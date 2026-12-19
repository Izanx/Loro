// chat.html, part 08: Rendering the messages, diagrams, artifacts, agent questions and retries.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    /* UX-7: «Go to the end» shows when the reader is away from the end, with the messages that arrived meanwhile. */
    let jumpSeen = 0;
    let jumpChat = null;
    function syncJumpToEnd() {
      const scroller = document.getElementById('chat-scroll');
      const button = document.getElementById('jump-end');
      if (!scroller || !button) return;
      const away = messages.length > 0 && scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight > 140;
      if (!away || jumpChat !== activeConversationId || messages.length < jumpSeen) jumpSeen = messages.length;
      jumpChat = activeConversationId;
      const fresh = Math.max(0, messages.length - jumpSeen);
      button.classList.toggle('hidden', !away);
      button.classList.toggle('inline-flex', away);
      const badge = document.getElementById('jump-end-count');
      badge.textContent = fresh > 9 ? '9+' : String(fresh);
      badge.classList.toggle('hidden', fresh === 0);
    }
    document.getElementById('chat-scroll')?.addEventListener('scroll', syncJumpToEnd, { passive: true });
    document.getElementById('jump-end')?.addEventListener('click', () => {
      const scroller = document.getElementById('chat-scroll');
      scroller.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' });
    });

    /* The room around the list changes without a render: the «Thinking…» pill, the «Queued» panel, the composer or the
       keyboard resize the scroller or the messages. A reader who was at the end (or near it) stays at the end; one who
       scrolled up is not moved. `nearEnd` is read from scroll events only, never from the resize itself. */
    function chatShouldStick(scrollHeight, scrollTop, clientHeight, margin = 140) {
      return scrollHeight - scrollTop - clientHeight <= margin;
    }
    {
      const scroller = document.getElementById('chat-scroll');
      const box = document.getElementById('messages');
      let nearEnd = true;
      let pending = false;
      let lastClient = scroller ? scroller.clientHeight : 0;
      scroller?.addEventListener('scroll', () => {
        // A scroll caused by the viewport resizing (keyboard, queue panel) is not the reader leaving the end.
        const resized = scroller.clientHeight !== lastClient;
        lastClient = scroller.clientHeight;
        if (resized) return;
        nearEnd = chatShouldStick(scroller.scrollHeight, scroller.scrollTop, scroller.clientHeight);
      }, { passive: true });
      const follow = () => {
        if (pending || !nearEnd) return;
        pending = true;  // one step per frame, however many resizes arrive
        requestAnimationFrame(() => {
          pending = false;
          if (nearEnd && scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight > 1) {
            scroller.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' });
          }
        });
      };
      if (scroller && window.ResizeObserver) {
        const observer = new ResizeObserver(follow);
        observer.observe(scroller);
        if (box) observer.observe(box);
      }
    }

    /* CAP-18: a thin line above the first message after the context was compacted. */
    function compactMarkHtml(m) {
      return m.compacted
        ? `<div role="separator" class="flex w-full items-center gap-3 self-stretch py-1 text-[11px] text-on-surface-variant"><span class="h-px flex-1 bg-outline-variant"></span><span class="shrink-0">${esc(LoroI18n.t('Context compacted here'))}</span><span class="h-px flex-1 bg-outline-variant"></span></div>`
        : '';
    }

    /* UX-2: what the steps of a turn did («read 3 · edited 2 · ran 1 · failed 1»); empty when no step has a known kind. */
    const STEP_GROUPS = [
      ['read', ['view_file', 'read_file', 'read']],
      ['edited', ['edit_file', 'replace_file_content', 'multi_replace_file_content', 'apply_patch', 'write_file', 'write_to_file', 'write']],
      ['ran', ['run_command', 'exec', 'bash', 'shell', 'PowerShell']],
      ['searched', ['grep_search', 'grep', 'codebase_search', 'find_files', 'find_by_name', 'glob', 'list_dir', 'list',
        'search_web', 'websearch', 'web_search', 'read_url', 'read_url_content', 'webfetch']],
    ];
    function stepsBreakdown(steps) {
      const work = (steps || []).filter(step => step.kind === 'tool');
      const parts = STEP_GROUPS
        .map(([word, tools]) => [word, work.filter(step => tools.includes(step.toolName)).length])
        .filter(([, count]) => count > 0);
      const failed = work.filter(step => (step.exitCode != null && step.exitCode !== 0) || String(step.phase || '').toUpperCase() === 'FAILED').length;
      if (failed) parts.push(['failed', failed]);
      // A no-break space keeps «falló 1» on one line when the pill wraps on a phone.
      return parts.map(([word, count]) => `${LoroI18n.t(word)} ${count}`).join(' · ');
    }

    const stoppedMessageMarks = new Set([
      '(cancelled)', '(cancelado)', '(interrumpido)', 'interrupted', '[request interrupted by user]',
    ]);

    /* A quoted reply (leading lines that start with ">") shows as a quote with a side bar, not as raw signs. */
  function userTextHtml(text) {
    const lines = String(text || '').split('\n');
    let count = 0;
    while (count < lines.length && (lines[count].trimStart().startsWith('>') || !lines[count].trim())) count++;
    const quoted = lines.slice(0, count).filter(l => l.trimStart().startsWith('>'))
      .map(l => l.trimStart().slice(1).trim()).filter(Boolean);
    const own = quoted.length ? lines.slice(count).join('\n').trim() : String(text || '');
    const quoteHtml = quoted.length
      ? `<blockquote class="mb-2 border-l-[3px] border-primary/60 pl-3 font-body text-[13px] leading-snug text-on-surface-variant whitespace-pre-wrap break-words max-h-48 overflow-y-auto">${esc(quoted.join('\n'))}</blockquote>`
      : '';
    // UX-10: a long message is folded to a few lines, with «Show more».
    const long = own.length > LONG_MESSAGE_CHARS || own.split('\n').length > LONG_MESSAGE_LINES;
    const ownHtml = own
      ? `<p class="font-body text-[15px] leading-relaxed text-on-surface whitespace-pre-wrap break-words ${long ? 'max-h-60 overflow-hidden' : ''}">${esc(own)}</p>`
        + (long ? `<button type="button" onclick="toggleLongMessage(this)" class="btn btn-ghost btn-sm mt-1 text-primary">${esc(LoroI18n.t('Show more'))}</button>` : '')
      : '';
    return quoteHtml + ownHtml;
  }
  const LONG_MESSAGE_CHARS = 1200;
  const LONG_MESSAGE_LINES = 14;
  function toggleLongMessage(button) {
    const text = button.previousElementSibling;
    const folded = text.classList.toggle('max-h-60');
    text.classList.toggle('overflow-hidden', folded);
    button.textContent = LoroI18n.t(folded ? 'Show more' : 'Show less');
  }

  function isStoppedMessage(text) {
      const lastLine = text.split('\n').pop().trim().replace(/^⚠️\s*/, '').toLowerCase();
      return stoppedMessageMarks.has(lastLine) || lastLine.endsWith('[request interrupted by user]');
    }

    function messageParrotState(message, isLast) {
      const text = (message.text || '').trim();
      // The text marks only stand in for an outcome that is not known (history); a live «done» wins over a ⚠️ line.
      const fromHistory = !message.streaming && !message.turnOutcome;
      if (message.turnOutcome === 'cancelled' || (fromHistory && isStoppedMessage(text))) return 'idle';
      if (message.turnOutcome === 'quota') return 'quota';
      if (message.turnOutcome === 'error' || (fromHistory && (text.startsWith('⚠️') || text.split('\n').pop().trimStart().startsWith('⚠️')))) return 'error';
      const permission = message.permissionRequest;
      if (message.plan?.status === 'pending' || message.versions?.status === 'pending' ||
          (message.sandbox && !message.sandbox.branch && !message.sandbox.state) ||
          (isLast && message.questions?.length) ||
          (message.streaming && (message.pendingPermission || (permission && permission.resolved == null)))) return 'waiting';
      if (!message.streaming) return isLast ? 'done' : 'idle';  // the last answer of a finished conversation stays «done»
      const steps = message.steps || [];
      const lastStep = steps.at(-1);
      const hasWork = steps.some(step => step.kind === 'tool' &&
        (!text || step.phase === 'RUNNING' || (step === lastStep && message.status && !step.phase)));
      const assigned = (message.status || !text) && lastStep?.kind === 'event' && lastStep.icon === 'assignment';
      if (hasWork || assigned || message.subagents?.some(agent => !agent.done) ||
          message.checklist?.some(step => (step.status || '').toLowerCase() === 'in_progress')) return 'working';
      return text ? 'talking' : 'thinking';
    }

    // While the agent works, its pose can flip between thinking, working and talking many times a second (short
    // tools one after another): the gear would blink. A live pose stays at least this long before the next one.
    const POSE_HOLD_MS = 1500;
    const LIVE_POSES = new Set(['thinking', 'working', 'talking']);
    const poseSince = new WeakMap();
    let poseTimer = null;

    function steadyPose(message, wanted) {
      const now = Date.now();
      const held = poseSince.get(message);
      if (!held || held.pose === wanted || !LIVE_POSES.has(held.pose) || !LIVE_POSES.has(wanted) || !message.streaming) {
        if (!held || held.pose !== wanted) poseSince.set(message, { pose: wanted, at: now });
        return wanted;
      }
      const left = POSE_HOLD_MS - (now - held.at);
      if (left <= 0) {
        poseSince.set(message, { pose: wanted, at: now });
        return wanted;
      }
      clearTimeout(poseTimer);  // look again when the hold ends, even if no new text arrives
      poseTimer = setTimeout(() => renderMessages(false), left + 20);
      return held.pose;
    }

    function renderMessageAvatar(row, message, isLast) {
      const node = row.firstElementChild;
      const state = steadyPose(message, messageParrotState(message, isLast));
      // «Done» hops once when the turn ends here and stays as it is; one read from the history is still from the start.
      const fromHistory = state === 'done' && message.turnOutcome !== 'done';
      const animated = message.streaming || (isLast && !fromHistory);
      LoroStyle.updateChatAvatar(node, state, animated);
      node.onanimationend = null;
    }

    function renderMessages(autoScroll = true) {
      // Another conversation is on screen: which queued messages are «here» changed with it.
      if (queueDrawnFor !== queueChatKey()) renderQueue();
      renderPlanBar();
      renderRunBar();
      if (window.LoroTabs) syncChatTabs();
      LoroSubagents.sync(messages);  // the chip over the composer and the Team tab
      const emptyEl = document.getElementById('empty-state');
      const box = document.getElementById('messages');
      const scroller = document.getElementById('chat-scroll');
      const prevTop = scroller.scrollTop;
      const wasNearBottom = (scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight) < 140;
      const innerScrolls = {};
      box.querySelectorAll('[data-steps-list]').forEach(el => {
        innerScrolls[el.getAttribute('data-steps-list')] = el.scrollTop;
      });

      document.getElementById('chat-boot')?.remove();  // the skeleton of the HTML, until this script takes over
      let loadingEl = document.getElementById('chat-loading');
      if (!loadingEl) {
        loadingEl = document.createElement('div');
        loadingEl.id = 'chat-loading';
        loadingEl.className = 'w-full chat-col';
        loadingEl.setAttribute('role', 'status');
        loadingEl.innerHTML = `<span class="sr-only">${LoroI18n.t('Loading the conversation…')}</span>
          <div aria-hidden="true" class="flex flex-col gap-6 py-4">
            <div class="skeleton ml-auto h-10 w-2/5 rounded-2xl"></div>
            <div class="flex flex-col gap-2"><div class="skeleton h-3.5 w-11/12 rounded"></div><div class="skeleton h-3.5 w-10/12 rounded"></div><div class="skeleton h-3.5 w-7/12 rounded"></div></div>
            <div class="skeleton ml-auto h-10 w-1/3 rounded-2xl"></div>
            <div class="flex flex-col gap-2"><div class="skeleton h-3.5 w-9/12 rounded"></div><div class="skeleton h-3.5 w-11/12 rounded"></div></div>
          </div>`;
        emptyEl.after(loadingEl);
        scroller.addEventListener('scroll', saveConversationView, { passive: true });
        for (const gesture of ['wheel', 'touchstart']) scroller.addEventListener(gesture, () => { stickToEnd = false; }, { passive: true });
        scroller.addEventListener('load', () => { if (stickToEnd) scroller.scrollTop = scroller.scrollHeight; }, true);
      }
      let errorEl = document.getElementById('chat-load-error');
      if (!errorEl) {
        errorEl = document.createElement('div');
        errorEl.id = 'chat-load-error';
        errorEl.className = 'w-full chat-col hidden flex-col items-center gap-3 py-16 text-center';
        errorEl.setAttribute('role', 'alert');
        errorEl.innerHTML = `<span class="material-symbols-outlined text-[32px] text-error" aria-hidden="true">cloud_off</span>
          <p class="font-body text-[14px] text-on-surface-variant">${esc(LoroI18n.t('Could not load the conversation history.'))}</p>
          <button type="button" onclick="retryLoadConversation()" class="${LoroDialog.ui.primary}">${esc(LoroI18n.t('Try again'))}</button>`;
        loadingEl.after(errorEl);
      }
      const showError = Boolean(chatLoadError) && !messages.length && !chatLoading;
      errorEl.classList.toggle('hidden', !showError);
      errorEl.classList.toggle('flex', showError);
      loadingEl.classList.toggle('hidden', Boolean(messages.length) || !chatLoading);
      if (!messages.length) {
        emptyEl.classList.toggle('hidden', chatLoading || showError);
        box.classList.add('hidden');
        box.classList.remove('flex');
        box.innerHTML = '';
        if (!chatLoading && !showError) emptyEl.classList.remove('hidden');
        return;
      }
      emptyEl.classList.add('hidden');
      box.classList.remove('hidden');
      box.classList.add('flex');

      const rendered = messages.map((m, idx) => {
        if (m.role === 'user') {
          const attsHtml = (m.atts && m.atts.length)
            ? `<div class="flex min-w-0 max-w-full flex-wrap gap-2 justify-end">${m.atts.map(a => {
                if (isImageAtt(a)) {
                  const url = getAttUrl(a);
                  return `<button type="button" onclick="if(this.dataset.unavailable){return;} openImageLightbox(${jsArg(url)}, ${jsArg(a.filename || LoroI18n.t('Image'))})" aria-label="${esc(LoroI18n.t(`Enlarge ${a.filename || LoroI18n.t('Image')}`))}" class="btn btn-sm overflow-hidden">
                    <img src="${esc(url)}" alt="${esc(a.filename || LoroI18n.t('Attached image'))}" class="w-20 h-20 object-cover block" loading="lazy" data-att-img />
                  </button>`;
                }
                return `<span class="inline-flex max-w-full min-w-0 items-center gap-1 rounded-md bg-surface-container border border-outline-variant px-2.5 py-1 font-code text-[11px] text-on-surface-variant"><span class="material-symbols-outlined text-[14px] text-primary shrink-0" aria-hidden="true">description</span><span class="truncate min-w-0">${esc(a.filename)}</span></span>`;
              }).join('')}</div>`
            : '';
          return `
            <div class="group flex flex-col items-end gap-1.5">
              ${compactMarkHtml(m)}
              ${attsHtml}
              <div class="lo-user-message rounded-2xl rounded-tr-md bg-surface-container-high px-4 py-3">
                ${userTextHtml(m.text)}
              </div>
              <div class="flex items-center gap-1.5">
                ${messageTime(m)}
                ${messageAction('content_copy', LoroI18n.t('Copy message'), `copyMsg(${idx}, this)`)}
                ${messageAction('refresh', LoroI18n.t('Send again'), `retryPromptFrom(${idx})`)}
                ${messageAction('edit', LoroI18n.t('Edit and send again'), `editAndResendPrompt(${idx})`)}
                ${messageAction('alt_route', LoroI18n.t('Branch from here'), `branchFrom(${idx})`)}
                ${messageAction('bookmark_add', LoroI18n.t('Save as memory'), `LoroKnowledge.saveText(messages[${idx}].text)`)}
                ${messageAction('bookmarks', LoroI18n.t('Save as prompt'), `LoroPrompts.saveText(messages[${idx}].text)`)}
              </div>
            </div>`;
        }

        // CAP-11: the orchestrator's events are lines of their own under the activity; the pill counts the work steps.
        const stepCount = (m.steps || []).filter(s => s.kind !== 'event').length;
        const summaryText = m.status
          ? statusMarkup(m.status)
          : (m.streaming
            ? `${stepCount} ${stepCount === 1 ? LoroI18n.t('step') : LoroI18n.t('steps')}`
            : m.durationSeconds
            ? `${LoroI18n.t('Worked')} ${formatDuration(m.durationSeconds)} • ${stepsBreakdown(m.steps) || `${stepCount} ${stepCount === 1 ? LoroI18n.t('step') : LoroI18n.t('steps')}`}`
            : (stepCount === 1 ? LoroI18n.t('1 step completed') : LoroI18n.t('{} steps completed').replace('{}', stepCount)));

        const stepsHtml = stepCount
          ? `<div class="flex flex-col gap-1.5" data-avatar-align="steps">
              <button type="button" onclick="toggleSteps(${idx})" aria-expanded="${Boolean(m.stepsExpanded)}" class="btn btn-sm inline-flex items-center gap-2 w-fit max-w-full">
                ${m.streaming && m.turnStartedMs
                  ? `<span class="font-label text-[12px] font-medium text-primary tabular-nums shrink-0" data-elapsed-from="${m.turnStartedMs}">${formatDuration((Date.now() - m.turnStartedMs) / 1000)}</span>`
                  : `<span class="material-symbols-outlined text-[15px] ${m.streaming && m.status ? 'text-primary animate-pulse' : 'text-secondary'} shrink-0" aria-hidden="true">bolt</span>`}
                <span class="font-label text-[12px] font-medium text-on-surface-variant min-w-0 flex-1 overflow-hidden">${summaryText}</span>
                <span class="material-symbols-outlined text-[15px] text-on-surface-variant shrink-0 transition-transform ${m.stepsExpanded ? 'rotate-90' : ''}" aria-hidden="true">chevron_right</span>
              </button>
              <div data-steps-list="${idx}" class="${m.stepsExpanded ? 'flex' : 'hidden'} rounded-xl bg-surface-container-low border border-outline-variant p-2.5 max-h-72 overflow-y-auto scrollable flex-col gap-1.5">
                ${LoroSubagents.stepRows(m, idx, (s, sIdx) => withStepTime(s, (() => {
                  if (s.kind === 'event') return '';
                  if (s.kind === 'review') return reviewStepHtml(s, idx, sIdx);
                  if (activityDetail() === 'compact') {
                    return s.kind === 'thought' ? '' : `<div class="flex items-center gap-2 px-2 text-[12px]" title="${esc(s.rawDetail || s.detail || s.label)}">
                      <span class="font-label font-medium text-on-surface shrink-0">${esc(s.label)}</span>
                      ${s.detail ? (isPathText(s.detail) ? pathStartSpan(s.detail, 'font-code text-[11px] text-on-surface-variant flex-1') : `<span class="font-code text-[11px] text-on-surface-variant truncate">${esc(s.detail)}</span>`) : ''}
                    </div>`;
                  }
                  const open = s.expanded ?? (activityDetail() === 'expanded');
                  if (s.kind === 'thought') {
                    return `<div class="px-2.5 py-2 rounded-lg bg-surface-container/50 border border-outline-variant/50 text-[12px] text-on-surface-variant">
                      <div class="flex items-center gap-1.5 font-label font-medium text-secondary mb-1">
                        <span class="material-symbols-outlined text-[15px]" aria-hidden="true">psychology</span>
                        <span>${LoroI18n.t('Reasoning')}</span>
                      </div>
                      <p class="font-body text-[12px] leading-relaxed italic whitespace-pre-wrap">${esc(s.detail)}</p>
                    </div>`;
                  }
                  const isEditableFile = (s.toolName === 'edit_file' || s.toolName === 'write_file') && s.rawDetail;
                  if (isEditableFile && !s.paths?.length) {
                    return `<button type="button" onclick="toggleRightPanel(true, 'diff', ${jsArg(s.rawDetail)})" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap w-full flex items-center justify-between gap-2 group" title="${esc(LoroI18n.t(`View diff of ${s.rawDetail}`))}">
                      <div class="flex items-center gap-2 min-w-0">
                        <span class="material-symbols-outlined text-[15px] text-primary shrink-0" aria-hidden="true">${esc(s.icon || 'edit')}</span>
                        <span class="font-label font-medium text-on-surface shrink-0">${esc(s.label)}</span>${taskStatusChip(s)}
                        ${s.detail ? `<span class="font-code text-[11px] text-primary/90 truncate">${esc(s.detail)}</span>` : ''}
                      </div>
                      <span class="font-label text-[10px] text-primary opacity-0 group-hover:opacity-100 shrink-0 transition-opacity">${esc(LoroI18n.t('View diff →'))}</span>
                    </button>`;
                  }
                  if (s.paths?.length || s.command || s.exitCode != null || s.phase === 'FAILED') {
                    const failed = s.phase === 'FAILED' || (s.exitCode ?? 0) !== 0;
                    const state = s.exitCode != null && s.exitCode !== 0 ? LoroI18n.t(`Exit code ${s.exitCode}`) : (failed ? LoroI18n.t('Failed') : '');
                    const summaryText = s.detail || (s.command || '').split('\n')[0] || (s.paths || [])[0] || '';
                    return `<details class="rounded-lg bg-surface-container/30 border border-outline-variant/40 px-2 py-1" ${open ? 'open' : ''} data-activity-row="${idx}:${sIdx}">
                      <summary class="cursor-pointer text-[12px] flex items-center gap-2 min-w-0${statusWrap(s)}">
                        <span class="material-symbols-outlined text-[15px] ${failed ? 'text-error' : 'text-primary'} shrink-0" aria-hidden="true">${esc(failed ? 'error' : (s.icon || 'terminal'))}</span>
                        <span class="font-label font-medium text-on-surface shrink-0">${esc(s.label)}</span>${taskStatusChip(s)}
                        ${summaryText ? (isPathText(summaryText) ? pathStartSpan(summaryText, 'font-code text-[11px] text-on-surface-variant flex-1') : `<span class="font-code text-[11px] text-on-surface-variant truncate min-w-0">${esc(summaryText)}</span>`) : ''}
                        <span class="ml-auto flex shrink-0 items-center gap-1.5">${stepMark(m, s, sIdx)}${state ? `<span class="font-label text-[11px] text-error">${esc(state)}</span>` : ''}</span>
                      </summary>
                      ${s.command ? `<div class="mt-2">${stepBlock(LoroI18n.t('Input'), s.command, idx, sIdx, 'command')}</div>` : ''}
                      ${(s.paths || []).map(path => `<div class="my-1 flex items-center gap-1">
                        <span class="min-w-0 flex-1 truncate font-code text-[11px]" title="${esc(path)}">${esc(path)}</span>
                        <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-file="${esc(path)}">${LoroI18n.t('Open')}</button>
                        <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-diff="${esc(path)}">Diff</button>
                      </div>`).join('')}
                      ${s.output ? `<div class="mt-2">${stepBlock(LoroI18n.t('Output'), s.output, idx, sIdx, 'output', 'text-on-surface-variant')}</div>
                        <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-output="${idx}:${sIdx}">${LoroI18n.t('Add output to draft')}</button>` : ''}
                    </details>`;
                  }
                  const imageButton = isImagePath(s.rawDetail)
                    ? `<button type="button" class="btn btn-ghost btn-sm shrink-0 text-primary" data-chat-file="${esc(s.rawDetail)}">${LoroI18n.t('View image')}</button>`
                    : s.delegationId
                      ? `<button type="button" class="btn btn-ghost btn-sm shrink-0 text-primary" data-chat-delegation="${esc(s.delegationId)}">${LoroI18n.t('View task')}</button>` : '';
                  const hasExpandable = (s.rawDetail && s.rawDetail.length > 40) || !!s.output;
                  if (hasExpandable) {
                    return `<div class="rounded-lg bg-surface-container/30 border border-outline-variant/40">
                      <div class="flex items-center gap-1${statusWrap(s)}">
                      <button type="button" onclick="toggleStepDetail(${idx}, ${sIdx})" class="btn btn-ghost btn-sm flex-1 flex items-center justify-between gap-2 text-left">
                        <div class="flex items-center gap-2 min-w-0">
                          <span class="material-symbols-outlined text-[15px] text-primary shrink-0" aria-hidden="true">${esc(s.icon || 'terminal')}</span>
                          <span class="font-label font-medium text-on-surface shrink-0">${esc(s.label)}</span>${taskStatusChip(s)}
                          ${s.detail ? (isPathText(s.detail) ? pathStartSpan(s.detail, 'font-code text-[11px] text-on-surface-variant flex-1') : `<span class="font-code text-[11px] text-on-surface-variant truncate">${esc(s.detail)}</span>`) : ''}
                        </div>
                        <span class="flex shrink-0 items-center gap-1.5">${stepMark(m, s, sIdx)}<span class="material-symbols-outlined text-[14px] text-on-surface-variant transition-transform ${open ? 'rotate-90' : ''}" aria-hidden="true">chevron_right</span></span>
                      </button>
                      ${imageButton}
                      </div>
                      ${open ? `<div class="px-2.5 pb-2 pt-1 space-y-1.5 border-t border-outline-variant/40">
                        ${s.rawDetail ? stepBlock(LoroI18n.t('Input'), s.rawDetail, idx, sIdx, 'rawDetail') : ''}
                        ${s.output ? stepBlock(LoroI18n.t('Output'), s.output, idx, sIdx, 'output', 'text-on-surface-variant') : ''}
                      </div>` : ''}
                    </div>`;
                  }
                  return `<div class="flex items-center gap-2 px-2 py-1 rounded-lg hover:bg-surface-container/60 text-[12px]${statusWrap(s)}" title="${esc(s.rawDetail || s.detail || s.label)}">
                    <span class="material-symbols-outlined text-[15px] text-primary shrink-0" aria-hidden="true">${esc(s.icon || 'terminal')}</span>
                    <span class="font-label font-medium text-on-surface shrink-0">${esc(s.label)}</span>${taskStatusChip(s)}
                    ${s.detail ? (isPathText(s.detail) ? pathStartSpan(s.detail, 'font-code text-[11px] text-on-surface-variant flex-1') : `<span class="font-code text-[11px] text-on-surface-variant truncate">${esc(s.detail)}</span>`) : ''}
                    ${imageButton}<span class="ml-auto shrink-0">${stepMark(m, s, sIdx)}</span>
                  </div>`;
                })()))}
              </div>
            </div>`
          : (m.status
            ? `<div data-avatar-align="steps" class="badge badge-outline badge-primary h-auto gap-2 px-3 py-1 w-fit max-w-full min-w-0">
                ${m.turnStartedMs
                  ? `<span class="font-label text-[12px] font-medium text-primary tabular-nums shrink-0" data-elapsed-from="${m.turnStartedMs}">${formatDuration((Date.now() - m.turnStartedMs) / 1000)}</span>`
                  : `<span class="material-symbols-outlined text-[15px] text-primary animate-pulse" aria-hidden="true">bolt</span>`}
                <span class="font-label text-[12px] font-medium text-primary min-w-0 flex-1 overflow-hidden">${statusMarkup(m.status)}</span>
              </div>`
            : '');

        const actionsHtml = !m.streaming && m.text
          ? `<div class="flex flex-col pt-1">
            <div class="flex items-center justify-between gap-3 flex-wrap">
              <div class="flex items-center gap-1 flex-wrap">
                ${messageAction('format_quote', LoroI18n.t('Quote'), `quoteReply(${idx})`)}
                ${messageAction('volume_up', LoroI18n.t('Listen'), `speakMsg(${idx})`)}
                ${messageAction('content_copy', LoroI18n.t('Copy answer'), `copyMsg(${idx}, this)`)}
                ${messageAction('refresh', LoroI18n.t('Regenerate'), `retryAssistantMsg(${idx})`)}
                ${messageAction('alt_route', LoroI18n.t('Branch from here'), `branchFrom(${idx})`)}
                ${messageAction('bookmark_add', LoroI18n.t('Save as memory'), `LoroKnowledge.saveText(messages[${idx}].text)`)}
                ${LoroOrch.isActive() && idx === messages.length - 1 ? `${messageAction('thumb_up', LoroI18n.t('Good result'), `LoroOrch.rate(true, this)`)}${messageAction('thumb_down', LoroI18n.t('Bad result'), `LoroOrch.rate(false, this)`)}` : ''}
                ${modelsList && modelsList.length && !LoroOrch.isActive() ? `<div class="btn btn-ghost btn-sm btn-square lo-action-picker" title="${esc(LoroI18n.t('Retry with another model'))}">
                  <span class="material-symbols-outlined" aria-hidden="true">tune</span>
                  <select class="select select-bordered select-xs" onchange="if(this.value){ retryAssistantWithModel(${idx}, this.value); this.value=''; }" aria-label="${esc(LoroI18n.t('Retry with another model'))}">
                    <option value="">${esc(LoroI18n.t('Another model…'))}</option>
                    ${modelsList.map(mod => `<option value="${esc(mod.id)}">${esc(mod.name || mod.id)}</option>`).join('')}
                  </select>
                </div>` : ''}
              </div>
              ${m.tokens && LoroPresentation.get('show_tokens') === 'true' ? (() => {
                const nf = new Intl.NumberFormat((window.LoroI18n?.locale() || 'es-ES'), { notation: 'compact', maximumFractionDigits: 1 });
                const hasProc = m.processedTokens && m.processedTokens > m.tokens;
                const label = hasProc ? `${nf.format(m.tokens)} ${LoroI18n.t('new')} · ${nf.format(m.processedTokens)} proc.` : `${nf.format(m.tokens)} tokens`;
                const title = hasProc ? `${m.tokens.toLocaleString(LoroI18n.locale())} ${LoroI18n.t('new')} · ${m.processedTokens.toLocaleString(LoroI18n.locale())} ${LoroI18n.t('processed')}` : `${m.tokens.toLocaleString(LoroI18n.locale())} tokens`;
                return `<button type="button" class="btn btn-ghost btn-sm lo-token-pill tabular-nums" title="${title} · ${LoroI18n.t('tap to see what it means')}" onclick="explainTokens(${Number(m.tokens) || 0}, ${Number(m.processedTokens) || 0})"><span class="material-symbols-outlined" aria-hidden="true">data_usage</span>${label}</button>`;
              })() : ''}
            </div>
            <div class="flex justify-end">${messageTime(m)}</div>
            </div>`
          : '';

        const checklistHtml = (m.checklist && m.checklist.length && !(m.streaming && idx === messages.length - 1))
          ? `<div data-avatar-align="checklist" class="rounded-xl bg-surface-container-low border border-outline-variant px-3 py-2.5 space-y-1.5">
              <div class="text-[11px] font-label font-semibold uppercase tracking-wider text-primary flex items-center gap-1.5">
                <span class="material-symbols-outlined text-[14px]" aria-hidden="true">checklist</span>
                <span>${LoroI18n.t('Progress')}</span>
              </div>
              ${m.checklist.map(st => {
                const stLow = stepState(st);
                const icon = stLow === 'done' ? 'check_circle' : (stLow === 'in_progress' ? 'pending' : (stLow === 'failed' ? 'error' : 'radio_button_unchecked'));
                const cls = stLow === 'done' ? 'text-tertiary' : (stLow === 'in_progress' ? 'text-primary animate-pulse' : (stLow === 'failed' ? 'text-error' : 'text-on-surface-variant'));
                return `<div class="flex items-center gap-2 text-[12px] ${stLow === 'done' ? 'text-on-surface-variant' : 'text-on-surface'}">
                  <span class="material-symbols-outlined text-[15px] ${cls} shrink-0" aria-hidden="true">${icon}</span>
                  <span class="truncate">${esc(st.title)}</span>
                </div>`;
              }).join('')}
            </div>`
          : '';

        const subagentsHtml = LoroSubagents.cardHtml(m, idx);

        const artifactsHtml = (m.artifacts && m.artifacts.length)
          ? `<div class="flex flex-wrap gap-1.5">${m.artifacts.map(art => `
              <button type="button" onclick="openArtifactModal(${jsArg(art.path)})" class="btn btn-ghost btn-sm inline-flex items-center gap-1.5 text-primary">
                <span class="material-symbols-outlined text-[14px]" aria-hidden="true">article</span>
                <span>${esc(art.name)}</span>
              </button>`).join('')}</div>`
          : '';

        const questionsHtml = ''; // The agent's questions are shown in the bar above the input (MOV-05).

        // The files the agent changed in this turn, collapsed under its answer: open one or see its diff.
        const editedPaths = editedPathsOf(m);
        const editedFilesHtml = editedPaths.length ? `<div class="collapse collapse-arrow border border-base-300 bg-base-200 ${m.filesExpanded ? 'collapse-open' : ''}">
              <button type="button" onclick="toggleEditedFiles(${idx})" aria-expanded="${Boolean(m.filesExpanded)}" class="collapse-title flex min-h-0 w-full items-center gap-2.5 py-2 text-left">
                <span class="material-symbols-outlined text-[18px] text-primary shrink-0" aria-hidden="true">code</span>
                <span class="min-w-0 flex-1"><span class="block font-label text-[13px] font-medium text-on-surface">${editedPaths.length === 1 ? LoroI18n.t('Changed file') : `${LoroI18n.t('Changed files')} (${editedPaths.length})`}</span>
                  <span class="block truncate font-code text-[11px] text-on-surface-variant">${esc(editedPaths.map(path => path.split('/').pop()).join(', '))}</span></span>
              </button>
              ${m.filesExpanded ? `<div class="collapse-content flex flex-col gap-1.5">${editedPaths.map(path => { const stat = turnFileStat(m, path); return `<div class="rounded-lg border border-outline-variant/60 bg-surface-container-low px-2.5 py-1.5"><div class="flex items-center gap-1">
                <span class="min-w-0 flex-1"><span class="block truncate font-label text-[12px] text-on-surface">${esc(path.split('/').pop())}${stat ? ` <span class="tabular-nums text-success">+${stat.additions}</span> <span class="tabular-nums text-error">−${stat.deletions}</span>` : ''}</span>
                  <span class="block truncate font-code text-[10.5px] text-on-surface-variant" title="${esc(path)}">${esc(path.split('/').slice(0, -1).join('/'))}</span></span>
                <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-file="${esc(path)}">${LoroI18n.t('Open')}</button>
                ${stat ? `<button type="button" onclick="toggleTurnDiff(${idx}, ${jsArg(path)})" aria-expanded="${Boolean(m.openTurnDiffs?.[path])}" class="btn btn-ghost btn-sm text-primary">${esc(LoroI18n.t(m.openTurnDiffs?.[path] ? 'Hide changes' : 'See changes'))}</button>` : ''}
                <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-diff="${esc(path)}">Diff</button>
              </div>${stat && m.openTurnDiffs?.[path] ? turnDiffHtml(m, path) : ''}</div>`; }).join('')}</div>` : ''}
            </div>` : '';

        const outAttsHtml = (m.atts && m.atts.length)
          ? `<div class="flex flex-wrap gap-2 pt-1">${m.atts.map(a => {
              const url = getAttUrl(a);
              if (isImageAtt(a)) {
                return `<button type="button" onclick="openImageLightbox(${jsArg(url)}, ${jsArg(a.filename || LoroI18n.t('Image'))})" class="btn btn-sm overflow-hidden">
                  <img src="${esc(url)}" alt="${esc(a.filename || LoroI18n.t('Image'))}" class="w-24 h-24 object-cover block" loading="lazy" />
                </button>`;
              }
              const fname = a.filename || a.name || a.id || LoroI18n.t('file');
              if (isTextPreviewableName(fname)) {
                return `<div class="inline-flex items-center gap-1 rounded-xl bg-surface-container border border-outline-variant px-2 py-1.5 hover:border-primary transition-colors">
                  <button type="button" onclick="openFileInRightPanel(${jsArg(url)}, ${jsArg(fname)})" class="btn btn-ghost btn-sm inline-flex items-center gap-2 text-left justify-start">
                    <span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">code</span>
                    <span class="font-code text-[12px] text-on-surface truncate max-w-[190px]">${esc(fname)}</span>
                  </button>
                  <a href="${esc(url)}" download="${esc(fname)}" title="${esc(LoroI18n.t('Download'))}" class="inline-flex items-center justify-center w-7 h-7 rounded-btn text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface">
                    <span class="material-symbols-outlined text-[15px]" aria-hidden="true">download</span>
                  </a>
                </div>`;
              }
              return `<a href="${esc(url)}" download="${esc(fname)}" class="inline-flex items-center gap-2 rounded-xl bg-surface-container border border-outline-variant px-3 py-2 hover:border-primary transition-colors">
                <span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">download</span>
                <span class="font-code text-[12px] text-on-surface truncate max-w-[220px]">${esc(fname)}</span>
              </a>`;
            }).join('')}</div>`
          : '';

        return `
          <div class="flex items-start gap-3">
            <div class="lo-chat-avatar text-primary" data-chat-avatar="message" aria-hidden="true"></div>
            <div class="lo-assistant-content flex-1 min-w-0 flex flex-col gap-2.5">
              ${compactMarkHtml(m)}
              ${checklistHtml}
              ${subagentsHtml}
              ${stepsHtml}
              ${eventLinesHtml(m, idx)}
              ${(() => {
                const rawText = String(m.text || '').trim();
                const normText = rawText.replace(/^⚠️\s*/, '').trim();
                const isInterrupted = stoppedMessageMarks.has(normText.toLowerCase());
                if (isInterrupted) {
                  return `<div data-avatar-align="notice" class="inline-flex items-center gap-2 rounded-xl bg-surface-container border border-outline-variant px-3 py-2 text-xs text-on-surface-variant w-fit"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">stop_circle</span><span>${esc(LoroI18n.t('Response stopped'))}</span></div>`;
                }
                if (rawText.startsWith('⚠️')) {
                  return errorCardHtml(m, idx, normText);
                }
                return `<div class="lo-response-text font-body text-[15px] leading-relaxed text-on-surface break-words space-y-2">${formatSimpleMd(withoutInternalBlocks(m.text || ''))}</div>`;
              })()}
              ${editedFilesHtml}
              ${artifactsHtml}
              ${questionsHtml}
              ${LoroOrch.planCard(m, idx)}
              ${LoroOrch.versionsCard(m, idx)}
              ${m.sandbox ? (() => {
                const sb = m.sandbox;
                const inBranch = Boolean(sb.branch);
                const done = sb.state === 'applied' || sb.state === 'discarded';
                return `<div class="rounded-xl bg-surface-container border border-outline-variant p-3 flex flex-col gap-2">
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-label text-[13px] font-semibold text-on-surface">${inBranch ? LoroI18n.t('Changes in a Git branch') : LoroI18n.t('Sandbox draft')} · ${sb.files.length} ${LoroI18n.t('file(s)')}</span>
                    ${done ? `<span class="text-[11px] text-on-surface-variant">${sb.state === 'applied' ? LoroI18n.t('Applied') : LoroI18n.t('Discarded')}</span>` : ''}
                  </div>
                  <div class="font-code text-[11px] text-on-surface-variant truncate">${sb.files.map(f => esc(f)).join(', ')}</div>
                  ${sb.diff ? `<details class="text-[11px]" open><summary class="cursor-pointer text-primary">${LoroI18n.t('View diff')}</summary>
                    <div class="mt-1.5 max-h-56 overflow-auto rounded-lg bg-surface-low diff-wrap">${LoroDiff.render(sb.diff, esc)}</div>
                    <button type="button" onclick="LoroDiff.openFullscreen(${jsArg(LoroI18n.t('Changes of the draft'))}, messages[${idx}].sandbox.diff, esc)" class="btn btn-outline btn-sm mt-1.5 inline-flex items-center gap-1 text-primary">
                      <span class="material-symbols-outlined text-[14px]" aria-hidden="true">fullscreen</span>${LoroI18n.t('Full screen')}</button></details>` : ''}
                  ${inBranch ? `<code class="text-[11px] text-primary break-all">${esc(sb.branch)}</code>
                    <span class="text-[12px] text-on-surface-variant">${LoroI18n.t('Review it and merge it with Git, or ask any model to do it.')}</span>` : ''}
                  ${sb.branch_failed ? `<span class="text-[12px] text-warning">${LoroI18n.t('They could not be left in a branch because they touch work not yet committed (or the branch is open): approve them here.')}</span>` : ''}
                  ${done || inBranch ? '' : `<div class="flex gap-2">
                    <button type="button" onclick="resolveSandbox(${idx}, ${jsArg(sb.id)}, 'apply')" class="btn btn-primary btn-sm text-on-primary">${LoroI18n.t('Apply')}</button>
                    <button type="button" onclick="resolveSandbox(${idx}, ${jsArg(sb.id)}, 'discard')" class="btn btn-outline btn-sm text-on-surface-variant">${LoroI18n.t('Discard')}</button>
                  </div>`}
                </div>`;
              })() : ''}
              ${m.permissionRequest && (idx !== messages.length - 1 || (m.permissionRequest.resolved !== null && m.permissionRequest.resolved !== undefined)) ? (() => {
                const pr = m.permissionRequest;
                const done = pr.resolved !== null && pr.resolved !== undefined;
                return `<div class="rounded-xl bg-surface-container border border-outline-variant p-3 flex flex-col gap-2">
                  <div class="flex items-center gap-2">
                    <span class="material-symbols-outlined text-[18px] text-warning" aria-hidden="true">shield</span>
                    <span class="min-w-0">${permissionAskerLine(pr, m.permissionQueue)}<span class="block font-label text-[13px] font-semibold text-on-surface">${esc(pr.title || LoroI18n.t('Confirm action'))}</span></span>
                  </div>
                  ${pr.detail ? `<pre class="font-code text-[11px] text-on-surface-variant bg-surface-container-low rounded-lg p-2 overflow-x-auto">${esc(pr.detail)}</pre>` : ''}
                  ${done
                    ? `<span class="font-label text-[12px] ${pr.resolved ? 'text-success' : 'text-error'}">${pr.resolved ? LoroI18n.t('✓ Approved') : pr.unanswered ? LoroI18n.t('✕ Denied: nobody answered in time') : LoroI18n.t('✕ Rejected')}</span>`
                    : `<div class="flex flex-wrap items-center gap-2">${permissionButtons(idx, pr)}</div>${permissionExtraHtml(idx, pr)}`}
                </div>`;
              })() : ''}
              ${outAttsHtml}
              ${actionsHtml}
              ${idx === messages.length - 1 && !m.streaming ? suggestedRepliesHtml(m) : ''}
            </div>
          </div>`;
      });
      updateChatNodes(box, rendered, messages);
      messages.forEach((message, index) => {
        if (message.role !== 'user') renderMessageAvatar(box.children[index], message, index === messages.length - 1);
      });

      box.querySelectorAll('[data-steps-list]').forEach(el => {
        const k = el.getAttribute('data-steps-list');
        if (k in innerScrolls) el.scrollTop = innerScrolls[k];
      });
      if (stickToEnd || (autoScroll && (wasNearBottom || !prevTop))) {
        scroller.scrollTop = scroller.scrollHeight;
      } else {
        scroller.scrollTop = prevTop;
      }
      renderMermaidBlocks(box);
      if (speaking) syncAutoTtsIcon();
      syncJumpToEnd();
    }

    function renderMermaidBlocks(rootEl) {
      if (!window.mermaid || !rootEl) return;
      try {
        const theme = document.documentElement.classList.contains('light') ? 'default' : 'dark';
        if (window.__mermaidTheme !== theme) {  // first time, or the app changed between light and dark (FAB84-06)
          window.mermaid.initialize({ startOnLoad: false, theme });
          if (window.__mermaidTheme) {  // diagrams already drawn are drawn again from their source
            document.querySelectorAll('.mermaid[data-processed][data-src]').forEach((node) => {
              node.textContent = node.dataset.src;
              node.removeAttribute('data-processed');
            });
          }
          window.__mermaidTheme = theme;
        }
        const nodes = rootEl.querySelectorAll('.mermaid:not([data-processed])');
        nodes.forEach((node) => { if (!node.dataset.src) node.dataset.src = node.textContent; });
        if (nodes.length) window.mermaid.run({ nodes });
      } catch (_) {}
    }
    new MutationObserver(() => renderMermaidBlocks(document.body))
      .observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });

    async function openArtifactModal(path) {
      const dlg = document.getElementById('artifact-dialog');
      const titleEl = document.getElementById('artifact-dialog-title');
      const bodyEl = document.getElementById('artifact-dialog-body');
      titleEl.textContent = path.split('/').pop() || LoroI18n.t('Artifact');
      bodyEl.innerHTML = LoroLoading.block();
      dlg.showModal();
      try {
        const res = await apiFetch(`/fs/artifact?path=${encodeURIComponent(path)}`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('Could not load artifact'));
        bodyEl.innerHTML = formatSimpleMd(data.content || '');
        renderMermaidBlocks(bodyEl);
      } catch (e) {
        bodyEl.textContent = LoroDialog.readable(e.message) || LoroI18n.t('Could not load artifact');
      }
    }

    // What was picked for the agent's open questions, per assistant message, until they are sent.
    const questionPicks = new WeakMap();

    function pendingQuestions() {
      const m = messages[messages.length - 1];
      return m && m.role === 'assistant' && m.questions?.length ? m : null;
    }

    function pickQuestionOption(qi, oi) {
      const m = pendingQuestions();
      const q = m?.questions?.[qi];
      const opt = q?.options?.[oi];
      if (opt === undefined) return;
      const picks = { ...(questionPicks.get(m) || {}) };
      const chosen = picks[qi] || [];
      picks[qi] = q.is_multi_select
        ? (chosen.includes(opt) ? chosen.filter(x => x !== opt) : [...chosen, opt])
        : (chosen.includes(opt) ? [] : [opt]);
      questionPicks.set(m, picks);
      renderMessages(false);
    }

    /** Every answer in one message, each next to its question, so none is lost. */
    function sendQuestionAnswers() {
      const m = pendingQuestions();
      if (!m) return;
      const picks = questionPicks.get(m) || {};
      const answered = m.questions.map((q, qi) => [q, picks[qi] || []]).filter(([, list]) => list.length);
      if (!answered.length) return;
      const text = m.questions.length === 1
        ? answered[0][1].join(', ')
        : answered.map(([q, list]) => `${q.question} → ${list.join(', ')}`).join('\n');
      questionPicks.delete(m);
      sendQuickReply(text);
    }

    // CAP-10: the question the user answers in their own words («Replying to»), tied to the message that asked it.
    let replyTo = null;

    /** The answer as the agent receives it: «question → answer», like several answers sent together. */
    function questionReplyText(question, answer) {
      return `${question} → ${answer}`;
    }

    /** «Replying to» only lasts while its question (or, 73, the plan to change) is still the one waiting for an answer. */
    function activeReplyTo() {
      const waiting = replyTo?.plan ? LoroOrch.pendingPlanMessage() : pendingQuestions();
      return replyTo && waiting === replyTo.message ? replyTo : null;
    }

    function replyToQuestion(qi) {
      const m = pendingQuestions();
      const q = m?.questions?.[qi];
      if (!q) return;
      replyTo = { message: m, question: q.question };
      renderReplyTo();
      document.getElementById('prompt-input').focus();
    }

    function clearReplyTo() {
      replyTo = null;
      renderReplyTo();
    }

    function renderReplyTo() {
      const bar = document.getElementById('reply-to-bar');
      if (!bar) return;
      const active = activeReplyTo();
      if (!active) {
        replyTo = null;
        bar.classList.add('hidden');
        bar.classList.remove('flex');
        bar.innerHTML = '';
        return;
      }
      bar.classList.remove('hidden');
      bar.classList.add('flex');
      bar.innerHTML = `<span class="material-symbols-outlined text-[16px] text-primary shrink-0" aria-hidden="true">reply</span>
        <span class="min-w-0 flex-1 truncate" title="${esc(active.question)}">${active.plan ? `<span class="font-semibold text-on-surface">${esc(active.question)}</span> <span class="text-on-surface-variant">${esc(LoroI18n.t('Write or say what to change.'))}</span>` : `<span class="font-semibold text-on-surface">${esc(LoroI18n.t('Replying to:'))}</span> <span class="text-on-surface-variant">${esc(active.question)}</span>`}</span>
        <button type="button" onclick="clearReplyTo()" aria-label="${esc(active.plan ? LoroI18n.t('Do not change the plan') : LoroI18n.t('Stop replying to this question'))}" title="${esc(active.plan ? LoroI18n.t('Do not change the plan') : LoroI18n.t('Stop replying to this question'))}" class="btn btn-ghost btn-sm btn-square inline-flex items-center justify-center shrink-0 text-on-surface-variant">
          <span class="material-symbols-outlined text-[16px]" aria-hidden="true">close</span>
        </button>`;
    }

    // An answer goes on its own: what was being written (and attached) stays in the composer.
    function sendQuickReply(text) {
      if (!text) return;
      const input = document.getElementById('prompt-input');
      const draft = input.value;
      const attached = pendingAttachments;
      pendingAttachments = [];
      input.value = text;
      sendOrQueue(true);
      pendingAttachments = attached;
      renderAttachments();
      input.value = draft;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }

    function retryPromptFrom(idx) {
      const m = messages[idx];
      if (!m || !m.text) return;
      sendQuickReply(m.text);
    }

    /* UX-3: an error as a card: what happened, how to fix it when the kind is known, and what can be done. */
    function errorCardHtml(m, idx, text) {
      const hints = {
        auth: 'The engine needs you to log in again: open Settings → Engines and sign in.',
        quota: 'The engine is out of quota: pick another engine, or wait until it renews.',
      };
      const hint = hints[m.errorKind] ? `<p class="text-[12px] text-on-surface-variant">${esc(LoroI18n.t(hints[m.errorKind]))}</p>` : '';
      const button = 'btn btn-sm btn-outline gap-1.5';
      return `<div data-avatar-align="notice" role="alert" class="flex max-w-full flex-col gap-2 rounded-xl bg-error-container/55 border border-error/45 px-3 py-2.5 text-on-error-container w-fit">
        <div class="flex items-start gap-2 text-xs"><span class="material-symbols-outlined text-[16px] text-error shrink-0" aria-hidden="true">warning</span><span class="min-w-0 break-words">${esc(text)}</span></div>
        ${hint}
        <div class="flex flex-wrap gap-2">
          <button type="button" onclick="retryAssistantMsg(${idx})" class="${button}"><span class="material-symbols-outlined text-[15px]" aria-hidden="true">refresh</span>${esc(LoroI18n.t('Try again'))}</button>
          <button type="button" onclick="copyErrorDetail(${idx}, this)" class="${button}"><span class="material-symbols-outlined text-[15px]" aria-hidden="true">content_copy</span><span>${esc(LoroI18n.t('Copy the detail'))}</span></button>
        </div></div>`;
    }

    function copyErrorDetail(idx, button) {
      const text = String(messages[idx]?.text || '').split('\n').pop().replace(/^⚠️\s*/, '').trim();
      if (!text) return;
      LoroSafe.copy(text).then((done) => {
      const label = button.querySelector('span:last-child');
      if (label) {
        label.textContent = LoroI18n.t(done ? 'Copied' : 'Could not copy');
        setTimeout(() => { label.textContent = LoroI18n.t('Copy the detail'); }, 1500);
      }
      });
    }

    function retryAssistantMsg(idx) {
      for (let i = idx - 1; i >= 0; i--) {
        if (messages[i] && messages[i].role === 'user' && messages[i].text) {
          sendQuickReply(messages[i].text);
          return;
        }
      }
    }

    async function retryAssistantWithModel(idx, modelId) {
      await updateSession({ model: modelId });
      retryAssistantMsg(idx);
    }

    function activityViewId(message) {
      const text = (message.text || '').trim();
      let hash = 0;
      for (let i = 0; i < text.length; i++) hash = (Math.imul(hash, 31) + text.charCodeAt(i)) | 0;
      return `${message.role}:${text.length}:${hash}`;
    }

    function readActivityViews() {
      try {
        const views = JSON.parse(getUiPreference(`activity_${activeEngine}_${activeConversationId}`, '{}'));
        return views && typeof views === 'object' && !Array.isArray(views) ? views : {};
      } catch (_) {
        return {};
      }
    }

    function saveActivityView(message) {
      if (!activeConversationId || message.streaming) return;
      const key = activityViewId(message);
      const views = readActivityViews();
      const openSteps = (message.steps || []).flatMap((step, index) => step.expanded ? [index] : []);
      const groups = message.openGroups || [];  // the timelines of the tools in parallel the user opened
      delete views[key];
      if (Boolean(message.stepsExpanded) !== activityExpandedByDefault() || openSteps.length
          || typeof message.teamOpen === 'boolean' || groups.length) {
        views[key] = { expanded: Boolean(message.stepsExpanded), openSteps };
        if (typeof message.teamOpen === 'boolean') views[key].team = message.teamOpen;  // the subagents card, as left
        if (groups.length) views[key].groups = groups;
      }
      const recent = Object.fromEntries(Object.entries(views).slice(-80));
      setUiPreference(`activity_${activeEngine}_${activeConversationId}`, JSON.stringify(recent));
    }

    const EDIT_TOOLS = new Set(['edit_file', 'write_file', 'replace_file_content', 'multi_replace_file_content',
      'write_to_file', 'edit', 'write', 'patch', 'apply_patch', 'create_file']);
    /** Paths the agent wrote in a turn (same rule as the app), leaving out temporary files. */
    function editedPathsOf(m) {
      const found = [];
      for (const step of m.steps || []) {
        const tool = String(step.toolName || '').toLowerCase();
        const title = String(step.label || '').toLowerCase();
        if (!EDIT_TOOLS.has(tool) && !/^(edit|escrib|crea|modif|parche)/.test(title)) continue;
        const raw = String(step.rawDetail || '').trim();
        const paths = step.paths?.length ? step.paths : (raw.includes('/') && !/\s/.test(raw) ? [raw] : []);
        for (const path of paths) if (path && !/^\/(var\/folders|tmp|private\/var)\//.test(path)) found.push(path);
      }
      return [...new Set(found)];
    }

    /** UX-19: what you might ask next, as chips under the last answer; a tap fills the box (it does not send). */
    function suggestedReplies(m) {
      if (LoroPresentation.get('suggested_replies') !== 'true') return [];
      if (!m || m.role !== 'assistant' || !m.text || (m.turnOutcome && m.turnOutcome !== 'done')) return [];
      if (editedPathsOf(m).length) return [LoroI18n.t('Run the tests'), LoroI18n.t('Review these changes for bugs')];
      if (m.text.length > 1500) return [LoroI18n.t('Summarize it in three lines')];
      return [];
    }
    function suggestedRepliesHtml(m) {
      const list = suggestedReplies(m);
      return list.length
        ? `<div class="flex flex-nowrap gap-1.5 pt-1 overflow-x-auto scrollable" data-suggested-replies>${list.map(text => `<button type="button" onclick="useSuggestedReply(${jsArg(text)})" class="btn btn-sm shrink-0 whitespace-nowrap text-on-surface-variant">${esc(text)}</button>`).join('')}</div>`
        : '';
    }
    function useSuggestedReply(text) {
      const field = document.getElementById('prompt-input');
      field.value = text;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.focus();
    }

    function toggleEditedFiles(idx) {
      if (!messages[idx]) return;
      messages[idx].filesExpanded = !messages[idx].filesExpanded;
      if (messages[idx].filesExpanded && !messages[idx].turnChanges) loadTurnChanges(idx);
      renderMessages(false);
    }

    /** UX-9: lines added and removed per file of a turn, and its diff, for the card under the answer.
     * Only the conversation's last turn with changes is known to the server, so older cards keep their plain list. */
    async function loadTurnChanges(idx) {
      const m = messages[idx];
      const last = messages.map((x, i) => (x.role === 'assistant' && editedPathsOf(x).length ? i : -1)).filter(i => i >= 0).pop();
      if (!m || last !== idx || !activeConversationId) return;
      const params = new URLSearchParams({ conversation_id: activeConversationId, source: 'session', session_scope: 'last' });
      if (activeWorkdir) params.set('workdir', activeWorkdir);
      if (myEngine()) params.set('engine', myEngine());
      try {
        const res = await apiFetch(`/diff?${params.toString()}`);
        const data = await res.json();
        if (!res.ok) return;
        m.turnChanges = { files: data.session_files || data.files || [], diff: String(data.session_diff || data.diff || '') };
        renderMessages(false);
      } catch { /* the plain list stays */ }
    }

    /** The part of a unified diff that belongs to one file (by its name at the end of a header). */
    function diffOfFile(diff, path) {
      const chunks = String(diff || '').split(/^(?=diff --git )/m);
      return chunks.find(chunk => {
        const head = chunk.split('\n', 1)[0];
        return head.endsWith(' b/' + path) || path.endsWith('/' + head.split(' b/').pop());
      }) || '';
    }

    function turnFileStat(m, path) {
      const found = (m.turnChanges?.files || []).find(f => f.path === path || path.endsWith('/' + (f.display_path || '')));
      return found && found.additions !== undefined ? found : null;
    }

    function toggleTurnDiff(idx, path) {
      const m = messages[idx];
      if (!m) return;
      m.openTurnDiffs = m.openTurnDiffs || {};
      m.openTurnDiffs[path] = !m.openTurnDiffs[path];
      renderMessages(false);
    }

    function turnDiffHtml(m, path) {
      const f = (m.turnChanges?.files || []).find(x => x.path === path || path.endsWith('/' + (x.display_path || '')));
      const text = diffOfFile(m.turnChanges?.diff, f?.display_path || path);
      if (!text) return `<div class="px-2 py-1 font-label text-[11px] text-on-surface-variant">${esc(LoroI18n.t('No changes to show'))}</div>`;
      const lines = text.split('\n').slice(0, 400).map(line => {
        const tone = line.startsWith('+') && !line.startsWith('+++') ? 'text-success'
          : line.startsWith('-') && !line.startsWith('---') ? 'text-error'
          : line.startsWith('@@') ? 'text-primary' : 'text-on-surface-variant';
        return `<span class="${tone}">${esc(line)}</span>`;
      }).join('\n');
      return `<pre class="mt-1 max-h-60 overflow-auto rounded bg-surface-container-high p-2 font-code text-[11px] leading-snug whitespace-pre">${lines}</pre>`;
    }

    function toggleSteps(idx) {
      if (!messages[idx]) return;
      messages[idx].stepsExpanded = !messages[idx].stepsExpanded;
      saveActivityView(messages[idx]);
      renderMessages(false);
    }

    /** A tool's row: spinner while it runs, green check when it finished, red mark when it failed. */
    // 68: how an executor's task ended, from the server's fixed code. A report from before 68 has no code and no chip.
    function taskStatusChip(s) {
      if (typeof s.taskStatus !== 'string') return '';
      const [tone, text] = s.taskStatus === 'done' ? ['badge-success', LoroI18n.t('Task done')]
        : s.taskStatus === 'done_with_problems' ? ['badge-warning', LoroI18n.t('Task done with problems')]
        : s.taskStatus === 'not_done' ? ['badge-error', LoroI18n.t('Task not done')]
        : ['badge-outline', LoroI18n.t('Status not reported')];
      return `<span class="badge badge-sm shrink-0 whitespace-nowrap ${tone}">${esc(text)}</span>`;
    }

    // A row with a status chip may not fit a phone: it wraps instead of pushing «View conversation» out of the card.
    function statusWrap(s) { return typeof s.taskStatus === 'string' ? ' flex-wrap' : ''; }

    function stepMark(m, s, sIdx) {
      const failed = s.phase === 'FAILED' || (s.exitCode != null && s.exitCode !== 0);
      const lastWork = (m.steps || []).findLastIndex(step => step.kind !== 'event');
      const running = !failed && m.streaming && sIdx === lastWork && s.phase !== 'COMPLETED';
      if (running) return `<span class="material-symbols-outlined text-[14px] text-primary animate-spin shrink-0" role="img" aria-label="${esc(LoroI18n.t('Working'))}">progress_activity</span>`;
      if (failed) return `<span class="material-symbols-outlined text-[14px] text-error shrink-0" role="img" aria-label="${esc(LoroI18n.t('Failed'))}">error</span>`;
      if (s.phase === 'DONE') return `<span class="material-symbols-outlined text-[14px] text-success shrink-0" role="img" aria-label="${esc(LoroI18n.t('Finished'))}">check_circle</span>`;
      return '';
    }

    /** What a tool was given or returned, labelled and copyable (the expanded card of a step). */
    const STEP_OUTPUT_SHOWN = 6000;
    /** UX-10: a huge output shows its first part and says how much is left; «Show all» fills in the rest. */
    function showFullStep(button, msgIdx, stepIdx, field) {
      const pre = button.closest('.step-block').querySelector('pre');
      pre.textContent = messages[msgIdx].steps[stepIdx][field];
      button.parentElement.remove();
    }
    function stepBlock(label, text, msgIdx, stepIdx, field, tone = 'text-on-surface', prose = false) {
      const cut = String(text).length > STEP_OUTPUT_SHOWN;
      const note = cut
        ? `<div class="flex items-center gap-2 px-1 pt-1 font-label text-[11px] text-on-surface-variant"><span>${esc(LoroI18n.t('Showing {} of {} characters').replace('{}', STEP_OUTPUT_SHOWN.toLocaleString()).replace('{}', String(text).length.toLocaleString()))}</span><button type="button" onclick="showFullStep(this, ${msgIdx}, ${stepIdx}, '${field}')" class="btn btn-ghost btn-sm text-primary">${esc(LoroI18n.t('Show all'))}</button></div>`
        : '';
      text = cut ? String(text).slice(0, STEP_OUTPUT_SHOWN) : text;
      const body = prose
        ? `<p class="step-block__prose">${esc(text)}</p>`
        : `<pre class="font-code text-[11px] ${tone} bg-surface-container-low border border-outline-variant rounded p-2 whitespace-pre-wrap break-all max-h-48 overflow-y-auto">${esc(text)}</pre>`;
      return `<div class="step-block${prose ? ' step-block--prose' : ''}"><div class="step-block__head"><span>${esc(label)}</span>
        <button type="button" class="btn btn-ghost btn-sm btn-square step-block__copy" onclick="copyPlain(messages[${msgIdx}].steps[${stepIdx}].${field})" aria-label="${esc(LoroI18n.t('Copy'))} ${esc(label)}" title="${esc(LoroI18n.t('Copy'))}">
          <span class="material-symbols-outlined" aria-hidden="true">content_copy</span></button></div>
        ${body}${note}</div>`;
    }

    /** The final review's inner steps, folded in one line («Final review · <engine>»): spinner while it works, the steps inside. */
    function reviewStepHtml(s, idx, sIdx) {
      const open = Boolean(s.expanded);
      const mark = s.running
        ? `<span class="material-symbols-outlined text-[14px] text-primary animate-spin shrink-0" role="img" aria-label="${esc(LoroI18n.t('Working'))}">progress_activity</span>`
        : '';
      const inner = open ? `<div class="px-2.5 pb-2 pt-1 space-y-1 border-t border-outline-variant/40">${(s.children || []).map(c => `<div class="flex items-center gap-2 min-w-0 text-[12px]" title="${esc(c.rawDetail || c.detail || c.label)}">
          <span class="font-label font-medium text-on-surface shrink-0">${esc(c.label)}</span>
          ${c.detail ? `<span class="font-code text-[11px] text-on-surface-variant truncate">${esc(c.detail)}</span>` : ''}
        </div>`).join('')}</div>` : '';
      return `<div class="rounded-lg bg-surface-container/30 border border-outline-variant/40" data-review-fold="${idx}:${sIdx}">
        <button type="button" onclick="toggleEventLine(${idx}, ${sIdx})" aria-expanded="${open}" class="btn btn-ghost btn-sm w-full flex items-center gap-2 text-left justify-start">
          <span class="material-symbols-outlined text-[15px] text-primary shrink-0" aria-hidden="true">rate_review</span>
          <span class="font-label text-[12px] font-medium text-on-surface min-w-0 flex-1 truncate">${esc(s.label)}</span>${mark}
          <span class="material-symbols-outlined text-[14px] text-on-surface-variant shrink-0 transition-transform ${open ? 'rotate-90' : ''}" aria-hidden="true">chevron_right</span>
        </button>${inner}</div>`;
    }

    const EVENT_TONE = { success: 'text-success', warning: 'text-warning', error: 'text-error' };
    /** CAP-11: the orchestrator's events, one short line each. A tap opens the full text and its files;
     * the chip opens the task (instruction, full report and the executor's conversation). */
    function eventLinesHtml(m, idx) {
      const rows = (m.steps || []).flatMap((s, sIdx) => s.kind === 'event' ? [[s, sIdx]] : []);
      if (!rows.length) return '';
      return `<div data-avatar-align="steps" class="flex flex-col gap-0.5" data-orch-events="${idx}">${rows.map(([s, sIdx]) => {
        const expandable = Boolean(String(s.rawDetail || '').trim()) || Boolean(s.paths?.length);
        const open = expandable && Boolean(s.expanded);
        const line = `<span class="material-symbols-outlined text-[15px] ${EVENT_TONE[s.tone] || 'text-primary'} shrink-0" aria-hidden="true">${esc(s.icon || 'bolt')}</span>
          <span class="min-w-0 flex-1 truncate font-label text-[12px] text-on-surface-variant">${esc(s.label)}${s.note ? `<span class="opacity-70"> · ${esc(s.note)}</span>` : ''}</span>
          ${expandable ? `<span class="material-symbols-outlined text-[14px] text-on-surface-variant shrink-0 transition-transform ${open ? 'rotate-90' : ''}" aria-hidden="true">chevron_right</span>` : ''}`;
        const head = expandable
          ? `<button type="button" onclick="toggleEventLine(${idx}, ${sIdx})" aria-expanded="${open}" class="btn btn-ghost btn-sm min-w-0 flex-1 flex items-center gap-2 text-left justify-start" title="${esc(s.label)}">${line}</button>`
          : `<div class="min-w-0 flex-1 flex items-center gap-2 px-1.5 py-1" title="${esc(s.label)}">${line}</div>`;
        const chip = s.delegationId
          ? `<button type="button" class="btn btn-sm shrink-0 inline-flex items-center gap-1 text-primary" data-chat-delegation="${esc(s.delegationId)}" aria-label="${esc(LoroI18n.t('View task'))}" title="${esc(LoroI18n.t('View task'))}"><span class="material-symbols-outlined text-[13px]" aria-hidden="true">assignment</span><span class="hidden sm:inline">${esc(LoroI18n.t('View task'))}</span></button>`
          : '';
        const body = open ? `<div class="ml-7 mb-1 space-y-1.5">
            ${String(s.rawDetail || '').trim() ? stepBlock(LoroI18n.t('Full text'), s.rawDetail, idx, sIdx, 'rawDetail', 'text-on-surface', true) : ''}
            ${(s.paths || []).map(path => `<div class="flex items-center gap-1">
              <span class="min-w-0 flex-1 truncate font-code text-[11px]" title="${esc(path)}">${esc(path)}</span>
              <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-file="${esc(path)}">${LoroI18n.t('Open')}</button>
              <button type="button" class="btn btn-ghost btn-sm text-primary" data-chat-diff="${esc(path)}">Diff</button>
            </div>`).join('')}
          </div>` : '';
        return `<div class="min-w-0"><div class="flex min-w-0 items-center gap-1">${head}${chip}</div>${body}</div>`;
      }).join('')}</div>`;
    }

    function toggleEventLine(msgIdx, stepIdx) {
      const step = messages[msgIdx]?.steps?.[stepIdx];
      if (!step) return;
      step.expanded = !step.expanded;
      saveActivityView(messages[msgIdx]);
      renderMessages(false);
    }

    function toggleStepDetail(msgIdx, stepIdx) {
      const m = messages[msgIdx];
      if (!m || !m.steps || !m.steps[stepIdx]) return;
      m.steps[stepIdx].expanded = !(m.steps[stepIdx].expanded ?? activityExpandedByDefault());
      saveActivityView(m);
      renderMessages(false);
    }

    /* WEB-09: an attached image that is gone from the server. A capture listener replaces the inline `onerror`, whose
       escaped text lived inside a JS string inside an HTML attribute (one apostrophe in a translation broke it). */
    document.getElementById('messages')?.addEventListener('error', (event) => {
      const img = event.target;
      if (!(img instanceof HTMLImageElement) || !img.hasAttribute('data-att-img') || img.parentElement?.dataset.unavailable) return;
      const box = img.parentElement;
      img.style.display = 'none';
      box.dataset.unavailable = '1';
      box.title = LoroI18n.t('This image is no longer on the server');
      const note = document.createElement('span');
      note.className = 'w-20 h-20 flex flex-col items-center justify-center gap-1 px-1 text-center text-on-surface-variant';
      const icon = document.createElement('span');
      icon.className = 'material-symbols-outlined text-[20px]';
      icon.setAttribute('aria-hidden', 'true');
      icon.textContent = 'broken_image';
      const label = document.createElement('span');
      label.className = 'font-label text-[10px] leading-tight';
      label.textContent = LoroI18n.t('Not available');
      note.append(icon, label);
      box.append(note);
    }, true);

