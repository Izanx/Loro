// chat.html, part 11: Review comments, approving or discarding session changes, and Git actions.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // COD-01 «Comentarios de revisión»: comments on lines of a diff, sent together to the agent.
    let reviewComments = [];
    let reviewScope = '';
    function reviewScopeNow() { return `${activeWorkdir || ''}::${activeConversationId || ''}`; }
    function dropForeignReview() {
      if (reviewScope !== reviewScopeNow()) { reviewComments = []; reviewScope = reviewScopeNow(); }
    }
    async function onReviewLineClick(event) {
      const line = event.target.closest('[data-review-line]');
      if (!line) return;
      const file = line.dataset.reviewFile;
      const number = Number(line.dataset.reviewLine);
      const comment = await LoroDialog.ask({
        title: LoroI18n.t(`Comment on ${file.split('/').pop() || LoroI18n.t('the file')}, line ${number}`),
        label: LoroI18n.t('What the agent should change or check'),
        ok: LoroI18n.t('Save'),
        allowEmpty: false,
      });
      if (!comment) return;
      dropForeignReview();
      reviewComments = reviewComments.filter(c => !(c.file === file && c.line === number));
      reviewComments.push({ file, line: number, text: comment, snippet: line.textContent.slice(0, 120) });
      renderReviewBar(document.getElementById('rp-diff-body') || line.parentElement);
    }

    function renderReviewBar(container) {
      if (!container) return;
      container.querySelectorAll('[data-review-bar], [data-review-note]').forEach(el => el.remove());
      dropForeignReview();
      if (!reviewComments.length) return;
      renderReviewNotes(container);
      const bar = document.createElement('div');
      bar.dataset.reviewBar = '1';
      bar.className = 'flex items-center justify-between gap-2 rounded-xl bg-surface-container px-3 py-2 mb-2 sticky top-0 z-10';
      bar.innerHTML = `<span class="font-label text-[12px] text-on-surface">${reviewComments.length === 1 ? LoroI18n.t('1 review comment') : LoroI18n.t(`${reviewComments.length} review comments`)}</span>
        <span class="flex gap-2"><button type="button" data-review-send class="${LoroDialog.ui.primary}">${LoroI18n.t('Send to agent')}</button>
        <button type="button" data-review-clear class="${LoroDialog.ui.secondary}">${LoroI18n.t('Clear')}</button></span>`;
      bar.querySelector('[data-review-send]').onclick = sendReviewComments;
      bar.querySelector('[data-review-clear]').onclick = () => { reviewComments = []; renderReviewBar(container); };
      container.prepend(bar);
    }

    /** CAP-15: each comment shows right under its line, with a ✕ to drop it. */
    function renderReviewNotes(container) {
      for (const comment of reviewComments) {
        const line = [...container.querySelectorAll('[data-review-line]')]
          .find(el => el.dataset.reviewFile === comment.file && Number(el.dataset.reviewLine) === comment.line);
        if (!line) continue;
        const note = document.createElement('div');
        note.dataset.reviewNote = '1';
        note.className = 'diff-review-note flex items-start gap-2 rounded-lg border border-primary/40 bg-primary-container/30 px-3 py-1.5 my-0.5 font-body text-[12.5px] text-on-surface';
        note.innerHTML = `<span class="material-symbols-outlined text-[16px] text-primary mt-0.5" aria-hidden="true">comment</span>
          <span class="min-w-0 flex-1 whitespace-pre-wrap break-words">${esc(comment.text)}</span>
          <button type="button" aria-label="${esc(LoroI18n.t('Clear'))}" title="${esc(LoroI18n.t('Clear'))}" class="btn btn-ghost btn-sm btn-square shrink-0 text-on-surface-variant"><span class="material-symbols-outlined text-[15px]" aria-hidden="true">close</span></button>`;
        note.querySelector('button').onclick = () => {
          reviewComments = reviewComments.filter(c => c !== comment);
          renderReviewBar(container);
        };
        (line.closest('.diff-row') || line).after(note);
      }
    }

    function sendReviewComments() {
      dropForeignReview();
      if (!reviewComments.length) { renderReviewBar(document.getElementById('rp-diff-body')); return; }
      const lines = reviewComments.map(c => `- ${c.file}:${c.line} (${c.snippet.trim()}): ${c.text}`);
      const text = `${LoroI18n.t('Review of the changes. Address these comments:')}\n${lines.join('\n')}`;
      const input = document.getElementById('prompt-input');
      // The review goes on its own: what was being written (and attached) stays in the composer.
      const draft = input.value;
      const attached = pendingAttachments;
      pendingAttachments = [];
      input.value = text;
      reviewComments = [];
      renderReviewBar(document.getElementById('rp-diff-body'));
      sendOrQueue(true);
      pendingAttachments = attached;
      renderAttachments();
      input.value = draft;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }

    async function acceptSessionDiff(path) {
      const statusEl = document.getElementById('rp-session-status');
      statusEl.textContent = LoroI18n.t('Approving…');
      try {
        const res = await apiFetch('/diff/accept', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            conversation_id: activeConversationId || null,
            engine: myEngine() || null,
            workdir: activeWorkdir || null,
            path: path || null,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('Could not approve'));
        statusEl.textContent = path ? LoroI18n.t('Change approved') : LoroI18n.t('All changes approved');
        await loadRightDiff(null);
      } catch (e) {
        statusEl.textContent = LoroDialog.readable(e.message) || LoroI18n.t('Could not approve');
      }
    }

    async function rejectSessionDiff(path) {
      if (!path) return;
      if (!(await LoroDialog.confirm({ title: LoroI18n.t(`Discard this session's changes in ${path.split('/').pop()}?`), ok: LoroI18n.t('Discard'), danger: true }))) return;
      const statusEl = document.getElementById('rp-session-status');
      statusEl.textContent = LoroI18n.t('Discarding changes…');
      try {
        const res = await apiFetch('/diff/reject', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            conversation_id: activeConversationId || null,
            engine: myEngine() || null,
            workdir: activeWorkdir || null,
            path,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('Could not discard'));
        statusEl.textContent = data.output || LoroI18n.t('Changes discarded');
        await loadRightDiff(null);
      } catch (e) {
        statusEl.textContent = LoroDialog.readable(e.message) || LoroI18n.t('Could not discard');
      }
    }

    function setGitStatusText(msg, isError = false) {
      const el = document.getElementById('rp-git-status');
      if (!el) return;
      el.textContent = msg || '';
      el.className = `text-[11px] truncate ${isError ? 'text-error' : 'text-on-surface-variant'}`;
    }

    async function openAiCommitBox() {
      document.getElementById('rp-commit-box').classList.remove('hidden');
      await generateAiCommitMessage();
    }

    function closeAiCommitBox() {
      document.getElementById('rp-commit-box').classList.add('hidden');
    }

    async function generateAiCommitMessage() {
      const titleEl = document.getElementById('rp-commit-title');
      const descEl = document.getElementById('rp-commit-desc');
      titleEl.value = LoroI18n.t('Writing a title with AI…');
      descEl.value = LoroI18n.t('Analysing changes…');
      setGitStatusText(LoroI18n.t('Writing the message with AI…'));
      try {
        const res = await apiFetch('/git/generate-commit', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ workdir: activeWorkdir || null }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('Could not write the commit'));
        titleEl.value = data.title || '';
        descEl.value = data.description || '';
        setGitStatusText(LoroI18n.t('Ready to review and confirm'));
      } catch (e) {
        titleEl.value = '';
        descEl.value = '';
        setGitStatusText(e.message || LoroI18n.t('Could not write the message'), true);
      }
    }

    async function submitGitCommit(doPush) {
      const title = (document.getElementById('rp-commit-title').value || '').trim();
      const description = (document.getElementById('rp-commit-desc').value || '').trim();
      if (!title) { setGitStatusText(LoroI18n.t('Write a commit title'), true); return; }
      setGitStatusText(doPush ? LoroI18n.t('Committing and pushing…') : LoroI18n.t('Committing…'));
      try {
        const res = await apiFetch('/git/commit', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ workdir: activeWorkdir || null, title, description, push: !!doPush }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('Commit error'));
        closeAiCommitBox();
        if (doPush && data.push_error) {
          setGitStatusText(LoroI18n.t('Commit {} OK, push failed: {}').replace('{}', data.hash).replace('{}', data.push_error), true);
        } else {
          setGitStatusText(LoroI18n.t(doPush ? 'Commit {} + Push OK' : 'Commit {} created').replace('{}', data.hash));
        }
        await loadRightDiff(null);
      } catch (e) {
        setGitStatusText(e.message || LoroI18n.t('Commit failed'), true);
      }
    }

    async function runGitPush() {
      setGitStatusText(LoroI18n.t('Pushing (git push)…'));
      try {
        const res = await apiFetch('/git/push', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ workdir: activeWorkdir || null }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('git push error'));
        setGitStatusText(LoroI18n.t('Push done'));
      } catch (e) {
        setGitStatusText(e.message || LoroI18n.t('Push failed'), true);
      }
    }

    async function runGitRevert() {
      if (!currentDiffPath) return;
      if (!(await LoroDialog.confirm({ title: LoroI18n.t(`Discard the pending changes in ${currentDiffPath}?`), ok: LoroI18n.t('Discard'), danger: true }))) return;
      setGitStatusText(LoroI18n.t('Reverting file…'));
      try {
        const res = await apiFetch('/git/revert', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ workdir: activeWorkdir || null, path: currentDiffPath }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || LoroI18n.t('Revert failed'));
        setGitStatusText(data.output || LoroI18n.t('File reverted'));
        await loadRightDiff(null);
      } catch (e) {
        setGitStatusText(e.message || LoroI18n.t('Revert failed'), true);
      }
    }

    function clearConsole() {
      document.getElementById('rp-console-out').innerHTML = `<div class="text-on-surface-variant">${esc(LoroI18n.t('Console cleared.'))}</div>`;
    }

    function submitConsoleInput() {
      const inp = document.getElementById('rp-console-input');
      const cmd = inp.value.trim();
      if (!cmd) return;
      inp.value = '';
      consoleHistory.unshift(cmd);
      consoleHistIdx = -1;
      runConsoleCommand(cmd);
    }

    // Desktop alerts, and whether they show the answer's text, are switched on in Ajustes (this browser).
    function desktopNotifOn() { return localStorage.getItem('loro_notifs') === 'true'; }

    /** Background work of an orchestration ended, or its report is being read by the principal. */
    function orchestrationUpdated(ev) {
      loadConversations();
      window.LoroOrchLive?.onSocket(ev);
      const here = LoroOrch.isActive() && activeConversationId === ev.orchestration_id;
      if (here && !isStreaming) {
        LoroOrch.rewind();
        runSeqShown = 0;
        openOrchestration(ev.orchestration_id, false);
        return;
      }
      if (here) return;
      const message = `${LoroI18n.t('A background task has finished')}: ${ev.title || ''}`;
      if (document.hidden) maybeNotifyDone(message);
      window.LoroToast?.show({ icon: 'assignment_turned_in', message });
    }

    /** The conversation fills much of the model's memory: say what it costs and offer to shorten it. */
    function offerCompaction(hint, conversationId) {
      const bar = document.getElementById('compact-bar');
      const size = new Intl.NumberFormat(LoroI18n.locale(), { notation: 'compact' }).format(hint.tokens);
      bar.innerHTML = `<span class="font-body text-[12.5px] text-on-surface-variant flex-1 min-w-[220px]">${esc(LoroI18n.t('This conversation already carries'))} ${size} tokens (${hint.percent} %). ${esc(hint.can_compact ? LoroI18n.t('Compacting it makes each turn cheaper.') : LoroI18n.t('A new conversation makes each turn cheaper.'))}</span>
        <span class="flex gap-2 shrink-0">${hint.can_compact ? '' : `<button type="button" data-relay class="${LoroDialog.ui.secondary}">${esc(LoroI18n.t('Continue with another agent'))}</button>`}
        <button type="button" data-compact class="${LoroDialog.ui.primary}">${esc(hint.can_compact ? LoroI18n.t('Compact') : LoroI18n.t('New conversation'))}</button>
        <button type="button" data-later class="${LoroDialog.ui.secondary}">${esc(LoroI18n.t('Not now'))}</button></span>`;
      bar.querySelector('[data-later]').onclick = hideCompaction;
      const relay = bar.querySelector('[data-relay]');
      if (relay) relay.onclick = () => { hideCompaction(); LoroRelay.open(); };
      bar.querySelector('[data-compact]').onclick = () => { hideCompaction(); runCompaction(hint, conversationId); };
      bar.classList.remove('hidden');
      bar.classList.add('flex');
    }

    async function runCompaction(hint, conversationId) {
      if (!hint.can_compact) { newConversation(); return; }
      if (hint.engine === 'claude') { executePrompt('/compact', []); return; }
      let res;
      try {
        res = await apiFetch('/session/compact', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ conversation_id: conversationId, engine: myEngine() || null }) });
      } catch (err) {  // WEB-19: no network or a lost session: said, not an unhandled rejection
        window.LoroToast?.show({ icon: 'error', message: err.message || LoroI18n.t('Could not complete') });
        return;
      }
      window.LoroToast?.show(res.ok ? { icon: 'check_circle', message: LoroI18n.t('Conversation compacted.') }
        : { icon: 'error', message: (await res.json().catch(() => ({}))).detail || LoroI18n.t('Could not complete') });
    }

    function hideCompaction() {
      const bar = document.getElementById('compact-bar');
      bar.classList.add('hidden');
      bar.classList.remove('flex');
    }

    /** Another conversation left changes in its copy: say so, wherever the user is. */
    function offerChangesReview(conversationId, engine = '') {
      maybeNotifyDone('', true);
      window.LoroToast?.show({
        icon: 'difference',
        message: LoroI18n.t('Another conversation has changes waiting for your approval.'),
        action: { label: LoroI18n.t('Review'), run: () => (conversationId ? openSearchResult(conversationId, engine || '') : openInbox()) },
      });
    }
