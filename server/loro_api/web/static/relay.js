/* LoroI18n.t('Continue with another agent'): relay the current conversation to another engine.
   Flow (docs/design/tareas-relevo-memoria.md §3): stop a running turn if needed → preview the
   mechanical packet (editable) → POST /tasks/relays with a stable request_id → follow the SSE run
   (re-attach with /events after a drop) → open the new conversation.
   Uses chat.html globals: apiFetch, activeEngine, activeConversationId, activeWorkdir, enginesList,
   isStreaming, selectEngine, openConversation, loadConversations; and LoroDialog. */
window.LoroRelay = (() => {
  const PENDING_KEY = 'loro_pending_relay';
  const PROVIDERS = { agy: 'Google (Antigravity)', codex: 'OpenAI (Codex)', claude: 'Anthropic (Claude Code)', opencode: LoroI18n.t('the provider set up in OpenCode') };
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  let dialog = null;  // the open relay panel's <dialog>, if any

  const loadPending = () => { try { return JSON.parse(localStorage.getItem(PENDING_KEY) || 'null'); } catch (_) { return null; } };
  const savePending = (value) => { try { value ? localStorage.setItem(PENDING_KEY, JSON.stringify(value)) : localStorage.removeItem(PENDING_KEY); } catch (_) {} };
  const engineName = (id) => (enginesList.find((e) => e.id === id) || {}).name || id;
  const sourceName = (id) => (id === 'orchestrator' ? LoroI18n.t('Orchestrator') : engineName(id));

  async function json(path, options = {}) {
    const res = await apiFetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(typeof data.detail === 'string' ? data.detail : `Error ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  /** Whether the project on screen is working (others may be too: they do not matter here). */
  async function serverBusy() {
    return Boolean(await busyKind());
  }

  /** What keeps the project busy: 'orchestration', 'turn' (any other work) or '' (C-32). */
  async function busyKind() {
    try {
      const status = await json('/status');
      return status.busy ? (status.busy_kind || 'turn') : '';
    } catch (_) { return ''; }
  }

  async function stopRunningTurn() {
    await apiFetch(`/chat/cancel?conversation_id=${encodeURIComponent(activeConversationId || '')}&workdir=${encodeURIComponent(activeWorkdir || '')}`, { method: 'POST' }).catch(() => {});
    for (let i = 0; i < 20 && await serverBusy(); i++) await new Promise((r) => setTimeout(r, 500));
  }

  const UI = () => LoroDialog.ui;
  let panel = null;

  /** One house-style panel at a time (LoroDialog.panel); reused across the relay steps. */
  function shell(title, subtitle) {
    if (panel && panel.dialog.isConnected) {
      panel.setTitle(title);
      panel.setSubtitle(subtitle);
    } else {
      panel = LoroDialog.panel({ title, subtitle, icon: 'swap_horiz', width: 660 });
      panel.dialog.addEventListener('close', () => { dialog = null; panel = null; }, { once: true });
    }
    dialog = panel.dialog;
    panel.setFooter('');
    return panel;
  }

  const targetButton = (e, on) => `<button type="button" data-target="${esc(e.id)}" aria-pressed="${on}" class="${UI().option(on)}">
    <span class="flex items-center gap-1.5 font-label text-[13px] font-medium text-on-surface">
      ${e.id === 'orchestrator'
        ? `<span class="lo-orch-icon text-[16px] ${on ? 'text-secondary' : 'text-on-surface-variant'}" aria-hidden="true"></span>`
        : `<span class="material-symbols-outlined text-[16px] ${on ? 'text-secondary' : 'text-on-surface-variant'}" aria-hidden="true">smart_toy</span>`}${esc(e.name)}</span>
    <span class="font-body text-[11px] text-on-surface-variant">${esc(e.id === 'orchestrator' ? LoroI18n.t('Principal and executor') : (PROVIDERS[e.id] || ''))}</span></button>`;

  /** Entry point: from the chat menu, or after a quota rejection (reason = message to show). */
  async function open({ reason = '', source: given = null } = {}) {
    if (!given && !activeConversationId) {
      await LoroDialog.alert({ title: LoroI18n.t('Nothing to continue'), message: LoroI18n.t('Open or start a conversation before passing it to another agent.') });
      return;
    }
    const pending = loadPending();
    if (pending && pending.state !== 'done') { resume(pending); return; }
    // A chat that is not the one on screen has already stopped (C-59): what runs on screen is not its own.
    const elsewhere = given && given.conversation_id !== activeConversationId;
    const busy = elsewhere ? '' : isStreaming && LoroOrch.isActive() ? 'orchestration' : (await busyKind()) || (isStreaming ? 'turn' : '');
    let forceCopy = false;  // WEB-FU-01: the choice «copy» must hold even if the orchestration ends while the packet is reviewed
    if (busy === 'orchestration') {
      // An orchestration is not stopped without asking, and it need not be: the handover can work in a copy (C-32).
      const choice = await LoroDialog.choose({
        title: LoroI18n.t('This will stop the orchestration'),
        message: LoroI18n.t('To continue with another agent the orchestration working in this project would stop halfway. The handover can go in a copy instead, without stopping it.'),
        options: [
          { value: 'stop', label: LoroI18n.t('Stop and continue') },
          { value: 'copy', label: LoroI18n.t('Continue in a copy'), primary: true },
        ],
      });
      if (!choice) return;
      forceCopy = choice === 'copy';
      if (choice === 'stop') {
        await stopRunningTurn();
        isStreaming = false;
      }
    } else if (busy) {
      const stop = await LoroDialog.confirm({
        title: LoroI18n.t('The agent is still working'),
        message: LoroI18n.t('To continue with another agent the running task must stop. What it did so far is kept and included in the handover.'),
        ok: LoroI18n.t('Stop and continue'), danger: true,
      });
      if (!stop) return;
      await stopRunningTurn();
      isStreaming = false;
    }
    const source = given || { engine: activeEngine, conversation_id: activeConversationId, workdir: activeWorkdir };
    const targets = enginesList.filter((e) => e.available && e.id !== source.engine);
    // The orchestrator is a destination too, once it has a profile (and not when leaving it).
    if (source.engine !== 'orchestrator') {
      try { if ((await json('/orchestrator')).profile) targets.push({ id: 'orchestrator', name: LoroI18n.t('Orchestrator'), available: true }); } catch (_) {}
    }
    if (!targets.length) {
      await LoroDialog.alert({ title: LoroI18n.t('No other engine available'), message: LoroI18n.t('Install or sign in to another engine in Settings.') });
      return;
    }
    const view = shell(LoroI18n.t('Continue with another agent'), LoroI18n.t('From {}').replace('{}', sourceName(source.engine)));
    view.body.innerHTML = '<p class="font-body text-[14px] text-on-surface-variant">Preparing the conversation summary…</p>';
    let preview;
    try {
      preview = await json('/tasks/handoff-preview', { method: 'POST', body: JSON.stringify({ engine: source.engine, conversation_id: source.conversation_id }) });
    } catch (err) {
      view.body.innerHTML = `<p class="${UI().note('error')}">${LoroI18n.t('Could not prepare the handoff:')} ${esc(err.message)}</p>`;
      return;
    }
    renderForm(source, targets, preview, reason, forceCopy);
  }

  function renderForm(source, targets, preview, reason, forceCopy = false) {
    let target = targets[0].id;
    const ui = UI();
    const warnings = [...(preview.warnings || [])];
    if (preview.redacted_count) warnings.push(LoroI18n.t('{} possible secrets were hidden.').replace('{}', preview.redacted_count));
    const view = shell(LoroI18n.t('Continue with another agent'), LoroI18n.t('From {}').replace('{}', sourceName(source.engine)));
    view.body.innerHTML = `
      ${reason ? `<p class="${ui.note('warning')}">${esc(reason)}</p>` : ''}
      <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Continue with')}</span>
        <div data-targets class="grid grid-cols-2 md:grid-cols-3 gap-2">${targets.map((e, i) => targetButton(e, i === 0)).join('')}</div></div>
      <label data-model-row class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Model of the new agent')}</span>
        <select data-model class="${ui.select}"><option value="">${LoroI18n.t('Engine default')}</option></select></label>
      <label class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Working folder')}</span>
        <input data-workdir value="${esc(source.workdir || '')}" class="${ui.code}" /></label>
      <label class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Goal')}</span>
        <input data-goal value="${esc(preview.goal || '')}" maxlength="4000" class="${ui.input}" /></label>
      <label class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('What the new agent receives · edit it or remove what you do not want to send')}</span>
        <textarea data-packet rows="12" class="${ui.areaCode} leading-relaxed">${esc(preview.packet || '')}</textarea></label>
      ${warnings.map((w) => `<p class="${ui.note('warning')}">${esc(w)}</p>`).join('')}
      <p data-provider class="font-body text-[12px] text-on-surface-variant"></p>
      <p data-error class="hidden ${ui.note('error')}"></p>`;
    view.setFooter(`<button type="button" data-close class="${ui.secondary}">${LoroI18n.t('Cancel')}</button>
      <button type="button" data-go class="${ui.primary}">${LoroI18n.t('Continue')}</button>`);
    const provider = () => { dialog.querySelector('[data-provider]').textContent = target === 'orchestrator'
      ? LoroI18n.t('The text above will be the first request to the orchestrator: the providers of its principal and executor receive it. Check it has nothing you do not want to share.')
      : LoroI18n.t(`The text above will be sent to ${PROVIDERS[target] || engineName(target)}. Check that it holds nothing you do not want to share.`); };
    provider();
    // Model of the destination engine: its real catalog (the orchestrator uses its own profile).
    const models = {};
    const loadModels = async () => {
      const row = dialog.querySelector('[data-model-row]');
      row.classList.toggle('hidden', target === 'orchestrator');
      if (target === 'orchestrator') return;
      const wanted = target;
      if (!models[wanted]) {
        try { models[wanted] = (await json(`/orchestrator/models/${encodeURIComponent(wanted)}`)).models || []; } catch (_) { models[wanted] = []; }
      }
      if (!dialog || wanted !== target) return;
      dialog.querySelector('[data-model]').innerHTML =
        // An engine that lists its own default says which model it is: «Engine default» next to it says less.
        (models[wanted].some((m) => m.id === 'default') ? '' : LoroI18n.t('<option value="">Engine default</option>'))
        + models[wanted].map((m) => `<option value="${esc(m.id)}">${esc(m.name || m.id)}</option>`).join('');
    };
    loadModels();
    dialog.querySelector('[data-targets]').onclick = (event) => {
      const button = event.target.closest('[data-target]');
      if (!button) return;
      target = button.dataset.target;
      dialog.querySelector('[data-targets]').innerHTML = targets.map((e) => targetButton(e, e.id === target)).join('');
      provider();
      loadModels();
    };
    dialog.querySelector('[data-go]').onclick = async () => {
      const goal = dialog.querySelector('[data-goal]').value.trim();
      const packet = dialog.querySelector('[data-packet]').value.trim();
      const workdir = dialog.querySelector('[data-workdir]').value.trim();
      const errorBox = dialog.querySelector('[data-error]');
      if (!goal || !packet || !workdir) { errorBox.textContent = LoroI18n.t('Give the goal, folder and the text to send.'); errorBox.classList.remove('hidden'); return; }
      if (target === 'orchestrator') {
        dialog.close();
        LoroOrch.startFromRelay({ packet, goal, workdir, source: { engine: source.engine, conversation_id: source.conversation_id } });
        return;
      }
      const relay = {
        request_id: (crypto.randomUUID && crypto.randomUUID()) || `${Date.now()}-${Math.random().toString(16).slice(2)}`,
        source_engine: source.engine, source_conversation_id: source.conversation_id, target_engine: target,
        title: goal.slice(0, 120), goal, approved_packet: packet, target_workdir: workdir,
        target_model: dialog.querySelector('[data-model]').value || null,
      };
      try {
        await json('/tasks/relays', { method: 'POST', body: JSON.stringify(relay) });
      } catch (err) {
        errorBox.textContent = err.status === 409 ? LoroI18n.t(`${err.message}. Check the text and try again.`) : err.message;
        errorBox.classList.remove('hidden');
        return;
      }
      const pending = { request_id: relay.request_id, target_engine: target, workdir, state: 'prepared', copy: forceCopy };
      savePending(pending);
      run(pending, false);
    };
  }

  function progressView(pending) {
    const view = shell(LoroI18n.t(`Continuing with ${engineName(pending.target_engine)}`), LoroI18n.t('You can close this window: the handover continues on the computer.'));
    view.body.innerHTML = `
      <p data-status class="flex items-center gap-2 font-body text-[13.5px] text-on-surface"><span class="material-symbols-outlined animate-spin text-[18px] text-primary" aria-hidden="true">progress_activity</span><span>${LoroI18n.t('Starting…')}</span></p>
      <pre data-text class="m-0 max-h-72 overflow-auto scrollable whitespace-pre-wrap break-words ${UI().card} font-body text-[13.5px] text-on-surface"></pre>`;
    view.setFooter(`<button type="button" data-close class="${UI().secondary}">${LoroI18n.t('Close')}</button>`);
  }

  const setStatus = (text, icon = 'progress_activity', spin = true) => {
    if (icon === 'error' || icon === 'wifi_off') window.LoroReport?.('relevo', text);
    const el = dialog?.querySelector('[data-status]');
    if (el) el.innerHTML = `<span class="material-symbols-outlined ${spin ? 'animate-spin ' : ''}text-[18px] text-primary" aria-hidden="true">${icon}</span><span>${esc(text)}</span>`;
  };

  /** Start (or re-attach to) a relay and follow its events until it ends. */
  async function run(pending, reattach) {
    progressView(pending);
    const afterSeq = Number(pending.last_seq || 0);
    const path = reattach ? `/tasks/relays/${encodeURIComponent(pending.request_id)}/events?after_seq=${afterSeq}` : `/tasks/relays/${encodeURIComponent(pending.request_id)}/stream${pending.copy ? '?copy=true' : ''}`;
    let finished = false;
    try {
      const res = await apiFetch(path, { method: reattach ? 'GET' : 'POST' });
      if (!res.ok) throw Object.assign(new Error((await res.json().catch(() => ({}))).detail || `Error ${res.status}`), { status: res.status });
      pending.state = 'running';
      savePending(pending);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let text = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.seq && Number(ev.seq) > Number(pending.last_seq || 0)) {
            pending.last_seq = Number(ev.seq);
            savePending(pending);
          }
          if (ev.type === 'delta') { text += ev.text || ''; const box = dialog?.querySelector('[data-text]'); if (box) box.textContent = text.slice(-4000); setStatus(LoroI18n.t('Working…')); }
          else if (ev.type === 'status') setStatus(ev.tool_name ? LoroI18n.t('Using {}…').replace('{}', ev.tool_name) : LoroI18n.t('Thinking…'));
          else if (ev.type === 'done') { finished = true; await complete(pending, ev.conversation_id); return; }
          else if (ev.type === 'error') {
            finished = true;
            savePending(null);
            setStatus(`${LoroI18n.t('Could not complete:')} ${ev.message || 'error'}${ev.had_effects ? LoroI18n.t(' · The agent made changes: check the files before retrying.') : ''}`, 'error', false);
            return;
          }
        }
      }
    } catch (err) {
      if (err.status === 410 || err.status === 409) { await settleFromState(pending); return; }
      setStatus(LoroI18n.t('The connection dropped. I will reattach when you open the chat again.'), 'wifi_off', false);
      return;
    }
    if (!finished) await settleFromState(pending);
  }

  /** The live run is gone: decide from the persisted state. */
  async function settleFromState(pending) {
    try {
      const state = await json(`/tasks/relays/${encodeURIComponent(pending.request_id)}`);
      if (state.state === 'completed' && state.target_conversation_id) { await complete(pending, state.target_conversation_id); return; }
      if (state.state === 'running') { setTimeout(() => run(pending, true), 1500); return; }
      savePending(null);
      setStatus(state.state === 'interrupted'
        ? LoroI18n.t('The handover was interrupted (the server restarted). Check the files and start another if needed.')
        : LoroI18n.t('The handover did not finish. Check the files before trying again.'), 'error', false);
    } catch (err) {
      setStatus(LoroI18n.t(`Could not check the handover: ${err.message}`), 'error', false);
    }
  }

  async function complete(pending, conversationId) {
    savePending(null);
    setStatus(LoroI18n.t(`Done. Opening the conversation in ${engineName(pending.target_engine)}…`), 'check_circle', false);
    try {
      await openSearchResult(conversationId, pending.target_engine);
      loadConversations();
      dialog?.close();
    } catch (err) {
      setStatus(LoroI18n.t(`The handover finished but the conversation could not be opened: ${err.message}`), 'error', false);
    }
  }

  /** Called on page load: re-attach to a relay that was running when the page closed. */
  function resume(pending = loadPending()) {
    if (!pending) return;
    if (pending.state === 'prepared' || pending.state === 'running') run(pending, true);
  }

  /** After a quota rejection in a normal chat: offer to continue elsewhere. */
  // C-59: the server's «out of quota» notice of the chat on screen, which arrives just before its error.
  let screenNotice = null;

  /** «Claude Code has run out of quota · resets at 19:00»; the reset only when the server knew it and it is ahead. */
  function quotaText(name, resetAt) {
    const reset = resetAt ? new Date(resetAt) : null;
    const now = new Date();
    if (!reset || Number.isNaN(reset.getTime()) || reset <= now) return LoroI18n.t(`${name} has run out of quota`);
    const time = reset.toLocaleTimeString(LoroI18n.locale(), { hour: '2-digit', minute: '2-digit', hour12: false });
    const tomorrow = new Date(now);
    tomorrow.setDate(now.getDate() + 1);
    if (reset.toDateString() === now.toDateString()) return LoroI18n.t(`${name} has run out of quota · resets at ${time}`);
    if (reset.toDateString() === tomorrow.toDateString()) return LoroI18n.t(`${name} has run out of quota · resets tomorrow at ${time}`);
    const day = reset.toLocaleDateString(LoroI18n.locale(), { day: 'numeric', month: 'short' });
    return LoroI18n.t(`${name} has run out of quota · resets on ${day} at ${time}`);
  }

  /** An engine ran out of quota anywhere (`owner_notice` of kind quota on the socket, C-59): say it even when it is
   *  not the open chat, with «Continue with another agent» from that chat; an orchestration only says it. */
  function onQuotaNotice(notice) {
    const name = engineName(notice.engine) || notice.title || notice.engine;
    const text = quotaText(name, notice.reset_at);
    const cid = notice.conversation_id || '';
    const onScreen = cid && cid === activeConversationId && !LoroOrch.isActive();
    if (onScreen) {
      screenNotice = notice;  // the error of the turn follows and asks
    } else if (window.LoroToast) {
      const source = { engine: notice.engine, conversation_id: cid, workdir: notice.workdir || activeWorkdir };
      const others = enginesList.some((e) => e.available && e.id !== notice.engine);
      window.LoroToast.show({
        message: text, icon: 'hourglass_disabled', duration: 20000,
        action: cid && others ? { label: LoroI18n.t('Continue with another agent'), run: () => open({ reason: LoroI18n.t(`${name} has run out of quota.`), source }) } : null,
      });
    }
    if (document.hidden && localStorage.getItem('loro_notifs') === 'true' && 'Notification' in window && Notification.permission === 'granted') {
      try { new Notification(text, { body: LoroI18n.t('Open Loro to continue with another agent.'), icon: '/icon-192.png' }); } catch (_) {}
    }
  }

  /** 65: when the reset is known and ahead, offer to carry on by itself a minute after the quota is back. */
  async function offerAutoResume(notice) {
    const reset = notice && notice.reset_at ? new Date(notice.reset_at) : null;
    if (!reset || Number.isNaN(reset.getTime()) || reset <= new Date() || !activeConversationId) return false;
    const time = reset.toLocaleTimeString(LoroI18n.locale(), { hour: '2-digit', minute: '2-digit', hour12: false });
    const go = await LoroDialog.confirm({
      title: LoroI18n.t('Carry on by itself?'),
      message: LoroI18n.t('This conversation can go on without you a minute after the quota is back (about {}). It shows in Scheduled tasks, where you can cancel it.').replace('{}', time),
      ok: LoroI18n.t('Carry on when it is back'),
    });
    if (!go) return false;
    try {
      const res = await apiFetch('/schedules/resume', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: activeConversationId, engine: activeEngine, project: activeWorkdir, reset_at: notice.reset_at }) });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || String(res.status));
      if (window.LoroToast) window.LoroToast.show({ message: LoroI18n.t('It will carry on by itself.'), icon: 'schedule', duration: 6000 });
      return true;
    } catch (error) {
      if (window.LoroToast) window.LoroToast.show({ message: String(error.message || error), icon: 'error', duration: 8000 });
      return false;
    }
  }

  async function offerAfterQuota(ev) {
    const notice = screenNotice && screenNotice.engine === activeEngine ? screenNotice : null;
    screenNotice = null;
    if (await offerAutoResume(notice)) return;
    const others = enginesList.filter((e) => e.available && e.id !== activeEngine);
    if (!others.length) return;
    const go = await LoroDialog.confirm({
      title: quotaText(sourceName(activeEngine), notice ? notice.reset_at : ''),
      message: ev.had_effects
        ? LoroI18n.t('It made changes before stopping. You can continue with another agent: it gets what was done and checks the real state of the files.')
        : LoroI18n.t('Continue this conversation with another agent? It gets the goal, your instructions and the state of the work.'),
      ok: LoroI18n.t('Continue with another agent'),
    });
    if (go) open({ reason: LoroI18n.t(`${sourceName(activeEngine)} has run out of quota.`) });
  }

  /** Discreet hint after sustained work; dismissal is remembered per conversation. */
  function suggestTask(reason, conversationId) {
    const key = `loro_task_hint_${conversationId}`;
    try { if (localStorage.getItem(key)) return; localStorage.setItem(key, '1'); } catch (_) {}
    const msg = reason === 'edits'
      ? LoroI18n.t('The agent edited files. If it runs out of quota you can continue with another.')
      : LoroI18n.t('Conversation under way. If it runs out of quota you can continue with another agent.');
    if (window.LoroToast) {
      window.LoroToast.show({ message: msg, icon: 'task_alt', action: { label: LoroI18n.t('View'), run: open }, duration: 12000 });
    }
  }

  /** Bar above the messages linking the conversations of the same task (relays). */
  async function showTaskLinks() {
    document.getElementById('task-links')?.remove();
    const engine = activeEngine;
    const cid = activeConversationId;
    if (!cid) return;
    let data;
    try {
      const res = await apiFetch(`/tasks/by-conversation?engine=${encodeURIComponent(engine)}&conversation_id=${encodeURIComponent(cid)}`);
      if (!res.ok) return;
      data = await res.json();
    } catch (_) { return; }
    if (engine !== activeEngine || cid !== activeConversationId) return;
    const rows = data.conversations || [];
    const index = rows.findIndex((r) => r.engine === engine && r.conversation_id === cid);
    if (!rows.length || index < 0) return;
    const link = (row, label, icon) => `<button type="button" data-engine="${esc(row.engine)}" data-cid="${esc(row.conversation_id)}"
      class="btn btn-sm gap-1.5">
      <span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">${icon}</span>${esc(label)}</button>`;
    const parts = [];
    if (index > 0) parts.push(link(rows[index - 1], LoroI18n.t(`Continues from ${sourceName(rows[index - 1].engine)}`), 'arrow_back'));
    if (index < rows.length - 1) parts.push(link(rows[index + 1], LoroI18n.t(`Continued in ${sourceName(rows[index + 1].engine)}`), 'arrow_forward'));
    const bar = document.createElement('div');
    bar.id = 'task-links';
    bar.className = 'w-full max-w-3xl mx-auto flex flex-wrap items-center gap-2 px-1 pb-3';
    const count = rows.length === 1 ? LoroI18n.t('1 conversation') : LoroI18n.t('{} conversations').replace('{}', rows.length);
    bar.innerHTML = `<span class="inline-flex items-center gap-1 font-label text-[12px] text-on-surface-variant" title="${esc(data.task?.goal || '')}"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">task_alt</span>${esc(data.task?.title || LoroI18n.t('Task'))} · ${count} · ${LoroI18n.t('now')} ${esc(sourceName(engine))}</span>${parts.join('')}
      <button type="button" data-export title="Export the whole task to Markdown" class="btn btn-sm gap-1.5">
      <span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">download</span>${LoroI18n.t('Export task')}</button>`;
    const messages = document.getElementById('messages');
    messages?.parentElement?.insertBefore(bar, messages);
    bar.onclick = async (event) => {
      if (event.target.closest('[data-export]')) { exportTask(data.task); return; }
      const button = event.target.closest('[data-cid]');
      if (!button) return;
      await openSearchResult(button.dataset.cid, button.dataset.engine);
    };
  }

  /** Whole task (all linked conversations) as a Markdown download. */
  async function exportTask(task) {
    try {
      const res = await apiFetch(`/tasks/${encodeURIComponent(task.id)}/export.md`);
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Error ${res.status}`);
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = url;
      a.download = `${(task.title || LoroI18n.t('task')).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || LoroI18n.t('task')}.md`;
      document.body.append(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      window.LoroReport?.('relevo', `Exportar tarea: ${err.message}`);
      await LoroDialog.alert({ title: LoroI18n.t('Could not export the task'), message: err.message });
    }
  }

  /** Text proposed to continue an interrupted turn: the user reviews and sends it. */
  const continuation = (run) => LoroI18n.t('The previous turn was interrupted because the Loro server restarted{}. First check the real state of the files and continue from there, without repeating what is already done. The request was: {}')
    .replace('{}', run.had_effects ? LoroI18n.t(' after running commands or editing files') : '').replace('{}', () => run.prompt);

  /** Banner for turns cut off by a server restart (design doc §5): never replayed automatically. */
  async function showInterrupted() {
    document.getElementById('interrupted-runs')?.remove();
    let runs;
    try {
      const res = await apiFetch('/runs/interrupted');
      if (!res.ok) return;
      runs = (await res.json()).runs || [];
    } catch (_) { return; }
    const run = runs.find((r) => r.engine === activeEngine && r.conversation_id && r.conversation_id === activeConversationId)
      || (!activeConversationId && runs.find((r) => !r.conversation_id && r.engine === activeEngine));
    if (!run) return;
    const when = (() => { try { return new Date(run.started_at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); } catch (_) { return ''; } })();
    const bar = document.createElement('div');
    bar.id = 'interrupted-runs';
    bar.setAttribute('role', 'status');
    bar.className = 'w-full max-w-3xl mx-auto mb-3 rounded-2xl border border-warning/50 bg-surface-container px-4 py-3 text-[13.5px] text-on-surface';
    bar.innerHTML = `<p class="flex items-start gap-2"><span class="material-symbols-outlined text-[18px] text-warning" aria-hidden="true">restart_alt</span>
      <span>${run.conversation_id ? LoroI18n.t('This turn') : esc(LoroI18n.t(`A turn starting a new conversation in ${run.workdir || ''}`))} ${LoroI18n.t('was interrupted when the server restarted')} (${esc(when)}).
      ${run.had_effects ? LoroI18n.t(' It ran commands or edited files: check the state before going on.') : ''}</span></p>
      <p class="mt-1 line-clamp-2 pl-7 text-[12.5px] text-on-surface-variant">${LoroI18n.t('You asked')}: «${esc(run.prompt)}»</p>
      ${LoroTaskState.savedLine(run) ? `<p class="mt-1 pl-7 text-[12.5px] text-on-surface-variant">${esc(LoroTaskState.savedLine(run))}</p>` : ''}
      <div class="mt-2 flex flex-wrap gap-2 pl-7">
        <button type="button" data-continue class="btn btn-primary btn-sm">${LoroI18n.t('Continue')}</button>
        <button type="button" data-relay class="btn btn-outline btn-sm">${LoroI18n.t('With another agent')}</button>
        <button type="button" data-dismiss class="btn btn-ghost btn-sm text-on-surface-variant">${LoroI18n.t('Discard')}</button></div>`;
    const messages = document.getElementById('messages');
    messages?.parentElement?.insertBefore(bar, messages);
    const done = () => { bar.remove(); apiFetch(`/runs/${encodeURIComponent(run.id)}/acknowledge`, { method: 'POST' }).catch(() => {}); };
    bar.querySelector('[data-dismiss]').onclick = done;
    bar.querySelector('[data-relay]').onclick = () => { done(); open({ reason: LoroI18n.t('The previous turn was interrupted by a server restart.') }); };
    bar.querySelector('[data-continue]').onclick = () => {
      done();
      const input = document.getElementById('prompt-input');
      input.value = continuation(run);
      input.dispatchEvent(new Event('input'));
      input.focus();
    };
  }

  return { open, resume, offerAfterQuota, onQuotaNotice, quotaText, suggestTask, showTaskLinks, showInterrupted };
})();
