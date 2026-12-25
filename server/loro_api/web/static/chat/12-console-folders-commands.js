// chat.html, part 12: Notifications, the console, import, the folder picker, slash commands and start-up.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // A system notice is only useful while nobody is looking: it goes away on coming back.
    let shownNotice = null;
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) shownNotice?.close();
    });

    function maybeNotifyDone(text, needsApproval = false, seconds = 0) {
      const took = seconds >= 1 ? ` (${formatDuration(seconds)})` : '';
      if (needsApproval) text = LoroI18n.t('Changes waiting for your approval');
      if (document.hidden && window.LoroToast) {
        const cid = activeConversationId;
        const engine = activeEngine;
        window.LoroToast.record({
          message: text ? `${LoroI18n.t('Answer ready')}${took}: ${text.slice(0, 120)}` : `${LoroI18n.t('Answer ready in Loro')}${took}`,
          icon: 'check_circle',
          action: cid ? { label: LoroI18n.t('Open'), run: () => openSearchResult(cid, engine) } : null,
        });
      }
      if (!desktopNotifOn() || !('Notification' in window) || Notification.permission !== 'granted') return;
      if (!document.hidden) return;
      try {
        const showText = localStorage.getItem('loro_notif_text') === 'true';
        shownNotice?.close();
        shownNotice = new Notification(`${LoroI18n.t('Loro finished')}${took}`, {
          body: needsApproval ? text : showText ? (text || LoroI18n.t('Answer ready')).slice(0, 140) : LoroI18n.t('Answer ready in Loro'),
          icon: '/icon-192.png',
        });
      } catch (_) {}
    }

    let termWs = null;
    let activeTermBlock = null;

    function ensureTermWs() {
      return new Promise((resolve) => {
        if (termWs && termWs.readyState === WebSocket.OPEN) return resolve(termWs);
        if (!sessionReady) return resolve(null);
        const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
        const sock = new WebSocket(`${proto}//${location.host}/ws/terminal`);
        sock.onopen = () => { termWs = sock; resolve(sock); };
        sock.onerror = () => resolve(null);
        sock.onclose = () => {
          if (termWs === sock) termWs = null;
          activeTermBlock = null;  // its 'done' will never come: do not block the next command
        };
        sock.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (!activeTermBlock) return;
            const outEl = document.getElementById('rp-console-out');
            const pre = activeTermBlock.querySelector('.term-stream');
            if (msg.type === 'stdout' || msg.type === 'stderr') {
              if (pre.dataset.empty === '1') { pre.textContent = ''; pre.dataset.empty = '0'; }
              const span = document.createElement('span');
              if (msg.type === 'stderr') span.className = 'text-error';
              span.textContent = msg.text || '';
              pre.appendChild(span);
              outEl.scrollTop = outEl.scrollHeight;
            } else if (msg.type === 'done') {
              if (pre.dataset.empty === '1') pre.textContent = LoroI18n.t('(no output)');
              if (msg.returncode !== 0) {
                const rcEl = document.createElement('div');
                rcEl.className = 'text-[10px] text-error';
                rcEl.textContent = `exit ${msg.returncode}`;
                activeTermBlock.appendChild(rcEl);
              }
              activeTermBlock = null;
              outEl.scrollTop = outEl.scrollHeight;
            } else if (msg.type === 'error') {
              pre.className = 'whitespace-pre-wrap break-words text-error';
              pre.textContent = msg.text || LoroI18n.t('Error');
              activeTermBlock = null;
            }
          } catch (_) {}
        };
      });
    }

    async function runConsoleCommand(cmd) {
      const outEl = document.getElementById('rp-console-out');
      const block = document.createElement('div');
      block.className = 'space-y-1 border-b border-outline-variant/40 pb-2';
      block.innerHTML = `<div class="text-primary font-semibold">$ ${esc(cmd)}</div><pre class="term-stream whitespace-pre-wrap break-words text-on-surface-variant" data-empty="1">${LoroI18n.t('Running…')}</pre>`;
      outEl.appendChild(block);
      outEl.scrollTop = outEl.scrollHeight;
      if (activeTermBlock) {
        // One command at a time: sending it would make the running one lose the rest of its output here.
        const pre = block.querySelector('.term-stream');
        pre.className = 'whitespace-pre-wrap break-words text-error';
        pre.textContent = LoroI18n.t('A command is already running. Wait for it to finish.');
        return;
      }

      const sock = await ensureTermWs();
      if (sock && sock.readyState === WebSocket.OPEN) {
        activeTermBlock = block;
        sock.send(JSON.stringify({ type: 'exec', command: cmd, workdir: activeWorkdir || null }));
        return;
      }

      try {
        const res = await apiFetch('/terminal/exec', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ command: cmd, workdir: activeWorkdir || null }),
        });
        const d = await res.json();
        const statusEl = block.lastElementChild;
        let html = '';
        if (d.stdout) html += `<pre class="whitespace-pre-wrap break-words text-on-surface">${esc(d.stdout)}</pre>`;
        if (d.stderr) html += `<pre class="whitespace-pre-wrap break-words text-error">${esc(d.stderr)}</pre>`;
        if (!d.stdout && !d.stderr) html += `<span class="text-on-surface-variant">${esc(LoroI18n.t('(no output)'))}</span>`;
        if (d.returncode !== 0) html += `<div class="text-[10px] text-error">exit ${d.returncode}</div>`;
        statusEl.outerHTML = html;
      } catch (e) {
        block.lastElementChild.outerHTML = `<div class="text-error">${esc(e.message || LoroI18n.t('Run error'))}</div>`;
      }
      outEl.scrollTop = outEl.scrollHeight;
    }

    document.getElementById('rp-console-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowUp' && consoleHistory.length) {
        e.preventDefault();
        consoleHistIdx = Math.min(consoleHistIdx + 1, consoleHistory.length - 1);
        e.target.value = consoleHistory[consoleHistIdx];
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        consoleHistIdx = Math.max(consoleHistIdx - 1, -1);
        e.target.value = consoleHistIdx >= 0 ? consoleHistory[consoleHistIdx] : '';
      }
    });

    // Diff Modal (routes to Right Panel)
    async function openDiffModal(path = null) {
      toggleRightPanel(true, 'diff', path);
    }

    // Import Modal
    async function openImportModal() {
      document.getElementById('import-dialog').showModal();
      const body = document.getElementById('import-body');
      body.textContent = LoroI18n.t('Loading Antigravity Desktop conversations…');
      try {
        const res = await apiFetch('/conversations/desktop?limit=30');
        if (!res.ok) throw new Error(LoroI18n.t('Could not load'));
        const data = await res.json();
        const items = data.conversations || [];
        if (!items.length) {
          body.textContent = LoroI18n.t('No conversations left to import.');
          return;
        }
        body.innerHTML = items.map(c => `
          <div class="flex items-center justify-between gap-3 p-3 rounded-xl bg-surface-container border border-outline-variant">
            <div class="min-w-0 flex-1">
              <div class="font-title text-[14px] font-semibold text-on-surface truncate">${esc(c.title)}</div>
              <div class="font-code text-[11px] text-on-surface-variant">${esc(c.modified)}${c.workdir ? ' • ' + esc(c.workdir.split('/').pop()) : ''}</div>
            </div>
            <button type="button" onclick="importDesktopConv(${jsArg(c.id)}, this)" class="btn btn-primary btn-sm text-on-primary shrink-0">${LoroI18n.t('Import')}</button>
          </div>
        `).join('');
      } catch (e) {
        body.textContent = LoroDialog.readable(e.message) || LoroI18n.t('Could not load');
      }
    }

    async function importDesktopConv(cid, btnEl) {
      if (btnEl) { btnEl.disabled = true; btnEl.textContent = LoroI18n.t('Importing…'); }
      try {
        const res = await apiFetch('/conversations/import', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ conversation_id: cid }),
        });
        const raw = await res.text();
        let d = {};
        try { d = JSON.parse(raw); } catch (_) {}
        if (!res.ok) throw new Error(d.detail || raw || `Error HTTP ${res.status}`);
        document.getElementById('import-dialog').close();
        await loadContext();
        await openConversation(d.conversation_id);
      } catch (e) {
        LoroDialog.alert({ title: e.message || LoroI18n.t('Import failed') });
        if (btnEl) { btnEl.disabled = false; btnEl.textContent = LoroI18n.t('Import'); }
      }
    }

    let folderBrowserPath = '';
    let folderBrowserParent = null;

    async function openFolderPicker() {
      document.getElementById('folder-dialog').showModal();
      await browseFolder(activeWorkdir || '');
    }

    async function browseFolder(path) {
      const box = document.getElementById('fp-dirs');
      box.innerHTML = `<div class="px-3 py-2 text-[12px] text-on-surface-variant">${esc(LoroI18n.t('Loading folders…'))}</div>`;
      try {
        const params = new URLSearchParams();
        if (path) params.set('path', path);
        const res = await apiFetch(`/fs/browse?${params.toString()}`);
        const d = await res.json();
        if (!res.ok) throw new Error(d.detail || `HTTP ${res.status}`);
        folderBrowserPath = d.current_path || '';
        folderBrowserParent = d.parent_path || null;
        document.getElementById('fp-path-input').value = folderBrowserPath;
        document.getElementById('fp-up-btn').disabled = !folderBrowserParent;
        const dirs = d.dirs || [];
        box.innerHTML = dirs.length
          ? dirs.map(item => `
              <button type="button" onclick="browseFolder(${jsArg(item.path)})" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap w-full flex items-center justify-between gap-2">
                <div class="flex items-center gap-2 min-w-0">
                  <span class="material-symbols-outlined text-[18px] ${item.is_git ? 'text-primary' : 'text-on-surface-variant'} shrink-0" aria-hidden="true">folder</span>
                  <span class="font-body text-[13px] text-on-surface truncate">${esc(item.name)}</span>
                </div>
                ${item.is_git ? '<span class="badge badge-secondary badge-sm text-on-primary-container shrink-0">git</span>' : ''}
              </button>
            `).join('')
          : `<div class="px-3 py-2 text-[12px] text-on-surface-variant">${esc(LoroI18n.t('No subfolders'))}</div>`;
      } catch (e) {
        box.innerHTML = `<div class="px-3 py-2 text-[12px] text-error">${esc(e.message || LoroI18n.t('Could not browse'))}</div>`;
      }
    }

    /** A new folder for a project, here, with Git if wanted. */
    async function newProjectFolder() {
      const values = await LoroDialog.form({
        title: LoroI18n.t('New folder'),
        fields: [{ name: 'name', label: LoroI18n.t('Name'), value: '' }, { name: 'git', label: LoroI18n.t('Start Git in it'), type: 'checkbox', checked: true }],
        ok: LoroI18n.t('Create'),
      });
      if (!values?.name?.trim()) return;
      const git = Boolean(values.git);
      try {
        const res = await apiFetch('/fs/folder', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ parent: folderBrowserPath, name: values.name, git }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
        await browseFolder(data.path);
      } catch (error) {
        LoroDialog.alert({ title: error.message });
      }
    }

    async function confirmFolderSelection() {
      const chosen = (document.getElementById('fp-path-input').value || folderBrowserPath || '').trim();
      if (!chosen) return;
      try {
        const res = await apiFetch('/projects/add', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: chosen }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          LoroDialog.alert({ title: err.detail || LoroI18n.t('Could not select that folder') });
          return;
        }
        const d = await res.json();
        activeWorkdir = d.active_workdir || chosen;
        projectsList = d.projects || projectsList;
        updateHeaderLabels();
        renderSidebarLists();
        if (rightPanelOpen) {
          document.getElementById('rp-console-cwd').textContent = activeWorkdir;
          if (rightPanelTab === 'diff') loadRightDiff(null);
        }
        document.getElementById('folder-dialog').close();
      } catch (e) {
        LoroDialog.alert({ title: e.message || LoroI18n.t('Could not save the project') });
      }
    }

    // Shared with the other pages (static/safe.js): esc() for text and attributes, jsArg() for inline handlers.
    const esc = LoroSafe.esc;
    const jsArg = LoroSafe.jsArg;

    const DEFAULT_SLASH_CMDS = [
      { cmd: '/estado', desc: LoroI18n.t('See the project branch and Git changes (no turn used)'), kind: 'local' },
      { cmd: '/tests', desc: LoroI18n.t('Run project tests (no turn used)'), kind: 'local' },
      { cmd: '/lint', desc: LoroI18n.t('Run the style/lint check (no turn used)'), kind: 'local' },
      { cmd: '/run', desc: LoroI18n.t('Run the project (no turn used)'), kind: 'local' },
      { cmd: '/diffs', desc: LoroI18n.t('Open pending project changes'), kind: 'ui' },
      { cmd: '/prompts', desc: LoroI18n.t('Open the saved prompt library'), kind: 'ui' },
      { cmd: '/ayuda', desc: LoroI18n.t('List commands for this engine'), kind: 'local' },
    ];
    let SLASH_CMDS = [...DEFAULT_SLASH_CMDS];
    let slashCommandsLoadedFor = '';

    async function refreshSlashCommands(force = false) {
      const key = `${activeEngine || 'agy'}::${activeWorkdir || ''}::${LoroOrch.isActive()}`;
      if (!force && slashCommandsLoadedFor === key) return;
      try {
        const q = new URLSearchParams({ engine: activeEngine || 'agy', project: activeWorkdir || '' });
        const res = await apiFetch(`/commands?${q.toString()}`);
        if (!res.ok) return;
        const data = await res.json();
        if (Array.isArray(data.commands)) {
          SLASH_CMDS = data.commands;
          if (LoroOrch.isActive() && !SLASH_CMDS.some((item) => item.cmd === '/compact')) {  // C-101: the orchestrator's own /compact
            SLASH_CMDS = [...SLASH_CMDS, { cmd: '/compact', desc: LoroI18n.t("Shorten the principal's conversation"), kind: 'engine', group: 'motor' }];
          }
          slashCommandsLoadedFor = key;
        }
      } catch (_) {}
    }

    async function runLocalSlashCommand(rawCmd) {
      const cmdWord = rawCmd.trim().split(/\s+/)[0].toLowerCase();
      if (cmdWord === '/diffs') { toggleRightPanel(true, 'diff'); return; }
      if (cmdWord === '/prompts') { if (window.LoroPrompts) LoroPrompts.open(); return; }
      const reply = { role: 'assistant', text: LoroI18n.t(`Running ${cmdWord}…`), steps: [], streaming: false };
      const pair = [{ role: 'user', text: rawCmd, atts: [], steps: [], streaming: false }, reply];
      const tail = messages[messages.length - 1];
      // The streaming reply must stay last: that is where the agent's events are written.
      messages.splice(tail && tail.streaming ? Math.max(0, messages.length - 2) : messages.length, 0, ...pair);
      renderMessages();
      localCommand = cmdWord;
      renderQueue();
      try {
        const res = await apiFetch('/commands/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ command: rawCmd, engine: activeEngine || 'agy', workdir: activeWorkdir || '' }),
        });
        const data = await res.json();
        if (data.action === 'open_diffs') { toggleRightPanel(true, 'diff'); return; }
        if (data.action === 'open_prompts') { if (window.LoroPrompts) LoroPrompts.open(); return; }
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        reply.text = data.text || LoroI18n.t('Done.');
        renderMessages();
      } catch (err) {
        reply.text = LoroI18n.t(`Could not run the command: ${err.message}`);
        renderMessages();
      } finally {
        localCommand = '';
        renderQueue();
      }
    }
    let suggestDebounce = null;
    let suggestMode = null;

    function closeAttachMenu() {
      const m = document.getElementById('attach-menu');
      const b = document.getElementById('attach-plus-btn');
      if (m) { m.classList.add('hidden'); m.classList.remove('flex'); }
      if (b) b.setAttribute('aria-expanded', 'false');
    }
    function toggleAttachMenu(ev) {
      ev?.stopPropagation();
      const m = document.getElementById('attach-menu');
      const b = document.getElementById('attach-plus-btn');
      if (!m) return;
      const open = m.classList.contains('hidden');
      if (open) {
        m.classList.remove('hidden');
        m.classList.add('flex');
        if (b) b.setAttribute('aria-expanded', 'true');
      } else {
        closeAttachMenu();
      }
    }
    document.addEventListener('click', (ev) => {
      const m = document.getElementById('attach-menu');
      if (m && !m.classList.contains('hidden') && !ev.target.closest('#attach-menu') && !ev.target.closest('#attach-plus-btn')) {
        closeAttachMenu();
      }
    });

    function updateSlashTriggerVisibility(text) {
      const btn = document.getElementById('slash-trigger-btn');
      if (!btn) return;
      const v = String(text ?? '');
      const isSlash = v.startsWith('/') && !v.includes(' ') && !v.includes('\n');
      const visible = v.length === 0 || isSlash;
      btn.style.width = visible ? '1.5rem' : '0';
      btn.style.marginRight = visible ? '0.5rem' : '0';
      btn.style.opacity = visible ? '1' : '0';
      btn.style.transform = visible ? 'scale(1)' : 'scale(0.75)';
      btn.style.pointerEvents = visible ? 'auto' : 'none';
      btn.classList.toggle('text-primary', isSlash);
    }

    function toggleSlashTrigger() {
      const input = document.getElementById('prompt-input');
      if (!input) return;
      const val = input.value || '';
      if (val.startsWith('/') && !val.includes(' ') && !val.includes('\n')) {
        input.value = '';
      } else {
        input.value = '/';
      }
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
    }

    function hideComposerSuggest() {
      const box = document.getElementById('composer-suggest');
      if (box) { box.classList.add('hidden'); box.classList.remove('flex'); box.innerHTML = ''; }
      suggestMode = null;
    }

    async function insertTemplate(template) {
      const content = await LoroTemplates.fill(template);
      if (content === null) return;
      promptEl.value = content;
      promptEl.dispatchEvent(new Event('input', { bubbles: true }));
      promptEl.focus();
    }

    function applyComposerSuggest(val) {
      const text = promptEl.value;
      saveDraftForConversation(activeConversationId, text);
      const cur = promptEl.selectionStart || text.length;
      if (suggestMode === 'slash') {
        const match = SLASH_CMDS.find(c => c.cmd === val);
        if (match && match.kind === 'prompt' && match.content) {
          hideComposerSuggest();
          insertTemplate(match.content);
          return;
        } else if (match && match.kind === 'ui') {
          promptEl.value = '';
          hideComposerSuggest();
          runLocalSlashCommand(match.cmd);
          return;
        } else {
          promptEl.value = val + ' ';
        }
      } else if (suggestMode === 'file') {
        const before = text.slice(0, cur).replace(/@[^\s@]*$/, `@${val} `);
        promptEl.value = before + text.slice(cur);
      }
      hideComposerSuggest();
      promptEl.focus();
    }

    const promptEl = document.getElementById('prompt-input');
    promptEl.addEventListener('input', async () => {
      const text = promptEl.value;
      updateSlashTriggerVisibility(text);
      saveDraftForConversation(activeConversationId, text);
      const cur = promptEl.selectionStart || text.length;
      const before = text.slice(0, cur);
      const box = document.getElementById('composer-suggest');
      if (before.startsWith('/') && !before.includes(' ') && !before.includes('\n')) {
        await refreshSlashCommands();
        const q = before.toLowerCase();
        const matches = SLASH_CMDS
          .filter(c => c.cmd.startsWith(q))
          .sort((a, b) => {
            const aEnd = (a.kind === 'prompt' || a.kind === 'skill' || a.group === 'prompt' || a.group === 'skill') ? 1 : 0;
            const bEnd = (b.kind === 'prompt' || b.kind === 'skill' || b.group === 'prompt' || b.group === 'skill') ? 1 : 0;
            if (aEnd !== bEnd) return aEnd - bEnd;
            return a.cmd.toLowerCase().localeCompare(b.cmd.toLowerCase());
          });
        if (matches.length) {
          suggestMode = 'slash';
          box.innerHTML = matches.map(m => `
            <button type="button" onclick="applyComposerSuggest(${jsArg(m.cmd)})" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap w-full flex items-center justify-between gap-3">
              <span class="font-code text-[12px] text-primary font-medium shrink-0 max-w-[42%] truncate">${esc(m.cmd)}</span>
              <span class="text-[11px] text-on-surface-variant text-right leading-snug line-clamp-2">${esc(m.desc)}</span>
            </button>`).join('');
          box.classList.remove('hidden');
          box.classList.add('flex');
          highlightSuggest(0);
          return;
        }
      }
      const atMatch = before.match(/(?:^|\s)@([^\s@]*)$/);
      if (atMatch) {
        const q = atMatch[1] || '';
        clearTimeout(suggestDebounce);
        suggestDebounce = setTimeout(async () => {
          try {
            const params = new URLSearchParams({ q, limit: '15' });
            if (activeWorkdir) params.set('workdir', activeWorkdir);
            const res = await apiFetch(`/fs/files?${params.toString()}`);
            if (!res.ok) return;
            const d = await res.json();
            const files = d.files || [];
            if (!files.length) { hideComposerSuggest(); return; }
            suggestMode = 'file';
            box.innerHTML = files.map(f => `
              <button type="button" onclick="applyComposerSuggest(${jsArg(f)})" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap justify-start w-full flex items-center gap-2">
                <span class="material-symbols-outlined text-[15px] text-primary shrink-0" aria-hidden="true">description</span>
                <span class="font-code text-[12px] text-on-surface truncate">${esc(f)}</span>
              </button>`).join('');
            box.classList.remove('hidden');
            box.classList.add('flex');
            highlightSuggest(0);
          } catch (_) {}
        }, 160);
        return;
      }
      hideComposerSuggest();
    });

    /** Keyboard choice in the open suggestion list: the highlighted item is the one Enter or Tab picks. */
    let suggestIndex = 0;
    function suggestItems() {
      return Array.from(document.getElementById('composer-suggest')?.querySelectorAll('button') || []);
    }
    function suggestOpen() {
      const box = document.getElementById('composer-suggest');
      return Boolean(box && !box.classList.contains('hidden') && suggestItems().length);
    }
    function highlightSuggest(index) {
      const items = suggestItems();
      if (!items.length) return;
      suggestIndex = (index + items.length) % items.length;
      items.forEach((btn, i) => {
        const on = i === suggestIndex;
        btn.classList.toggle('bg-surface-container-high', on);
        btn.classList.toggle('ring-1', on);
        btn.classList.toggle('ring-primary/50', on);
        btn.setAttribute('aria-selected', on ? 'true' : 'false');
        if (on) btn.scrollIntoView({ block: 'nearest' });
      });
    }

    /** Up/down recall of what was sent in this conversation. Active only from an empty box, and only
     *  while the box still shows the last recalled text; moving the caret or typing ends it. */
    let historyNav = null; // { pos: -1 = empty box, 0 = newest sent, …, text: value shown }
    function sentPromptsNewestFirst() {
      return messages.filter(m => m.role === 'user' && String(m.text || '').trim()).map(m => m.text).reverse();
    }
    function recallPrompt(older) {
      const sent = sentPromptsNewestFirst();
      const active = historyNav && promptEl.value === historyNav.text;
      if (!active) {
        if (!older || promptEl.value !== '' || !sent.length) return false;
        historyNav = { pos: -1, text: '' };
      }
      const pos = historyNav.pos;
      const next = Math.min(Math.max(pos + (older ? 1 : -1), -1), sent.length - 1);
      if (next === pos) return true;
      const text = next === -1 ? '' : sent[next];
      historyNav = { pos: next, text };
      promptEl.value = text;
      promptEl.setSelectionRange(text.length, text.length);
      saveDraftForConversation(activeConversationId, text);
      updateSlashTriggerVisibility(text);
      return true;
    }

    promptEl.addEventListener('mousedown', () => { historyNav = null; });

    promptEl.addEventListener('keydown', (e) => {
      // While an IME composes (Japanese, Chinese, dead-key accents) Enter and the arrows belong to it.
      if (e.isComposing || e.keyCode === 229) return;
      if (suggestOpen()) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          e.preventDefault();
          highlightSuggest(suggestIndex + (e.key === 'ArrowDown' ? 1 : -1));
          return;
        }
        if ((e.key === 'Enter' && !e.shiftKey) || e.key === 'Tab') {
          e.preventDefault();
          suggestItems()[suggestIndex]?.click();
          return;
        }
      }
      if (e.key === 'Escape') { hideComposerSuggest(); return; }
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        if (recallPrompt(e.key === 'ArrowUp')) e.preventDefault();
        return;
      }
      if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) historyNav = null;
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        hideComposerSuggest();
        sendOrQueue();
      }
    });

    const HUGE_PASTE_CHARS = 20000;
    promptEl.addEventListener('paste', (e) => {
      const cb = e.clipboardData;
      if (!cb) return;
      const files = [];
      if (cb.items) {
        for (const item of cb.items) {
          if (item.kind === 'file') {
            const f = item.getAsFile();
            if (f) files.push(f);
          }
        }
      } else if (cb.files && cb.files.length) {
        files.push(...cb.files);
      }
      // UX-10: a huge paste goes as a text attachment, not into the box.
      const pasted = cb.getData('text/plain');
      if (!files.length && pasted.length > HUGE_PASTE_CHARS) {
        e.preventDefault();
        uploadSelectedFiles([new File([pasted], `${LoroI18n.t('pasted')}.txt`, { type: 'text/plain' })]);
        return;
      }
      if (files.length) {
        if (!cb.getData('text/plain')) e.preventDefault();
        uploadSelectedFiles(files);
      }
    });

    // Files can be dropped anywhere on the conversation, not only on the input box.
    const composerBox = document.getElementById('composer-box');
    const dropArea = document.querySelector('.chat-main');
    const hasFiles = (e) => Array.from(e.dataTransfer?.types || []).includes('Files');
    const markDrop = (on) => composerBox.classList.toggle('border-primary', on);
    dropArea.addEventListener('dragover', (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      markDrop(true);
    });
    dropArea.addEventListener('dragleave', (e) => {
      if (!dropArea.contains(e.relatedTarget)) markDrop(false);
    });
    dropArea.addEventListener('drop', (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      markDrop(false);
      if (e.dataTransfer.files.length) uploadSelectedFiles(e.dataTransfer.files);
    });

    let deferredInstallPrompt = null;
    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      deferredInstallPrompt = e;
      const btn = document.getElementById('pwa-install-btn');
      if (btn) {
        btn.classList.remove('hidden');
        btn.classList.add('inline-flex');
      }
    });
    window.addEventListener('appinstalled', () => {
      deferredInstallPrompt = null;
      const btn = document.getElementById('pwa-install-btn');
      if (btn) {
        btn.classList.add('hidden');
        btn.classList.remove('inline-flex');
      }
    });
    async function installPwaApp() {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      await deferredInstallPrompt.userChoice;
      deferredInstallPrompt = null;
    }

    window.activeSafeMode = window.activeSafeMode || false;

    // With a mouse the folded toolbar opens a menu under its button; the sheet from the bottom is for touch screens.
    function foldedActionItems() {
      return [
        { icon: 'graphic_eq', label: 'Loro Live', run: () => openLiveModal() },
        { icon: 'search', label: LoroI18n.t('Search in this conversation'), run: () => toggleChatSearch(true), divider: true },
        { icon: 'volume_up', label: LoroI18n.t('Auto read aloud (TTS)'), run: () => toggleAutoTts() },
        { icon: 'swap_horiz', label: LoroI18n.t('Continue with another agent'), run: () => LoroRelay.open() },
        { icon: 'tune', label: LoroI18n.t('What is sent to the agent'), run: () => LoroContext.edit() },
        { icon: 'download', label: LoroI18n.t('Export conversation (.md)'), run: () => exportChatMarkdown(), divider: true },
        { icon: 'shield', label: LoroI18n.t('Safe mode (ask permission)'), run: () => toggleSafeMode() },
        { icon: 'contrast', label: LoroI18n.t('Switch light / dark theme'), run: () => toggleTheme() },
        { icon: 'key', label: LoroI18n.t('Set API token'), run: () => askToken(true) },
      ];
    }

    function openMobileActionsSheet(anchor = null) {
      if (anchor && matchMedia('(hover: hover) and (pointer: fine)').matches) {
        LoroMenu.open({ anchor, items: foldedActionItems(), key: 'folded-actions', label: LoroI18n.t('More') });
        return;
      }
      const lbl = document.getElementById('mobile-safe-label');
      if (lbl) lbl.textContent = window.activeSafeMode ? LoroI18n.t('On') : LoroI18n.t('Off');
      const dlg = document.getElementById('mobile-actions-dialog');
      if (dlg && typeof dlg.showModal === 'function') dlg.showModal();
    }

    function updateSafeModeBtn() {
      const btn = document.getElementById('safe-mode-btn');
      const icon = document.getElementById('safe-mode-icon');
      if (!btn || !icon) return;
      btn.setAttribute('aria-pressed', String(Boolean(window.activeSafeMode)));
      if (window.activeSafeMode) {
        btn.classList.add('bg-warning/20', 'text-warning');
        btn.title = LoroI18n.t('Safe mode on (asks first)');
      } else {
        btn.classList.remove('bg-warning/20', 'text-warning');
        btn.title = LoroI18n.t('Safe mode off (automatic permissions)');
      }
    }

    let safeModeSaving = false;

    async function toggleSafeMode(next = !window.activeSafeMode) {
      if (safeModeSaving) return;
      safeModeSaving = true;
      try {
        const res = await apiFetch('/session', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ safe_mode: next }),
        });
        if (!res.ok) throw new Error(LoroI18n.t('Could not save safe mode.'));
        window.activeSafeMode = next;
      } catch (_) {
        await LoroDialog.alert({ title: LoroI18n.t('Could not save safe mode.') });
      } finally {
        safeModeSaving = false;
        updateSafeModeBtn();
      }
    }

    // The decision only counts as given once the server says it reached the agent; until then the buttons wait.
    // `shownId` is the request the clicked card showed: if the list changed since it was drawn (another chat,
    // a reload) and that index now holds another request, nothing is answered (WEB-20).
    async function respondPermission(msgIdx, approved, note = '', shownId = null) {
      const m = messages[msgIdx];
      const pr = m && m.permissionRequest;
      if (!pr || pr.sending || (pr.resolved !== null && pr.resolved !== undefined)) return;
      if (shownId !== null && (pr.request_id || '') !== shownId) { renderMessages(false); return; }
      pr.sending = true;
      renderMessages(false);
      let outcome = 'unreachable';
      try {
        const res = await apiFetch('/chat/permission', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ request_id: pr.request_id || '', approved: Boolean(approved), explanation: note }),
        });
        if (res.ok) outcome = (await res.json()).ok ? 'given' : 'stale';
      } catch (_) {}
      pr.sending = false;
      if (outcome === 'given') {
        pr.resolved = Boolean(approved);
      } else if (outcome === 'stale') {
        // Nobody waits for it any more (answered elsewhere or withdrawn); the next executor's, if any, takes its place (72).
        m.permissionRequest = m.permissionQueue?.length ? m.permissionQueue.shift() : null;
        window.LoroToast?.show({ icon: 'info', message: LoroI18n.t('This permission is no longer pending.') });
      } else {
        window.LoroToast?.show({ icon: 'error', message: LoroI18n.t("It didn't reach the Mac. Try again.") });
      }
      renderMessages(false);
    }

    function _draftKey(cid) {
      return `loro_draft_${cid || '__new__'}`;
    }

    function saveDraftForConversation(cid, valueOverride = null) {
      try {
        const el = document.getElementById('prompt-input');
        const val = valueOverride !== null ? valueOverride : (el ? el.value : '');
        if (val && val.trim()) {
          localStorage.setItem(_draftKey(cid), val);
        } else {
          localStorage.removeItem(_draftKey(cid));
        }
      } catch (_) {}
    }

    /** What was typed before the page knew its conversation belongs to the one that has just loaded. */
    function adoptTypedDraft(cid) {
      const typed = document.getElementById('prompt-input')?.value || '';
      if (!cid || !typed.trim()) return;
      clearDraftForConversation(null);
      saveDraftForConversation(cid, typed);
    }

    function restoreDraftForConversation(cid) {
      try {
        const el = document.getElementById('prompt-input');
        if (!el) return;
        el.value = localStorage.getItem(_draftKey(cid)) || '';
      } catch (_) {}
    }

    function clearDraftForConversation(cid) {
      try {
        localStorage.removeItem(_draftKey(cid));
      } catch (_) {}
    }

    function editAndResendPrompt(idx) {
      const m = messages[idx];
      if (!m || m.role !== 'user') return;
      const input = document.getElementById('prompt-input');
      if (!input) return;
      input.value = m.text || '';
      saveDraftForConversation(activeConversationId, input.value);
      messages = messages.slice(0, idx);
      renderMessages();
      input.focus();
    }

    let _chatSearchMatches = [];
    let _chatSearchIndex = 0;

    function toggleChatSearch(force, { focus = true } = {}) {
      const bar = document.getElementById('chat-search-bar');
      const inp = document.getElementById('chat-search-input');
      if (!bar) return;
      const open = typeof force === 'boolean' ? force : bar.classList.contains('hidden');
      setUiPreference('chat_search_open', open);
      if (open) {
        bar.classList.remove('hidden');
        if (inp && focus) { inp.focus(); inp.select(); }
      } else {
        bar.classList.add('hidden');
        if (inp) inp.value = '';
        runChatSearch('');
      }
    }

    function runChatSearch(query) {
      const box = document.getElementById('messages');
      const cnt = document.getElementById('chat-search-count');
      if (!box) return;
      const q = (query || '').trim().toLowerCase();
      _chatSearchMatches = [];
      _chatSearchIndex = 0;
      const children = Array.from(box.children);
      for (const el of children) {
        el.classList.remove('ring-2', 'ring-primary', 'rounded-xl');
        if (q && (el.textContent || '').toLowerCase().includes(q)) {
          _chatSearchMatches.push(el);
        }
      }
      if (_chatSearchMatches.length) {
        _highlightChatMatch(0);
      } else if (cnt) {
        cnt.textContent = '0/0';
      }
    }

    function _highlightChatMatch(idx) {
      const cnt = document.getElementById('chat-search-count');
      if (!_chatSearchMatches.length) return;
      _chatSearchMatches.forEach(el => el.classList.remove('ring-2', 'ring-primary', 'rounded-xl'));
      _chatSearchIndex = ((idx % _chatSearchMatches.length) + _chatSearchMatches.length) % _chatSearchMatches.length;
      const target = _chatSearchMatches[_chatSearchIndex];
      target.classList.add('ring-2', 'ring-primary', 'rounded-xl');
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
      if (cnt) cnt.textContent = `${_chatSearchIndex + 1}/${_chatSearchMatches.length}`;
    }

    function stepChatSearch(delta) {
      if (_chatSearchMatches.length) _highlightChatMatch(_chatSearchIndex + delta);
    }


    function exportChatMarkdown() {
      if (!messages.length) return;
      const lines = [LoroI18n.t('# Loro conversation\n')];
      for (const m of messages) {
        const who = m.role === 'user' ? (LoroI18n.locale() === 'en-US' ? '## User' : '## Usuario') : `## ${LoroI18n.t('Assistant')}`;
        lines.push(`${who}\n\n${(m.text || '').trim()}\n`);
      }
      const md = lines.join('\n---\n\n');
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `loro-chat-${(activeConversationId || 'sesion').slice(0, 12)}.md`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }

    // Boot after every script (relay, knowledge, orchestrator) has loaded: they come after this one.
    document.addEventListener('DOMContentLoaded', async () => {
      syncAutoTtsIcon();
      const mobileLayout = window.matchMedia('(max-width: 767px)');
      const restoreSidebar = () => {
        if (mobileLayout.matches && !document.querySelector('.chat-main').inert) {
          toggleSidebar(getUiPreference('sidebar_open', 'false') === 'true');
        } else if (sidebarDocked.matches) {
          // A tablet starts with the menu folded; a desktop with it open, until the user chooses.
          const saved = getUiPreference('sidebar_collapsed', '');
          setSidebarCollapsed(saved === '' ? innerWidth < 1200 : saved === 'true', false);
          syncToolsLayout();
        } else {
          syncToolsLayout();
        }
      };
      sidebarDocked.addEventListener('change', restoreSidebar);
      mobileLayout.addEventListener('change', restoreSidebar);
      restoreSidebar();
      if (getUiPreference('chat_search_open', 'false') === 'true') {
        toggleChatSearch(true, { focus: false });
      }
      await ensureToken();
      connectWs();
      await loadContext();
      if (getUiPreference('rp_open', 'false') === 'true' && !rightPanelOpen) toggleRightPanel(true);
      LoroRelay.resume();  // re-attach to a relay that was running when the page closed
      LoroRelay.showInterrupted();
      if (location.hash === '#orchestrator-settings') {  // the link of Settings › Automation (adversarial cross review)
        history.replaceState(null, '', location.pathname + location.search);
        LoroOrch.openSettings();
      }
    });
