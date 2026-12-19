// chat.html, part 10: The tools panel: its tabs, files, orchestration settings and diff layout.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // Another project: the panel takes the width and the tab that project had.
    function applyProjectPanel() {
      if (panelProject === activeWorkdir) return;
      const first = panelProject === null;
      panelProject = activeWorkdir;
      if (first) return;
      const width = parseInt(getProjectPreference('rp_width', '0'), 10);
      if (width >= 420) document.getElementById('right-panel').style.setProperty('--tools-width', `${width}px`);
      const tab = getProjectPreference('rp_tab', rightPanelTab);
      if (pinnedToolTabs.includes(tab)) {
        rightPanelTab = tab;
        if (rightPanelOpen) switchRightTab(tab);
      }
    }

    function toggleRightPanel(forceOpen = null, tab = null, diffPath = null) {
      const panel = document.getElementById('right-panel');
      const resizer = document.getElementById('rp-resizer');
      const btn = document.getElementById('right-panel-btn');
      const wasOpen = rightPanelOpen;
      rightPanelOpen = forceOpen === null ? !rightPanelOpen : Boolean(forceOpen);
      if (rightPanelOpen && innerWidth < 768) toggleSidebar(false);
      syncToolsLayout();
      setUiPreference('rp_open', rightPanelOpen);
      saveConversationView();
      btn.setAttribute('aria-expanded', String(rightPanelOpen));
      if (rightPanelOpen) {
        panel.classList.remove('hidden');
        panel.classList.add('flex');
        if (resizer) {
          resizer.classList.remove('hidden', 'lg:hidden');
          resizer.classList.add('lg:block');
        }
        const savedW = parseInt(getProjectPreference('rp_width', '0'), 10);
        if (savedW >= 420) {
          panel.style.setProperty('--tools-width', `${savedW}px`);
        }
        btn.classList.add('text-primary', 'bg-primary-container/40');
        btn.classList.remove('text-on-surface-variant');
        switchRightTab(tab || rightPanelTab, diffPath);
        if (!wasOpen) document.getElementById('rp-close-btn').focus();
      } else {
        LoroTerminal.hide();
        panel.classList.add('hidden');
        panel.classList.remove('flex');
        if (resizer) {
          resizer.classList.add('hidden', 'lg:hidden');
          resizer.classList.remove('lg:block');
        }
        btn.classList.remove('text-primary', 'bg-primary-container/40');
        btn.classList.add('text-on-surface-variant');
        if (wasOpen) btn.focus();
      }
    }

    (() => {
      const resizer = document.getElementById('rp-resizer');
      const panel = document.getElementById('right-panel');
      if (!resizer || !panel) return;
      const maxWidth = () => window.innerWidth - (window.innerWidth >= 1200 ? 860 : 440);
      const resize = (width) => {
        const bounded = Math.round(Math.max(420, Math.min(maxWidth(), width)));
        panel.style.setProperty('--tools-width', `${bounded}px`);
        resizer.setAttribute('aria-valuenow', bounded);
        resizer.setAttribute('aria-valuemax', maxWidth());
        return bounded;
      };
      let dragging = false;
      resizer.addEventListener('pointerdown', (e) => {
        dragging = true;
        resizer.setPointerCapture(e.pointerId);
        document.body.style.userSelect = 'none';
      });
      resizer.addEventListener('pointermove', (e) => {
        if (!dragging) return;
        resize(window.innerWidth - e.clientX);
      });
      const stopDrag = () => {
        if (!dragging) return;
        dragging = false;
        document.body.style.userSelect = '';
        const w = parseInt(panel.style.getPropertyValue('--tools-width'), 10);
        if (w >= 420) setProjectPreference('rp_width', w);
      };
      resizer.addEventListener('pointerup', stopDrag);
      resizer.addEventListener('pointercancel', stopDrag);
      resizer.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
        event.preventDefault();
        setProjectPreference('rp_width', resize(panel.offsetWidth + (event.key === 'ArrowLeft' ? 32 : -32)));
      });
    })();

    const TEXT_PREVIEW_RE = /\.(txt|md|markdown|log|json|ya?ml|xml|py|kts?|java|jsx?|tsx?|sh|bash|zsh|csv|toml|ini|conf|cfg|properties|gradle|html|css|sql|diff|patch)$/i;
    function isTextPreviewableName(name) {
      return TEXT_PREVIEW_RE.test(String(name || '').trim());
    }

    let _rightFileRawText = '';

    let fileRequest = 0;  // WEB-22: the last file asked for wins, whatever order the answers come in
    async function openFileInRightPanel(url, filename) {
      const mine = ++fileRequest;
      document.getElementById('rp-tab-file')?.classList.remove('hidden');
      document.getElementById('rp-file-name').textContent = filename || LoroI18n.t('File');
      const dl = document.getElementById('rp-file-download');
      if (dl) {
        dl.href = url;
        dl.setAttribute('download', filename || LoroI18n.t('file'));
      }
      const body = document.getElementById('rp-file-body');
      body.innerHTML = LoroLoading.block();
      _rightFileRawText = '';
      toggleRightPanel(true, 'file');
      try {
        const res = await apiFetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const txt = await res.text();
        if (mine !== fileRequest) return;
        _rightFileRawText = txt;
        if (/\.md$/i.test(filename || '') || /\.markdown$/i.test(filename || '')) {
          body.className = 'flex-1 p-4 visible-scroll font-body text-[14px] leading-relaxed text-on-surface space-y-2';
          body.innerHTML = formatSimpleMd(txt);
          renderMermaidBlocks(body);
        } else {
          body.className = 'flex-1 p-3 visible-scroll font-code text-[12px] leading-relaxed text-on-surface whitespace-pre-wrap break-words';
          body.textContent = txt;
        }
      } catch (e) {
        if (mine !== fileRequest) return;
        body.textContent = LoroI18n.t(`Could not load the file: ${e.message || e}`);
      }
    }

    async function copyRightFileContent() {
      if (!_rightFileRawText) return;
      if (!(await LoroSafe.copy(_rightFileRawText))) window.LoroToast?.show({ icon: 'error', message: LoroI18n.t('Could not copy') });
    }

    // Every tab of the tools panel: its button, its pane and what shows in the header while it is open.
    const RIGHT_TABS = {
      workspace: { pane: 'rp-workspace-pane', open: () => LoroWorkspace.open() },
      diff: { pane: 'rp-diff-pane', refresh: true, open: (diffPath) => loadRightDiff(diffPath !== undefined ? diffPath : currentDiffPath) },
      repo: { pane: 'rp-repo-pane', open: () => LoroRepo.open(document.getElementById('rp-repo-pane')) },
      console: {
        pane: 'rp-console-pane', clear: true,
        open: () => { document.getElementById('rp-console-cwd').textContent = activeWorkdir || '—'; LoroTerminal.open(); },
      },
      file: { pane: 'rp-file-pane' },
      context: { pane: 'rp-context-pane', open: () => LoroToolsTabs.context(document.getElementById('rp-context-pane')) },
      tasks: {
        pane: 'rp-tasks-pane',
        open: () => LoroToolsTabs.tasks(document.getElementById('rp-tasks-pane')).then(() => setTabBadge('tasks', LoroSchedules.count())),
      },
      artifacts: { pane: 'rp-artifacts-pane', open: () => LoroArtifacts.mount(document.getElementById('rp-artifacts-pane')) },
      usage: { pane: 'rp-usage-pane', open: () => LoroToolsTabs.usage(document.getElementById('rp-usage-pane')) },
      memory: { pane: 'rp-memory-pane', open: () => LoroToolsTabs.memory(document.getElementById('rp-memory-pane')) },
      preview: { pane: 'rp-preview-pane', open: () => LoroToolsTabs.preview(document.getElementById('rp-preview-pane')) },
      live: { pane: 'rp-live-pane', open: () => LoroOrchLive.open(document.getElementById('rp-live-pane')) },
      team: { pane: 'rp-team-pane', open: () => LoroOrchLive.open(document.getElementById('rp-team-pane'), 'conversation') },
      orchestration: { pane: 'rp-orchestration-pane', open: () => LoroToolsTabs.orchestration(document.getElementById('rp-orchestration-pane')) },
    };

    /** The little number on a tab's icon (changed files, active tasks); 0 hides it. */
    function setTabBadge(tab, count) {
      const badge = document.querySelector(`#rp-tab-${tab} .rp-tab-badge`);
      if (!badge) return;
      badge.textContent = count > 99 ? '99+' : String(count);
      badge.classList.toggle('hidden', !count);
      const label = document.getElementById(`rp-tab-${tab}`);
      const base = label.dataset.baseLabel || label.getAttribute('aria-label');
      label.dataset.baseLabel = base;
      label.setAttribute('aria-label', count ? `${base} (${count})` : base);
    }

    /** Knowledge, scheduled tasks and usage live in tabs of the tools panel; every entry point opens the tab. */
    function openTool(tab) {
      toggleRightPanel(true, tab);
    }

    /** The orchestrator's settings live in its tab of the tools panel, not in a pop-up. */
    function showOrchestrationSettings() {
      toggleRightPanel(true, 'orchestration');
    }

    /** The header's orchestrator button: the live Worktree of the orchestration on screen, or the settings when there is none yet. */
    function orchestratorButtonTab(orchestrating, conversationId) {
      return orchestrating && conversationId ? 'live' : 'orchestration';
    }

    function openOrchestratorButton() {
      toggleRightPanel(true, orchestratorButtonTab(LoroOrch.isActive(), activeConversationId));
    }

    document.getElementById('rp-tabs')?.addEventListener('keydown', (event) => {
      const keys = { ArrowRight: 1, ArrowLeft: -1, Home: 'first', End: 'last' };
      if (!(event.key in keys)) return;
      const tabs = [...document.querySelectorAll('#rp-tabs [role="tab"]:not(.hidden)')];
      const at = tabs.indexOf(document.activeElement);
      if (at < 0) return;
      const step = keys[event.key];
      const next = step === 'first' ? tabs[0] : step === 'last' ? tabs[tabs.length - 1] : tabs[(at + step + tabs.length) % tabs.length];
      event.preventDefault();
      next.focus();
      next.click();
    });

    function switchRightTab(tab, diffPath = undefined) {
      if (!RIGHT_TABS[tab] || (['orchestration', 'live'].includes(tab) && !LoroOrch.isActive()) || (tab === 'team' && LoroOrch.isActive())) tab = 'diff';
      rightPanelTab = tab;
      saveConversationView();
      if (pinnedToolTabs.includes(tab)) setProjectPreference('rp_tab', tab);
      if (tab !== 'console') LoroTerminal.hide();
      for (const [id, spec] of Object.entries(RIGHT_TABS)) {
        const pane = document.getElementById(spec.pane);
        const button = document.getElementById(`rp-tab-${id}`);
        const on = id === tab;
        pane?.classList.toggle('hidden', !on);
        pane?.classList.toggle('flex', on);
        button.setAttribute('aria-selected', String(on));
        button.tabIndex = on ? 0 : -1;  // WEB84-09: one tab stop; the arrow keys move between tabs
        if (on) button.classList.remove('hidden');
      }
      // The orchestrator's tabs (Worktree, Orchestration) belong to the orchestrator only: one left visible by an earlier view would send its click to Diffs.
      document.querySelectorAll('[data-orch-tab]').forEach((el) => el.classList.toggle('hidden', !LoroOrch.isActive()));
      const spec = RIGHT_TABS[tab];
      const clear = document.getElementById('rp-clear-btn');
      document.getElementById('rp-refresh-btn').classList.toggle('hidden', !spec.refresh);
      syncDiffSplitButton();
      applyDiffWrap();
      clear.classList.toggle('hidden', !spec.clear);
      clear.classList.toggle('inline-flex', Boolean(spec.clear));
      document.getElementById(`rp-tab-${tab}`).scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
      Promise.resolve(spec.open?.(diffPath)).catch(() => {});
      window.LoroOrchLive?.syncFloat();  // CAP-12: the team window hides while the live view is on screen
    }

    // V-13: the tab strip scrolls sideways; a soft fade on the side with more tabs says so.
    (() => {
      const strip = document.getElementById('rp-tabs');
      const sync = () => {
        strip.dataset.fadeStart = String(strip.scrollLeft > 4);
        strip.dataset.fadeEnd = String(strip.scrollLeft + strip.clientWidth < strip.scrollWidth - 4);
      };
      strip.addEventListener('scroll', sync, { passive: true });
      window.addEventListener('resize', sync);
      new ResizeObserver(sync).observe(strip);
      sync();
    })();

    // Tablist keys: arrows move to the neighbouring visible tab and open it; Home and End jump to the ends.
    document.getElementById('rp-tabs').addEventListener('keydown', (event) => {
      const keys = { ArrowLeft: -1, ArrowRight: 1, Home: 'first', End: 'last' };
      if (!(event.key in keys) || event.altKey || event.ctrlKey || event.metaKey || !event.target.matches('[role="tab"]')) return;
      const tabs = [...document.querySelectorAll('#rp-tabs [role="tab"]')].filter((el) => !el.classList.contains('hidden'));
      const step = keys[event.key];
      const at = tabs.indexOf(event.target);
      const next = step === 'first' ? tabs[0] : step === 'last' ? tabs[tabs.length - 1] : tabs[(at + step + tabs.length) % tabs.length];
      if (!next) return;
      event.preventDefault();
      next.focus();
      switchRightTab(next.dataset.tab);
    });

    const savedDiffSource = getUiPreference('diff_source', 'auto');
    let diffSource = ['git', 'session'].includes(savedDiffSource) ? savedDiffSource : 'auto';
    let gitDiffScope = 'combined';
    let diffRequest = 0;
    // Side by side needs room: the choice only applies when the panel is wide enough.
    const SPLIT_MIN_WIDTH = 720;
    const diffSplitOn = () => getUiPreference('diff_split', '0') === '1' && document.getElementById('right-panel').offsetWidth >= SPLIT_MIN_WIDTH;
    // Long lines: wrapped by default on a touch screen, where scrolling sideways is awkward.
    const diffWrapOn = () => getUiPreference('diff_wrap', matchMedia('(hover: none) and (pointer: coarse)').matches ? '1' : '0') === '1';
    function applyDiffWrap() {
      document.getElementById('rp-diff-body')?.classList.toggle('diff-wrap', diffWrapOn());
      const button = document.getElementById('rp-wrap-btn');
      if (!button) return;
      button.classList.toggle('hidden', rightPanelTab !== 'diff');
      button.setAttribute('aria-pressed', String(diffWrapOn()));
      const label = LoroI18n.t(diffWrapOn() ? 'Do not wrap long lines' : 'Wrap long lines');
      button.setAttribute('aria-label', label);
      button.title = label;
    }
    function toggleDiffWrap() {
      setUiPreference('diff_wrap', diffWrapOn() ? '0' : '1');
      applyDiffWrap();
    }
    function toggleDiffSplit() {
      setUiPreference('diff_split', getUiPreference('diff_split', '0') === '1' ? '0' : '1');
      syncDiffSplitButton();
      loadRightDiff(currentDiffPath, document.getElementById('rp-diff-body').hasAttribute('data-show-all'));
    }
    function syncDiffSplitButton() {
      const button = document.getElementById('rp-split-btn');
      if (!button) return;
      const wide = document.getElementById('right-panel').offsetWidth >= SPLIT_MIN_WIDTH;
      const on = getUiPreference('diff_split', '0') === '1';
      button.classList.toggle('hidden', !wide || rightPanelTab !== 'diff');
      button.setAttribute('aria-pressed', String(on));
      const label = LoroI18n.t(on ? 'Show the diff in one column' : 'Show the diff side by side');
      button.setAttribute('aria-label', label);
      button.title = label;
    }
    let lastSplit = false;
    new ResizeObserver(() => {
      syncDiffSplitButton();
      const now = diffSplitOn();
      if (now !== lastSplit && rightPanelTab === 'diff' && rightPanelOpen) loadRightDiff(currentDiffPath, document.getElementById('rp-diff-body').hasAttribute('data-show-all'));
      lastSplit = now;
    }).observe(document.getElementById('right-panel'));

    function returnToDiffFiles() {
      gitDiffScope = 'combined';
      loadRightDiff(null).then(() => document.getElementById('rp-diff-files').focus());
    }

    // REPO-1: the AI session shows the last turn that changed files, or everything the conversation changed.
    let sessionScope = getUiPreference('session_scope', 'all') === 'last' ? 'last' : 'all';
    function setSessionScope(scope) {
      sessionScope = scope;
      setUiPreference('session_scope', scope);
      loadRightDiff(null);
    }

    // While a turn works the diffs follow it: the list as files change, an open file only when that file changes
    // (reloading it would lose where you were reading). At most once every 1.5 s.
    let diffSoonTimer = null;
    let diffSoonPaths = new Set();
    function refreshDiffSoon(paths) {
      if (!rightPanelOpen || rightPanelTab !== 'diff') return;
      paths.forEach((path) => diffSoonPaths.add(path));
      if (diffSoonTimer) return;
      diffSoonTimer = setTimeout(() => {
        const changed = diffSoonPaths;
        diffSoonTimer = null;
        diffSoonPaths = new Set();
        if (!rightPanelOpen || rightPanelTab !== 'diff') return;
        const showAll = document.getElementById('rp-diff-body').hasAttribute('data-show-all');
        if ((!currentDiffPath && !showAll) || changed.has(currentDiffPath)) loadRightDiff(currentDiffPath, showAll);
      }, 1500);
    }

    function setDiffSource(src) {
      diffSource = src;
      setUiPreference('diff_source', src);
      gitDiffScope = 'combined';
      loadRightDiff(null);
    }

    async function loadRightDiff(path = null, showAll = false) {
      const request = ++diffRequest;
      currentDiffPath = path;
      const bodyEl = document.getElementById('rp-diff-body');
      const errorEl = document.getElementById('rp-diff-error');
      errorEl.textContent = '';
      const filesEl = document.getElementById('rp-diff-files');
      const previousScroll = filesEl.getClientRects().length ? filesEl.scrollTop : Number(filesEl.dataset.scroll || 0);
      filesEl.dataset.scroll = previousScroll;
      const focusedFile = filesEl.contains(document.activeElement);
      document.getElementById('rp-diff-pane').toggleAttribute('data-file-selected', Boolean(path || showAll));
      bodyEl.toggleAttribute('data-show-all', showAll);
      if (focusedFile && !filesEl.getClientRects().length) document.getElementById('rp-diff-back').focus();
      bodyEl.scrollTop = 0;
      bodyEl.innerHTML = LoroLoading.block();
      const params = new URLSearchParams();
      if (activeWorkdir) params.set('workdir', activeWorkdir);
      if (activeConversationId) params.set('conversation_id', activeConversationId);
      if (path) params.set('path', path);
      if (diffSource !== 'auto') params.set('source', diffSource);
      params.set('git_scope', gitDiffScope);
      params.set('session_scope', sessionScope);
      if (myEngine()) params.set('engine', myEngine());
      try {
        const res = await apiFetch(`/diff?${params.toString()}`);
        const d = await res.json();
        if (request !== diffRequest) return;
        if (!res.ok) throw new Error(d.detail || LoroI18n.t('Could not load diffs'));
        const activeSrc = d.diff_source || (d.is_git ? 'git' : 'session');
        const srcBar = document.getElementById('rp-diff-source-bar');
        const srcSessBtn = document.getElementById('rp-src-session');
        const srcGitBtn = document.getElementById('rp-src-git');
        const srcHint = document.getElementById('rp-diff-source-hint');
        const sessCount = (d.session_files || []).filter(f => !f.approved).length;
        if (d.is_git) {
          srcBar.classList.remove('hidden');
          srcSessBtn.textContent = `${LoroI18n.t('AI session')}${sessCount ? ` (${sessCount})` : ''}`;
          srcSessBtn.className = `tab ${activeSrc === 'session' ? 'tab-active' : ''}`;
          srcGitBtn.className = `tab ${activeSrc === 'git' ? 'tab-active' : ''}`;
          srcHint.textContent = activeSrc === 'session' ? '' : LoroI18n.t('Full Git status');
        } else {
          srcBar.classList.toggle('hidden', !(d.session_files || []).length && sessionScope === 'all');
          srcSessBtn.parentElement.classList.add('hidden');
          srcHint.textContent = '';
        }
        if (d.is_git) srcSessBtn.parentElement.classList.remove('hidden');
        const scopeEl = document.getElementById('rp-session-scope');
        scopeEl.classList.toggle('hidden', activeSrc !== 'session');
        scopeEl.querySelectorAll('[data-session-scope]').forEach((button) => {
          const on = button.dataset.sessionScope === sessionScope;
          // The turn at work is the last one: its changes so far.
          if (button.dataset.sessionScope === 'last') button.textContent = LoroI18n.t(d.turn_running ? 'Current turn' : 'Last turn');
          button.setAttribute('aria-pressed', String(on));
          button.className = `tab ${on ? 'tab-active' : ''}`;
        });

        const filesContext = JSON.stringify([activeSrc, params.get('workdir'), activeSrc === 'session' ? params.get('conversation_id') : null]);
        const filesScroll = filesEl.dataset.context === filesContext ? previousScroll : 0;
        if (filesEl.dataset.context !== filesContext) LoroGit.resetStats();
        filesEl.dataset.context = filesContext;
        LoroGit.remember(d.files || []);
        setTabBadge('diff', (d.files || []).length);
        const relMatch = path ? (d.files || []).find(f => path.endsWith(f.path) || f.path === path || f.display_path === path)?.path : null;
        if (activeSrc === 'git') {
          LoroGit.renderFiles(filesEl, d.files || [], path);
        } else {
          // Approved files leave the list (folded at the end): only what still needs a look stays in sight.
          const pending = (d.files || []).filter(file => !file.approved);
          const approvedFiles = (d.files || []).filter(file => file.approved);
          const sessionRow = (file) => {
                const selected = path === file.path || relMatch === file.path;
                const attrs = `data-diff-path="${esc(file.path)}"`;
                const name = file.display_path || file.path;
                const folder = name.includes('/') ? name.slice(0, name.lastIndexOf('/')) : '';
                return `<div class="lo-file-row flex w-full min-w-0 items-center gap-2 py-1 ${selected ? 'bg-primary-container/50 rounded-xl' : ''}">
                  <button type="button" ${attrs} onclick="loadRightDiff(this.dataset.diffPath)" class="btn btn-ghost btn-sm flex-1 min-w-0 text-left justify-start" title="${esc(file.path)}" aria-pressed="${selected}">
                    <span class="min-w-0 flex-1">
                      <span class="lo-file-name block truncate text-sm">${esc(name.split('/').pop())}</span>
                      ${folder ? `<span class="path-start block text-xs text-on-surface-variant"><bdi>${esc(folder)}</bdi></span>` : ''}
                    </span>
                  </button>
                  ${LoroGit.statBadge(file)}
                  ${file.approved ? `<span class="px-2 text-xs text-success">${LoroI18n.t('Approved change')}</span>` :
                    `<button type="button" ${attrs} class="btn btn-ghost btn-sm btn-square shrink-0" onclick="acceptSessionDiff(this.dataset.diffPath)" aria-label="${esc(`${LoroI18n.t('Approve')} ${name}`)}" title="${esc(LoroI18n.t('Approve'))}">
                      <span class="material-symbols-outlined" aria-hidden="true">check</span></button>
                    ${file.can_reject === false ? '' : `<button type="button" ${attrs} class="btn btn-ghost btn-sm btn-square shrink-0 text-error" onclick="rejectSessionDiff(this.dataset.diffPath)" aria-label="${esc(`${LoroI18n.t('Discard changes of')} ${name}`)}" title="${esc(LoroI18n.t('Discard'))}">
                      <span class="material-symbols-outlined" aria-hidden="true">undo</span></button>`}`}
                </div>`;
          };
          filesEl.innerHTML = (d.files || []).length
            ? (pending.length ? `<button type="button" class="btn btn-ghost btn-sm mb-2" onclick="loadRightDiff(null, true)">${LoroI18n.t('All')} (${pending.length})</button>` + LoroGit.summary(pending) + LoroGit.byFolder(pending, file => file.display_path || file.path, sessionRow)
              : `<span class="block p-2 text-sm text-on-surface-variant">${LoroI18n.t('Everything is approved.')}</span>`) +
              (approvedFiles.length ? `<details class="w-full mt-1"><summary class="cursor-pointer px-2 py-1 text-xs text-on-surface-variant">${LoroI18n.t('Approved')} · ${approvedFiles.length}</summary>${LoroGit.byFolder(approvedFiles, file => file.display_path || file.path, sessionRow)}</details>` : '')
            : `<span class="text-sm text-on-surface-variant">${LoroI18n.t(sessionScope !== 'last' ? 'No changed files' : d.turn_running ? 'The current turn has not changed files yet.' : 'The last turn changed no files.')}</span>`;
        }
        if (filesEl.getClientRects().length) filesEl.scrollTop = filesScroll;
        filesEl.dataset.scroll = filesScroll;
        const sessActionsEl = document.getElementById('rp-session-actions');
        const sessRejectBtn = document.getElementById('rp-session-reject-btn');
        const gitActionsEl = document.getElementById('rp-git-actions');
        const revertBtn = document.getElementById('rp-git-revert-btn');

        if (activeSrc === 'session') {
          gitActionsEl.classList.add('hidden');
          document.getElementById('rp-commit-box').classList.add('hidden');
          if ((d.files || []).length) {
            sessActionsEl.classList.remove('hidden');
            const selectedFile = d.files.find(f => f.path === path || f.path === relMatch);
            if (path && selectedFile && selectedFile.can_reject !== false) {
              sessRejectBtn.classList.remove('hidden');
            } else {
              sessRejectBtn.classList.add('hidden');
            }
          } else {
            sessActionsEl.classList.add('hidden');
          }
        } else {
          sessActionsEl.classList.add('hidden');
          if (d.is_git) {
            gitActionsEl.classList.remove('hidden');
            LoroGit.syncBadge();
            if (path && gitDiffScope !== 'index' && (d.files || []).some(f => (f.path === path || f.path === relMatch) && (f.unstaged || f.untracked))) {
              revertBtn.classList.remove('hidden');
            } else {
              revertBtn.classList.add('hidden');
            }
          } else {
            gitActionsEl.classList.add('hidden');
            document.getElementById('rp-commit-box').classList.add('hidden');
          }
        }

        if (!d.diff) {
          bodyEl.textContent = activeSrc === 'session'
            ? LoroI18n.t('No changes left to review in this conversation.')
            : LoroI18n.t('No pending Git changes for this file.');
          return;
        }
        // COD-01: each line of the new file gets its number, so a comment points at a place in the code.
        const reviewFile = d.path || path || currentDiffPath || '';
        let newLine = 0;
        let inHunk = false;  // inside one, «---» is a removed line that starts with «--», not a header
        let fileHere = reviewFile;  // a diff of several files: each line belongs to the «diff --git» above it
        const lines = d.diff.split('\n');
        const changed = LoroDiff.changedParts(lines);
        const parts = lines.map((line, index) => {
          let cls = 'diff-line';
          let lineAttr = '';
          let kind = 'ctx';
          if (line.startsWith('diff --git')) {
            cls += ' diff-hdr'; kind = 'hdr'; inHunk = false;
            fileHere = /^diff --git a\/.+? b\/(.+)$/.exec(line)?.[1] || reviewFile;
          }
          else if (!inHunk && (line.startsWith('+++') || line.startsWith('---'))) { cls += ' diff-hdr'; kind = 'hdr'; }
          else if (line.startsWith('@@')) {
            inHunk = true;
            cls += ' diff-hunk';
            kind = 'hdr';
            const hunk = /\+(\d+)/.exec(line);
            newLine = hunk ? Number(hunk[1]) - 1 : newLine;
          } else if (line.startsWith('+')) { cls += ' diff-add'; kind = 'add'; newLine += 1; lineAttr = ` data-review-line="${newLine}"`; }
          else if (line.startsWith('-')) { cls += ' diff-del'; kind = 'del'; }
          else if (line.startsWith(' ')) { newLine += 1; lineAttr = ` data-review-line="${newLine}"`; }
          else if (!inHunk || line.startsWith('\\')) kind = 'hdr'; // «index …», «new file mode …», «\ No newline…»
          if (lineAttr) cls += ' cursor-pointer hover:bg-surface-container-high';
          return { kind, cls, lineAttr, file: fileHere, html: LoroDiff.html(line, changed.get(index), esc) };
        });
        const cell = (part, side) => part
          ? `<div class="${part.cls} diff-cell"${part.lineAttr} data-review-file="${esc(part.file)}">${part.html}</div>`
          : `<div class="diff-line diff-cell diff-empty" aria-hidden="true"></div>`;
        if (!diffSplitOn()) {
          bodyEl.classList.remove('diff-split');
          bodyEl.innerHTML = parts.map(part => `<div class="${part.cls}"${part.lineAttr} data-review-file="${esc(part.file)}">${part.html}</div>`).join('');
        } else {
          // Side by side: what was removed on the left, what was added on the right, paired line by line.
          bodyEl.classList.add('diff-split');
          const rows = [];
          for (let i = 0; i < parts.length;) {
            const part = parts[i];
            if (part.kind === 'hdr') { rows.push(`<div class="diff-row diff-row--full">${cell(part)}</div>`); i++; continue; }
            if (part.kind === 'ctx') { rows.push(`<div class="diff-row">${cell({ ...part, lineAttr: '' })}${cell(part)}</div>`); i++; continue; }
            const removed = [];
            const added = [];
            while (parts[i]?.kind === 'del') removed.push(parts[i++]);
            while (parts[i]?.kind === 'add') added.push(parts[i++]);
            for (let k = 0; k < Math.max(removed.length, added.length); k++) rows.push(`<div class="diff-row">${cell(removed[k])}${cell(added[k])}</div>`);
            if (!removed.length && !added.length) i++;
          }
          bodyEl.innerHTML = rows.join('');
        }
        const chosenFile = (d.files || []).find(f => f.path === path || f.path === relMatch);
        if (activeSrc === 'git' && chosenFile && !chosenFile.untracked && gitDiffScope !== 'combined') {
          LoroGit.addHunkActions(bodyEl, chosenFile.path, gitDiffScope, lines);
        }
        LoroDiff.addHunkNav(bodyEl);
        renderReviewBar(bodyEl);
        bodyEl.onclick = onReviewLineClick;
      } catch (e) {
        if (request === diffRequest) {
          bodyEl.replaceChildren();
          errorEl.textContent = LoroDialog.readable(e.message) || LoroI18n.t('Could not load the changes.');
        }
      }
    }
