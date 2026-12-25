// chat.html, part 06: Header menus, conversation actions, session settings, attachments and sending.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    function openHeaderMore(anchor) {
      LoroMenu.open({ anchor, items: headerMoreItems(), key: 'header-more', label: LoroI18n.t('More') });
    }

    function openConversationMenu(anchor, cid) {
      LoroMenu.open({ anchor, items: conversationItems(cid), key: `conversation:${cid}`, label: LoroI18n.t('Conversation options') });
    }

    function copyPlain(text) {
      LoroSafe.copy(text).then((done) => window.LoroToast?.show(
        done ? { icon: 'content_copy', message: LoroI18n.t('Copied') } : { icon: 'error', message: LoroI18n.t('Could not copy') }));
    }

    async function deleteConversation(cid) {
      const waiting = activity.some(item => item.conversation_id === cid && item.state === 'changes');
      if (!(await LoroDialog.confirm({ title: LoroI18n.t('Delete this conversation?'), message: waiting ? LoroI18n.t('It has changes waiting for your approval: they will not reach the project.') : '', ok: LoroI18n.t('Delete'), danger: true }))) return;
      if (LoroOrch.isActive()) {
        try { await LoroOrch.deleteConversation(cid); } catch (error) { await LoroDialog.alert({ title: LoroI18n.t('Could not delete'), message: error.message }); return; }
      } else {
        await apiFetch(`/conversations/${encodeURIComponent(cid)}${myEngine() ? `?engine=${encodeURIComponent(myEngine())}` : ''}`, { method: 'DELETE' });
      }
      LoroTabs.forget(cid);
      if (activeConversationId === cid) newConversation();
      else loadConversations();
    }

    function explainTokens(fresh, processed) {
      const nf = (value) => value.toLocaleString(LoroI18n.locale());
      const reread = Math.max(0, processed - fresh);
      const total = Math.max(processed, fresh);
      const share = (value) => (total ? Math.max(2, Math.round(value * 100 / total)) : 0);
      const gauge = LoroToolsTabs.gaugeOf(activeConversationId);
      const canCompact = ['agy', 'claude'].includes(activeEngine);
      const needs = !!gauge && (gauge.percent >= 70 || gauge.tokens >= 200000);
      const bar = (icon, label, value, tone, help) => `<div class="flex flex-col gap-1.5">
        <div class="flex items-center justify-between gap-3"><span class="inline-flex items-center gap-2 font-label text-[13px] font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] ${tone.text}" aria-hidden="true">${icon}</span>${esc(label)}</span>
          <span class="font-title text-[15px] font-semibold tabular-nums text-on-surface">${esc(nf(value))}</span></div>
        <progress class="progress ${tone.prog} w-full" value="${share(value)}" max="100" aria-hidden="true"></progress>
        <p class="text-[12px] leading-snug text-on-surface-variant">${esc(help)}</p></div>`;
      const { dialog, heading, box } = LoroDialog.create(LoroI18n.t('Tokens in this answer'));
      const body = document.createElement('div');
      body.className = 'mt-3 flex flex-col gap-4';
      body.innerHTML = `<p class="text-[12.5px] text-on-surface-variant">${esc(LoroI18n.t('A token is a piece of text, roughly three quarters of a word.'))}</p>
        ${bar('edit_note', LoroI18n.t('New'), fresh, { text: 'text-primary', prog: 'progress-primary' }, LoroI18n.t('What the agent read for the first time (your message, files, results) and what it wrote.'))}
        ${reread ? bar('history', LoroI18n.t('Reread from cache'), reread, { text: 'text-secondary', prog: 'progress-secondary' }, LoroI18n.t('The conversation it already knew and rereads at each step. Each costs far less than a new one, but long conversations add up and use quota too.')) : ''}
        <div class="flex items-baseline justify-between border-t border-outline-variant/50 pt-3"><span class="font-label text-[13px] text-on-surface-variant">${esc(LoroI18n.t('Processed in total'))}</span><span class="font-title text-[16px] font-semibold tabular-nums text-on-surface">${esc(nf(total))}</span></div>
        ${needs ? `<div class="flex flex-col gap-2 rounded-2xl border border-warning/50 bg-warning/10 p-3" role="alert">
          <span class="inline-flex items-center gap-2 font-label text-[13px] font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-warning" aria-hidden="true">warning</span>${esc(LoroI18n.t('This conversation is getting full'))} · ${gauge.percent}%</span>
          <progress class="progress progress-warning w-full" value="${gauge.percent}" max="100" aria-hidden="true"></progress>
          <p class="text-[12px] text-on-surface-variant">${esc(canCompact ? LoroI18n.t('Compacting it makes each turn cheaper.') : LoroI18n.t('A new conversation makes each turn cheaper.'))}</p></div>`
          : (reread ? `<p class="text-[12px] text-on-surface-variant">${esc(LoroI18n.t('To use fewer, start a new conversation when you change topic, or compact this one.'))}</p>` : '')}
        <div class="modal-action gap-2" style="margin-top:.25rem">
          ${needs && !canCompact ? `<button type="button" data-relay class="btn btn-sm">${esc(LoroI18n.t('Continue with another agent'))}</button>` : ''}
          ${needs ? `<button type="button" data-act class="btn btn-sm btn-primary">${esc(canCompact ? LoroI18n.t('Compact now') : LoroI18n.t('New conversation'))}</button>` : ''}
          <button type="button" data-close class="btn btn-sm" autofocus>${esc(LoroI18n.t('Got it'))}</button></div>`;
      box.append(heading, body);
      document.body.append(dialog);
      dialog.addEventListener('close', () => dialog.remove(), { once: true });
      body.querySelector('[data-close]').onclick = () => dialog.close();
      const act = body.querySelector('[data-act]');
      if (act) act.onclick = () => { dialog.close(); runCompaction({ can_compact: canCompact, engine: activeEngine }, activeConversationId); };
      body.querySelector('[data-relay]')?.addEventListener('click', () => { dialog.close(); LoroRelay.open(); });
      dialog.showModal();
    }

    async function updateSession(request) {
      const requestEngineChange = engineChange;
      const patch = { ...request };
      const mine = myEngine();
      if (mine && !('engine' in patch)) {
        // Say which engine this page is on: the shared session may have been moved by another device or tab.
        if (patch.conversation_id || patch.new_session) patch.engine = mine;
        else await keepMyChat();
      }
      const res = await apiFetch('/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      lastSessionStatus = res.status;
      if (res.status === 409) {
        await LoroDialog.alert({ title: (await res.json().catch(() => ({}))).detail || LoroI18n.t('Could not make the change.') });
      }
      if (res.ok) {
        const d = await res.json();
        if (d.session && requestEngineChange === engineChange) {
          // Another client moved the session to its own engine in between: that is not this page's engine, model or mode.
          const foreign = Boolean(mine) && !('engine' in request) && d.session.engine && d.session.engine !== mine;
          if (!foreign) {
            if (d.session.workdir) activeWorkdir = d.session.workdir;
            if (d.session.model) activeModel = d.session.model;
            if (d.session.mode) activeMode = d.session.mode;
            if (d.session.effort) activeEffort = d.session.effort;
            if (d.session.engine) setActiveEngine(d.session.engine);
            updateHeaderLabels();
          }
          return d.session;
        }
      }
      return null;
    }

    // Files chosen with the + button may go through the review screen; pasting or dropping never does.
    async function pickFiles(fileList) {
      let files = Array.from(fileList || []);
      const pictures = files.filter(f => f.type && f.type.startsWith('image/'));
      if (pictures.length && LoroPresentation.get('review_images') === 'true') {
        const kept = await LoroImageEditor.review(pictures);
        if (!kept) return;
        files = [...files.filter(f => !pictures.includes(f)), ...kept];
      }
      await uploadSelectedFiles(files);
    }

    async function uploadSelectedFiles(fileList) {
      if (!fileList || !fileList.length) return;
      const fd = new FormData();
      const previews = [];
      for (const rawFile of fileList) {
        let f = rawFile;
        if (!f.name || !/\.[a-zA-Z0-9]+$/.test(f.name)) {
          const extMap = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif' };
          const ext = extMap[f.type] || 'png';
          f = new File([f], `imagen-${Date.now()}.${ext}`, { type: f.type || 'image/png' });
        }
        fd.append('files', f);
        previews.push(f.type && f.type.startsWith('image/') ? URL.createObjectURL(f) : null);
      }
      let res;
      try {
        res = await apiFetch('/upload', { method: 'POST', body: fd });
      } catch (err) {  // WEB-06: no network or a lost session: the previews are released and the person is told
        previews.forEach(u => { if (u) URL.revokeObjectURL(u); });
        window.LoroToast?.show({ icon: 'error', message: err.message || LoroI18n.t('Could not attach the files.') });
        return;
      }
      if (res.ok) {
        const d = await res.json();
        const items = (d.files || d.images || []).map((item, idx) => ({
          ...item,
          previewUrl: previews[idx] || null,
        }));
        pendingAttachments.push(...items);
        renderAttachments();
      } else {
        previews.forEach(u => { if (u) URL.revokeObjectURL(u); });
        const body = await res.json().catch(() => ({}));
        window.LoroToast?.show({ icon: 'error', message: typeof body.detail === 'string' ? LoroI18n.t(body.detail) : `${LoroI18n.t('Could not attach the files.')} (${res.status})` });
      }
    }

    // The edited picture takes the place of the original in the draft.
    async function editAttachment(idx) {
      const item = pendingAttachments[idx];
      const blob = item && await LoroImageEditor.open(item.previewUrl);
      if (!blob) return;
      const at = pendingAttachments.indexOf(item);
      if (at < 0) return;
      const before = pendingAttachments.length;
      await uploadSelectedFiles([new File([blob], item.filename.replace(/\.[^.]+$/, '') + '.png', { type: 'image/png' })]);
      if (pendingAttachments.length === before) return;
      const [edited] = pendingAttachments.splice(pendingAttachments.length - 1, 1);
      pendingAttachments.splice(at, 1, edited);
      URL.revokeObjectURL(item.previewUrl);
      renderAttachments();
    }

    function removeAttachment(idx) {
      const removed = pendingAttachments.splice(idx, 1)[0];
      if (removed && removed.previewUrl) URL.revokeObjectURL(removed.previewUrl);
      renderAttachments();
    }

    function renderAttachments() {
      const el = document.getElementById('attach-list');
      if (!pendingAttachments.length) {
        el.classList.add('hidden');
        el.classList.remove('flex');
        el.innerHTML = '';
        return;
      }
      el.classList.remove('hidden');
      el.classList.add('flex');
      el.innerHTML = pendingAttachments.map((a, i) => {
        if (a.previewUrl) {
          return `
            <div class="flex shrink-0 items-start gap-1 pt-1">
              <button type="button" onclick="openImageLightbox(${jsArg(a.previewUrl)}, ${jsArg(a.filename)})" aria-label="${esc(LoroI18n.t(`Enlarge ${a.filename}`))}" class="btn btn-outline btn-sm block h-auto overflow-hidden p-0">
                <img src="${a.previewUrl}" alt="${esc(a.filename)}" class="w-20 h-20 object-cover block" />
              </button>
              <span class="flex flex-col gap-1">
              <button type="button" onclick="editAttachment(${i})" aria-label="${esc(LoroI18n.t('Edit image'))}" title="${esc(LoroI18n.t('Edit image'))}" class="btn btn-sm btn-square text-on-surface flex items-center justify-center">
                <span class="material-symbols-outlined text-[13px]" aria-hidden="true">draw</span>
              </button>
              <button type="button" onclick="removeAttachment(${i})" aria-label="${esc(LoroI18n.t(`Remove ${a.filename}`))}" class="btn btn-sm btn-square text-on-surface flex items-center justify-center">
                <span class="material-symbols-outlined text-[13px]" aria-hidden="true">close</span>
              </button>
              </span>
            </div>`;
        }
        return `
          <span class="inline-flex items-center gap-2 rounded-md bg-surface-container border border-outline-variant pl-3 pr-2 py-1.5 text-on-surface shrink-0">
            <span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">description</span>
            <span class="font-label text-[12px] font-medium max-w-[160px] truncate">${esc(a.filename)}</span>
            <button type="button" onclick="removeAttachment(${i})" aria-label="${esc(LoroI18n.t(`Remove ${a.filename}`))}" class="btn btn-ghost btn-sm btn-square inline-flex items-center justify-center text-on-surface-variant">
              <span class="material-symbols-outlined text-[14px]" aria-hidden="true">close</span>
            </button>
          </span>`;
      }).join('');
    }

    function quickPrompt(text) {
      document.getElementById('prompt-input').value = text;
      sendOrQueue(true);
    }

    /** `quick`: a prompt sent on its own (an option, a review, a quick prompt), never tied to «Replying to». */
    function sendOrQueue(quick = false) {
      if (isSwitchingEngine) return;
      const input = document.getElementById('prompt-input');
      // Until the server says which engine, project and conversation this page shows, a message would go to the wrong
      // one: it stays in the box and goes out when that is known.
      if (!contextEverLoaded) {
        if (!input.value.trim() && !pendingAttachments.length) return;
        sendWhenLoaded = { quick };
        window.LoroToast?.show({ icon: 'schedule_send', message: LoroI18n.t('It will be sent when the conversation has loaded') });
        return;
      }
      // What is there must not go out alone while the voice is still turning into text: it waits for the text.
      if (!quick && isDictating && recognition) {
        sendAfterDictation = true;
        window.LoroToast?.show({ icon: 'schedule_send', message: LoroI18n.t('It will be sent when the dictation is written') });
        recognition.stop();
        return;
      }
      const text = input.value.trim();
      if (!text && !pendingAttachments.length) return;
      let prompt = text || LoroI18n.t('Analyse the attached files.');
      const firstWord = prompt.split(/\s+/)[0].toLowerCase();
      if (!pendingAttachments.length && ['/estado', '/tests', '/lint', '/run', '/ayuda', '/diffs', '/prompts'].includes(firstWord)) {
        input.value = '';
        clearDraftForConversation(activeConversationId);
        runLocalSlashCommand(prompt);
        return;
      }
      // CAP-10: an answer written in the user's own words goes next to the question it answers.
      const reply = quick ? null : activeReplyTo();
      if (reply && text && !reply.plan) prompt = questionReplyText(reply.question, text);
      if (reply) clearReplyTo();
      if (!quick && quotedMessage) prompt = quotedPrompt(quotedMessage, prompt);
      if (!quick) clearQuote();
      input.value = '';
      clearDraftForConversation(activeConversationId);
      const atts = pendingAttachments.slice();
      pendingAttachments = [];
      renderAttachments();

      // C-101: «/compact» in the orchestrator shortens the principal's conversation; it is no turn for the team.
      if (!quick && LoroOrch.isActive() && prompt.trim().toLowerCase() === '/compact') {
        if (activeConversationId && !isStreaming) LoroOrch.compactPrincipal();
        else window.LoroToast?.show({ icon: 'compress', message: LoroI18n.t(isStreaming ? 'Wait for the answer to finish to compact.' : 'There is no conversation to compact yet.') });
        return;
      }

      if (isStreaming || !transportReady()) {
        LoroContract.drop();  // REV10-M1: it does not go out now, and a later message must not take it
        queuedPrompts.push({ id: newSendId(), prompt, atts, engine: activeEngine, project: activeWorkdir,
          conversation: activeConversationId, orch: LoroOrch.isActive() });
        renderQueue();
        flushOutbox();
        return;
      }
      executePrompt(prompt, atts);
    }

    let sendWhenLoaded = null;
    /** What was sent while the page was still loading goes out now, to the conversation that is on screen. */
    function sendHeldPrompt() {
      if (!sendWhenLoaded) return;
      const { quick } = sendWhenLoaded;
      sendWhenLoaded = null;
      sendOrQueue(quick);
    }

    /** The orchestrator streams over HTTP; the engines use the chat WebSocket. */
    function transportReady() {
      return LoroOrch.isActive() || Boolean(ws && ws.readyState === WebSocket.OPEN);
    }

    function executePrompt(prompt, atts) {
      hideCompaction();
      runSeqShown = 0;
      shownStream = newSendId();
      lastSent = { prompt, atts };
      queuePaused = false;
      chatLoading = false;
      stickToEnd = false;
      isStreaming = true;
      updateButtons();
      const liveEpoch = ++liveTurnEpoch;
      messages.push({ role: 'user', text: prompt, atts, steps: [], streaming: false, createdMs: Date.now(), clientId: shownStream, liveEpoch });
      messages.push({ role: 'assistant', text: '', steps: [], streaming: true, turnStartedMs: Date.now(), status: LoroI18n.t('Thinking…'), clientId: shownStream, liveEpoch });
      renderMessages();
      if (LoroOrch.isActive()) {
        LoroContract.drop();
        LoroOrch.execute(prompt, { image_ids: (atts || []).map(a => a.id) });
        return;
      }
      sentTurns.set(shownStream, { engine: activeEngine, project: activeWorkdir, conversation: activeConversationId });
      if (sentTurns.size > 40) sentTurns.delete(sentTurns.keys().next().value);

      const payload = JSON.stringify({
        type: 'chat',
        prompt,
        client_message_id: shownStream,
        engine: activeEngine || 'agy',
        model: activeModel || null,
        mode: activeMode || 'auto',
        effort: activeEffort || 'medium',
        workdir: activeWorkdir || null,
        conversation_id: activeConversationId,
        image_ids: (atts || []).map(a => a.id),
        contract_id: LoroContract.take(activeWorkdir, activeConversationId),
      });
      unackedSend = { payload, at: Date.now() };
      socketOwnsTurn = true;
      ws.send(payload);
    }

    let unackedSend = null;
    function resumeAfterReconnect(socket) {
      socketOwnsTurn = false;
      if (unackedSend && isStreaming && Date.now() - unackedSend.at < 120000) {
        socketOwnsTurn = true;
        socket.send(unackedSend.payload);
        return;
      }
      // C-81: the orchestrator's turn is followed over its own stream: re-attach it if nothing follows it.
      if (LoroOrch.isActive()) { LoroOrch.resumeOnReconnect(activeConversationId); return; }
      replayActiveRun();
    }

    function belongsToActiveChat(item) {
      return item.engine === activeEngine && item.project === activeWorkdir && item.conversation === activeConversationId;
    }

    /** The project is working on another conversation: what was just sent waits its turn. */
    // Where each message sent from this page went, to put the right one in the queue if the server refuses it.
    const sentTurns = new Map();

    /**
     * The server refused a message because the project was already working (often a queued message that started
     * a moment earlier). That message, and only that one, leaves the conversation and waits in the queue: the
     * turn that is running keeps its own messages.
     */
    function refusedSend(id) {
      const user = messages.find(m => m.role === 'user' && m.clientId === id);
      if (!user) return false;
      const where = sentTurns.get(id) || { engine: activeEngine, project: activeWorkdir, conversation: activeConversationId };
      messages = messages.filter(m => m.clientId !== id);
      if (lastSent && lastSent.prompt === user.text) lastSent = null;
      if (shownStream === id) shownStream = '';
      isStreaming = messages.some(m => m.streaming);
      queuedPrompts.push({ id: newSendId(), prompt: user.text, atts: user.atts, ...where });
      updateButtons();
      renderMessages();
      renderQueue();
      flushOutbox();
      window.LoroToast?.show({ icon: 'schedule', message: LoroI18n.t('Queued: it goes out when the project is free.') });
      return true;
    }

    function queueWhatWasRefused() {
      const { prompt, atts } = lastSent;
      lastSent = null;
      isStreaming = false;
      messages.splice(-2, 2);
      const item = { id: newSendId(), prompt, atts, engine: activeEngine, project: activeWorkdir,
        conversation: activeConversationId };
      // The orchestration was still working (C-32): first in its queue; the server sends it when that turn ends (C-105).
      if (LoroOrch.isActive()) queuedPrompts.unshift({ ...item, orch: true });
      else queuedPrompts.push(item);
      updateButtons();
      renderMessages();
      renderQueue();
      flushOutbox();
      window.LoroToast?.show({ icon: 'schedule', message: LoroI18n.t('Queued: it goes out when the project is free.') });
    }

    /** The conversation cannot go on in the project folder: say why and let the user choose. */
    async function offerCopy(ev) {
      const { prompt, atts } = lastSent;
      const chat = { engine: activeEngine, project: activeWorkdir, conversation: activeConversationId };
      lastSent = null;
      isStreaming = false;
      messages.splice(-2, 2);
      updateButtons();
      renderMessages();
      const options = [{ value: 'copy', label: LoroI18n.t('Continue in a copy'), primary: true }];
      if (ev.error_kind === 'busy') options.unshift({ value: 'wait', label: LoroI18n.t('Wait in the queue') });
      const choice = await LoroDialog.choose({ title: LoroI18n.t('This conversation cannot go on here now'), message: ev.message, options });
      if (choice === 'wait') {
        queuedPrompts.push({ id: newSendId(), prompt, atts, ...chat });
        renderQueue();
        flushOutbox();
        return;
      }
      if (choice === 'copy' && await sendInCopy(prompt, atts)) return;
      giveBackPrompt(prompt, atts);
    }

    /** Nothing was sent: the message goes back to the composer. */
    function giveBackPrompt(prompt, atts) {
      const input = document.getElementById('prompt-input');
      input.value = prompt;
      pendingAttachments = (atts || []).slice();
      renderAttachments();
    }

    /** «Continue in a copy»: a new conversation gets the history and the message. Its project being busy, the
     * server gives it its own copy, so nothing working there stops. */
    async function sendInCopy(prompt, atts) {
      let branched;
      if (messages.some(m => m.text)) branched = await branchFrom(messages.length - 1);
      else { await newConversation(); branched = !activeConversationId; }
      if (!branched) return false;
      const attached = [...(atts || []), ...pendingAttachments];
      pendingAttachments = [];
      renderAttachments();
      executePrompt(prompt, attached);
      return true;
    }

    /** C-32: the answer could only read (the project was busy) and it needs to change files. */
    async function offerAfterReadOnly(ev, asked) {
      const options = [
        { value: 'wait', label: LoroI18n.t('Wait in the queue') },
        { value: 'stop', label: LoroI18n.t('Stop the other work') },
      ];
      if (ev.can_copy) options.push({ value: 'copy', label: LoroI18n.t('Continue in a copy'), primary: true });
      const choice = await LoroDialog.choose({
        title: LoroI18n.t('To do this I have to change files'),
        message: LoroI18n.t('The project is busy with other work, so this answer could only read. It can wait until the project is free, go on in a copy, or stop the other work.'),
        options,
      });
      if (choice === 'copy') {
        if (!await sendInCopy(asked.prompt, asked.atts)) giveBackPrompt(asked.prompt, asked.atts);
      } else if (choice === 'wait' || choice === 'stop') {
        queuedPrompts.push({ id: newSendId(), prompt: asked.prompt, atts: asked.atts, engine: activeEngine,
          project: activeWorkdir, conversation: activeConversationId, stopOthers: choice === 'stop' });
        renderQueue();
        flushOutbox();
      }
    }

    /** «Send now» on a message the server keeps. An orchestration in the way is not stopped without asking (C-32). */
    async function sendServerQueuedNow(id, stop = false) {
      let res;
      try {
        res = await apiFetch(`/queue/${encodeURIComponent(id)}/now`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ stop }),
        });
      } catch (_) { return; }
      if (res.ok) {
        takeQueueAnswer(await res.json());
        renderQueue();
        return;
      }
      if (res.status !== 409 || res.headers.get('X-Loro-Error') !== 'stops_orchestration') return;
      const choice = await LoroDialog.choose({
        title: LoroI18n.t('This will stop the orchestration'),
        message: LoroI18n.t('An orchestration is working in this project and would stop halfway. The message can go in a copy instead, beside it, without stopping anything.'),
        options: [
          { value: 'stop', label: LoroI18n.t('Stop and send') },
          { value: 'copy', label: LoroI18n.t('Continue in a copy'), primary: true },
        ],
      });
      if (choice === 'stop') sendServerQueuedNow(id, true);
      else if (choice === 'copy') continueQueuedInCopy(id);
    }

    async function continueQueuedInCopy(id) {
      const item = serverQueue.items.find(entry => entry.id === id);
      if (!item) return;
      const path = `/queue/${encodeURIComponent(id)}`;
      // Held while the copy is made and removed only once it went there: a copy that fails leaves it waiting (C-32).
      await queueAction(path, 'PATCH', { paused: true });
      const atts = (item.attachments || []).map(a => ({ ...a, url: `/files/${a.id}` }));
      if (await sendInCopy(item.prompt, atts)) await queueAction(path, 'DELETE');
      else await queueAction(path, 'PATCH', { paused: Boolean(item.paused) });
    }

    /** Leaving a chat that is working: the turn goes on by itself, this page just stops showing it. */
    function leaveRunningChat() {
      hideCompaction();
      if (replayAbort) { replayAbort.abort(); replayAbort = null; }
      clearInterval(activeRunPollTimer);
      activeRunPollTimer = null;
      shownStream = '';
      lastSent = null;
      unackedSend = null;
      pendingAfterCancel = null;
      socketOwnsTurn = false;
      isStreaming = false;
      updateButtons();
    }

    function newSendId() {
      return crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
    }

    /** Hands the messages this page still holds to the server, in order. */
    let outboxBusy = false;
    async function flushOutbox() {
      if (outboxBusy || !sessionReady) return;
      outboxBusy = true;
      try {
        let item;
        while ((item = queuedPrompts.find(q => (!q.orch || q.conversation) && !q.paused))) {
          const res = await apiFetch('/queue', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              id: item.id,
              prompt: item.prompt,
              engine: item.engine || 'agy',
              workdir: item.project || '',
              conversation_id: item.conversation || null,
              // WEB-18: this chat's model, mode and effort belong to this chat's engine; another engine's message takes its own defaults.
              model: item.orch ? null : (item.engine || activeEngine) === activeEngine ? activeModel || null : null,
              mode: item.orch ? 'auto' : (item.engine || activeEngine) === activeEngine ? activeMode || 'auto' : 'auto',
              effort: item.orch ? 'medium' : (item.engine || activeEngine) === activeEngine ? activeEffort || 'medium' : 'medium',
              attachments: (item.atts || []).map(a => ({ id: a.id, filename: a.filename || '', is_image: Boolean(a.is_image || a.previewUrl) })),
              hold: Boolean(item.held),
            }),
          });
          // Refused for good (an engine that is gone): keep it on screen, where it can be removed.
          if (!res.ok) break;
          takeQueueAnswer(await res.json());
          queuedPrompts = queuedPrompts.filter(q => q.id !== item.id);
          renderQueue();
          if (item.stopOthers) sendServerQueuedNow(item.id, true);  // «Stop the other work» (C-32)
        }
      } catch (_) {  // offline: it goes on the next connection
      } finally {
        outboxBusy = false;
      }
    }

    /** The socket tells every change in order; an HTTP answer may arrive late and show what already left. */
    function takeQueueAnswer(answer) {
      if (!wsIsOpen()) serverQueue = answer;
    }

    async function queueAction(path, method = 'POST', body = null) {
      try {
        const res = await apiFetch(path, body ? { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { method });
        if (res.ok) takeQueueAnswer(await res.json());
      } catch (_) {}
      renderQueue();
    }

    function queuedChat(item) {
      return { engine: item.engine, project: item.workdir || activeWorkdir, conversation: item.conversation_id || null };
    }

    /** The server is sending a queued message: show it and its answer, if its chat is the one on screen. */
    function showQueuedTurn(item) {
      if (item.engine === 'orchestrator') { showQueuedOrchestration(item); return; }
      const chat = queuedChat(item);
      // Another chat's queued message (also the one in the second column, ESC-20b) must not unplug the turn shown here.
      if (LoroOrch.isActive() || chat.engine !== activeEngine || chat.project !== activeWorkdir
          || chat.conversation !== (activeConversationId || null)) return;
      shownStream = item.id;
      if (typeof stopLiveAudio === 'function') stopLiveAudio(); // a new turn begins: the previous answer stops being read
      const lastUser = [...messages].reverse().find(m => m.role === 'user');
      if (isStreaming && lastUser && lastUser.text === item.prompt) return;  // already followed from /status
      messages.forEach(m => { m.streaming = false; m.status = null; });
      lastSent = null;
      runSeqShown = 0;
      chatLoading = false;
      isStreaming = true;
      socketOwnsTurn = true;
      const liveEpoch = ++liveTurnEpoch;
      messages.push({ role: 'user', text: item.prompt, atts: (item.attachments || []).map(a => ({ ...a, url: `/files/${a.id}` })), steps: [], streaming: false, createdMs: Date.now(), liveEpoch });
      messages.push({ role: 'assistant', text: '', steps: [], streaming: true, turnStartedMs: Date.now(), status: LoroI18n.t('Thinking…'), liveEpoch });
      updateButtons();
      renderMessages();
    }

    /** C-105: the server sends a message queued for an orchestration. If it is the one on screen, show the message
     * and follow its turn by the orchestration's own events (the same as after a drop). */
    function showQueuedOrchestration(item) {
      if (!LoroOrch.isActive() || item.conversation_id !== activeConversationId || isStreaming) return;
      messages.push({ role: 'user', text: item.prompt, atts: (item.attachments || []).map(a => ({ ...a, url: `/files/${a.id}` })), steps: [], streaming: false, createdMs: Date.now() });
      LoroOrch.rewind();
      LoroOrch.follow(item.conversation_id);
    }

    /** The orchestrator's queued messages that have no orchestration yet, sent from here once it exists. */
    function flushQueue() {
      if (queuePaused || isSwitchingEngine || isStreaming || !LoroOrch.isActive()) return;
      const index = queuedPrompts.findIndex(item => item.orch && !item.conversation && !item.paused && belongsToActiveChat(item));
      if (index < 0) return;
      const next = queuedPrompts.splice(index, 1)[0];
      renderQueue();
      setTimeout(() => {
        if (!isSwitchingEngine && !isStreaming && belongsToActiveChat(next)) {
          executePrompt(next.prompt, next.atts);
        } else {
          queuedPrompts.unshift(next);
          renderQueue();
        }
      }, 180);
    }

    function resumeQueue() {
      queuePaused = false;
      queuedPrompts.forEach(item => { item.held = false; });
      queueAction('/queue/resume').then(flushOutbox);
      flushQueue();
    }

    function clearQueue() {
      queuedPrompts = [];
      queuePaused = false;
      queueAction('/queue', 'DELETE');
    }

    /** Change the text of a waiting message. */
    /** «Edit the waiting message»: its text and its attachments (thumbnails to look at, take off or add to). Nothing changes until «Save». */
    async function editQueued(id) {
      const local = queuedPrompts.find(item => item.id === id);
      const remote = local ? null : serverQueue.items.find(item => item.id === id);
      const current = local ? local.prompt : remote?.prompt;
      if (current === undefined) return;
      const before = ((local ? local.atts : remote.attachments) || []).map(a => ({ ...a }));
      let atts = before.map(a => ({ ...a }));
      let text = current;
      let selected = -1;
      const t = LoroI18n.t;
      const done = await new Promise((resolve) => {
        const { dialog, heading, box } = LoroDialog.create(t('Edit the waiting message'));
        box.append(heading);
        const body = document.createElement('div');
        body.className = 'mt-4 flex flex-col gap-3';
        box.append(body);
        const picker = document.createElement('input');
        picker.type = 'file';
        picker.multiple = true;
        picker.className = 'hidden';
        box.append(picker);
        const draw = () => {
          body.innerHTML = `<label class="form-control w-full"><span class="label-text mb-1">${esc(t('Message'))}</span>
            <textarea data-text rows="4" class="textarea textarea-bordered w-full text-[14px]">${esc(text)}</textarea></label>
            <div class="flex flex-wrap items-center gap-2">${atts.map((a, i) => `<button type="button" data-pick="${i}" aria-label="${esc(a.filename || a.id)}"
              class="btn btn-sm btn-square h-14 w-14 overflow-hidden p-0 ${i === selected ? 'btn-primary' : ''}">${isImageAtt(a)
                ? `<img src="${esc(getAttUrl(a))}" alt="" class="h-full w-full object-cover">`
                : `<span class="material-symbols-outlined" aria-hidden="true">description</span>`}</button>`).join('')}
              <button type="button" data-add aria-label="${esc(t('Attach'))}" class="btn btn-sm btn-square h-14 w-14"><span class="material-symbols-outlined" aria-hidden="true">add</span></button></div>
            ${selected >= 0 && atts[selected] ? `<div class="flex flex-col gap-2">
              ${isImageAtt(atts[selected]) ? `<img src="${esc(getAttUrl(atts[selected]))}" alt="" class="max-h-56 w-full rounded-xl object-contain bg-base-300">` : ''}
              <div class="flex items-center gap-2"><span class="min-w-0 flex-1 truncate font-label text-[12px] text-on-surface-variant">${esc(atts[selected].filename || atts[selected].id)}</span>
                <button type="button" data-remove class="${LoroDialog.ui.danger}">${esc(t('Remove'))}</button></div></div>` : ''}
            <div class="modal-action gap-2"><button type="button" data-cancel class="btn btn-sm">${esc(t('Cancel'))}</button>
              <button type="button" data-save class="btn btn-sm btn-primary">${esc(t('Save'))}</button></div>`;
          const field = body.querySelector('[data-text]');
          field.addEventListener('input', () => { text = field.value; });
          body.querySelectorAll('[data-pick]').forEach(btn => btn.addEventListener('click', () => {
            selected = selected === Number(btn.dataset.pick) ? -1 : Number(btn.dataset.pick);
            draw();
          }));
          body.querySelector('[data-add]').addEventListener('click', () => picker.click());
          body.querySelector('[data-remove]')?.addEventListener('click', () => { atts.splice(selected, 1); selected = -1; draw(); });
          body.querySelector('[data-cancel]').addEventListener('click', () => dialog.close(''));
          body.querySelector('[data-save]').addEventListener('click', () => dialog.close('ok'));
        };
        picker.addEventListener('change', async () => {
          const fd = new FormData();
          Array.from(picker.files || []).forEach(file => fd.append('files', file));
          picker.value = '';
          if (![...fd.keys()].length) return;
          try {
            const res = await apiFetch('/upload', { method: 'POST', body: fd });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(typeof data.detail === 'string' ? LoroI18n.t(data.detail) : t('Could not attach the files.'));
            atts = atts.concat(data.files || data.images || []);
            draw();
          } catch (err) {
            window.LoroToast?.show({ icon: 'error', message: err.message || t('Could not attach the files.') });
          }
        });
        dialog.addEventListener('close', () => { const value = dialog.returnValue; dialog.remove(); resolve(value); }, { once: true });
        draw();
        document.body.append(dialog);
        dialog.showModal();
      });
      const prompt = text.trim();
      if (done !== 'ok' || !prompt) return;
      const sameFiles = atts.length === before.length && atts.every((a, i) => a.id === before[i].id);
      if (prompt === current && sameFiles) return;
      if (local) { local.prompt = prompt; local.atts = atts; renderQueue(); }
      else {
        const attachments = atts.map(a => ({ id: a.id, filename: a.filename || a.id, is_image: isImageAtt(a) }));
        await queueAction(`/queue/${encodeURIComponent(id)}`, 'PATCH', { prompt, attachments });
      }
    }

    /** Hold one waiting message back (the others go on) or let it go again. */
    async function toggleQueuedPause(id) {
      const local = queuedPrompts.find(item => item.id === id);
      if (local) { local.paused = !local.paused; renderQueue(); if (!local.paused) flushOutbox(); return; }
      const paused = !serverQueue.items.find(item => item.id === id)?.paused;
      await queueAction(`/queue/${encodeURIComponent(id)}`, 'PATCH', { paused });
    }

    function removeQueued(id) {
      if (queuedPrompts.some(item => item.id === id)) {
        queuedPrompts = queuedPrompts.filter(item => item.id !== id);
        renderQueue();
      } else {
        queueAction(`/queue/${encodeURIComponent(id)}`, 'DELETE');
      }
    }
