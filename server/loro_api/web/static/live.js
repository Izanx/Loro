/* Loro Live: hands-free voice, attachments, screen awake and spoken progress.
   Shares chat.html's globals (isLiveOpen, isLiveListening, recognition, isStreaming, messages). */
(() => {
  const el = (id) => document.getElementById(id);
  const PHRASES = [LoroI18n.t('Still working on it, give me a moment.'), LoroI18n.t('Still on your request.'),
    LoroI18n.t('One more second, checking it.'), LoroI18n.t('Still making progress.')];
  let paused = false; // the user stopped the microphone on purpose
  let heard = false; // something was recognized in the current listening
  let wakeLock = null;
  let progressTimer = null;
  let lastProgressAt = 0;
  let phrase = 0;

  /* Live shows and reads plain text: no file markers, links reduced to their label, no backticks. */
  const plain = (text) => String(text || '')
    .replace(/\[\[SEND_FILE:[^\]]*\]?\]?/g, '')
    .replace(/\[([^\]]+)\]\([^)\s]+\)/g, '$1')
    .replace(/`+|\*\*|^#{1,6}\s+/gm, '')
    .trim();

  // The colour parrot of the big disc takes the pose of what Live is doing (the same poses as the chat's).
  const label = (state, detail, pose = 'idle') => {
    el('live-state-label').textContent = state;
    if (detail !== undefined) el('live-sub-label').textContent = detail;
    const parrot = el('live-parrot');
    if (parrot && window.LoroStyle) LoroStyle.updateChatAvatar(parrot, pose, true);
  };
  const micActive = (active) => {
    el('live-mic-btn').classList.toggle('bg-error', active);
    el('live-mic-btn').classList.toggle('text-on-error', active);
    el('live-mic-btn').classList.toggle('bg-primary', !active);
    el('live-mic-btn').classList.toggle('text-on-primary', !active);
  };
  const speaking = () => Boolean(ttsAudio && !ttsAudio.paused && !ttsAudio.ended);

  /* Live waits a moment before sending, so a wrong transcription can be stopped. */
  const MAX_COUNTDOWN = 3;
  const countdownSeconds = () => {
    const saved = Number(localStorage.getItem('loro_send_countdown') ?? 2);
    return Number.isInteger(saved) && saved >= 0 && saved <= MAX_COUNTDOWN ? saved : 2;
  };
  let pendingSend = null;

  const toneOn = () => localStorage.getItem('loro_send_tone') !== 'off';
  function showTone() {
    const on = toneOn();
    el('live-send-tone-icon').textContent = on ? 'volume_up' : 'volume_off';
    const label = LoroI18n.t(on ? 'Mute the sent beep' : 'Play a beep when sent');
    el('live-send-tone').setAttribute('aria-label', label);
    el('live-send-tone').title = label;
  }
  el('live-send-tone')?.addEventListener('click', () => {
    localStorage.setItem('loro_send_tone', toneOn() ? 'off' : 'on');
    showTone();
  });
  showTone();

  function beep() {
    if (!toneOn()) return;
    try {
      const audio = new AudioContext();
      const tone = audio.createOscillator();
      const gain = audio.createGain();
      gain.gain.value = 0.08;
      tone.frequency.value = 880;
      tone.connect(gain).connect(audio.destination);
      tone.start();
      tone.stop(audio.currentTime + 0.12);
      tone.onended = () => audio.close();
    } catch (_) {}
  }

  function showCountdown(visible) {
    el('live-countdown').classList.toggle('hidden', !visible);
    el('live-countdown').classList.toggle('flex', visible);
  }

  function cancelSend() {
    if (!pendingSend) return '';
    clearInterval(pendingSend.timer);
    const { text } = pendingSend;
    pendingSend = null;
    showCountdown(false);
    return text;
  }

  function send(text) {
    label(LoroI18n.t('Sending…'), '', 'thinking');
    showFiles([]);
    lastProgressAt = Date.now();
    executePrompt(text, []);
  }

  function sendAfterCountdown(text) {
    let left = countdownSeconds();
    if (!left) return send(text);
    const show = () => { el('live-countdown-label').textContent = `${LoroI18n.t('Sending in')} ${left} s`; };
    label(LoroI18n.t('Ready to send'), '', 'waiting');
    show();
    showCountdown(true);
    pendingSend = { text, timer: setInterval(() => {
      left -= 1;
      if (left > 0) return show();
      cancelSend();
      beep();
      send(text);
    }, 1000) };
  }

  /* How long a pause the microphone waits before it takes the sentence as finished (1 to 8 s, as in the app),
     changed in steps of half a second with two buttons. */
  const PAUSE_MIN = 1, PAUSE_MAX = 8, PAUSE_STEP = 0.5;
  const pauseSeconds = () => {
    // Read here, not from LoroVoiceInput: that script is loaded after this one.
    const saved = parseFloat(localStorage.getItem('loro_pause_seconds'));
    return Math.min(PAUSE_MAX, Math.max(PAUSE_MIN, Number.isFinite(saved) ? saved : 4));  // the same default as voice-input.js and the app
  };
  const showPause = () => {
    const seconds = pauseSeconds();
    el('live-pause-label').textContent = `${seconds.toFixed(1)} s`;
    el('live-pause-less').disabled = seconds <= PAUSE_MIN;
    el('live-pause-more').disabled = seconds >= PAUSE_MAX;
  };
  const stepPause = (step) => {
    localStorage.setItem('loro_pause_seconds', String(Math.min(PAUSE_MAX, Math.max(PAUSE_MIN, pauseSeconds() + step))));
    showPause();
  };
  el('live-pause-less')?.addEventListener('click', () => stepPause(-PAUSE_STEP));
  el('live-pause-more')?.addEventListener('click', () => stepPause(PAUSE_STEP));
  showPause();

  el('live-countdown-cancel')?.addEventListener('click', () => {
    cancelSend();
    paused = true;
    el('live-user-caption').textContent = '—';
    label(LoroI18n.t('Paused'), LoroI18n.t('Tap the microphone to continue'));
  });
  el('live-countdown-edit')?.addEventListener('click', () => {
    const text = cancelSend();
    window.closeLiveModal();
    const input = el('prompt-input');
    input.value = text;
    input.dispatchEvent(new Event('input'));
    input.focus();
  });

  /* "Interrupt by talking": while an answer is read, the microphone waits for your voice.
     It only stops the reading, never the agent's work, and it is off unless turned on (headphones). */
  const BARGE_IN_BLOCKS = 4; // about a third of a second of voice: a cough does not count
  let monitor = null; // { microphone } while waiting for a voice

  function stopMonitor() {
    monitor?.microphone?.close();
    monitor = null;
  }

  async function waitForVoice() {
    stopMonitor();
    if (localStorage.getItem('loro_barge_in') !== 'true' || !navigator.mediaDevices?.getUserMedia) return;
    const mine = {};
    monitor = mine;
    const isSpeech = LoroVoiceInput.speechDetector();
    let voiced = 0;
    let played = false;
    try {
      const microphone = await LoroVoiceInput.openMicrophone((_, level) => {
        if (monitor !== mine) return;
        if (!speaking()) {
          if (played) stopMonitor(); // muted or finished
          return;
        }
        played = true;
        voiced = isSpeech(level) ? voiced + 1 : 0;
        if (voiced >= BARGE_IN_BLOCKS) {
          stopMonitor();
          stopLiveAudio();
          paused = false;
          listen();
        }
        // Echo cancelling also swallows your voice while the answer sounds: with headphones it is not needed.
      }, { echoCancellation: false });
      if (monitor === mine) mine.microphone = microphone;
      else microphone.close();
    } catch (_) {
      stopMonitor();
    }
  }

  function readAloud(text) {
    label(LoroI18n.t('Speaking…'), localStorage.getItem('loro_barge_in') === 'true'
      ? LoroI18n.t('Speak or tap the microphone to interrupt') : LoroI18n.t('Tap the microphone to interrupt'), 'talking');
    speakText(text, { onEnd: () => { stopMonitor(); resume(); } });
    waitForVoice();
  }

  async function keepAwake() {
    // Only available over HTTPS or on this computer; without it the screen simply follows the system.
    try {
      if (isLiveOpen && !document.hidden && navigator.wakeLock) wakeLock = await navigator.wakeLock.request('screen');
    } catch (_) {}
  }

  function caption(text) {
    const box = el('live-ai-caption');
    box.textContent = text || '—';
    box.scrollTop = box.scrollHeight;
  }

  function showFiles(files) {
    el('live-files').innerHTML = (files || []).map((file) => {
      const size = file.size > 1048576 ? `${(file.size / 1048576).toFixed(1)} MB` : file.size ? `${Math.max(1, Math.round(file.size / 1024))} KB` : '';
      return `<a href="/files/${encodeURIComponent(file.id)}" download="${window.LoroSafe.esc(file.name || file.filename || '')}" class="btn btn-sm flex gap-2 text-[13px]">
        <span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">download</span>
        <span class="flex-1 min-w-0 truncate">${window.LoroSafe.esc(file.name || file.filename || LoroI18n.t('File'))}</span>
        <span class="text-[11px] text-on-surface-variant">${size}</span></a>`;
    }).join('');
  }

  function listen() {
    if (!isLiveOpen || isLiveListening || document.hidden || pendingSend) return;
    const rec = initSpeechRecognition();
    if (!rec) {
      LoroDialog.alert({ title: LoroI18n.t('Your browser does not support speech recognition.') });
      return;
    }
    stopMonitor();
    stopLiveAudio();
    recognition = rec;
    isLiveListening = true;
    label(LoroI18n.t('Listening…'), LoroI18n.t('Speak when you like'), 'listening');
    micActive(true);
    let finalText = '';
    heard = false;
    rec.onresult = (event) => {
      let interim = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) finalText += event.results[i][0].transcript;
        else interim += event.results[i][0].transcript;
      }
      heard = Boolean((finalText || interim).trim());
      el('live-user-caption').textContent = finalText || interim || '…';
    };
    // Dictation on the Mac gives no words until the end: it says when it hears and when it writes.
    rec.onspeech = () => { heard = true; el('live-user-caption').textContent = '…'; };
    rec.ontranscribing = () => { micActive(false); label(LoroI18n.t('Writing what you said…'), '', 'thinking'); };
    rec.onerror = (event) => {
      if (event.error === 'no-speech' || event.error === 'aborted') return; // onend decides
      paused = true;
      label(LoroI18n.t('Microphone error'), LoroI18n.t('Tap the microphone to retry'), 'error');
    };
    rec.onend = () => {
      if (rec !== recognition) return;
      isLiveListening = false;
      micActive(false);
      if (!isLiveOpen) return;
      const text = finalText.trim();
      if (text) {
        if (handleVoiceCommand(text)) return;
        sendAfterCountdown(text);
      } else if (!paused && !isStreaming) {
        setTimeout(() => { if (!paused && !isStreaming && !speaking()) listen(); }, 400);
      } else {
        label(LoroI18n.t('Paused'), LoroI18n.t('Tap the microphone to continue'));
      }
    };
    try { rec.start(); } catch (_) { isLiveListening = false; micActive(false); }
  }

  const resume = () => {
    if (!isLiveOpen || paused || isStreaming || isLiveListening || speaking()) return;
    listen();
  };

  window.openLiveModal = () => {
    isLiveOpen = true;
    paused = false;
    el('live-user-caption').textContent = '—';
    caption('');
    showFiles([]);
    label(LoroI18n.t('Ready to listen'), LoroI18n.t('Tap the microphone to talk to Loro'));
    el('live-dialog').showModal();
    keepAwake();
    resume();  // it listens at once, as in the app (opened by a tap, so the browser allows the microphone)
    progressTimer = setInterval(() => {
      if (!isStreaming) { lastProgressAt = Date.now(); return; }
      if (speechDetail() !== 'all' || isLiveListening || speaking() || Date.now() - lastProgressAt < 15000) return;
      const last = messages[messages.length - 1];
      if (!last || last.text || last.permissionRequest) return;
      lastProgressAt = Date.now();
      speakText(PHRASES[phrase++ % PHRASES.length]);
    }, 3000);
  };

  window.closeLiveModal = () => {
    cancelSend();
    stopMonitor();
    isLiveOpen = false;
    paused = true;
    const current = recognition;
    recognition = null;
    isLiveListening = false;
    try { current?.abort(); } catch (_) {}
    micActive(false);
    stopLiveAudio();
    clearInterval(progressTimer);
    wakeLock?.release().catch(() => {});
    wakeLock = null;
    el('live-dialog').close();
  };

  window.toggleLiveListening = () => {
    cancelSend(); // tapping the microphone again means "let me say it better"
    if (isLiveListening && recognition) {
      // "That's all": what was heard is sent; with nothing heard it stays paused.
      paused = !heard;
      recognition.stop();
      return;
    }
    paused = false;
    stopLiveAudio();
    listen();
  };

  window.LoroLive = {
    say(text) {
      caption(text);
      readAloud(text);
    },
    delta(text) { caption(plain(text).slice(-1200)); },
    turnEnded(text, files, { alert = false, question = '', approve = false, checks = '', took = '' } = {}) {
      if (!isLiveOpen) return;
      const clean = plain(text);
      caption(clean.slice(0, 4000));
      el('live-ai-caption').scrollTop = 0;
      showFiles(files);
      // With "only alerts", the answer stays on screen: just errors, questions and approvals are said.
      let spoken = alert || speechDetail() !== 'alerts' ? clean : plain(question);
      if (checks && speechDetail() !== 'alerts') spoken = [spoken, checks].filter(Boolean).join(' ');
      if (took && speechDetail() !== 'alerts') spoken = [spoken, took].filter(Boolean).join(' ');
      if (approve) spoken = [spoken, LoroI18n.t('Changes waiting for your approval')].filter(Boolean).join('. ');
      if (spoken) {
        readAloud(spoken);
      } else {
        setTimeout(resume, 500);
      }
    },
  };

  document.addEventListener('visibilitychange', () => {
    if (!isLiveOpen || document.hidden) return;
    keepAwake();
    setTimeout(resume, 400);
  });
  el('live-dialog')?.addEventListener('cancel', () => window.closeLiveModal());
})();
