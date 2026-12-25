// chat.html, part 02: Queue storage, reading answers aloud, the access token, API calls and the chat WebSocket.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // CONV-02: the server keeps and sends the queue (`serverQueue`). `queuedPrompts` holds what it does not have:
    // messages written offline, until they reach it, and the orchestrator's, which this page sends.
    // What survives a reload waits for you; it never goes out by itself.
    const QUEUE_KEY = 'loro_queue';
    function storedQueue() {
      try { const items = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); return Array.isArray(items) ? items : []; } catch (_) { return []; }
    }
    let queuedPrompts = storedQueue().map(item => ({ ...item, id: item.id || newSendId(), held: true }));
    let serverQueue = { items: [], paused: '' };
    let activity = [];  // what each conversation is doing: the server tells it as it changes
    let shownStream = '';  // the turn whose socket events this chat is showing: several can work at once
    let lastSent = null;
    let localCommand = '';
    // After Stop or an error the orchestrator's queue waits for the user: it never fires by itself.
    let queuePaused = queuedPrompts.some(item => item.orch);
    let messages = [];
    // While something is being brought, an empty chat shows a spinner instead of flashing the welcome screen.
    let chatLoading = true;
    document.querySelectorAll('[data-mod-key]').forEach((key) => { if (/Mac|iPhone|iPad/.test(navigator.platform)) key.textContent = '⌘'; });
    // A conversation just opened is placed at its end at once, and stays there while its images arrive.
    let stickToEnd = false;
    let currentDiffPath = null;

    let autoTts = (() => { try { return localStorage.getItem('loro_auto_tts') === 'true'; } catch (_) { return false; } })();  // WEB-19: blocked storage must not stop the page
    let ttsAudio = null;
    let recognition = null;
    let isDictating = false;
    let sendAfterDictation = false;  // «Send» was pressed while the voice was still being recorded or written: it goes out with the text
    let isLiveOpen = false;
    let isLiveListening = false;

    // What is being read aloud (a message, an answer, Live): the header speaker turns red and stops it with a tap,
    // like the app's. With nothing being read, it switches the automatic reading on and off.
    let speaking = false;
    let speakingMsg = -1;

    function syncAutoTtsIcon() {
      const btn = document.getElementById('tts-auto-btn');
      const icon = document.getElementById('tts-auto-icon');
      const red = ['bg-error-container', 'text-on-error-container'];
      const on = ['text-primary', 'bg-primary-container/40'];
      btn.classList.remove(...red, ...on, 'text-on-surface-variant');
      let label;
      if (speaking) {
        btn.classList.add(...red);
        icon.textContent = 'volume_up';
        icon.style.fontVariationSettings = "'FILL' 1";
        label = LoroI18n.t('Stop reading aloud');
      } else if (autoTts) {
        btn.classList.add(...on);
        icon.textContent = 'volume_up';
        icon.style.fontVariationSettings = "'FILL' 1";
        label = LoroI18n.t('Turn off automatic reading aloud');
      } else {
        btn.classList.add('text-on-surface-variant');
        icon.textContent = 'volume_off';
        icon.style.fontVariationSettings = "'FILL' 0";
        label = LoroI18n.t('Turn on automatic reading aloud');
      }
      btn.setAttribute('aria-label', label);
      btn.title = label;
      // The listen button of the message being read becomes its stop button.
      document.querySelectorAll('[onclick^="speakMsg("]').forEach((button) => {
        const mine = speaking && button.getAttribute('onclick') === `speakMsg(${speakingMsg})`;
        const glyph = button.querySelector('.material-symbols-outlined');
        if (glyph) glyph.textContent = mine ? 'stop_circle' : 'volume_up';
        const text = LoroI18n.t(mine ? 'Stop reading aloud' : 'Listen');
        button.title = text;
        button.setAttribute('aria-label', text);
      });
    }

    function toggleAutoTts() {
      if (speaking) {
        stopLiveAudio();
        if (autoTts) {
          autoTts = false;
          localStorage.setItem('loro_auto_tts', 'false');
        }
        syncAutoTtsIcon();
        return;
      }
      autoTts = !autoTts;
      localStorage.setItem('loro_auto_tts', String(autoTts));
      syncAutoTtsIcon();
    }

    /** How much is read on its own: 'all', 'summary' (the result and decisions) or 'alerts'. */
    const speechDetail = () => localStorage.getItem('loro_speech_detail') || 'all';

    let ttsRun = 0;
    let ttsRelease = null;
    let ttsAbort = null; // what is being asked of the server for the voice, cancelled when the reading stops

    /** Short sentences, so the first one is heard while the next ones are still being made. */
    function sentencesOf(text) {
      const pieces = text.replace(/\s+/g, ' ').match(/[^.!?…\n]+[.!?…]*\s*/g) || [text];
      const out = [];
      for (const piece of pieces) {
        const clean = piece.trim();
        if (!clean) continue;
        if (out.length && out[out.length - 1].length < 40) out[out.length - 1] += ' ' + clean;
        else out.push(clean);
      }
      return out;
    }

    async function fetchSpeech(sentence) {
      try {
        const voice = localStorage.getItem('loro_tts_voice') || 'es-ES-AlvaroNeural';
        const rateVal = parseFloat(localStorage.getItem('loro_tts_rate') || '1.1');
        const pct = Math.round((rateVal - 1) * 100);
        const rate = (pct >= 0 ? '+' : '') + pct + '%';
        const res = await apiFetch('/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: sentence.slice(0, 1800), voice, rate, pitch: '+0Hz' }),
          signal: ttsAbort?.signal,
        });
        return res.ok ? URL.createObjectURL(await res.blob()) : null;
      } catch (_) { return null; }
    }

    async function speakText(text, { onEnd } = {}) {
      if (!text || !text.trim()) return onEnd?.();
      stopLiveAudio();
      const run = ++ttsRun;
      ttsAbort = new AbortController();
      speaking = true;
      syncAutoTtsIcon();
      const parts = sentencesOf(text.slice(0, 1800));
      let next = fetchSpeech(parts[0]);
      for (let i = 0; i < parts.length; i++) {
        const url = await next;
        if (run !== ttsRun) { if (url) URL.revokeObjectURL(url); return; }
        // The next sentence is made while this one is heard.
        next = i + 1 < parts.length ? fetchSpeech(parts[i + 1]) : null;
        if (!url) continue;
        await new Promise((resolve) => {
          ttsRelease = resolve;
          ttsAudio = new Audio(url);
          ttsAudio.onended = resolve;
          ttsAudio.onerror = resolve;
          ttsAudio.play().catch(resolve);
        });
        URL.revokeObjectURL(url);
        if (run !== ttsRun) return;
      }
      speaking = false;
      speakingMsg = -1;
      syncAutoTtsIcon();
      onEnd?.();
    }

    function stopLiveAudio() {
      ttsRun++;
      ttsAbort?.abort();
      ttsAbort = null;
      if (speaking) {
        speaking = false;
        speakingMsg = -1;
        syncAutoTtsIcon();
      }
      if (ttsAudio) {
        try { ttsAudio.pause(); ttsAudio.currentTime = 0; } catch (_) {}
        ttsAudio = null;
      }
      const release = ttsRelease;
      ttsRelease = null;
      release?.();
    }

    async function ensureToken() {
      if (apiToken && window.LoroApi) {
        const ok = await window.LoroApi.exchangeSessionCookie(apiToken);
        apiToken = '';
        if (ok) {
          sessionReady = true;
          return true;
        }
      }
      if (window.LoroApi && await window.LoroApi.hasActiveSession()) {
        sessionReady = true;
        return true;
      }
      const ticket = new URLSearchParams(location.hash.slice(1)).get('ticket');
      if (ticket && window.LoroApi) {
        history.replaceState(null, '', location.pathname + location.search);
        if (await window.LoroApi.exchangeSessionCookie(ticket)) {
          sessionReady = true;
          return true;
        }
      }
      return askToken(false);
    }

    function askToken(forcePrompt) {
      if (!forcePrompt && sessionReady) return true;
      const dlg = document.getElementById('token-dialog');
      const inp = document.getElementById('token-modal-input');
      const err = document.getElementById('token-modal-error');
      if (err) { err.textContent = ''; err.classList.add('hidden'); }
      if (inp) inp.value = '';
      if (dlg && typeof dlg.showModal === 'function') {
        dlg.showModal();
      }
      return false;
    }

    async function submitTokenModal(ev) {
      if (ev) ev.preventDefault();
      const dlg = document.getElementById('token-dialog');
      const inp = document.getElementById('token-modal-input');
      const err = document.getElementById('token-modal-error');
      const candidate = (inp ? inp.value : '').trim();
      if (!candidate) {
        if (err) { err.textContent = LoroI18n.t('Enter a valid token.'); err.classList.remove('hidden'); }
        return;
      }
      if (window.LoroApi) {
        const ok = await window.LoroApi.exchangeSessionCookie(candidate);
        if (!ok) {
          if (err) { err.textContent = LoroI18n.t('Wrong token or rejected by the server.'); err.classList.remove('hidden'); }
          return;
        }
      }
      apiToken = '';
      sessionReady = true;
      if (dlg) dlg.close();
      connectWs();
      loadContext();
      flushOutbox();
    }

    /** WEB-03: after a 401 (sessions closed, or expired) nothing would ask for the key again and the socket stayed parked. */
    function sessionLost() {
      apiToken = '';
      sessionReady = false;
      const dlg = document.getElementById('token-dialog');
      if (dlg && !dlg.open) askToken(true);  // once: while the dialog is open further 401s add nothing
      watchForSession();
    }

    /** The key may be fine again (another tab signed in, or a clash of cookies ended): look quietly instead of staying parked. */
    let sessionWatch = null;
    async function recoverSession() {
      if (sessionReady || !window.LoroApi || !(await window.LoroApi.hasActiveSession())) return;
      sessionReady = true;
      const dlg = document.getElementById('token-dialog');
      if (dlg && dlg.open) dlg.close();
      connectWs();
      loadContext();
      flushOutbox();  // what was written while the page had no session goes now, not on the next click
    }

    function watchForSession() {
      if (sessionWatch) return;
      const dlg = document.getElementById('token-dialog');
      if (dlg) dlg.addEventListener('close', () => { recoverSession(); });  // closed without a key: try the session we may still hold
      sessionWatch = setInterval(recoverSession, 15000);
      document.addEventListener('visibilitychange', () => { if (!document.hidden) recoverSession(); });
    }

    async function apiFetch(path, opts = {}) {
      if (window.LoroApi) return window.LoroApi.apiFetch(path, apiToken, opts, sessionLost);
      const res = await fetch(path, Object.assign({ credentials: 'same-origin' }, opts));
      if (res.status === 401) {
        sessionLost();
        throw new Error(LoroI18n.t('Invalid token (401)'));
      }
      return res;
    }

    /** An event that cannot be handled must not stop the socket, but it leaves a trace: once per kind. */
    const reportedWsFailures = new Set();
    function receiveWsEvent(raw) {
      let event = null;
      try {
        event = JSON.parse(raw);
        handleWsEvent(event);
      } catch (err) {
        const kind = event?.type || 'json';
        if (reportedWsFailures.has(kind)) return;
        reportedWsFailures.add(kind);
        window.LoroReport?.('chat-ws', `${kind}: ${err.stack || err.message}`);
      }
    }

    function connectWs() {
      if (!sessionReady) return;
      if (window.LoroWs) {
        if (!wsClient) {
          wsClient = window.LoroWs.createReconnectingSocket({
            getUrl: () => {
              if (!sessionReady) return '';
              const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
              return `${proto}//${location.host}/ws/chat`;
            },
            onOpen: (_ev, sock) => {
              ws = sock;
              setConnectionStatus(LoroI18n.t('Online'), 'success');
              resumeAfterReconnect(sock);
              flushOutbox();
              renderQueue();
              flushQueue();
              refreshAfterActivity();  // what changed while the socket was down was never announced
            },
            onClose: () => {
              setConnectionStatus(LoroI18n.t('Reconnecting'), 'warning');
            },
            onMessage: (ev) => {
              receiveWsEvent(ev.data);
            },
          });
          window.addEventListener('online', () => { if (wsClient) wsClient.forceReconnect(); });
          // CONV-14 / UX-4: back on screen, check the socket now (reconnect, or ping one that looks open)
          // instead of waiting for the backoff.
          document.addEventListener('visibilitychange', () => {
            if (!document.hidden && wsClient) wsClient.check();
          });
        }
        ws = wsClient.connect();
        return;
      }
      if (ws) { try { ws.close(); } catch (_) {} }
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
      ws = new WebSocket(`${proto}//${location.host}/ws/chat`);
      ws.onopen = () => {
        setConnectionStatus(LoroI18n.t('Online'), 'success');
        resumeAfterReconnect(ws);
        flushOutbox();
        flushQueue();
        refreshAfterActivity();
      };
      ws.onclose = () => {
        setConnectionStatus(LoroI18n.t('Reconnecting'), 'warning');
        setTimeout(connectWs, 2500);
      };
      ws.onmessage = (ev) => {
        receiveWsEvent(ev.data);
      };
    }

    function wsIsOpen() {
      const sock = (wsClient && wsClient.getSocket()) || ws;
      return Boolean(sock && sock.readyState === WebSocket.OPEN);
    }
