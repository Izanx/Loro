const LoroTerminal = (() => {
  const panel = document.getElementById('rp-terminal-live');
  const legacy = document.getElementById('rp-console-legacy');
  let project = '';
  let sessions = [];
  let profiles = [];
  let selected = '';
  let cursor = 0;
  let screen = null; // the xterm.js screen, made once and moved into each rendering of the panel
  const host = Object.assign(document.createElement('div'), {
    className: 'lo-terminal font-code flex-1 min-h-0 mx-3 rounded-xl border border-outline-variant p-2 overflow-hidden',
  });
  host.dataset.terminalOutput = '';
  host.dataset.wheelFree = '';
  host.dataset.noI18n = '';
  host.setAttribute('aria-label', 'Terminal output');
  let outbox = '';
  let flushing = false;
  let resizing;
  let lastInput = 0;
  let timer;
  let generation = 0;
  let showing = false;
  let profileNote = '';
  const drafts = new Map();
  const cleared = new Map();  // session -> cursor it was cleared at
  const finished = new Map(); // session -> long commands already announced
  let searching = false;
  let query = '';
  let results = '';
  let ctrl = false;
  let watcher;
  const highlights = () => localStorage.getItem('loro_term_highlight') !== 'false';
  const KEYS = [
    ['Esc', '\x1b'], ['Tab', '\t'], ['Ctrl', 'ctrl'], ['Ctrl+C', '\x03'], ['Ctrl+D', '\x04'], ['↑', '\x1b[A'], ['Paste', 'paste'],
    ['Ctrl+Z', '\x1a'], ['Ctrl+L', '\x0c'], ['Home', '\x1b[H'], ['End', '\x1b[F'], ['←', '\x1b[D'], ['↓', '\x1b[B'], ['→', '\x1b[C'],
  ];

  function history() {
    try { return JSON.parse(localStorage.getItem(`loro_term_history:${project}`) || '[]'); } catch (_) { return []; }
  }
  // WEB-11: the same filter as the Android app (ADF-08): assignments of keys, Authorization/Bearer, user:pass@ in URLs, -pPASSWORD.
  const SECRET_IN_COMMAND = /(pass(word|wd)?|token|secret|api[_-]?key|access[_-]?key|private[_-]?key|credential)[\w-]*\s*[=:]|authorization\s*:|bearer\s+\S|:\/\/[^/\s:@]+:[^/\s@]+@|\s-p\S|--(password|token|secret)\b/i;
  // Only what was typed at the prompt is kept: an answer to a program (a password) never is.
  function remember(command) {
    if (!command.trim() || command.startsWith(' ') || SECRET_IN_COMMAND.test(command)) return;
    const next = [command, ...history().filter(item => item !== command)].slice(0, 50);
    localStorage.setItem(`loro_term_history:${project}`, JSON.stringify(next));
  }

  function endpoint(path = '', extra = {}) {
    return `/terminal/${path || 'sessions'}?${new URLSearchParams({ project, ...extra })}`;
  }
  async function request(url, data, method = 'POST') {
    const response = await apiFetch(url, method === 'DELETE' ? { method } : data ? {
      method, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, ...data }),
    } : {});
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || LoroI18n.t('Terminal error.'));
    return payload;
  }
  function status(message) {
    const el = panel.querySelector('[data-terminal-status]');
    if (el) el.textContent = message;
  }

  function tab(session) {
    const dot = !session.running ? 'bg-outline' : session.busy ? 'bg-warning animate-pulse' : 'bg-success';
    return `<button type="button" class="btn btn-ghost btn-sm gap-1.5 shrink-0" data-terminal="select" data-id="${esc(session.id)}"
      aria-pressed="${selected === session.id}" title="${esc(session.busy ? LoroI18n.t('Running a command') : session.name)}">
      <span class="inline-block w-2 h-2 rounded-full ${dot}" aria-hidden="true"></span>${esc(session.name)}${session.running ? '' : ' · ' + LoroI18n.t('finished')}</button>`;
  }

  function renderTabs() {
    const bar = panel.querySelector('[data-terminal-tabs]');
    if (bar) bar.innerHTML = `<button type="button" class="btn btn-ghost btn-sm shrink-0" data-terminal="new"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">add</span>Terminal</button>${sessions.map(tab).join('')}`;
  }

  function render() {
    const btn = (icon, label, action, attrs = '') => `<button type="button" class="btn btn-ghost btn-sm shrink-0 gap-1.5" data-terminal="${action}" ${attrs}><span class="material-symbols-outlined text-[16px]" aria-hidden="true">${icon}</span>${esc(label)}</button>`;
    const tool = (icon, label, action, pressed = null) => `<button type="button" class="btn btn-ghost btn-sm btn-square shrink-0 ${pressed ? 'text-primary' : ''}"
      data-terminal="${action}" title="${esc(LoroI18n.t(label))}" aria-label="${esc(LoroI18n.t(label))}" ${pressed === null ? '' : `aria-pressed="${pressed}"`}>
      <span class="material-symbols-outlined" aria-hidden="true">${icon}</span></button>`;
    panel.innerHTML = `
      <div data-terminal-tabs class="shrink-0 flex gap-1 overflow-x-auto border-b border-outline-variant px-3 py-2"></div>
      <div class="shrink-0 flex items-center gap-1 overflow-x-auto px-3 py-2">
        ${btn('bookmark_add', LoroI18n.t('Save command'), 'profile')}${btn('preview', LoroI18n.t('Preview'), 'preview')}${profiles.map(profile => {
          const del = profile.source === 'saved'
            ? `<button type="button" class="btn btn-ghost btn-sm text-error" data-terminal="delete-profile" data-name="${esc(profile.name)}" aria-label="${LoroI18n.t('Delete')} ${esc(profile.name)}" title="Delete command">×</button>`
            : '';
          return `<span class="inline-flex items-center gap-0.5 shrink-0">${btn(profile.confirm ? 'warning' : 'play_arrow', profile.name, 'run', `data-name="${esc(profile.name)}" title="${esc(profile.command)}"`)}${del}</span>`;
        }).join('')}
      </div>
      ${selected ? `<div class="shrink-0 flex items-center gap-1 overflow-x-auto px-3 pb-2">
        ${tool('search', 'Search the output', 'search', searching)}
        ${tool('format_color_text', 'Highlight errors and warnings', 'highlight', highlights())}
        ${tool('vertical_align_bottom', 'Go to the end', 'end')}
        ${tool('history', 'Recent commands', 'history')}
        ${tool('attach_file', 'Insert a file or screenshot', 'attach')}
        ${tool('mop', 'Clear the screen', 'clear')}
        ${tool('restart_alt', 'Restart this terminal', 'restart')}
        ${tool('add_comment', 'Add output to draft', 'send')}
        ${tool('close', 'Close session', 'close')}
        <input type="file" data-terminal-file class="hidden">
      </div>` : ''}
      ${selected && searching ? `<div class="shrink-0 flex items-center gap-1 px-3 pb-2">
        <input data-terminal-search aria-label="${esc(LoroI18n.t('Search the output'))}" placeholder="${esc(LoroI18n.t('Search…'))}" value="${esc(query)}" class="input input-bordered input-sm min-w-0 flex-1">
        <span data-terminal-count class="text-xs text-on-surface-variant whitespace-nowrap">${esc(results)}</span>
        ${tool('keyboard_arrow_up', 'Previous match', 'previous')}${tool('keyboard_arrow_down', 'Next match', 'next')}
      </div>` : ''}
      <p data-terminal-status role="status" class="px-3 text-xs text-on-surface-variant empty:hidden">${esc(profileNote)}</p>
      <p data-terminal-slot class="mx-3 text-sm text-on-surface-variant">${esc(LoroI18n.t('Open a terminal to run commands in the project.'))}</p>
      ${selected ? `<div data-no-i18n class="shrink-0 grid grid-cols-7 gap-1 px-3 py-2">
        ${KEYS.map(([label], index) => `<button type="button" class="btn btn-ghost btn-sm min-w-0 px-0 font-code ${label === 'Ctrl' && ctrl ? 'bg-primary-container text-on-primary-container' : ''}" data-terminal="key" data-key="${index}" ${label === 'Ctrl' ? `aria-pressed="${ctrl}"` : ''}>${esc(label === 'Paste' ? LoroI18n.t('Paste') : label)}</button>`).join('')}
      </div>
      <form class="flex items-center gap-2 p-2 border-t border-outline-variant">
        <input aria-label="Terminal input" name="command" autocomplete="off" placeholder="${esc(ctrl ? LoroI18n.t('Type a letter for Ctrl…') : LoroI18n.t('Command or input…'))}" class="input input-bordered input-sm min-w-0 flex-1 font-code">
        <button class="btn btn-primary btn-sm">${esc(LoroI18n.t('Send'))}</button>
      </form>` : ''}`;
    renderTabs();
    mount();
    const field = panel.querySelector('input[name="command"]');
    if (field) field.value = drafts.get(selected) || '';
  }

  // Puts the screen where the panel has just drawn its slot; the screen itself is made once and keeps its content.
  function mount() {
    const slot = panel.querySelector('[data-terminal-slot]');
    if (!selected || !slot) return;
    slot.replaceWith(host);
    if (!screen) {
      screen = LoroTerminalScreen.create(host, {
        data: typed,
        size: () => syncSize(),
        link: (kind, target) => openLink(kind, target).catch(error => status(LoroDialog.readable(error.message))),
        results: (index, count) => {
          results = count ? `${index + 1} / ${count}` : query ? LoroI18n.t('Nothing found.') : '';
          const el = panel.querySelector('[data-terminal-count]');
          if (el) el.textContent = results;
        },
      });
      screen.highlight(highlights());
    }
    requestAnimationFrame(() => { screen.fit(); syncSize(); });
  }

  // The PTY learns the size of the screen, so full-screen programs (vim, less, tmux) draw to fit.
  function syncSize() {
    clearTimeout(resizing);
    const id = selected;
    resizing = setTimeout(() => {
      if (!id || id !== selected || !screen || !host.clientWidth) return;
      request(endpoint(`sessions/${id}/resize`), screen.size()).catch(() => {});
    }, 150);
  }

  // What the user types in the screen goes to the shell in order, joined while a request is in flight.
  function typed(data) {
    if (!selected) return;
    if (ctrl && /^[a-z]$/i.test(data)) {
      data = String.fromCharCode(data.toUpperCase().charCodeAt(0) - 64);
      ctrl = false;
      render();
      screen?.focus();
    }
    outbox += data;
    flush();
  }
  async function flush() {
    if (flushing) return;
    flushing = true;
    try {
      while (outbox) {
        const text = outbox;
        outbox = '';
        lastInput = Date.now();
        await send(text);
        wake();
      }
    } catch (error) { status(LoroDialog.readable(error.message)); } finally { flushing = false; }
  }
  // Reads the output again at once: what was just typed answers within a blink.
  function wake() {
    if (!showing || !selected) return;
    clearTimeout(timer);
    timer = setTimeout(poll, 25);
  }

  function showMatch(step) {
    screen?.find(query, { backwards: step < 0 });
  }

  async function openLink(kind, target) {
    if (kind === 'file') return LoroWorkspace.openReference(target);
    const url = new URL(target);
    const local = ['localhost', '127.0.0.1', '0.0.0.0', '[::1]'].includes(url.hostname);
    const choice = await LoroDialog.choose({
      title: target,
      options: [{ value: 'copy', label: LoroI18n.t('Copy') }, { value: 'open', label: LoroI18n.t(local ? 'Preview' : 'Open'), primary: true }],
    });
    if (choice === 'copy') { try { await navigator.clipboard.writeText(target); } catch (_) {} }  // no clipboard outside https or localhost
    if (choice !== 'open') return;
    // A «localhost» page lives on the Mac: from another device it is only reached through the preview.
    if (local) await LoroPreview.open(project, Number(url.port || 80), url.pathname.slice(1) + url.search);
    else window.open(target, '_blank', 'noopener');
  }

  // The path of an uploaded file, quoted, ready to be used in a command.
  async function insertFile(file) {
    const body = new FormData();
    body.append('files', file, file.name || 'screenshot.png');
    const response = await apiFetch('/upload', { method: 'POST', body });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || LoroI18n.t('Terminal error.'));
    type(`'${data.files[0].path.replace(/'/g, `'\\''`)}' `);
  }

  // Full-screen programs (vim, less) ask for the arrows as «ESC O A» instead of «ESC [ A».
  function applicationKey(key) {
    return screen?.term.modes.applicationCursorKeysMode && /^\x1b\[[ABCDHF]$/.test(key) ? `\x1bO${key[2]}` : key;
  }

  function type(text) {
    const field = panel.querySelector('input[name="command"]');
    if (!field) return;
    field.value += (field.value && !field.value.endsWith(' ') ? ' ' : '') + text;
    drafts.set(selected, field.value);
    field.focus();
  }

  // Follows every terminal while the panel is open or something is running, to announce what finishes.
  async function watch() {
    clearTimeout(watcher);
    if (!project) return;
    try {
      const list = (await request(endpoint())).sessions;
      for (const session of list) {
        if (finished.has(session.id) && session.finished > finished.get(session.id)) announce(session);
        finished.set(session.id, session.finished);
      }
      const changed = JSON.stringify(list.map(s => [s.id, s.running, s.busy])) !== JSON.stringify(sessions.map(s => [s.id, s.running, s.busy]));
      sessions = list;
      if (changed) renderTabs();
    } catch (_) { /* The output poll already reports errors. */ }
    if (showing || sessions.some(session => session.busy)) watcher = setTimeout(watch, 2000);
  }

  function announce(session) {
    const message = `${LoroI18n.t('A command has finished in the terminal')} «${session.name}»`;
    window.LoroToast?.show({ message, icon: 'terminal' });
    if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
      try { new Notification('Loro', { body: message, icon: '/icon-192.png' }); } catch (_) {}
    }
  }

  panel.addEventListener('input', event => {
    if (selected && event.target.matches('[name="command"]')) drafts.set(selected, event.target.value);
    if (event.target.matches('[data-terminal-search]')) {
      query = event.target.value;
      screen?.find(query, { incremental: true });
    }
  });
  panel.addEventListener('keydown', event => {
    if (event.target.matches('[data-terminal-search]') && event.key === 'Enter') {
      event.preventDefault();
      showMatch(event.shiftKey ? -1 : 1);
    }
    // «Ctrl» stays pressed for one letter.
    if (ctrl && event.target.matches('[name="command"]') && /^[a-z]$/i.test(event.key)) {
      event.preventDefault();
      ctrl = false;
      render();
      send(String.fromCharCode(event.key.toUpperCase().charCodeAt(0) - 64)).catch(error => status(LoroDialog.readable(error.message)));
    }
  });
  panel.addEventListener('change', event => {
    const file = event.target.matches('[data-terminal-file]') && event.target.files[0];
    if (file) insertFile(file).catch(error => status(LoroDialog.readable(error.message)));
  });
  panel.addEventListener('paste', event => {
    const file = [...(event.clipboardData?.files || [])][0];
    if (file && selected) { event.preventDefault(); event.stopPropagation(); insertFile(file).catch(error => status(LoroDialog.readable(error.message))); }
  }, true); // before the screen reads the paste: a file is not text for the shell
  panel.addEventListener('dragover', event => { if (selected) event.preventDefault(); });
  panel.addEventListener('drop', event => {
    const file = event.dataTransfer?.files[0];
    if (file && selected) { event.preventDefault(); event.stopPropagation(); insertFile(file).catch(error => status(LoroDialog.readable(error.message))); }
  });
  let failures = 0;  // WEB-14: consecutive failed polls; the wait grows with them (up to 15 s)
  async function poll() {
    if (!showing || !selected) return;
    const turn = generation;
    let result;
    try {
      result = await request(endpoint(`sessions/${selected}`, { cursor }));
      failures = 0;
      if (turn !== generation || !showing) return;
      cursor = result.cursor;
      if (result.reset) screen?.reset();
      if (result.text) screen?.write(result.text);
      if (!result.running) return status(LoroI18n.t('Process finished ({}).').replace('{}', result.returncode ?? '—'));
    } catch (error) {
      failures += 1;
      if (turn === generation) status(LoroDialog.readable(error.message));
    }
    // Quick while a program answers what was just typed, relaxed when the terminal is quiet, slower and slower while it fails.
    const quiet = Date.now() - lastInput > 3000 && !result?.text;
    const wait = failures ? Math.min(15000, 500 * 2 ** failures) : quiet ? 350 : 60;
    if (turn === generation && showing) timer = setTimeout(poll, wait);
  }

  function select(id) {
    clearTimeout(timer);
    generation++;
    failures = 0;
    selected = id;
    cursor = cleared.get(id) || 0;
    ctrl = false;
    outbox = '';
    screen?.reset();
    render();
    poll();
  }

  async function send(text) {
    return selected ? request(endpoint(`sessions/${selected}/input`), { text }) : null;
  }

  panel.addEventListener('submit', event => {
    event.preventDefault();
    const field = event.target.elements.command;
    const text = field.value;
    field.value = '';
    drafts.delete(selected);
    send(text + '\r').then(result => { if (result?.at_prompt) remember(text); watch(); }).catch(error => status(LoroDialog.readable(error.message)));
  });

  panel.addEventListener('click', async event => {
    const link = event.target.closest('.vt-link');
    if (link) {
      event.preventDefault();
      openLink(link.dataset.kind, link.dataset.target).catch(error => status(LoroDialog.readable(error.message)));
      return;
    }
    const button = event.target.closest('[data-terminal]');
    if (!button) return;
    try {
      switch (button.dataset.terminal) {
        case 'new': {
          const name = await LoroDialog.ask({ title: LoroI18n.t('New terminal'), label: LoroI18n.t('Name'), value: LoroI18n.t('Console'), ok: LoroI18n.t('Open') });
          if (!name) return;
          const session = await request(endpoint(), { name });
          sessions.push(session);
          select(session.id);
          screen?.focus();
          break;
        }
        case 'select': select(button.dataset.id); screen?.focus(); break;
        case 'close':
          if (!(await LoroDialog.confirm({ title: LoroI18n.t('Close this terminal?'), message: LoroI18n.t('The session processes will stop.'), ok: LoroI18n.t('Close'), danger: true }))) return;
          await request(endpoint(`sessions/${selected}`), null, 'DELETE');
          sessions = sessions.filter(session => session.id !== selected);
          drafts.delete(selected);
          select(sessions[0]?.id || '');
          break;
        case 'key': {
          const [, key] = KEYS[button.dataset.key];
          if (key === 'ctrl') { ctrl = !ctrl; render(); panel.querySelector('input[name="command"]')?.focus(); }
          else if (key === 'paste') {
            const text = (await navigator.clipboard.readText()).replace(/\n+$/, '');
            if (text) screen.term.paste(text); // keeps «bracketed paste» for the program that asked for it
          } else typed(applicationKey(key));
          screen?.focus();
          break;
        }
        case 'search':
          searching = !searching;
          if (!searching) screen?.clearSearch();
          render();
          panel.querySelector('[data-terminal-search]')?.focus();
          break;
        case 'previous': showMatch(-1); break;
        case 'next': showMatch(1); break;
        case 'highlight': localStorage.setItem('loro_term_highlight', String(!highlights())); screen?.highlight(highlights()); render(); break;
        case 'end': screen?.term.scrollToBottom(); screen?.focus(); break;
        case 'history': {
          const recent = history().slice(0, 12);
          if (!recent.length) { status(LoroI18n.t('No commands yet.')); break; }
          const choice = await LoroDialog.choose({
            title: LoroI18n.t('Recent commands'),
            options: recent.map((command, index) => ({ value: String(index), label: command })),
          });
          if (choice !== null && choice !== undefined && choice !== '') type(recent[Number(choice)]);
          break;
        }
        case 'attach': panel.querySelector('[data-terminal-file]').click(); break;
        case 'clear': cleared.set(selected, cursor); screen?.reset(); syncSize(); break;
        case 'restart': {
          const current = sessions.find(session => session.id === selected);
          if (!current) return;
          if (current.busy && !(await LoroDialog.confirm({ title: LoroI18n.t('Restart this terminal?'), message: LoroI18n.t('The session processes will stop.'), ok: LoroI18n.t('Restart'), danger: true }))) return;
          await request(endpoint(`sessions/${selected}`), null, 'DELETE');
          const session = await request(endpoint(), { name: current.name });
          sessions = [...sessions.filter(item => item.id !== current.id), session];
          select(session.id);
          break;
        }
        case 'send': {
          const text = screen?.text(6000);
          const input = document.getElementById('prompt-input');
          if (text) {
            input.value = [input.value, text].filter(Boolean).join('\n\n');
            saveDraftForConversation(activeConversationId);
          }
          if (input.closest('[inert]')) toggleRightPanel(false);
          input.focus();
          break;
        }
        case 'preview': await LoroPreview.ask(project); break;
        case 'profile': {
          const name = await LoroDialog.ask({ title: LoroI18n.t('Save command'), label: LoroI18n.t('Name'), placeholder: 'tests', ok: LoroI18n.t('Next') });
          if (!name) return;
          const command = await LoroDialog.ask({ title: name, label: LoroI18n.t('Project command'), placeholder: 'npm test', ok: LoroI18n.t('Next') });
          if (!command) return;
          const answer = await LoroDialog.choose({
            title: LoroI18n.t('Ask before running?'),
            message: LoroI18n.t('Recommended for sensitive commands (deploy, push or restart).'),
            options: [{ value: 'no', label: LoroI18n.t('Run directly') }, { value: 'yes', label: LoroI18n.t('Ask for confirmation'), primary: true }],
          });
          if (!answer) return;
          const confirm = answer === 'yes';
          await request(endpoint('profiles'), { name, command, confirm });
          profiles = (await request(endpoint('profiles'))).profiles;
          render();
          break;
        }
        case 'delete-profile': {
          const targetName = button.dataset.name;
          if (!targetName) return;
          const ok = await LoroDialog.confirm({
            title: LoroI18n.t(`Delete “${targetName}”`),
            message: LoroI18n.t('This saved command will be removed from the project.'),
            ok: LoroI18n.t('Delete'),
            danger: true,
          });
          if (!ok) return;
          const url = endpoint('profiles') + `&name=${encodeURIComponent(targetName)}`;
          const res = await apiFetch(url, { method: 'DELETE' });
          if (!res.ok) throw new Error(LoroI18n.t('Could not delete the command.'));
          profiles = (await request(endpoint('profiles'))).profiles;
          render();
          break;
        }
        case 'run': {
          const profile = profiles.find(item => item.name === button.dataset.name);
          if (!profile) return;
          if (profile.confirm) {
            const ok = await LoroDialog.confirm({
              title: LoroI18n.t(`Run “${profile.name}”`),
              message: profile.command,
              ok: LoroI18n.t('Run'),
              danger: true,
            });
            if (!ok) return;
          }
          if (!selected) {
            const session = await request(endpoint(), { name: profile.name });
            sessions.push(session);
            select(session.id);
          }
          await send(profile.command + '\r');
          break;
        }
      }
    } catch (error) { status(LoroDialog.readable(error.message)); }
  });

  async function open() {
    const changed = project !== activeWorkdir;
    project = activeWorkdir;
    showing = true;
    if (changed) selected = '';
    const turn = ++generation;
    clearTimeout(timer);
    try {
      const result = await request(endpoint());
      if (turn !== generation) return;
      if (!result.supported) {
        legacy.classList.remove('hidden');
        panel.classList.add('hidden');
        return;
      }
      sessions = result.sessions;
      const previous = selected;
      const next = sessions.some(session => session.id === previous) ? previous : sessions[0]?.id || '';
      profiles = (await request(endpoint('profiles'))).profiles;
      if (turn !== generation) return;
      legacy.classList.add('hidden');
      panel.classList.remove('hidden');
      panel.classList.add('flex');
      if (changed || next !== previous) select(next);
      else {
        render();
        poll();
      }
      watch();
    } catch (error) {
      if (turn !== generation) return;
      panel.classList.add('hidden');
      legacy.classList.remove('hidden');
      profileNote = LoroDialog.readable(error.message);
    }
  }

  function hide() {
    showing = false;
    generation++;
    clearTimeout(timer);
  }
  return { open, hide };
})();
