// chat.html, part 07: The message queue, interrupting, buttons state, images and the step markup.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // CONV-15: an interrupted-and-sent prompt waits for the server to confirm the stop (the `cancelled` event),
    // not for a fixed delay. If no confirmation comes, it is sent after a short cap.
    let pendingAfterCancel = null;
    function sendQueuedNow(item) {
      if (belongsToActiveChat(item) && !isSwitchingEngine && !isStreaming && transportReady()) {
        executePrompt(item.prompt, item.atts);
      } else {
        queuedPrompts.unshift(item);
        renderQueue();
      }
    }

    /** A waiting message that belongs to another conversation: go there, where it can be sent. */
    function openQueuedChat(id) {
      const local = queuedPrompts.find(item => item.id === id);
      const chat = local ? { engine: local.engine, conversation: local.conversation } : (() => {
        const item = serverQueue.items.find(entry => entry.id === id);
        return item ? { engine: item.engine, conversation: item.conversation_id } : null;
      })();
      if (chat?.conversation) openSearchResult(chat.conversation, chat.engine);
    }

    /** C-32: «Send now» on a message for the orchestration on screen stops it halfway. Asked first; the message
     * stays in the queue until the user decides. */
    async function confirmStopOrchestration() {
      const choice = await LoroDialog.choose({
        title: LoroI18n.t('This will stop the orchestration'),
        options: [{ value: 'stop', label: LoroI18n.t('Stop and send'), primary: true }],
      });
      return choice === 'stop';
    }

    async function interruptAndSend(id) {
      const local = queuedPrompts.find(item => item.id === id);
      if (!local) { sendServerQueuedNow(id); return; }
      if (!belongsToActiveChat(local)) return;
      if (local.orch && isStreaming && !await confirmStopOrchestration()) return;
      const index = queuedPrompts.findIndex(item => item.id === id);  // it may have left while the user decided
      if (index < 0 || !belongsToActiveChat(queuedPrompts[index])) return;
      const item = queuedPrompts.splice(index, 1)[0];
      renderQueue();
      queuePaused = false;
      if (!isStreaming) { sendQueuedNow(item); return; }
      if (await cancelChat(() => { pendingAfterCancel = item; }) === false) {  // «Keep waiting», or it could not stop
        queuedPrompts.splice(index, 0, item);  // the message goes back where it was
        renderQueue();
        if (!isStreaming) flushQueue();
        return;
      }
      setTimeout(() => {
        if (pendingAfterCancel === item) {
          pendingAfterCancel = null;
          sendQueuedNow(item);
        }
      }, 4000);
    }

    /* The agent already answered and the turn only waits for commands it left in the background: its «waiting» step is
       still open. Stopping then ends those commands, so it is asked first. */
    function waitingForBackgroundWork() {
      const steps = messages[messages.length - 1]?.steps || [];
      return isStreaming && steps.some(step => step.toolName === 'wait_background_subagents' && !step.endedMs);
    }

    /** False when nothing was stopped. `onStop` runs just before asking the server to stop. */
    async function cancelChat(onStop = () => {}) {
      if (LoroOrch.isActive()) { onStop(); LoroOrch.cancel(); return; }
      const turn = liveTurnEpoch;
      if (waitingForBackgroundWork() && !(await LoroDialog.confirm({
        title: LoroI18n.t('Stop the commands'),
        message: LoroI18n.t('The agent already answered. Stopping now ends its background commands.'),
        ok: LoroI18n.t('Stop the commands'), cancel: LoroI18n.t('Keep waiting'), danger: true,
      }))) return false;
      if (!isStreaming || turn !== liveTurnEpoch) return false;  // it ended while the dialog was open: the next one is not this
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        window.LoroToast?.show({ icon: 'cloud_off', message: LoroI18n.t('Without connection it cannot be stopped. Try again when it comes back.') });
        return false;
      }
      onStop();
      ws.send(JSON.stringify({ type: 'cancel', conversation_id: activeConversationId, workdir: activeWorkdir }));
      return true;
    }

    function toggleQueueFold() {
      const stored = localStorage.getItem('loro_queue_folded');
      const folded = stored === null ? LoroPresentation.get('queue_start_folded') === 'true' : stored !== '0';
      localStorage.setItem('loro_queue_folded', folded ? '0' : '1');  // the owner's choice wins over the default
      renderQueue();
    }

    // Which chat the queue was drawn for: «here» or «in another conversation» depends on it.
    let queueDrawnFor = '';
    const queueChatKey = () => `${activeEngine}|${activeWorkdir}|${activeConversationId || ''}`;

    /* UX-12: why a waiting message waits, from the server's code; empty when it is about to go out. «own_turn» and «behind»
       say what the queue already shows, so they say nothing. */
    function queueWaitText(code, paused) {
      if (paused) return LoroI18n.t('Held back by you');
      const texts = {
        orchestration: 'Waits for the orchestration to finish',
        other_conversation: 'Waits for another conversation working in this project',
        maintenance: 'Waits for a maintenance task to finish',
        background_work: 'Waits for background commands to finish',
        held: 'Held back until you go on',
        stopped: 'The queue is stopped: go on to send',
        quota: 'Out of quota: it goes on by itself when it renews',
        restart: 'Paused since the server restarted',
      };
      return texts[code] ? LoroI18n.t(texts[code]) : '';
    }

    function renderQueue() {
      const bar = document.getElementById('queue-bar');
      queueDrawnFor = queueChatKey();
      try { localStorage.setItem(QUEUE_KEY, JSON.stringify(queuedPrompts)); } catch (_) {}
      const runningNote = localCommand
        ? `<div class="flex items-center justify-between gap-2">
            <span class="font-body text-[12.5px] text-on-surface-variant">${esc(LoroI18n.t('Running'))} ${esc(localCommand)}…</span>
            <button type="button" onclick="apiFetch('/commands/cancel', { method: 'POST' })" class="${LoroDialog.ui.secondary}">${LoroI18n.t('Cancel')}</button></div>`
        : '';
      const waiting = [
        ...serverQueue.items.map(item => ({ id: item.id, prompt: item.prompt, paused: Boolean(item.paused), why: queueWaitText(item.waiting_for, item.paused), here: belongsToActiveChat(queuedChat(item)), chat: queuedChat(item) })),
        ...queuedPrompts.map(item => ({ id: item.id, prompt: item.prompt, paused: Boolean(item.paused), here: belongsToActiveChat(item), chat: { engine: item.engine, project: item.project, conversation: item.conversation } })),
      ];
      if (!waiting.length && !localCommand) {
        bar.classList.add('hidden');
        bar.classList.remove('flex');
        bar.innerHTML = '';
        return;
      }
      bar.classList.remove('hidden');
      bar.classList.add('flex');
      const paused = (serverQueue.items.length && serverQueue.paused) || queuePaused || queuedPrompts.some(item => item.held);
      const pausedNote = paused
        ? `<div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-body text-[12.5px] text-on-surface-variant">${serverQueue.paused === 'quota' ? LoroI18n.t('Out of quota: it resumes by itself when the engine has some again.') : LoroI18n.t('Paused. Nothing is sent until you resume it.')}</span>
            <span class="flex gap-2 shrink-0">
              <button type="button" onclick="resumeQueue()" class="${LoroDialog.ui.primary}">${LoroI18n.t('Follow')}</button>
              <button type="button" onclick="clearQueue()" class="${LoroDialog.ui.secondary}">${LoroI18n.t('Clear')}</button>
            </span></div>`
        : '';
      const stored = localStorage.getItem('loro_queue_folded');
      const folded = stored === null ? LoroPresentation.get('queue_start_folded') === 'true' : stored !== '0';
      const head = `<button type="button" onclick="toggleQueueFold()" aria-expanded="${!folded}" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap justify-start flex w-full items-center gap-1 text-primary">
        <span>${LoroI18n.t('Queued')} (${waiting.length})</span>
        <span class="material-symbols-outlined text-[16px] transition-transform ${folded ? '' : 'rotate-90'}" aria-hidden="true">chevron_right</span></button>`;
      bar.innerHTML = runningNote + (waiting.length ? pausedNote + head : '') +
        (folded ? [] : waiting).map(q => {
          const button = (icon, label, action, extra = '') => `<button type="button" onclick="${action}" aria-label="${esc(label)}" title="${esc(label)}" ${extra} class="lo-queue-btn btn btn-ghost btn-sm btn-square"><span class="material-symbols-outlined" aria-hidden="true">${icon}</span></button>`;
          return `
          <div class="flex items-center gap-1.5 ${q.paused ? 'opacity-60' : ''}">
            <span class="min-w-0 flex-1"><span class="block truncate text-on-surface">${esc(q.prompt)}</span>${q.why ? `<span class="block truncate text-[11px] text-on-surface-variant">${esc(q.why)}</span>` : ''}${q.here || !q.chat.conversation ? '' : `<span class="block truncate text-[11px] text-on-surface-variant">${esc(LoroI18n.t('In'))} ${esc(conversationsList.find(c => c.id === q.chat.conversation)?.title || LoroI18n.t('another conversation'))}</span>`}</span>
            ${q.here
              ? button('arrow_forward', LoroI18n.t('Send now'), `interruptAndSend(${jsArg(q.id)})`)
              : (q.chat.conversation
                ? button('forum', LoroI18n.t('Go to its conversation'), `openQueuedChat(${jsArg(q.id)})`)
                : button('arrow_forward', LoroI18n.t('Send now'), `interruptAndSend(${jsArg(q.id)})`, `disabled title="${esc(LoroI18n.t('Pending in another chat'))}"`))}
            ${button('edit', LoroI18n.t('Edit'), `editQueued(${jsArg(q.id)})`)}
            ${button(q.paused ? 'play_arrow' : 'pause', LoroI18n.t(q.paused ? 'Resume' : 'Pause'), `toggleQueuedPause(${jsArg(q.id)})`)}
            ${button('close', LoroI18n.t('Remove'), `removeQueued(${jsArg(q.id)})`)}
          </div>`;
        }).join('');
    }

    function updateButtons() {
      const stopBtn = document.getElementById('stop-btn');
      const sendBtn = document.getElementById('send-btn');
      sendBtn.disabled = isSwitchingEngine;
      if (isStreaming) {
        stopBtn.classList.remove('hidden');
        stopBtn.classList.add('inline-flex');
        sendBtn.classList.add('hidden');
      } else {
        stopBtn.classList.add('hidden');
        stopBtn.classList.remove('inline-flex');
        sendBtn.classList.remove('hidden');
      }
    }

    function isImageAtt(a) {
      if (a.is_image || a.previewUrl) return true;
      const name = (a.filename || a.id || '').toLowerCase();
      return /\.(jpg|jpeg|png|webp|gif)$/.test(name);
    }

    function getAttUrl(a) {
      if (a.previewUrl) return a.previewUrl;
      if (a.url) return a.url;
      return `/files/${encodeURIComponent(a.id)}`;
    }

    function isImagePath(path) {
      return /^[^\n]+\.(png|jpe?g|gif|webp|bmp)$/i.test(String(path || '').trim());
    }

    // An image on the server named by a step or the explorer, in the full-screen viewer.
    function openServerImage(path) {
      const query = new URLSearchParams({ path: String(path).trim(), project: activeWorkdir || '' });
      openImageLightbox(`/fs/image?${query}`, String(path).trim().split('/').pop());
    }

    function openImageLightbox(url, filename) {
      document.getElementById('image-dialog-title').textContent = filename || LoroI18n.t('Image');
      document.getElementById('image-dialog-img').src = url;
      document.getElementById('image-dialog').showModal();
    }

    /** A file path alone: no spaces and a slash. Shown with its beginning cut, never its file name. */
    const isPathText = (text) => /^\S*\/\S+$/.test(String(text || '').trim());
    const pathStartSpan = (text, extra = '') => `<span class="path-start min-w-0 ${extra}" title="${esc(text)}"><bdi>${esc(String(text).trim())}</bdi></span>`;
    /** «Editing /a/b/file.js»: the words stay, the path loses its beginning when it does not fit. */
    function statusMarkup(text) {
      const found = /^(.*\s)(\S*\/\S+)$/.exec(String(text || ''));
      if (!found) return `<span class="block truncate">${esc(text)}</span>`;
      return `<span class="flex min-w-0 items-baseline"><span class="shrink-0 whitespace-pre">${esc(found[1])}</span>${pathStartSpan(found[2], 'flex-1')}</span>`;
    }

    const renderedMessages = new WeakMap();

    // The row whose button is being pressed waits for the release before it is drawn again.
    let pressedChatRow = null;
    document.addEventListener('pointerdown', (event) => { pressedChatRow = event.target.closest?.('button, a, summary')?.closest('#messages > *') || null; });
    ['pointerup', 'pointercancel'].forEach(kind => document.addEventListener(kind, () => {
      if (!pressedChatRow) return;
      setTimeout(() => { pressedChatRow = null; if (isStreaming || renderMissed) { renderMissed = false; renderMessages(false); } }, 0);
    }));
    let renderMissed = false;

    /** One row per message: only the rows whose markup changed are replaced. While a message streams, its
     *  content is swapped and its avatar stays, so the parrot's animation never restarts (C-73). */
    function updateChatNodes(container, markup, items) {
      for (let index = 0; index < markup.length; index++) {
        const row = container.children[index];
        const previous = renderedMessages.get(row);
        const message = items[index];
        if (previous?.markup === markup[index] && previous.message === message) continue;
        const template = document.createElement('template');
        template.innerHTML = markup[index];
        const next = template.content.firstElementChild;
        if (previous?.message === message && row.lastElementChild.matches('.lo-assistant-content')) {
          if (row === pressedChatRow) { renderMissed = true; continue; }  // replaced between press and release, the button would lose the click
          // Keep the avatar in the document so incoming text never restarts its animation.
          const old = row.lastElementChild;
          const focusable = 'button, a[href], summary, input, [tabindex]';
          const focused = old.contains(document.activeElement) ? [...old.querySelectorAll(focusable)].indexOf(document.activeElement) : -1;
          old.replaceWith(next.lastElementChild);
          if (focused >= 0 && !old.contains(document.activeElement)) [...row.lastElementChild.querySelectorAll(focusable)][focused]?.focus({ preventScroll: true });
          renderedMessages.set(row, { message, markup: markup[index] });
        } else {
          if (row) row.replaceWith(next);
          else container.append(next);
          renderedMessages.set(next, { message, markup: markup[index] });
        }
      }
      while (container.children.length > markup.length) container.lastElementChild.remove();
    }

    /* A quoted message waits over the composer and goes before the text as «> » lines; it is not mixed into the field. */
    let quotedMessage = '';

    function quotedPrompt(quote, text) {
      return quote.split('\n').map(line => `> ${line}`.trimEnd()).join('\n') + '\n\n' + text;
    }

    function clearQuote() {
      quotedMessage = '';
      renderQuote();
    }

    function renderQuote() {
      const bar = document.getElementById('quote-bar');
      if (!bar) return;
      bar.classList.toggle('hidden', !quotedMessage);
      bar.classList.toggle('flex', Boolean(quotedMessage));
      bar.innerHTML = quotedMessage
        ? `<span class="self-stretch w-[3px] rounded-full bg-primary/60 shrink-0" aria-hidden="true"></span>
        <span class="min-w-0 flex-1 text-on-surface-variant line-clamp-2 whitespace-pre-wrap break-words">${esc(quotedMessage)}</span>
        <button type="button" onclick="clearQuote()" aria-label="${esc(LoroI18n.t('Remove the quote'))}" title="${esc(LoroI18n.t('Remove the quote'))}" class="btn btn-ghost btn-sm btn-square inline-flex items-center justify-center shrink-0 text-on-surface-variant"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">close</span></button>`
        : '';
    }

    function quoteReply(index) {
      const message = messages[index];
      if (!message?.text) return;
      quotedMessage = message.text.trim().slice(0, 3000);
      renderQuote();
      document.getElementById('prompt-input').focus();
    }

    /* UX-13: select words of a message and a «Quote» button appears beside them; it quotes just that snippet. */
    const quoteSelectionButton = document.createElement('button');
    quoteSelectionButton.type = 'button';
    quoteSelectionButton.hidden = true;
    quoteSelectionButton.className = 'lo-quote-pop fixed z-50 inline-flex items-center gap-1 rounded-btn bg-primary px-3 py-1 font-label text-[12px] text-on-primary shadow-lg';
    quoteSelectionButton.innerHTML = `<span class="material-symbols-outlined text-[14px]" aria-hidden="true">format_quote</span><span>${LoroSafe.esc(LoroI18n.t('Quote'))}</span>`;
    document.body.appendChild(quoteSelectionButton);
    let selectedSnippet = '';

    function selectedMessageText() {
      const selection = window.getSelection();
      if (!selection || selection.isCollapsed || !selection.rangeCount) return null;
      const box = document.getElementById('messages');
      const range = selection.getRangeAt(0);
      if (!box.contains(range.commonAncestorContainer)) return null;
      const text = selection.toString().trim();
      return text ? { text, rect: range.getBoundingClientRect() } : null;
    }

    function syncQuoteSelection() {
      const found = selectedMessageText();
      quoteSelectionButton.hidden = !found;
      if (!found) return;
      selectedSnippet = found.text.slice(0, 3000);
      quoteSelectionButton.style.top = `${Math.max(8, found.rect.top - 38)}px`;
      quoteSelectionButton.style.left = `${Math.max(8, Math.min(found.rect.left, window.innerWidth - 100))}px`;
    }

    quoteSelectionButton.addEventListener('mousedown', event => event.preventDefault());  // keep the selection until it is read
    quoteSelectionButton.addEventListener('click', () => {
      quotedMessage = selectedSnippet;
      quoteSelectionButton.hidden = true;
      window.getSelection()?.removeAllRanges();
      renderQuote();
      document.getElementById('prompt-input').focus();
    });
    for (const name of ['mouseup', 'keyup', 'touchend']) {
      document.getElementById('messages').addEventListener(name, () => setTimeout(syncQuoteSelection, 0));
    }
    document.addEventListener('mousedown', event => {
      if (event.target !== quoteSelectionButton && !quoteSelectionButton.contains(event.target)) quoteSelectionButton.hidden = true;
    });

    function appendPromptContext(text) {
      const field = document.getElementById('prompt-input');
      field.value = [field.value, text].filter(Boolean).join('\n\n');
      saveDraftForConversation(activeConversationId);
      field.focus();
    }

    // CAP-22: buttons drawn from a `loro-actions` block. Nothing runs by itself: each needs this click.
    // open_file uses data-chat-file (handled below); a prompt only fills the box and never sends.
    document.getElementById('messages').addEventListener('click', event => {
      const button = event.target.closest('[data-rich-command], [data-rich-prompt]');
      if (!button) return;
      const command = button.dataset.richCommand;
      if (command && window.LoroRich?.COMMANDS.includes(command)) runLocalSlashCommand(command);
      else if (button.dataset.richPrompt) appendPromptContext(button.dataset.richPrompt);
    });

    document.getElementById('messages').addEventListener('click', event => {
      const task = event.target.closest('[data-chat-delegation]');
      if (task) { LoroOrchLive.openTask(task.dataset.chatDelegation); return; }  // C-62: its card in Worktree
      const trigger = event.target.closest('[data-chat-file], [data-chat-diff], [data-chat-output]');
      if (!trigger) return;
      if (trigger.dataset.chatDiff) toggleRightPanel(true, 'diff', trigger.dataset.chatDiff);
      const file = trigger.dataset.chatFile;
      if (file) isImagePath(file) ? openServerImage(file) : LoroWorkspace.openReference(file);
      if (trigger.dataset.chatOutput) {
        const [message, step] = trigger.dataset.chatOutput.split(':').map(Number);
        const output = messages[message]?.steps?.[step]?.output;
        if (output) appendPromptContext(output.slice(-8000));
      }
    });
    document.getElementById('messages').addEventListener('toggle', event => {
      if (!event.target.dataset.activityRow) return;
      const [message, step] = event.target.dataset.activityRow.split(':').map(Number);
      const turn = messages[message];
      const item = turn?.steps?.[step];
      if (item && Boolean(item.expanded) !== event.target.open) {
        item.expanded = event.target.open;
        saveActivityView(turn);
      }
    }, true);

    // «Branch from here»: a new conversation that gets what was said up to this message as a file.
    async function branchFrom(idx) {
      const history = messages.slice(0, idx + 1).filter(m => m.text).map(m => ({ role: m.role, text: m.text }));
      if (!history.length) return false;
      const response = await apiFetch('/conversations/branch', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ messages: history }),
      });
      const file = await response.json();
      if (!response.ok) {
        await LoroDialog.alert({ title: file.detail || LoroI18n.t('Could not complete') });
        return false;
      }
      await newConversation();
      if (activeConversationId) return false;
      pendingAttachments.push({ ...file, previewUrl: null });
      renderAttachments();
      document.getElementById('prompt-input').focus();
      return true;
    }

    // Engines say «completed» or «done» for a finished step.
    function stepState(step) {
      const status = (step.status || 'pending').toLowerCase();
      return status === 'completed' ? 'done' : status;
    }

    // The plan of the work in hand, kept above the composer while it has steps left.
    /** MOV-05: what the agent is doing, for how long, and what it is waiting for, right above the input. */
    let runBarKey = '';
    function renderRunBar() {
      renderReplyTo();
      const bar = document.getElementById('run-bar');
      const idx = messages.length - 1;
      const m = messages[idx];
      const assistant = !!m && m.role === 'assistant';
      const waiting = assistant && m.permissionRequest && (m.permissionRequest.resolved === null || m.permissionRequest.resolved === undefined) ? m.permissionRequest : null;
      const asking = assistant && !m.streaming && !waiting && m.questions?.length ? m.questions : null;
      const key = waiting ? `permission:${waiting.request_id}:${waiting.sending ? 1 : 0}:${(m.permissionQueue || []).length}` : asking ? `question:${idx}:${asking.length}:${JSON.stringify(questionPicks.get(m) || {})}` : '';
      if (key === runBarKey) return;
      runBarKey = key;
      if (!key) {
        bar.classList.add('hidden');
        bar.classList.remove('flex');
        bar.innerHTML = '';
        return;
      }
      bar.classList.remove('hidden');
      bar.classList.add('flex');
      bar.classList.toggle('flex-wrap', Boolean(waiting || asking));
      // A question with long options must not take the whole screen: the bar scrolls inside a bounded height.
      bar.style.maxHeight = asking ? '40dvh' : '';
      bar.style.overflowY = asking ? 'auto' : '';
      if (waiting) {
        bar.innerHTML = `<span class="material-symbols-outlined text-[18px] text-warning shrink-0" aria-hidden="true">shield</span>
          <span class="min-w-0 flex-1">${permissionAskerLine(waiting, m.permissionQueue)}<span class="block font-label text-[13px] font-semibold text-on-surface">${esc(waiting.title || LoroI18n.t('Confirm action'))}</span>
            ${waiting.detail ? `<span class="block truncate font-code text-[11px] text-on-surface-variant" title="${esc(waiting.detail)}">${esc(String(waiting.detail).split('\n')[0])}</span>` : ''}</span>
          <span class="flex shrink-0 flex-wrap gap-2">
            ${permissionButtons(idx, waiting)}
          </span>
          ${permissionExtraHtml(idx, waiting)}`;
      } else if (asking) {
        // One plain question: an option is the answer. Several, or one that takes several options: pick, then send all.
        const together = asking.length > 1 || asking.some(q => q.is_multi_select);
        const picks = questionPicks.get(m) || {};
        bar.innerHTML = asking.map((q, qi) => `<div class="flex w-full flex-col gap-1.5" role="group" aria-label="${esc(q.question)}">
            <span class="inline-flex items-center gap-2 font-label text-[13px] font-semibold text-on-surface"><span class="material-symbols-outlined shrink-0 text-[18px] text-primary" aria-hidden="true">help</span>${esc(q.question)}${q.is_multi_select ? `<span class="font-normal text-on-surface-variant">· ${esc(LoroI18n.t('choose one or more'))}</span>` : ''}</span>
            <span class="flex flex-wrap gap-1.5">${(q.options || []).map((opt, oi) => {
              const on = (picks[qi] || []).includes(opt);
              const click = together ? `pickQuestionOption(${qi}, ${oi})` : `sendQuickReply(${jsArg(opt)})`;
              // C-44: the option the agent recommends carries a mark (and says so to screen readers).
              const best = q.recommended && q.recommended === opt
                ? `<span class="inline-flex items-center gap-0.5 font-label text-[11px] font-semibold text-primary"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">star</span>${esc(LoroI18n.t('Recommended'))}</span>` : '';
              return `<button type="button" onclick="${click}" ${together ? `aria-pressed="${on}"` : ''} ${best ? 'data-recommended="true"' : ''} class="btn btn-sm h-auto min-h-8 max-w-full gap-1.5 whitespace-normal text-left ${on ? 'btn-secondary' : best ? 'btn-outline btn-primary' : 'btn-outline'}"><span class="min-w-0 break-words">${on ? '✓ ' : ''}${esc(opt)}</span>${best}</button>`;
            }).join('')}${q.allow_free_text ? `<button type="button" onclick="replyToQuestion(${qi})" data-write-answer class="btn btn-outline btn-sm inline-flex items-center gap-1 text-on-surface-variant"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">edit</span><span>${esc(LoroI18n.t('Write your answer'))}</span></button>` : ''}</span></div>`).join('')
          + (together ? `<span class="flex w-full justify-end"><button type="button" onclick="sendQuestionAnswers()" ${Object.values(picks).some(list => list.length) ? '' : 'disabled'} class="btn btn-sm btn-primary">${esc(LoroI18n.t('Send answers'))}</button></span>` : '');
      }
    }

    /** 72: «The Codex executor asks for permission» over an executor's card, and how many more wait behind it. */
    function permissionAskerLine(pr, queue) {
      const more = (queue || []).length;
      if (!pr || (!pr.asker && !more)) return '';
      const name = pr.asker ? ((enginesList.find(e => e.id === pr.asker) || {}).name || pr.asker) : '';
      const parts = [name ? LoroI18n.t(`The ${name} executor asks for permission`) : '',
        more ? LoroI18n.t(`${more} more waiting`) : ''].filter(Boolean);
      return `<span class="block font-label text-[11.5px] text-on-surface-variant">${esc(parts.join(' · '))}</span>`;
    }

    /** Approve and Reject; while the answer travels both wait, with a spinner, until the server confirms it. */
    function permissionButtons(idx, pr) {
      const off = pr.sending ? ' disabled aria-disabled="true"' : '';
      const ghost = 'btn btn-sm btn-outline';
      const hasMore = Boolean(pr.reason || (pr.paths || []).length || (pr.full && pr.full !== pr.detail));
      return `<button type="button" onclick="respondPermission(${idx}, true, '', ${jsArg(pr.request_id || '')})"${off} class="btn btn-primary btn-sm text-on-primary">${esc(LoroI18n.t('Approve'))}</button>
        <button type="button" onclick="respondPermission(${idx}, false, '', ${jsArg(pr.request_id || '')})"${off} class="${ghost}">${esc(LoroI18n.t('Reject'))}</button>
        ${pr.canExplain ? `<button type="button" onclick="togglePermissionNote(${idx})"${off} aria-expanded="${Boolean(pr.noting)}" class="${ghost}">${esc(LoroI18n.t('Reject and say what to do'))}</button>` : ''}
        ${hasMore ? `<button type="button" onclick="togglePermissionDetails(${idx})" aria-expanded="${Boolean(pr.showDetails)}" class="btn btn-ghost btn-sm text-primary">${esc(LoroI18n.t(pr.showDetails ? 'Hide details' : 'Details'))}</button>` : ''}
        ${pr.sending ? `<span class="material-symbols-outlined text-[18px] text-on-surface-variant animate-spin" role="status" aria-label="${esc(LoroI18n.t('Sending the answer…'))}">progress_activity</span>` : ''}`;
    }

    /* UX-1: the details (why, paths, the whole command) and the box to reject with a note, under the buttons. */
    function permissionExtraHtml(idx, pr) {
      const details = pr.showDetails ? `<div class="flex flex-col gap-1.5 text-[12px] text-on-surface-variant">
          ${pr.reason ? `<p><span class="font-semibold text-on-surface">${esc(LoroI18n.t('Why'))}:</span> ${esc(pr.reason)}</p>` : ''}
          ${(pr.paths || []).length ? `<p><span class="font-semibold text-on-surface">${esc(LoroI18n.t('Paths'))}:</span> <span class="font-code text-[11px]">${pr.paths.map(esc).join(', ')}</span></p>` : ''}
          ${pr.full ? `<pre class="font-code text-[11px] bg-surface-container-low rounded-lg p-2 max-h-48 overflow-auto whitespace-pre-wrap break-words">${esc(pr.full)}</pre>` : ''}
        </div>` : '';
      const note = pr.noting ? `<div class="flex flex-col gap-1.5">
          <textarea id="perm-note-${idx}" rows="2" maxlength="1000" oninput="messages[${idx}].permissionRequest.note = this.value" placeholder="${esc(LoroI18n.t('Tell it what to do instead'))}" aria-label="${esc(LoroI18n.t('Tell it what to do instead'))}" class="textarea textarea-bordered w-full">${esc(pr.note || '')}</textarea>
          <span class="flex justify-end gap-2">
            <button type="button" onclick="togglePermissionNote(${idx})" class="btn btn-outline btn-sm text-on-surface-variant">${esc(LoroI18n.t('Cancel'))}</button>
            <button type="button" onclick="sendPermissionNote(${idx})" class="btn btn-primary btn-sm text-on-primary">${esc(LoroI18n.t('Reject and send'))}</button>
          </span></div>` : '';
      return details || note ? `<div class="flex w-full flex-col gap-2">${details}${note}</div>` : '';
    }

    function togglePermissionDetails(idx) {
      const pr = messages[idx]?.permissionRequest;
      if (!pr) return;
      pr.showDetails = !pr.showDetails;
      renderMessages(false);
    }

    function togglePermissionNote(idx) {
      const pr = messages[idx]?.permissionRequest;
      if (!pr) return;
      pr.noting = !pr.noting;
      renderMessages(false);
      if (pr.noting) document.getElementById(`perm-note-${idx}`)?.focus();
    }

    function sendPermissionNote(idx) {
      const pr = messages[idx]?.permissionRequest;
      if (pr) respondPermission(idx, false, String(pr.note || '').trim(), pr.request_id || '');
    }

    function renderPlanBar() {
      const bar = document.getElementById('plan-bar');
      const message = [...messages].reverse().find(m => m.role === 'assistant' && m.checklist?.length);
      const steps = message?.checklist || [];
      const done = steps.filter(step => stepState(step) === 'done').length;
      if (!steps.length || (done === steps.length && !message.streaming)) {
        bar.classList.add('hidden');
        bar.classList.remove('flex');
        return;
      }
      const open = getUiPreference('plan_open', 'false') === 'true';
      const current = steps.find(step => stepState(step) === 'in_progress') || steps.find(step => stepState(step) !== 'done');
      const row = (step) => {
        const state = stepState(step);
        const icon = { done: 'check_circle', in_progress: 'pending', failed: 'error' }[state] || 'radio_button_unchecked';
        return `<div class="flex items-center gap-2 ${state === 'done' ? 'text-on-surface-variant line-through' : 'text-on-surface'}">
          <span class="material-symbols-outlined text-[15px] shrink-0 ${state === 'in_progress' ? 'text-primary animate-pulse' : ''}" aria-hidden="true">${icon}</span><span class="truncate">${esc(step.title)}</span></div>`;
      };
      bar.classList.remove('hidden');
      bar.classList.add('flex');
      bar.innerHTML = `<button type="button" data-plan-toggle aria-expanded="${open}" class="btn btn-ghost btn-sm flex items-center gap-2 text-left justify-start">
          <span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">checklist</span>
          <span class="font-semibold text-primary shrink-0">${esc(LoroI18n.t('Steps'))} ${done}/${steps.length}</span>
          <span class="min-w-0 flex-1 truncate text-on-surface-variant">${open ? '' : esc(current?.title || '')}</span>
          <span class="material-symbols-outlined text-[16px]" aria-hidden="true">${open ? 'expand_more' : 'chevron_right'}</span>
        </button>${open ? `<div class="flex flex-col gap-1 max-h-40 overflow-y-auto">${steps.map(row).join('')}</div>` : ''}`;
      bar.querySelector('[data-plan-toggle]').onclick = () => { setUiPreference('plan_open', !open); renderPlanBar(); };
    }

    function messageAction(icon, label, action, accent = false) {
      return `<button type="button" class="btn btn-ghost btn-sm btn-square${accent ? ' text-primary' : ''}" onclick="${action}"
        title="${label}" aria-label="${label}"><span class="material-symbols-outlined" aria-hidden="true">${icon}</span></button>`;
    }
