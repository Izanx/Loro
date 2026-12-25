/* Settings page: Summary, quotas, projects and connection. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    // ---------- summary ----------
    function check(ok, icon, title, detail, link) {
      return `<a href="${link}" class="card card-bordered bg-base-100 flex-row items-start gap-3 ${ok ? '' : '!border-warning/50'} p-4 hover:bg-surface-container transition-colors">
        <span class="material-symbols-outlined text-[22px] ${ok ? 'text-success' : 'text-warning'}" aria-hidden="true">${ok ? 'check_circle' : icon}</span>
        <span class="min-w-0"><span class="block font-title text-[14px] font-semibold text-on-surface">${esc(title)}</span>
        <span class="block text-[12.5px] text-on-surface-variant">${esc(detail)}</span></span></a>`;
    }

    function renderSummary() {
      const engines = LoroEngines.list();
      const readyEngines = engines.filter(LoroEngines.ready);
      const network = state.config.host !== '127.0.0.1';
      $('summary-checks').innerHTML = [
        check(readyEngines.length > 0, 'smart_toy', !engines.length ? LoroI18n.t('Checking engines…') : readyEngines.length ? LoroI18n.t(`${readyEngines.length} of ${engines.length} engines ready`) : LoroI18n.t('No engine ready'),
          !engines.length ? LoroI18n.t('One moment') : readyEngines.length ? readyEngines.map((e) => e.name).join(', ') : LoroI18n.t('Install and sign in to at least one'), '#motores'),
        check(network, 'wifi_off', network ? LoroI18n.t('Reachable from your phone') : LoroI18n.t('Only reachable from this computer'),
          network ? state.local_url : LoroI18n.t('Change it in Connection to use the app'), '#conexion'),
        check(projects.length > 0, 'folder_off', LoroI18n.t(`${projects.length} project folder${projects.length === 1 ? '' : 's'}`), projects.join(', ') || LoroI18n.t('Add where you keep your code'), '#proyectos'),
        check(true, 'shield', state.config.allow_remote_terminal ? LoroI18n.t('Remote terminal on') : LoroI18n.t('Remote terminal off'),
          state.config.allow_remote_terminal ? LoroI18n.t('You can open a console from your phone') : LoroI18n.t('Safer; turn it on if you need it'), '#seguridad'),
      ].join('');
    }

    function resetLabel(iso) {
      const at = Date.parse(iso || '');
      if (!Number.isFinite(at)) return '';
      const ms = at - Date.now();
      if (ms <= 0) return LoroI18n.t('Already reset');
      const clock = new Date(at).toLocaleTimeString((window.LoroI18n?.locale() || 'es-ES'), { hour: '2-digit', minute: '2-digit' });
      const mins = Math.max(1, Math.round(ms / 60000));
      if (mins < 60) return `Reinicia en ${mins} min (${clock})`;
      const hrs = Math.floor(mins / 60);
      if (hrs < 24) return `Reinicia en ${hrs} h ${mins % 60} min (${clock})`;
      return `Reinicia en ${Math.floor(hrs / 24)} d ${hrs % 24} h (${new Date(at).toLocaleDateString((window.LoroI18n?.locale() || 'es-ES'), { weekday: 'short', day: 'numeric' })}, ${clock})`;
    }

    async function loadQuotas(event) {
      const box = $('quotas');
      if (!box.childElementCount || event) box.innerHTML = LoroLoading.block(LoroI18n.t('Checking limits…'));
      try {
        const data = await authed(event ? '/usage/all?refresh=1' : '/usage/all');
        box.innerHTML = (data.engines || []).map((engine) => `<div class="flex flex-col gap-2.5">
          <p class="font-title text-[14px] font-semibold text-on-surface">${esc(engine.name)}</p>
          ${engine.error ? `<p class="text-[12.5px] text-error">${esc(engine.error)}</p>`
            : !engine.quotas.length ? '<p class="text-[12.5px] text-on-surface-variant">No data yet: it appears after using this engine.</p>'
            : engine.quotas.map((q) => {
                const pct = Math.max(0, Math.min(100, q.remaining_percent));
                const color = pct >= 50 ? 'progress-success' : pct >= 20 ? 'progress-warning' : 'progress-error';
                const label = `${q.group.replace(/\s+models?$/i, '')} · ${q.window.replace(' Limit Remaining', '').replace('Five Hour', '5 h').replace('Weekly', LoroI18n.t('Weekly'))}`;
                return `<div><div class="flex justify-between text-[12.5px]"><span class="text-on-surface">${esc(label)}</span><span class="badge badge-sm font-code">${pct}% libre</span></div>
                  <progress class="progress ${color} w-full mt-1.5" value="${pct}" max="100"></progress>
                  <p class="mt-1 font-code text-[11.5px] text-on-surface-variant">${esc(resetLabel(q.reset_at))}</p></div>`;
              }).join('')}
        </div>`).join('<hr class="border-outline-variant">') || '<p class="text-[13px] text-on-surface-variant">No engine reports limits.</p>';
      } catch (err) {
        reportFailure('setup-quotas')(err);
        box.innerHTML = '<p class="text-[13px] text-on-surface-variant">Could not check the limits.</p>';
      }
    }

    // ---------- projects ----------
    function renderProjects() {
      $('projects-list').innerHTML = projects.length ? projects.map((path, i) => `<li class="flex items-center gap-2 rounded-DEFAULT bg-surface-container border border-outline-variant px-3 py-2">
        <span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">folder</span>
        <code class="flex-1 min-w-0 truncate font-code text-[13px]">${esc(path)}</code>
        <button type="button" data-remove-project="${i}" class="btn btn-ghost btn-sm btn-square text-on-surface-variant" aria-label="${esc(LoroI18n.t(`Remove ${path}`))}"><span class="material-symbols-outlined text-[18px]" aria-hidden="true">close</span></button></li>`).join('')
        : '<li class="text-[13px] text-on-surface-variant">No folders yet. Add at least one.</li>';
    }

    // ---------- connection ----------
    function choiceCards(container, name, options, selected) {
      container.innerHTML = options.map(([value, ...rest]) => {
        const [icon, title, explain] = rest.length === 3 ? rest : [null, ...rest];
        const checked = value === selected;
        return `<label class="card card-bordered bg-base-100 flex-row gap-3 cursor-pointer p-3.5 transition-colors ${checked ? '!border-primary !bg-surface-container' : 'hover:bg-surface-container'}">
          <input type="radio" name="${name}" value="${esc(value)}" ${checked ? 'checked' : ''} class="radio radio-sm mt-1 shrink-0" />
          ${icon ? `<span class="material-symbols-outlined text-[22px] text-primary shrink-0" aria-hidden="true">${icon}</span>` : ''}
          <span><span class="block font-title text-[14px] font-semibold text-on-surface">${esc(title)}</span>
          <span class="block mt-0.5 text-[12.5px] leading-relaxed text-on-surface-variant">${esc(explain)}</span></span></label>`;
      }).join('');
    }
    const picked = (name) => document.querySelector(`input[name="${name}"]:checked`)?.value;
    function renderConnection() {
      choiceCards($('host-choices'), 'host', HOSTS, state.config.host === '127.0.0.1' ? '127.0.0.1' : '0.0.0.0');
      choiceCards($('tls-choices'), 'tls', TLS, state.config.tls_mode || 'off');
      syncTls();
    }
    function syncTls() {
      const mode = picked('tls');
      $('tls-custom').classList.toggle('hidden', mode !== 'custom');
      $('tls-self-note').classList.toggle('hidden', mode !== 'self_signed');
    }

    async function saveConfig(patch, okMessage) {
      try {
        const data = await api('/api/setup/config', { method: 'POST', body: JSON.stringify(patch) });
        if (data.restarting) {
          banner(LoroI18n.t('Saved. Restarting the server… the page reloads by itself.'));
          const proto = data.tls_active ? 'https:' : 'http:';
          setTimeout(() => { location.href = `${proto}//${location.hostname}:${data.config.port}/setup${location.hash}`; }, 2500);
          return;
        }
        state = data;
        fillState();
        banner(okMessage);
      } catch (err) {
        banner(err.message, false);
      }
    }
