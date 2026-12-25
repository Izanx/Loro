// Cmd+K / Ctrl+K: jump to any action, project, conversation or file of the project (UI-04).
const LoroPalette = (() => {
  let dialog = null;

  // The actions come from the shared list (actions.js), with their shortcut; projects and chats follow.
  function commands() {
    const actions = LoroActions.list().filter((action) => action.inPalette && action.run).map((action) => ({
      icon: action.icon, label: LoroI18n.t(action.label), hint: LoroActions.hint(action.id), kind: 'action', run: () => action.run(),
    }));
    const projects = (projectsList || []).map(project => ({
      icon: 'folder_open', label: project.name || project.path, hint: LoroI18n.t('Project'), kind: 'project', run: () => selectProject(project.path),
    }));
    // UX-11: the conversations come first, those that need you on top, each saying what it does or waits for.
    const words = {
      waiting: 'Waiting for you', running: 'Working', changes: 'Changes waiting for your approval',
      failed: 'Ended with a problem', done: 'Finished',
    };
    const order = ['waiting', 'failed', 'changes', 'running', 'done'];
    const stateOf = (chat) => (typeof activity !== 'undefined' && activity.find(item => item.conversation_id === chat.id)?.state)
      || (chat.running ? 'running' : chat.has_unread ? 'done' : '');
    const rank = (state) => (order.includes(state) ? order.indexOf(state) : order.length);
    const chats = (conversationsList || []).filter(chat => !chat.archived).map((chat, index) => {
      const state = stateOf(chat);
      const age = chat.last_used ? LoroRecency.age(chat.last_used) : '';
      return {
        icon: state === 'waiting' ? 'pan_tool' : state === 'running' ? 'progress_activity' : state === 'failed' ? 'error' : 'chat_bubble',
        label: chat.title || chat.id,
        hint: [state ? LoroI18n.t(words[state]) : '', age].filter(Boolean).join(' · ') || LoroI18n.t('Conversation'),
        kind: 'chat', run: () => openSearchResult(chat.id, chat.engine || ''), sort: [rank(state), index],
      };
    }).sort((a, b) => a.sort[0] - b.sort[0] || a.sort[1] - b.sort[1]);
    return [...chats, ...actions, ...projects];
  }

  const plain = (text) => String(text).normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

  /** How well `query` fits `label`: lower is better; null when it does not fit at all. */
  function score(label, query) {
    const text = plain(label);
    const words = plain(query).split(/\s+/).filter(Boolean);
    let total = 0;
    for (const word of words) {
      const at = text.indexOf(word);
      if (at < 0) return null;
      total += at === 0 ? 0 : text[at - 1] === ' ' ? 1 : 3;
    }
    return total + text.length / 1000;
  }

  async function files(query) {
    if (query.length < 2 || !activeWorkdir) return [];
    try {
      const response = await apiFetch(`/workspace/search?${new URLSearchParams({ project: activeWorkdir, q: query, text: 'false' })}`);
      if (!response.ok) return [];
      return (await response.json()).matches.slice(0, 20).map(match => ({
        icon: 'description', label: match.path, hint: LoroI18n.t('File'), run: () => LoroWorkspace.openReference(match.path),
      }));
    } catch (_) { return []; }
  }

  function open() {
    if (dialog) return dialog.close();
    const made = LoroDialog.create(LoroI18n.t('Go to…'), 'wide');
    dialog = made.dialog;
    made.box.innerHTML = `<input data-query autocomplete="off" role="combobox" aria-expanded="true" aria-controls="palette-results" aria-autocomplete="list" aria-label="${LoroI18n.t('Go to…')}" placeholder="${LoroI18n.t('Go to…')} (${LoroI18n.t('type > for commands')})" class="input input-bordered w-full">
      <div data-results id="palette-results" data-no-i18n role="listbox" class="mt-2 max-h-[55vh] overflow-y-auto flex flex-col gap-0.5"></div>`;
    const input = dialog.querySelector('[data-query]');
    const list = dialog.querySelector('[data-results]');
    const all = commands();
    let shown = [];
    let chosen = 0;
    let round = 0;

    function paint() {
      list.innerHTML = shown.map((item, index) => `<button type="button" role="option" id="palette-option-${index}" data-index="${index}" aria-selected="${index === chosen}"
        class="btn btn-ghost btn-sm w-full justify-start gap-2 text-left font-normal ${index === chosen ? 'btn-active' : ''}">
        <span class="material-symbols-outlined text-[18px]" aria-hidden="true">${item.icon}</span>
        <span class="min-w-0 flex-1 truncate">${LoroSafe.esc(item.label)}</span><span class="${item.kind === 'action' && item.hint ? 'lo-kbd' : 'text-[11px] opacity-70'}">${LoroSafe.esc(item.hint || '')}</span></button>`).join('')
        || `<p class="p-2 text-sm text-on-surface-variant">${LoroI18n.t('Nothing found.')}</p>`;
      list.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
      if (shown.length) input.setAttribute('aria-activedescendant', `palette-option-${chosen}`);
      else input.removeAttribute('aria-activedescendant');
    }

    async function filter() {
      // A leading «>» asks for commands only, like in a code editor.
      const raw = input.value.trim();
      const onlyActions = raw.startsWith('>');
      const query = (onlyActions ? raw.slice(1) : raw).trim();
      const turn = ++round;
      const pool = onlyActions ? all.filter(item => item.kind === 'action') : all;
      shown = query
        ? pool.map(item => ({ item, rank: score(item.label, query) })).filter(entry => entry.rank !== null)
            .sort((a, b) => a.rank - b.rank).map(entry => entry.item).slice(0, 40)
        : pool.slice(0, 40);
      chosen = 0;
      paint();
      if (onlyActions) return;
      const found = await files(query);
      if (turn !== round || !found.length) return;
      shown = [...shown, ...found];
      paint();
    }

    const run = (index) => {
      const item = shown[index];
      if (!item) return;
      dialog.close();
      item.run();
    };
    input.addEventListener('input', filter);
    input.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        chosen = (chosen + (event.key === 'ArrowDown' ? 1 : -1) + shown.length) % (shown.length || 1);
        paint();
      } else if (event.key === 'Enter') { event.preventDefault(); run(chosen); }
    });
    list.addEventListener('click', (event) => {
      const target = event.target.closest('[data-index]');
      if (target) run(Number(target.dataset.index));
    });
    document.body.append(dialog);
    dialog.addEventListener('close', () => { dialog.remove(); dialog = null; }, { once: true });
    dialog.showModal();
    filter();
    input.focus();
  }

  return { open };
})();
