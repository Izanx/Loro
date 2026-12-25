/* Settings page: Search in the settings, section navigation and keyboard shortcuts. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    // ---------- UX-14: search in the settings ----------
    // Every section with a match shows, with just the cards that match; an empty box brings the section tabs back.
    // Every word of the query has to appear, in any order and ignoring accents, so a phrase that is not written
    // contiguously on the card still finds it (N-26).
    const searchFold = (text) => String(text || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ');
    function filterSettings() {
      const query = $('settings-search').value.trim().toLowerCase();
      const words = searchFold(query).split(' ').filter(Boolean);
      const matches = (text) => { const folded = searchFold(text); return words.every((word) => folded.includes(word)); };
      const cards = document.querySelectorAll('[data-section] article');
      cards.forEach((card) => card.classList.remove('hidden-by-search'));
      document.querySelectorAll('[data-section]').forEach((section) => section.classList.remove('hidden-by-search'));
      if (query.length < 2) {
        $('settings-search-count').textContent = '';
        showSection();
        return;
      }
      let found = 0;
      document.querySelectorAll('[data-section]').forEach((section) => {
        const own = [...section.querySelectorAll('article')];
        let hits = 0;
        own.forEach((card) => {
          const hit = matches(`${card.textContent} ${[...card.querySelectorAll('input, select, textarea')].map((field) => field.value || '').join(' ')}`);
          card.classList.toggle('hidden-by-search', !hit);
          if (hit) hits++;
        });
        const headerHit = !own.length && matches(section.textContent);
        found += hits + (headerHit ? 1 : 0);
        section.classList.toggle('hidden', !(hits || headerHit));
      });
      $('settings-search-count').textContent = found ? String(found) : LoroI18n.t('No results');
    }
    document.addEventListener('DOMContentLoaded', () => {
      const style = document.createElement('style');
      style.textContent = '.hidden-by-search { display: none !important; }';
      document.head.appendChild(style);
      $('settings-search').placeholder = LoroI18n.t('Search settings');
      $('settings-search').addEventListener('input', filterSettings);
    });

    // ---------- navigation ----------
    function showSection() {
      const wanted = SECTION_ALIASES[location.hash.slice(1)] || location.hash.slice(1);
      // A server that does not know the Automation settings (an older one) has no such section.
      const shown = SECTIONS.filter(([id]) => id !== 'automatizacion' || automation !== null);
      const current = shown.some(([id]) => id === wanted) ? wanted : 'resumen';
      document.querySelectorAll('[data-section]').forEach((el) => el.classList.toggle('hidden', el.dataset.section !== current));
      if (current === 'seguridad' && state?.os === 'Darwin' && !$('mac-permissions-cards').innerHTML.trim()) {
        loadMacPermissions();
      }
      $('nav').innerHTML = `<ul class="menu menu-horizontal md:menu-vertical flex-nowrap md:flex-wrap gap-1 p-0 w-full">${shown.map(([id, icon, label]) => {
        const active = id === current;
        return `<li class="shrink-0"><a href="#${id}" ${active ? 'aria-current="page"' : ''} class="${active ? 'active' : ''} flex items-center gap-2.5 px-3.5 py-2 text-[13.5px]">
          <span class="material-symbols-outlined text-[19px]" aria-hidden="true">${icon}</span>${label}</a></li>`;
      }).join('')}</ul>`;
      $('nav').querySelector('[aria-current="page"]')?.scrollIntoView({ inline: 'center', block: 'nearest' });
      if (current === 'diagnostico' && !$('updates-host').children.length) {
        window.apiFetch = window.apiFetch || ((path, options) => fetch(path, options));
        LoroDialog.dock($('updates-host'));
        LoroUpdates.open();
      }
      if (current === 'mcp' && !$('mcp-host').children.length) {
        window.apiFetch = window.apiFetch || ((path, options) => fetch(path, options));
        LoroDialog.dock($('mcp-host'));
        LoroMcp.open();
      }
      if (current === 'diagnostico') loadDiagnostics();
      if (current === 'chat') renderShortcuts();
      if (['apariencia', 'chat', 'motores'].includes(current) && state) loadWebPreferences();
      window.scrollTo({ top: 0 });
    }

    // ---------- keyboard shortcuts (ESC-14) ----------
    function renderShortcuts() {
      const notice = $('shortcut-notice');
      let capturing = null;
      const rows = LoroActions.list().map((action) => {
        const own = LoroActions.shortcutOf(action.id);
        return `<div class="flex items-center justify-between gap-3 border-b border-outline-variant/40 py-2 text-[13.5px] text-on-surface last:border-0">
          <span class="flex min-w-0 items-center gap-2"><span class="material-symbols-outlined text-[18px] text-on-surface-variant" aria-hidden="true">${esc(action.icon)}</span><span class="truncate">${esc(LoroI18n.t(action.label))}</span></span>
          <span class="flex shrink-0 items-center gap-2">
            <button type="button" data-shortcut="${esc(action.id)}" class="btn btn-sm min-w-[6.5rem] ${own ? '' : 'text-on-surface-variant'}">${own ? esc(LoroActions.label(own)) : esc(LoroI18n.t('None'))}</button>
          </span></div>`;
      }).join('');
      $('shortcut-settings').innerHTML = rows;
      const stop = () => {
        capturing = null;
        document.removeEventListener('keydown', onKey, true);
        renderShortcuts();
      };
      function onKey(event) {
        event.preventDefault();
        event.stopPropagation();
        if (event.key === 'Escape') return stop();
        if (event.key === 'Backspace' || event.key === 'Delete') { LoroActions.setShortcut(capturing, ''); return stop(); }
        const combo = LoroActions.comboOf(event);
        if (!combo) return;
        if (!/^(Mod|Alt)/.test(combo)) { notice.textContent = LoroI18n.t('Use Alt, or Ctrl or Cmd, with a key.'); return; }
        const other = LoroActions.conflictOf(combo, capturing);
        if (other) { notice.textContent = `${LoroActions.label(combo)}: ${LoroI18n.t('already used by')} «${LoroI18n.t(other.label)}».`; return; }
        LoroActions.setShortcut(capturing, combo);
        notice.textContent = '';
        stop();
      }
      $('shortcut-settings').querySelectorAll('[data-shortcut]').forEach((button) => button.addEventListener('click', () => {
        capturing = button.dataset.shortcut;
        notice.textContent = '';
        button.textContent = LoroI18n.t('Press the new keys…');
        document.addEventListener('keydown', onKey, true);
      }));
    }
    $('shortcuts-reset').addEventListener('click', () => { LoroActions.resetShortcuts(); $('shortcut-notice').textContent = ''; renderShortcuts(); });
