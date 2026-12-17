// Split view (ESC-20b): a second conversation in a column beside the main one, on wide screens only.
// The main column is the whole chat page and keeps every feature (tools, attachments, orchestrator...). This is a
// light, independent chat: its own WebSocket, its own messages, composer and queue. Events are told apart by their
// stream id and conversation, so the two columns can work at once. «Make main» swaps the two conversations.
// Both columns use the engine the page is on (the server holds one session engine).
window.LoroChatSplit = (() => {
  const STORE = 'loro_chat_split@';
  const WIDTH = 'loro_chat_split_width@';
  const SPLIT = 'chat-split';
  const WIDE = '(min-width: 1024px)';
  // What a running turn sends; the rest of the socket's traffic (queue, activity, teams...) is not a turn.
  const RUN_EVENTS = new Set(['init', 'status', 'retrying', 'delta', 'done', 'error', 'cancelled', 'question',
    'permission_request', 'permission_resolved', 'checklist', 'artifact', 'subagent', 'progress_voice']);
  const same = (text) => text;

  // ---- Pure logic: no page, so it is tested alone ----
  const core = {
    RUN_EVENTS,

    /** The second conversation of a project, as it was left: { id, engine, title } or null. */
    read(storage, workdir) {
      try {
        const saved = JSON.parse(storage.getItem(STORE + (workdir || '')) || 'null');
        if (!saved || typeof saved.id !== 'string' || !saved.id) return null;
        return { id: saved.id, engine: String(saved.engine || ''), title: String(saved.title || '') };
      } catch (_) { return null; }
    },

    write(storage, workdir, side) {
      try {
        if (side) storage.setItem(STORE + (workdir || ''), JSON.stringify({ id: side.id, engine: side.engine || '', title: side.title || '' }));
        else storage.removeItem(STORE + (workdir || ''));
      } catch (_) { /* private mode */ }
    },

    /**
     * Does this socket message belong to the turn this column shows? `view`: { conversationId, streams (the ids
     * of the turns sent from here), listening (a send or an attach is waiting for its events) }.
     * Events of a turn carry their stream id; the ones of a re-attach carry none.
     */
    accepts(view, ev) {
      if (!ev || !RUN_EVENTS.has(ev.type)) return false;
      if (ev.conversation_id && view.conversationId && ev.conversation_id !== view.conversationId) return false;
      if (ev.stream_id) return view.streams.has(ev.stream_id);
      return Boolean(view.listening);
    },

    /** The two columns trade conversations. */
    swap(main, side) { return { main: side, side: main }; },

    /**
     * What the second column shows once the main one changed: never the same conversation twice. If the main
     * column just opened the second one's conversation, the second takes the one the main one left.
     */
    reconcile(main, side, previousMain) {
      if (!side) return null;
      if (!main || side.id !== main.id) return side;
      return previousMain && previousMain.id !== main.id ? previousMain : null;
    },

    /** The saved history as this column's messages. */
    fromHistory(list, deps = {}) {
      const t = deps.t || same;
      const format = deps.format || ((name, detail, label, icon) => ({ label: label || name, icon: icon || 'bolt', detail: String(detail || '') }));
      return (list || []).map((m) => ({
        role: m.role === 'user' ? 'user' : 'assistant',
        text: String(m.text || ''),
        steps: (m.steps || []).flatMap((step) => {
          if (step.kind === 'thought' && step.text) return [{ icon: 'psychology', label: t('Reasoning'), detail: '', phase: 'DONE' }];
          if (step.kind === 'tool' && step.tool_name) {
            const f = format(step.tool_name, step.detail || '', step.label, step.icon);
            return [{ icon: f.icon, label: f.label, detail: f.detail, phase: step.step_state || 'DONE' }];
          }
          return [];
        }),
        streaming: false,
        status: null,
      }));
    },

    /**
     * Applies one event of a turn to the messages (the last one is the answer being written).
     * Returns 'done', 'error' or 'cancelled' when the turn ended, '' otherwise.
     */
    apply(messages, ev, deps = {}) {
      const t = deps.t || same;
      const format = deps.format || ((name, detail, label, icon) => ({ label: label || name, icon: icon || 'bolt', detail: String(detail || ''), shortStatus: label || name }));
      const last = messages[messages.length - 1];
      if (!last || last.role !== 'assistant') return '';
      switch (ev.type) {
        case 'init':
          last.status = t('Thinking…');
          return '';
        case 'status': {
          const raw = String(ev.tool_name || ev.state || t('Working')).trim();
          if (ev.state === 'thinking' && !ev.tool_name) { last.status = t('Thinking…'); return ''; }
          const f = format(raw, ev.detail || '', ev.label, ev.icon);
          last.status = f.shortStatus || f.label;
          if (raw === 'read_only_turn') { last.note = ev.detail || ''; return ''; } // the project was busy: this answer only reads
          if (['system_message', 'ephemeral_message', 'agent_response'].includes(raw)) return '';
          const key = ev.step_index != null ? `step-${ev.step_index}` : `step-${last.steps.length}`;
          const step = { key, icon: f.icon, label: f.label, detail: f.detail, phase: ev.step_state || '' };
          const at = last.steps.findIndex((item) => item.key === key);
          if (at >= 0) last.steps[at] = { ...last.steps[at], ...step };
          else last.steps.push(step);
          return '';
        }
        case 'retrying':
          last.status = ev.active === false ? t('Thinking…') : t('Request limit · retrying');
          return '';
        case 'delta':
          last.text += String(ev.text || '');
          last.status = null;
          return '';
        case 'question':
          last.questions = ev.questions || [];
          return '';
        case 'permission_request': {
          const asked = {
            request_id: ev.request_id || '', title: ev.title || t('Confirm action'),
            detail: ev.full || ev.detail || '', resolved: null, sending: false,
          };
          if (last.permission && last.permission.resolved == null) {
            if (last.permission.request_id !== asked.request_id) {
              last.permissionQueue = [...(last.permissionQueue || []).filter((p) => p.request_id !== asked.request_id), asked];
            }
          } else {
            last.permission = asked;
            last.status = t('Waiting for approval…');
          }
          return '';
        }
        case 'permission_resolved':
          last.permissionQueue = (last.permissionQueue || []).filter((p) => p.request_id !== ev.request_id);
          if (last.permission && last.permission.request_id === ev.request_id) {
            last.permission = last.permissionQueue.shift() || null;
          }
          return '';
        case 'done':
          last.text = ev.response || last.text;
          last.streaming = false;
          last.status = null;
          last.permission = null;
          if (ev.duration_seconds) last.durationSeconds = Math.round(ev.duration_seconds);
          return 'done';
        case 'error':
        case 'cancelled':
          if (ev.type === 'error') last.text = [last.text, `⚠️ ${ev.message || t('Error')}`].filter(Boolean).join('\n\n');
          else last.text = last.text || t('(Cancelled)');
          last.streaming = false;
          last.status = null;
          last.permission = null;
          return ev.type;
        default:
          return '';
      }
    },
  };

  // ---- The column ----
  let host = null; // what the page gives: see chat.html
  let columns = null;
  let panel = null;
  let box = null;
  let input = null;
  let socket = null;
  let side = null; // { id, engine, title } of the second conversation, or null
  let project = '';
  let previousMain = null;
  let lastMainId = '';
  let messages = [];
  let rows = [];
  let streams = new Set();
  let listening = false;
  let streaming = false;
  let seqShown = 0;
  let loadSeq = 0;
  let loadedFor = ''; // the conversation whose history is on screen
  let ready = false; // its history has been read: the socket may attach to a running turn
  let waiting = []; // this conversation's messages in the server queue
  let paintQueued = false;
  let narrow = null;

  const esc = (text) => window.LoroSafe.esc(text); // WEB-17
  const tr = (text) => LoroI18n.t(text);
  const newId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  const deps = () => ({ t: tr, format: host.formatStep });
  const wide = () => Boolean(narrow && narrow.matches);
  const available = () => Boolean(host && wide() && !host.orchestrating() && host.workdir());

  function visible() {
    // Never the same conversation twice: while the main column has it, the second one waits.
    return Boolean(side && available() && side.engine === host.engine() && side.id !== host.active());
  }

  function saveSide() {
    core.write(localStorage, project, side);
  }

  // Width of the divider, remembered per project like the tabs.
  const widthKey = () => WIDTH + (project || '');
  function restoreWidth() {
    let width = '';
    try { width = localStorage.getItem(widthKey()) || ''; } catch (_) { /* private mode */ }
    if (width) columns.style.setProperty(`--split-${SPLIT}`, width);
    else columns.style.removeProperty(`--split-${SPLIT}`);
  }
  function persistWidth() {
    const width = columns.style.getPropertyValue(`--split-${SPLIT}`);
    try {
      if (width) localStorage.setItem(widthKey(), width);
      else localStorage.removeItem(widthKey());
      localStorage.removeItem(`loro_split_${SPLIT}`); // the divider's own copy is global; ours is per project
    } catch (_) { /* private mode */ }
  }

  // ---- Socket ----
  function connect() {
    if (socket) return;
    socket = LoroWs.createReconnectingSocket({
      getUrl: () => (visible() ? `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/chat` : ''),
      onOpen: () => { setStatus(''); if (ready) attachRun(); loadQueue(); },
      onClose: () => { if (visible()) setStatus(tr('Reconnecting')); },
      onMessage: (event) => { try { onEvent(JSON.parse(event.data)); } catch (_) { /* not ours */ } },
    });
    socket.connect();
  }

  function disconnect() {
    if (!socket) return;
    socket.close();
    socket = null;
    listening = false;
    streams = new Set();
  }

  const open = () => Boolean(socket && socket.getSocket() && socket.getSocket().readyState === WebSocket.OPEN);
  const post = (payload) => { try { socket.getSocket().send(JSON.stringify(payload)); return true; } catch (_) { return false; } };

  function onEvent(ev) {
    if (!side) return;
    if (ev.type === 'queue') { setWaiting(ev.items || []); return; }
    if (ev.type === 'queue_started') {
      if (ev.item && ev.item.conversation_id === side.id) showQueued(ev.item);
      return;
    }
    if (ev.type === 'accepted') {
      if (ev.duplicate && streams.has(ev.client_message_id)) { streams.delete(ev.client_message_id); attachRun(); }
      return;
    }
    if (ev.type === 'error' && ev.error_kind === 'busy' && ev.stream_id && streams.has(ev.stream_id)) { refused(ev.stream_id); return; }
    if (!core.accepts({ conversationId: side.id, streams, listening }, ev)) return;
    if (typeof ev.seq === 'number') {
      if (ev.seq <= seqShown) return;
      seqShown = ev.seq;
    }
    const outcome = core.apply(messages, ev, deps());
    if (outcome) turnEnded(outcome);
    paint();
  }

  function turnEnded(outcome) {
    streaming = false;
    listening = false;
    setStatus('');
    host.afterTurn(side.id, outcome);
    refreshButtons();
  }

  // ---- Messages ----
  async function load() {
    const seq = ++loadSeq;
    const id = side.id;
    loadedFor = id;
    ready = false;
    messages = [];
    rows = [];
    box.replaceChildren();
    streaming = false;
    listening = false;
    streams = new Set();
    setStatus(tr('Loading the conversation…'));
    let list = null;
    try {
      const res = await host.api(`/conversations/${encodeURIComponent(id)}/messages?limit=60&engine=${encodeURIComponent(side.engine)}`);
      if (res.ok) list = (await res.json()).messages || [];
    } catch (_) { /* shown below */ }
    if (seq !== loadSeq || !side || side.id !== id) return;
    if (!list) {
      setStatus(tr('Could not load the conversation history.'), true);
      return;
    }
    setStatus('');
    messages = core.fromHistory(list, deps());
    ready = true;
    paint(true);
    await attachRun();
  }

  /** A turn already running in this conversation (started in the other column, or before a reload): follow it. */
  async function attachRun() {
    if (!side || !open()) return;
    const id = side.id;
    let run = null;
    try {
      run = (await (await host.api(`/status?conversation_id=${encodeURIComponent(id)}`, { cache: 'no-store' })).json()).active_run;
    } catch (_) { return; }
    if (!side || side.id !== id) return;
    if (!run || !run.running || run.conversation_id !== id) {
      if (streaming) { // its end was missed while offline
        messages.forEach((m) => { m.streaming = false; m.status = null; });
        streaming = false;
        paint();
        refreshButtons();
      }
      return;
    }
    const lastUser = [...messages].reverse().find((m) => m.role === 'user');
    if (run.prompt && (!lastUser || lastUser.text !== run.prompt)) {
      messages.forEach((m) => { m.streaming = false; });
      messages.push({ role: 'user', text: run.prompt, steps: [], streaming: false });
    }
    let last = messages[messages.length - 1];
    if (!last || last.role !== 'assistant' || !last.streaming) {
      last = { role: 'assistant', text: '', steps: [], streaming: true, status: tr('Thinking…') };
      messages.push(last);
    }
    last.text = '';
    last.steps = [];
    streaming = true;
    listening = true;
    seqShown = 0;
    paint();
    refreshButtons();
    post({ type: 'attach', conversation_id: id, after_seq: 0 });
  }

  function showQueued(item) {
    streams.add(item.id);
    seqShown = 0;
    listening = false;
    messages.forEach((m) => { m.streaming = false; m.status = null; });
    messages.push({ role: 'user', text: item.prompt, steps: [], streaming: false });
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: tr('Thinking…') });
    streaming = true;
    paint();
    refreshButtons();
  }

  async function send() {
    const text = input.value.trim();
    if (!text || !side) return;
    input.value = '';
    if (streaming || !open()) { await enqueue(text); return; }
    execute(text);
  }

  function execute(prompt) {
    const id = newId();
    streams.add(id);
    seqShown = 0;
    listening = true; // an error without a stream id (a folder that is not open) is for this send
    streaming = true;
    messages.push({ role: 'user', text: prompt, steps: [], streaming: false });
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: tr('Thinking…') });
    const sent = post({
      type: 'chat', prompt, client_message_id: id, engine: side.engine, model: host.model() || null,
      mode: host.mode() || 'auto', effort: host.effort() || 'medium', workdir: host.workdir() || null,
      conversation_id: side.id, image_ids: [],
    });
    if (!sent) {
      messages.splice(-2, 2);
      streaming = false;
      listening = false;
      input.value = prompt;
    }
    paint(true);
    refreshButtons();
  }

  /** The project is busy or the socket is down: the server's queue sends it when it can. */
  async function enqueue(prompt) {
    try {
      const res = await host.api('/queue', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          id: newId(), prompt, engine: side.engine || 'agy', workdir: host.workdir() || '', conversation_id: side.id,
          model: host.model() || null, mode: host.mode() || 'auto', effort: host.effort() || 'medium', attachments: [], hold: false,
        }),
      });
      if (!res.ok) throw new Error('refused');
      setWaiting((await res.json()).items || []);
      window.LoroToast?.show({ icon: 'schedule', message: tr('Queued: it goes out when the project is free.') });
    } catch (_) {
      input.value = prompt;
      window.LoroToast?.show({ icon: 'error', message: tr('Could not queue the message. Check the connection.') });
    }
  }

  /** The server said the project is busy: that message leaves the conversation and waits in the queue. */
  function refused(id) {
    streams.delete(id);
    listening = false;
    streaming = false;
    const user = messages[messages.length - 2];
    messages.splice(-2, 2);
    paint();
    refreshButtons();
    if (user && user.role === 'user') enqueue(user.text);
  }

  async function loadQueue() {
    try {
      const res = await host.api('/queue');
      if (res.ok) setWaiting((await res.json()).items || []);
    } catch (_) { /* the socket tells it as it changes */ }
  }

  function setWaiting(items) {
    if (!side) return;
    waiting = items.filter((item) => item.conversation_id === side.id);
    const list = panel.querySelector('[data-queue]');
    list.classList.toggle('hidden', !waiting.length);
    list.innerHTML = waiting.map((item) => `<div class="lo-chatsplit__queued"><span class="material-symbols-outlined" aria-hidden="true">schedule</span>
        <span class="lo-chatsplit__queued-text">${esc(item.prompt)}</span>
        <button type="button" data-unqueue="${esc(item.id)}" class="btn btn-ghost btn-sm btn-square" aria-label="${esc(tr('Remove from the queue'))}" title="${esc(tr('Remove from the queue'))}"><span class="material-symbols-outlined" aria-hidden="true">close</span></button></div>`).join('');
  }

  function cancel() {
    if (side) post({ type: 'cancel', conversation_id: side.id, workdir: host.workdir() || '' });
  }

  async function answerPermission(index, approved) {
    const asked = messages[index] && messages[index].permission;
    if (!asked || asked.sending || asked.resolved != null) return;
    asked.sending = true;
    paint();
    let outcome = 'unreachable';
    try {
      const res = await host.api('/chat/permission', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: asked.request_id, approved, explanation: '' }),
      });
      if (res.ok) outcome = (await res.json()).ok ? 'given' : 'stale';
    } catch (_) { /* told below */ }
    asked.sending = false;
    if (outcome === 'given') asked.resolved = approved;
    else if (outcome === 'stale') {
      messages[index].permission = (messages[index].permissionQueue || []).shift() || null;
      window.LoroToast?.show({ icon: 'info', message: tr('This permission is no longer pending.') });
    } else window.LoroToast?.show({ icon: 'error', message: tr("It didn't reach the Mac. Try again.") });
    paint();
  }

  // ---- Drawing ----
  function stepMark(step) {
    if (step.phase === 'FAILED') return '<span class="material-symbols-outlined lo-chatsplit__step-fail" aria-hidden="true">close</span>';
    if (step.phase === 'DONE') return '<span class="material-symbols-outlined lo-chatsplit__step-ok" aria-hidden="true">check</span>';
    if (step.phase) return '<span class="material-symbols-outlined animate-spin" aria-hidden="true">progress_activity</span>';
    return '';
  }

  function messageHtml(m, index) {
    if (m.role === 'user') {
      return `<div class="lo-chatsplit__user"><div class="lo-user-message rounded-2xl rounded-tr-md bg-surface-container-high px-4 py-3">${esc(m.text).replace(/\n/g, '<br>')}</div></div>`;
    }
    const steps = (m.steps || []).length
      ? `<details class="lo-chatsplit__steps" data-steps="${index}"${m.stepsOpen ? ' open' : ''}><summary>${m.status ? esc(m.status) : `${m.steps.length} ${esc(tr(m.steps.length === 1 ? 'step' : 'steps'))}`}</summary>
          ${m.steps.map((step) => `<div class="lo-chatsplit__step"><span class="material-symbols-outlined" aria-hidden="true">${esc(step.icon || 'bolt')}</span><span class="lo-chatsplit__step-text"><b>${esc(step.label)}</b> ${esc(step.detail)}</span>${stepMark(step)}</div>`).join('')}</details>`
      : (m.status ? `<div class="lo-chatsplit__status" role="status">${esc(m.status)}</div>` : '');
    const asked = m.permission && m.permission.resolved == null ? m.permission : null;
    const permission = asked ? `<div class="lo-chatsplit__permission" role="group" aria-label="${esc(asked.title)}">
        <b>${esc(asked.title)}</b>${asked.detail ? `<pre>${esc(asked.detail)}</pre>` : ''}
        <span><button type="button" data-allow="${index}" ${asked.sending ? 'disabled' : ''} class="btn btn-ghost btn-sm lo-chatsplit__yes">${esc(tr('Approve'))}</button>
        <button type="button" data-deny="${index}" ${asked.sending ? 'disabled' : ''} class="btn btn-ghost btn-sm lo-chatsplit__no">${esc(tr('Reject'))}</button></span></div>` : '';
    const note = m.note ? `<div class="lo-chatsplit__status">${esc(m.note)}</div>` : '';
    const questions = (m.questions || []).map((q) => `<div class="lo-chatsplit__status">${esc(q.question || '')}</div>`).join('');
    const body = m.text ? host.markdown(m.text) : '';
    return `<div class="lo-chatsplit__answer">${note}${steps}<div class="lo-assistant-content lo-response-text">${body}</div>${questions}${permission}</div>`;
  }

  function paint(toEnd = false) {
    if (paintQueued && !toEnd) return;
    paintQueued = true;
    requestAnimationFrame(() => {
      paintQueued = false;
      if (!side) return;
      const near = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
      messages.forEach((m, index) => {
        const html = messageHtml(m, index);
        let row = rows[index];
        if (!row) {
          row = { element: document.createElement('div'), html: '' };
          row.element.className = 'lo-chatsplit__row';
          box.append(row.element);
          rows[index] = row;
        }
        if (row.html !== html) {
          row.html = html;
          row.element.innerHTML = html;
          host.decorate(row.element);
        }
      });
      while (rows.length > messages.length) rows.pop().element.remove();
      if (toEnd || near) box.scrollTop = box.scrollHeight;
      box.parentElement.dataset.empty = String(!messages.length);
    });
  }

  function setStatus(text, failed = false) {
    const line = panel.querySelector('[data-status]');
    line.textContent = text;
    line.classList.toggle('hidden', !text);
    line.dataset.failed = String(failed);
  }

  function refreshButtons() {
    panel.querySelector('[data-stop]').classList.toggle('hidden', !streaming);
    panel.querySelector('[data-send]').classList.toggle('hidden', streaming);
  }

  function refreshHeader() {
    const title = (side && (host.title(side.id) || side.title)) || tr('New conversation');
    if (side && title !== side.title && host.title(side.id)) { side.title = title; saveSide(); }
    panel.querySelector('[data-title]').textContent = title;
    panel.querySelector('[data-pick]').title = title;
  }

  // ---- Showing, hiding, choosing ----
  function show() {
    const button = document.getElementById('split-btn');
    button?.classList.toggle('lo-split-off', !available());
    if (!panel) {
      if (!side) return;
      build();
    }
    const on = visible();
    columns.toggleAttribute('data-split-open', on);
    button?.setAttribute('aria-pressed', String(on));
    if (!on) { disconnect(); return; }
    refreshHeader();
    connect();
    if (loadedFor !== side.id) load();
  }

  /** Opens `choice` ({ id, engine, title }) in the second column. */
  function openIn(choice) {
    if (!available() || !choice || !choice.id) return false;
    if (choice.id === host.active()) {
      window.LoroToast?.show({ icon: 'info', message: tr('That conversation is already open in the main column.') });
      return false;
    }
    side = { id: choice.id, engine: choice.engine || host.engine(), title: choice.title || '' };
    saveSide();
    loadedFor = '';
    show();
    input?.focus();
    return true;
  }

  function close() {
    if (!side) return;
    disconnect();
    loadSeq++;
    loadedFor = '';
    ready = false;
    side = null;
    saveSide();
    messages = [];
    waiting = [];
    show();
    document.getElementById('split-btn')?.focus();
  }

  /** The second conversation becomes the main one, and the main one the second. */
  async function swapColumns() {
    if (!side) return;
    const swapped = core.swap({ id: host.active(), engine: host.engine(), title: host.title(host.active()) }, side);
    if (!swapped.side.id) { // the main chat is a new conversation: nothing to put beside it yet
      const next = side;
      close();
      await host.open(next.id, next.engine);
      return;
    }
    side = { ...swapped.side, engine: host.engine() };
    saveSide();
    loadedFor = '';
    const target = swapped.main;
    await host.open(target.id, target.engine);
    if (host.active() !== target.id) { // the main column could not open it: nothing was traded
      side = { ...swapped.main, engine: host.engine() };
      saveSide();
    }
    show();
    input.focus();
  }

  function candidates() {
    const mine = host.active();
    const seen = new Set([mine]);
    const out = [];
    for (const item of host.candidates()) {
      if (!item.id || seen.has(item.id)) continue;
      seen.add(item.id);
      out.push(item);
    }
    return out.slice(0, 14);
  }

  /** The conversations that can go in the second column, as a menu under `anchor`. */
  function choose(anchor) {
    const items = candidates().filter((item) => !side || item.id !== side.id);
    if (!items.length) {
      window.LoroToast?.show({ icon: 'info', message: tr('There are no other conversations in this project yet.') });
      return;
    }
    LoroMenu.open({
      anchor, key: 'chat-split-pick', label: tr('Open beside this conversation'),
      items: items.map((item) => ({ icon: 'chat_bubble', label: item.title || tr('New conversation'), run: () => openIn({ ...item, engine: item.engine || host.engine() }) })),
    });
  }

  /** The header button: closes the second column, or asks which conversation to put in it. */
  function toggle(anchor) {
    if (side && visible()) close();
    else choose(anchor);
  }

  /** Called by the page whenever its conversations, project or engine may have changed. */
  function sync() {
    if (!host) return;
    if (!columns) columns = document.getElementById('chat-columns');
    if (!columns) return;
    const workdir = host.workdir() || '';
    if (workdir !== project) {
      disconnect();
      loadSeq++;
      loadedFor = '';
      ready = false;
      project = workdir;
      lastMainId = '';
      side = workdir ? core.read(localStorage, workdir) : null;
      messages = [];
      if (panel) { box.replaceChildren(); rows = []; restoreWidth(); }
    }
    const main = host.active();
    if (main && main !== lastMainId) {
      const left = lastMainId ? { id: lastMainId, engine: host.engine(), title: host.title(lastMainId) } : null;
      if (side && left) {
        const kept = core.reconcile({ id: main }, side, left);
        if (kept !== side) {
          disconnect();
          loadSeq++;
          loadedFor = '';
          ready = false;
          messages = [];
          side = kept ? { ...kept, engine: host.engine() } : null;
          saveSide();
        }
      }
      lastMainId = main;
    }
    show();
  }

  // ---- Page ----
  function build() {
    panel = document.createElement('section');
    panel.id = 'chat-split';
    panel.className = 'lo-chatsplit';
    panel.setAttribute('aria-label', tr('Second conversation'));
    panel.innerHTML = `<header class="lo-chatsplit__head">
        <button type="button" data-pick class="btn btn-ghost btn-sm lo-chatsplit__title" aria-haspopup="menu"><span data-title class="truncate"></span><span class="material-symbols-outlined" aria-hidden="true">expand_more</span></button>
        <button type="button" data-swap class="btn btn-ghost btn-sm btn-square" aria-label="${esc(tr('Make this the main conversation'))}" title="${esc(tr('Make this the main conversation: the tools, shortcuts and changes follow the main one'))}"><span class="material-symbols-outlined" aria-hidden="true">swap_horiz</span></button>
        <button type="button" data-close class="btn btn-ghost btn-sm btn-square" aria-label="${esc(tr('Close the second column'))}" title="${esc(tr('Close the second column'))}"><span class="material-symbols-outlined" aria-hidden="true">close</span></button>
      </header>
      <div class="lo-chatsplit__body" data-empty="true">
        <div data-log role="log" aria-live="off" aria-label="${esc(tr('Second conversation'))}" tabindex="0" class="lo-chatsplit__log scrollable"></div>
        <p class="lo-chatsplit__hint">${esc(tr('This conversation has no messages yet.'))}</p>
      </div>
      <div data-status role="status" class="lo-chatsplit__line hidden"></div>
      <div data-queue class="lo-chatsplit__queue hidden"></div>
      <footer class="lo-chatsplit__composer">
        <textarea rows="2" data-input aria-label="${esc(tr('Message for the second conversation'))}" placeholder="${esc(tr('Reply here… (Enter sends)'))}"></textarea>
        <button type="button" data-stop class="btn btn-ghost btn-sm btn-square lo-chatsplit__round lo-chatsplit__round--stop hidden" aria-label="${esc(tr('Stop response'))}" title="${esc(tr('Stop response'))}"><span class="material-symbols-outlined" aria-hidden="true">stop</span></button>
        <button type="button" data-send class="btn btn-ghost btn-sm btn-square lo-chatsplit__round" aria-label="${esc(tr('Send message'))}" title="${esc(tr('Send message'))}"><span class="material-symbols-outlined" aria-hidden="true">send</span></button>
      </footer>`;
    columns.append(panel);
    box = panel.querySelector('[data-log]');
    input = panel.querySelector('[data-input]');
    panel.querySelector('[data-pick]').onclick = (event) => choose(event.currentTarget);
    panel.querySelector('[data-swap]').onclick = swapColumns;
    panel.querySelector('[data-close]').onclick = close;
    panel.querySelector('[data-send]').onclick = send;
    panel.querySelector('[data-stop]').onclick = cancel;
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); send(); }
      else if (event.key === 'Escape') document.getElementById('split-btn')?.focus();
    });
    panel.addEventListener('click', (event) => {
      const allow = event.target.closest('[data-allow]');
      const deny = event.target.closest('[data-deny]');
      const unqueue = event.target.closest('[data-unqueue]');
      if (allow) answerPermission(Number(allow.dataset.allow), true);
      else if (deny) answerPermission(Number(deny.dataset.deny), false);
      else if (unqueue) host.api(`/queue/${encodeURIComponent(unqueue.dataset.unqueue)}`, { method: 'DELETE' }).then((res) => (res.ok ? res.json() : null)).then((data) => data && setWaiting(data.items || [])).catch(() => {});
    });
    box.addEventListener('toggle', (event) => {
      const details = event.target.closest?.('[data-steps]');
      const message = details && messages[Number(details.dataset.steps)];
      if (message) message.stepsOpen = details.open;
    }, true);
    // The focused column shows a thin primary border; the tools panel always follows the main one.
    columns.addEventListener('focusin', (event) => { columns.dataset.focus = panel.contains(event.target) ? 'side' : 'main'; });
    LoroSplit.attach(columns, { name: SPLIT, label: tr('Width of the second column'), min: 300, minRest: 420, edge: 'end', target: '#chat-split' });
    columns.addEventListener('pointerup', (event) => { if (event.target.closest?.(`.lo-splitter[data-split="${SPLIT}"]`)) setTimeout(persistWidth, 0); });
    columns.addEventListener('keyup', (event) => { if (event.target.closest?.(`.lo-splitter[data-split="${SPLIT}"]`)) persistWidth(); });
    columns.addEventListener('dblclick', (event) => { if (event.target.closest?.(`.lo-splitter[data-split="${SPLIT}"]`)) setTimeout(persistWidth, 0); });
    restoreWidth();
  }

  /**
   * `config`: workdir(), engine(), active() (the main conversation), title(id), orchestrating(), model(), mode(),
   * effort(), api(path, options), markdown(text), decorate(element), formatStep(...), afterTurn(id, outcome),
   * candidates() [{ id, title, engine }], open(id, engine).
   */
  function init(config) {
    host = config;
    columns = document.getElementById('chat-columns');
    narrow = matchMedia(WIDE);
    narrow.addEventListener('change', () => sync());
    document.addEventListener('visibilitychange', () => { if (!document.hidden && socket) socket.check(); });
    const button = document.getElementById('split-btn');
    if (button) button.addEventListener('click', () => toggle(button));
    sync();
  }

  return { init, sync, openIn, close, available, toggle, core };
})();
