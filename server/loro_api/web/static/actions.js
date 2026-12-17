// One list of the things the app can do (ESC-11). The command palette, the tooltips, the «?» help and the
// shortcut settings all read it, so a key is written in one place only.
//
// A shortcut is a text like "Alt+N", "Mod+K" (Cmd on a Mac, Ctrl elsewhere) or "Alt+Shift+L". Letters are
// matched by the physical key (`event.code`), because Option+letter types another character on a Mac.
window.LoroActions = (() => {
  const STORAGE_KEY = 'loro_shortcuts';
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform || '');

  // id, icon, English label (translated when shown), default shortcut, group, whether the palette lists it.
  const DEFINITIONS = [
    ['new-chat', 'add_comment', 'New conversation', 'Alt+N', 'Chat'],
    ['next-chat', 'arrow_forward', 'Next open conversation', 'Alt+]', 'Chat'],
    ['previous-chat', 'arrow_back', 'Previous open conversation', 'Alt+[', 'Chat'],
    ['search-chat', 'search', 'Search in this conversation', 'Mod+F', 'Chat'],
    ['stop', 'stop_circle', 'Stop the agent', 'Alt+S', 'Chat'],
    ['model', 'tune', 'Change model and effort', 'Alt+M', 'Chat'],
    ['live', 'graphic_eq', 'Loro Live', 'Alt+V', 'Chat'],
    ['palette', 'search', 'Go to…', 'Mod+K', 'Navigation', false],
    ['projects', 'create_new_folder', 'Open another project', 'Alt+P', 'Navigation'],
    ['inbox', 'inbox', 'Activity', 'Alt+I', 'Navigation'],
    ['toggle-sidebar', 'left_panel_open', 'Show or hide the menu', 'Alt+B', 'Layout'],
    ['toggle-tools', 'right_panel_open', 'Show or hide the tools panel', 'Alt+T', 'Layout'],
    ['focus-mode', 'center_focus_strong', 'Focus mode', 'Alt+Z', 'Layout'],
    ['split-chat', 'vertical_split', 'Split view', '', 'Layout'],
    ['density', 'density_small', 'Switch compact and normal density', 'Alt+Shift+D', 'Layout'],
    ['theme', 'contrast', 'Switch light and dark', 'Alt+Shift+L', 'Layout'],
    ['tab-files', 'folder', 'Files', 'Alt+E', 'Tools'],
    ['tab-diff', 'difference', 'Diffs', 'Alt+G', 'Tools'],
    ['tab-terminal', 'terminal', 'Terminal', 'Alt+R', 'Tools'],
    ['tab-preview', 'preview', 'Preview', 'Alt+W', 'Tools'],
    ['tab-artifacts', 'auto_awesome_motion', 'Artifacts', '', 'Tools'],
    ['tab-team', 'groups', 'Subagents team', '', 'Tools'],
    ['expand-tools', 'fullscreen', 'Expand tools', 'Alt+Shift+T', 'Tools'],
    ['knowledge', 'psychology', 'Knowledge', '', 'More'],
    ['context', 'tune', 'What is sent to the agent', '', 'More'],
    ['context-defaults', 'tune', 'What is sent by default', '', 'More'],
    ['schedules', 'schedule', 'Scheduled tasks', '', 'More'],
    ['news', 'new_releases', 'What is new', '', 'More'],
    ['prompts', 'bookmarks', 'Saved prompts', '', 'More'],
    ['settings', 'settings', 'Settings', 'Alt+,', 'More'],
    ['help', 'keyboard', 'Keyboard shortcuts', '?', 'More'],
  ];

  const actions = DEFINITIONS.map(([id, icon, label, keys, group, inPalette = true]) =>
    ({ id, icon, label, defaults: keys, group, inPalette, run: null }));
  const byId = new Map(actions.map((action) => [action.id, action]));

  function overrides() {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') || {}; } catch (_) { return {}; }
  }

  function shortcutOf(id) {
    const own = overrides();
    return Object.prototype.hasOwnProperty.call(own, id) ? own[id] : (byId.get(id)?.defaults || '');
  }

  function setShortcut(id, combo) {
    const own = overrides();
    if (combo === (byId.get(id)?.defaults || '')) delete own[id];
    else own[id] = combo;
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(own)); } catch (_) { /* private mode */ }
  }

  function resetShortcuts() {
    try { localStorage.removeItem(STORAGE_KEY); } catch (_) { /* private mode */ }
  }

  /** The action that already uses `combo`, other than `exceptId`. */
  function conflictOf(combo, exceptId = '') {
    if (!combo) return null;
    return actions.find((action) => action.id !== exceptId && shortcutOf(action.id) === combo) || null;
  }

  // "Alt+Shift+N" -> what a person reads: ⌥⇧N on a Mac, Alt+Shift+N elsewhere.
  function label(combo) {
    if (!combo) return '';
    const parts = combo.split('+');
    const key = parts.pop() || '+';
    const names = parts.map((part) => (part === 'Mod' ? (isMac ? '⌘' : 'Ctrl')
      : part === 'Alt' && isMac ? '⌥' : part === 'Shift' && isMac ? '⇧' : part));
    return isMac ? [...names, key.toUpperCase()].join('') : [...names, key.length === 1 ? key.toUpperCase() : key].join('+');
  }

  const CODES = { '[': 'BracketLeft', ']': 'BracketRight', ',': 'Comma', '.': 'Period', '/': 'Slash', '-': 'Minus', '=': 'Equal', ';': 'Semicolon', '\\': 'Backslash' };

  function matches(event, combo) {
    if (!combo) return false;
    const parts = combo.split('+');
    const key = parts.pop() || '+';
    const wantAlt = parts.includes('Alt');
    const wantShift = parts.includes('Shift');
    const wantMod = parts.includes('Mod');
    if (key === '?') return !wantAlt && !wantMod && event.key === '?';
    if (event.altKey !== wantAlt || event.shiftKey !== wantShift) return false;
    if ((event.ctrlKey || event.metaKey) !== wantMod) return false;
    const code = /^[a-z]$/i.test(key) ? `Key${key.toUpperCase()}` : /^\d$/.test(key) ? `Digit${key}` : CODES[key] || key;
    return event.code === code;
  }

  /** A pressed key as a shortcut text, or '' while only a modifier is down. */
  function comboOf(event) {
    if (['Alt', 'Shift', 'Control', 'Meta'].includes(event.key)) return '';
    const code = event.code || '';
    const key = /^Key[A-Z]$/.test(code) ? code.slice(3) : /^Digit\d$/.test(code) ? code.slice(5)
      : Object.entries(CODES).find(([, name]) => name === code)?.[0] || '';
    if (!key) return '';
    const mods = [(event.ctrlKey || event.metaKey) ? 'Mod' : '', event.altKey ? 'Alt' : '', event.shiftKey ? 'Shift' : ''].filter(Boolean);
    return [...mods, key].join('+');
  }

  function editable(target) {
    return Boolean(target?.closest?.('input, textarea, select, [contenteditable="true"], .cm-editor, #rp-terminal-live'));
  }

  /** The chat page says what each action does; the settings page only needs the list. */
  function bind(id, run) {
    const action = byId.get(id);
    if (action) action.run = run;
  }

  function run(id) {
    const action = byId.get(id);
    if (action?.run) action.run();
    return Boolean(action?.run);
  }

  window.addEventListener('keydown', (event) => {
    if (event.defaultPrevented || event.isComposing || document.querySelector('dialog[open] [data-shortcut-capture]')) return;
    for (const action of actions) {
      const combo = shortcutOf(action.id);
      if (!combo || !action.run || !matches(event, combo)) continue;
      // A plain «?» is a character: it only opens the help when nobody is typing.
      if (combo === '?' && editable(event.target)) return;
      // In the terminal and the code editor the keys belong to them.
      if (event.target?.closest?.('.cm-editor, #rp-terminal-live')) return;
      event.preventDefault();
      action.run();
      return;
    }
  });

  const escapeHtml = (text) => String(text ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const t = (text) => (window.LoroI18n ? LoroI18n.t(text) : text);

  /** «?»: every shortcut, by group. */
  function showHelp() {
    const panel = LoroDialog.panel({ title: t('Keyboard shortcuts'), icon: 'keyboard', width: 560 });
    const groups = [...new Set(actions.map((action) => action.group))];
    panel.body.innerHTML = groups.map((group) => {
      const rows = actions.filter((action) => action.group === group && shortcutOf(action.id));
      if (!rows.length) return '';
      return `<section class="mb-3"><h3 class="mb-1 font-label text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant">${escapeHtml(t(group))}</h3>
        ${rows.map((action) => `<div class="flex items-center justify-between gap-3 py-1.5 text-[13px] text-on-surface">
          <span class="flex items-center gap-2"><span class="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden="true">${escapeHtml(action.icon)}</span>${escapeHtml(t(action.label))}</span>
          <kbd class="lo-kbd">${escapeHtml(label(shortcutOf(action.id)))}</kbd></div>`).join('')}</section>`;
    }).join('') + `<a href="/setup#chat" class="font-label text-[12px] text-primary hover:underline">${escapeHtml(t('Change shortcuts in Settings'))}</a>`;
  }

  return {
    showHelp, escapeHtml,
    list: () => actions.slice(),
    get: (id) => byId.get(id),
    bind, run, shortcutOf, setShortcut, resetShortcuts, conflictOf, label, comboOf, matches,
    isMac,
    /** «Alt+N» of an action as it is read, for tooltips and the palette. */
    hint: (id) => label(shortcutOf(id)),
  };
})();
