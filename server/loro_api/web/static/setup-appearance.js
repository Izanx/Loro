/* Settings page: Appearance, presentation and the alerts of this browser. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    let webEngines = [];

    function renderPaletteGrid() {
      const box = $('palette-grid');
      if (!box || !window.LoroThemes) return;
      const isLight = document.documentElement.classList.contains('light');
      box.innerHTML = window.LoroThemes.list().map(t => {
        const p = isLight ? t.light : t.dark;
        return `<button type="button" data-seg="palette:${esc(t.id)}" class="btn btn-sm h-auto min-h-8 flex-nowrap items-center gap-2 whitespace-normal py-1.5 text-left justify-start">
          <span class="inline-flex items-center -space-x-1 shrink-0" aria-hidden="true">
            <span class="w-3.5 h-3.5 rounded-full border border-outline/40" style="background:${p.bg}"></span>
            <span class="w-3.5 h-3.5 rounded-full border border-outline/40" style="background:${p.primary}"></span>
            <span class="w-3.5 h-3.5 rounded-full border border-outline/40" style="background:${p.secondary}"></span>
          </span>
          <span class="min-w-0 leading-snug">${esc(t.name)}</span>
        </button>`;
      }).join('');
    }

    function renderStyleGrids() {
      const card = 'btn btn-sm h-auto min-h-0 flex-col flex-nowrap items-start justify-start gap-0.5 whitespace-normal py-2 text-left font-normal';
      const two = (item) => `<span class="block leading-snug">${esc(item.label)}</span><span class="block text-[11px] leading-snug opacity-70">${esc(item.hint)}</span>`;
      $('preset-grid').innerHTML = LoroStyle.presets.map(p => `<button type="button" data-preset="${esc(p.id)}" class="${card}">${two(p)}</button>`).join('');
      $('font-grid').innerHTML = LoroStyle.fonts.map(f => `<button type="button" data-seg="font:${esc(f.id)}" class="${card}"${f.sans ? ` style="font-family:${esc(f.sans)}"` : ''}>${two(f)}</button>`).join('');
      $('brand-grid').innerHTML = LoroStyle.icons.map(i => `<button type="button" data-seg="brand:${esc(i.id)}" class="btn btn-sm h-auto min-h-0 grid place-items-center py-2" title="${esc(i.label)}" aria-label="${esc(i.label)}"><span class="lo-brand" style="width:22px;height:22px">${LoroStyle.iconMarkup(i.id, 22)}</span></button>`).join('');
    }

    function syncPresentationSegments() {
      const area = document.querySelector('main');
      for (const btn of area.querySelectorAll('[data-seg]')) {
        const [key, val] = btn.dataset.seg.split(':');
        const active = LoroPresentation.get(key) === val;
        btn.classList.toggle(btn.classList.contains('tab') ? 'tab-active' : 'btn-secondary', active);
      }
    }

    async function loadWebPreferences() {
      const area = document.querySelector('main');
      renderPaletteGrid();
      renderStyleGrids();
      syncPresentationSegments();
      for (const control of area.querySelectorAll('[data-presentation]')) {
        const key = control.dataset.presentation;
        const value = LoroPresentation.get(key);
        if (control.type === 'checkbox') control.checked = value === (key === 'chat_density' ? 'compact' : 'true');
        else control.value = value;
      }
      syncAlertPreferences();
      const container = $('presentation-engines');
      container.textContent = LoroI18n.t('Checking engines…');
      try {
        webEngines = (await authed('/engines')).engines || [];
        const hidden = LoroPresentation.hiddenEngines();
        container.innerHTML = webEngines.map(engine => `<label class="flex items-center justify-between gap-3 text-[14px] text-on-surface cursor-pointer">
          <span>${esc(engine.name)}</span>
          <input type="checkbox" class="toggle toggle-primary toggle-sm shrink-0" data-show-engine="${esc(engine.id)}" ${hidden.includes(engine.id) ? '' : 'checked'}></label>`).join('')
          || '<p class="text-sm text-on-surface-variant">The server has not published any engine.</p>';
      } catch (err) {
        reportFailure('setup-engines')(err);
        container.textContent = LoroI18n.t('Could not check the engines.');
      }
    }

    // Alerts of this browser: the chat reads them when something finishes (desktop alert, «Actividad» counter).
    function syncAlertPreferences() {
      const area = document.querySelector('main');
      const supported = 'Notification' in window;
      const values = {
        inbox_badge: (localStorage.getItem('loro_inbox_badge') ?? '1') === '1',
        notifs: supported && Notification.permission === 'granted' && localStorage.getItem('loro_notifs') === 'true',
        notif_text: localStorage.getItem('loro_notif_text') === 'true',
      };
      for (const control of area.querySelectorAll('[data-alert-pref]')) control.checked = values[control.dataset.alertPref];
      $('alerts-note').textContent = !supported ? LoroI18n.t('Your browser does not support desktop notifications.')
        : Notification.permission === 'denied' ? LoroI18n.t('Notifications are blocked in the browser settings.') : '';
    }

    async function saveAlertPreference(key, control) {
      if (key === 'inbox_badge') localStorage.setItem('loro_inbox_badge', control.checked ? '1' : '0');
      else if (key === 'notif_text') localStorage.setItem('loro_notif_text', String(control.checked));
      else if (!control.checked) localStorage.setItem('loro_notifs', 'false');
      else if ('Notification' in window) {
        const permission = Notification.permission === 'default' ? await Notification.requestPermission() : Notification.permission;
        localStorage.setItem('loro_notifs', String(permission === 'granted'));
      }
      syncAlertPreferences();
    }

    document.querySelector('main').addEventListener('click', event => {
      const preset = event.target.closest('[data-preset]');
      if (preset) {
        const chosen = LoroStyle.presets.find(p => p.id === preset.dataset.preset);
        for (const [key, value] of Object.entries(chosen.values)) LoroPresentation.set(key, value);
        LoroPresentation.apply();
        renderPaletteGrid();
        syncPresentationSegments();
        return;
      }
      const btn = event.target.closest('[data-seg]');
      if (!btn) return;
      const [key, val] = btn.dataset.seg.split(':');
      LoroPresentation.set(key, val);
      LoroPresentation.apply();
      if (key === 'theme') renderPaletteGrid();
      syncPresentationSegments();
    });

    document.querySelector('main').addEventListener('change', event => {
      const control = event.target;
      const engine = control.dataset.showEngine;
      if (engine) {
        const hidden = new Set(LoroPresentation.hiddenEngines());
        if (control.checked) hidden.delete(engine);
        else hidden.add(engine);
        const notice = $('presentation-notice');
        if (webEngines.some(item => item.available) && !webEngines.some(item => item.available && !hidden.has(item.id))) {
          control.checked = true;
          notice.textContent = LoroI18n.t('Keep at least one available engine visible.');
          return;
        }
        notice.textContent = '';
        LoroPresentation.set('hidden_engines', JSON.stringify([...hidden]));
        return;
      }
      if (control.dataset.alertPref) {
        saveAlertPreference(control.dataset.alertPref, control);
        return;
      }
      const key = control.dataset.presentation;
      if (!key) return;
      const value = key === 'chat_density' ? (control.checked ? 'compact' : 'normal') :
        control.type === 'checkbox' ? String(control.checked) : control.value;
      LoroPresentation.set(key, value);
      LoroPresentation.apply();
    });
