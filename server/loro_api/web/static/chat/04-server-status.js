// chat.html, part 04: Connection state, the server card, badges, the active engine and its quota.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // UX-4: a short drop (a phone waking up, a network change) shows nothing: the socket is back before
    // anyone notices. Past this the icon turns amber and a notice explains it, with «Retry».
    // The exact threshold is still to decide with the owner.
    const BRIEF_DISCONNECT_MS = 3000;
    let dropTimer = null;
    let dropNotice = null;
    /** Whether the new state may be painted now: not while a drop is still brief. */
    function watchConnection(tone) {
      if (tone === 'success') {
        clearTimeout(dropTimer);
        dropTimer = null;
        if (dropNotice) { dropNotice.dismiss(); dropNotice = null; }
        return true;
      }
      if (tone !== 'warning' || dropNotice) return true;  // a failed request, or a drop already announced
      if (!dropTimer) {
        dropTimer = setTimeout(() => {
          dropTimer = null;
          paintServerStatus();
          dropNotice = window.LoroToast?.show({
            icon: 'wifi_off', duration: 0, message: LoroI18n.t('Lost the connection with the server. Loro keeps trying.'),
            action: { label: LoroI18n.t('Retry'), run: retryConnection },
            secondary: { label: LoroI18n.t('Not connecting?'), run: showConnectionHelp },
          }) || null;
        }, BRIEF_DISCONNECT_MS);
      }
      return false;
    }

    function retryConnection() {
      dropNotice = null;  // the toast went with the tap; a new drop announces itself again
      if (wsClient) wsClient.forceReconnect();
      else connectWs();
    }

    function showConnectionHelp() {
      LoroDialog.alert({
        title: LoroI18n.t('Check these three things'),
        message: [LoroI18n.t('1. The computer is on, awake, and Loro shows its icon in the menu bar.'),
          LoroI18n.t('2. This device and the computer are on the same network, or Tailscale is connected on both.'),
          `${LoroI18n.t('3. This is the address Loro shows:')} ${location.origin}`].join('\n\n'),
      });
    }

    function setConnectionStatus(message, tone) {
      lastServerStatusMsg = message;
      lastServerTone = tone;
      if (watchConnection(tone)) paintServerStatus();
    }

    function paintServerStatus() {
      const message = lastServerStatusMsg;
      const tone = lastServerTone;
      const title = document.getElementById('srv-title');
      const customName = (localStorage.getItem('loro_server_name') || '').trim() || LoroI18n.t('Server');
      title.textContent = customName;
      title.title = `${customName} · ${message}`;
      const iconEl = document.getElementById('srv-icon');
      const iconId = localStorage.getItem('loro_server_icon') || 'server';
      iconEl.innerHTML = renderServerIconHtml(iconId);
      for (const [status, color] of [['success', 'text-success'], ['warning', 'text-warning'], ['error', 'text-error']]) {
        iconEl.classList.toggle(color, status === tone);
      }
    }

    function openServerAppearanceDialog() {
      const ui = LoroDialog.ui;
      let selectedIcon = localStorage.getItem('loro_server_icon') || 'server';
      let draftName = (localStorage.getItem('loro_server_name') || '').trim() || LoroI18n.t('Server');
      const view = LoroDialog.panel({ title: LoroI18n.t('Server appearance'), icon: 'dns', width: 460 });
      const draw = () => {
        view.body.innerHTML = `
          <div class="flex flex-col gap-4">
            <label class="flex flex-col gap-1.5">
              <span class="${ui.label}">${LoroI18n.t('Name')}</span>
              <input type="text" id="srv-name-input" value="${esc(draftName)}" class="${ui.input}" maxlength="40" />
            </label>
            <div class="flex flex-col gap-2">
              <span class="${ui.label}">${esc(LoroI18n.t('Icon'))}</span>
              <div class="grid grid-cols-4 gap-2">
                ${SERVER_ICONS.map(opt => `
                  <button type="button" data-srv-icon="${opt.id}" class="${ui.option(selectedIcon === opt.id)} items-center justify-center py-2.5">
                    <span class="inline-flex items-center justify-center ${selectedIcon === opt.id ? 'text-primary' : 'text-on-surface-variant'}">${renderServerIconHtml(opt.id)}</span>
                    <span class="font-label text-[11px] text-on-surface">${esc(opt.label)}</span>
                  </button>`).join('')}
              </div>
            </div>
            <div class="flex justify-end gap-2 pt-2">
              <button type="button" data-close class="${ui.secondary}">${LoroI18n.t('Cancel')}</button>
              <button type="button" data-save class="${ui.primary}">${LoroI18n.t('Save')}</button>
            </div>
          </div>`;
        // Keep what was typed: choosing an icon redraws the form.
        view.body.querySelector('#srv-name-input').addEventListener('input', (e) => { draftName = e.target.value; });
        view.body.querySelectorAll('[data-srv-icon]').forEach(btn => {
          btn.addEventListener('click', () => { selectedIcon = btn.dataset.srvIcon; draw(); });
        });
        view.body.querySelector('[data-close]').addEventListener('click', () => view.dialog.close());
        view.body.querySelector('[data-save]').addEventListener('click', () => {
          const val = (view.body.querySelector('#srv-name-input')?.value || '').trim() || LoroI18n.t('Server');
          localStorage.setItem('loro_server_name', val);
          localStorage.setItem('loro_server_icon', selectedIcon);
          setConnectionStatus(lastServerStatusMsg, lastServerTone);
          view.dialog.close();
        });
      };
      draw();
      view.dialog.showModal();
    }

    function updateServerCard(st) {
      const ramPct = st.ram ? Math.round(st.ram.used_percent) : '—';
      document.getElementById('srv-metrics').textContent = `RAM ${ramPct}% • CPU ${Math.round(st.cpu ? st.cpu.percent : 0)}%`;
      if (typeof st.inbox_count === 'number') window.voxInboxCount = st.inbox_count;
      updatePendingProposalsBadge(st.pending_proposals);
    }

    // «Waiting for you» badges: what waits outside the knowledge proposals, which have their own.
    // The counter can be turned off in Notifications; then nothing is asked either.
    function inboxBadgeOn() { return getUiPreference('inbox_badge', '1') === '1'; }
    async function refreshInboxBadge() {
      if (!sessionReady || document.hidden || !inboxBadgeOn()) return;
      try {
        const res = await apiFetch('/inbox/count', { cache: 'no-store' });
        if (!res.ok) return;
        const counts = await res.json();
        window.voxInboxCount = Number(counts.count || 0);
        updatePendingProposalsBadge(counts.pending_proposals);  // decided elsewhere: the badge follows
      } catch (_) { /* the next look tries again */ }
    }
    setInterval(refreshInboxBadge, 60000);  // REV-069: a fallback; the `activity` event asks when something changes
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshInboxBadge(); });

    function updatePendingProposalsBadge(pending) {
      const p = pending || window.voxPendingProposals || { memories: 0, skills: 0, orchestrator: 0, total: 0 };
      window.voxPendingProposals = p;
      // Each badge counts only what its screen shows; LoroI18n.t('More options') adds up both.
      const knowledge = Number(p.memories || 0) + Number(p.skills || 0);
      const orchestrator = Number(p.orchestrator || 0);
      const inbox = inboxBadgeOn() ? Number(window.voxInboxCount || 0) : 0;
      const proposalRows = (knowledge > 0 ? 1 : 0) + (orchestrator > 0 ? 1 : 0);
      const badges = {
        'knowledge-badge': knowledge, 'mobile-knowledge-badge': knowledge,
        // On narrow screens the bell lives inside LoroI18n.t('More options').
        'mobile-more-badge': Number(p.total || 0) + inbox,
        // The inbox also lists the proposals: one row for memories and skills, one for the orchestrator (C-54).
        'inbox-badge': inboxBadgeOn() ? inbox + proposalRows : 0, 'mobile-inbox-badge': inboxBadgeOn() ? inbox + proposalRows : 0,
        'orch-pending-badge': orchestrator, 'orch-config-badge': orchestrator, 'mobile-orch-badge': orchestrator,
      };
      for (const [id, count] of Object.entries(badges)) {
        const el = document.getElementById(id);
        if (!el) continue;
        el.textContent = count > 99 ? '99+' : String(count);
        el.classList.toggle('hidden', count <= 0);
      }
      // The loose icon only while «Set up orchestrator» (which carries the same badge) is not on screen.
      const inOrchestrator = typeof activeEngine !== 'undefined' && activeEngine === LoroOrch.ID;
      const loose = document.getElementById('orch-pending-btn');
      if (loose) loose.style.display = orchestrator > 0 && !inOrchestrator ? '' : 'none';
      const mobile = document.getElementById('mobile-orch-pending');
      if (mobile) mobile.style.display = orchestrator > 0 ? '' : 'none';
      const sub = document.getElementById('mobile-knowledge-sub');
      if (sub) {
        sub.textContent = knowledge > 0
          ? (knowledge === 1 ? LoroI18n.t('1 proposal to review') : LoroI18n.t(`${knowledge} proposals to review`))
          : LoroI18n.t('Memories and skills');
      }
    }
    window.updatePendingProposalsBadge = updatePendingProposalsBadge;

    function setActiveEngine(engine) {
      if (engine === activeEngine) return;
      activeEngine = engine;
      usageRequest++;
      clearUsageSummary();
    }

    function syncComposerQuota() {
      const button = document.getElementById('composer-model-btn');
      // C-68: in the orchestrator the outline is the principal's quota (the server's reading for its model).
      const principal = LoroOrch.isActive() ? (LoroOrch.participants()[0]?.quota ?? null) : undefined;
      const quota = principal === undefined ? remainingQuota
        : (principal && Number.isFinite(principal.percent) ? principal.percent : null);
      const shown = quota !== null && LoroPresentation.get('show_quota') === 'true';
      button.toggleAttribute('data-quota', shown);
      const label = button.dataset.modelLabel || LoroI18n.t('Agent settings');
      button.title = shown ? `${label} · ${LoroI18n.t('{}% of quota left').replace('{}', quota)}` : label;
      button.setAttribute('aria-label', button.title);
      if (!shown) return;
      const tone = quotaTone(quota);
      button.style.setProperty('--quota-color', `rgb(var(--lo-${tone}))`);
      drawQuotaRing(button, quota);
      button.querySelector('.composer-quota-label').textContent = `${quota}%`;
    }

    /** The quota left, as a thin daisyUI progress bar along the bottom edge of the model button. */
    function drawQuotaRing(button, percent) {
      let bar = button.querySelector('.composer-quota-bar');
      if (!bar) {
        bar = document.createElement('progress');
        bar.className = 'progress lo-quota-bar composer-quota-bar pointer-events-none absolute inset-x-2 bottom-0.5 h-1 w-auto';
        bar.setAttribute('aria-hidden', 'true');
        bar.max = 100;
        button.appendChild(bar);
      }
      bar.value = percent;
    }

    function quotaTone(percent) {
      return percent >= 50 ? 'success' : percent >= 20 ? 'warning' : 'error';
    }

    let usageModel = null; // the model the last /usage reading was asked for

    /**
     * The server decides which quota counts for the model (`available_percent` and `limiting` of /usage).
     * This only paints it. An older server sends neither: then the lowest window is shown, with no floor.
     */
    function applyCountedQuota(usage, windows) {
      const counted = 'available_percent' in usage;
      const pick = counted
        ? (usage.available_percent == null ? null : {
            group: usage.limiting?.group, window: usage.limiting?.window, pct: usage.available_percent,
          })
        : windows.reduce((a, b) => (b.pct < a.pct ? b : a));
      remainingQuota = pick ? pick.pct : null;
      syncComposerQuota();
      const metrics = document.getElementById('srv-metrics');
      const base = metrics.textContent.split(/ • (?:Quota|Cuota) /)[0];
      metrics.textContent = remainingQuota === null ? base : LoroI18n.t(`${base} • Quota ${remainingQuota}%`);
      const label = pick ? [pick.group, pick.window].filter(Boolean).join(' · ') : '';
      document.getElementById('model-quota-summary').textContent = remainingQuota === null ? '' :
        label ? LoroI18n.t(`${label} · ${remainingQuota}% available`) : LoroI18n.t(`Quota · ${remainingQuota}% available`);
    }

    function clearUsageSummary() {
      lastQuotaWindows = [];
      const metrics = document.getElementById('srv-metrics');
      metrics.textContent = metrics.textContent.split(/ • (?:Quota|Cuota) /)[0];
      remainingQuota = null;
      syncComposerQuota();
      document.getElementById('model-quota-engine').textContent = currentQuotaEngineName();
      document.getElementById('model-quota-summary').textContent = '';
      document.getElementById('composer-quota-card').replaceChildren();
    }

    function quotaResetLabel(iso) {
      if (!iso || iso.startsWith('1970')) return '';
      const at = Date.parse(iso);
      if (!Number.isFinite(at)) return '';
      if (at <= Date.now()) return LoroI18n.t('Already reset');
      const when = new Date(at);
      const clock = when.toLocaleTimeString((window.LoroI18n?.locale() || 'es-ES'), { hour: '2-digit', minute: '2-digit' });
      const mins = Math.max(1, Math.round((at - Date.now()) / 60000));
      const hrs = Math.floor(mins / 60);
      if (hrs >= 24) return LoroI18n.t(`Resets in ${Math.floor(hrs / 24)}d ${hrs % 24}h (${clock})`);
      if (hrs) return LoroI18n.t(`Resets in ${hrs}h ${mins % 60}m (${clock})`);
      return LoroI18n.t(`Resets in ${mins}m (${clock})`);
    }

    function currentQuotaEngineName() {
      return (enginesList.find(item => item.id === activeEngine)?.name) || ({
        agy: 'Antigravity', codex: 'Codex CLI', claude: 'Claude Code', opencode: 'OpenCode',
      })[activeEngine] || activeEngine;
    }

    async function loadUsageSummary() {
      if (LoroOrch.isActive()) { clearUsageSummary(); return; }
      const engine = activeEngine;
      const request = ++usageRequest;
      const summary = document.getElementById('model-quota-summary');
      document.getElementById('model-quota-engine').textContent = currentQuotaEngineName();
      if (remainingQuota === null) summary.textContent = LoroI18n.t('Checking limits…');
      // The model is sent so the server counts its own window (an Opus-only window limits Opus, not Sonnet).
      const model = activeModel;
      usageModel = model;
      try {
        const res = await apiFetch(`/usage?engine=${encodeURIComponent(engine)}${model ? `&model=${encodeURIComponent(model)}` : ''}`, { cache: 'no-store' });
        if (!res.ok) throw new Error(LoroI18n.t('Could not check the limits.'));
        const body = await res.json();
        const { quotas = [], engine: reportedEngine } = body;
        if (request !== usageRequest || engine !== activeEngine) return;
        if (reportedEngine && reportedEngine !== engine) throw new Error(LoroI18n.t('The active engine changed.'));
        const windows = quotas.flatMap(quota => {
          const value = quota.remaining_percent;
          return typeof value === 'number' && Number.isFinite(value)
            ? [{ ...quota, pct: Math.round(Math.max(0, Math.min(100, value))) }] : [];
        });
        if (!windows.length) {
          clearUsageSummary();
          summary.textContent = LoroI18n.t('This engine does not report its limits to Loro.');
          return;
        }
        lastQuotaWindows = windows;
        applyCountedQuota(body, windows);
        document.getElementById('composer-quota-card').innerHTML = windows.map(q => {
          const tone = quotaTone(q.pct);
          const title = [q.group, q.window].filter(Boolean).join(' · ');
          const reset = quotaResetLabel(q.reset_at);
          return `<div class="flex flex-col gap-1" style="--quota-color:rgb(var(--lo-${tone}))">
            <div class="flex items-center justify-between gap-2 text-xs">
              <span class="min-w-0 break-words">${esc(title)}</span><strong class="lo-quota-value">${q.pct}%</strong>
            </div>
            <div aria-hidden="true">
              <progress class="progress lo-quota-bar w-full" value="${q.pct}" max="100"></progress>
            </div>
            ${reset ? `<span class="text-[11px] text-on-surface-variant">${esc(reset)}</span>` : ''}
          </div>`;
        }).join('');
      } catch (_) {
        if (request === usageRequest && engine === activeEngine) {
          summary.textContent = remainingQuota === null ? LoroI18n.t('Could not check the limits.') :
            LoroI18n.t(`Last reading · ${remainingQuota}% available`);
        }
      }
    }

    const LEVELS = new Set(['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra', 'default']);
    function groupBaseModels(models) {
      const rx = /^(.*?)\s*\(([^)]+)\)$/;
      const map = new Map();
      for (const item of models || []) {
        const name = (item.name || item.id || '').trim();
        const found = name.match(rx);
        // Only an effort splits a name: «Default (recommended)» and «Orchestrator (Neon)» are whole names.
        const m = found && (LEVELS.has(found[2].trim().toLowerCase()) || /[@#]/.test(String(item.id))) ? found : null;
        const baseName = m ? m[1].trim() : name;
        const level = m ? m[2].trim() : 'Default';
        if (!map.has(baseName)) map.set(baseName, []);
        map.get(baseName).push({ level, levelLower: level.toLowerCase(), item });
      }
      const order = { low: 0, medium: 1, high: 2, xhigh: 3, max: 4, ultra: 5, default: 6 };
      const groups = [];
      for (const [baseName, variants] of map.entries()) {
        variants.sort((a, b) => (order[a.levelLower] ?? 99) - (order[b.levelLower] ?? 99));
        groups.push({ baseName, variants });
      }
      return groups;
    }

    const holdsActive = (group) => group.variants.some(v => v.item.id === activeModel);

    function getActiveModelGroup(groups) {
      return groups.find(g => g.variants.some(v => v.item.id === activeModel)) || groups[0] || null;
    }

    function updateHeaderLabels() {
      if (LoroOrch.isActive()) {
        // In the orchestrator the composer button shows the principal's engine and model and opens the
        // configuration; its outline is the principal's quota (C-68).
        const label = LoroOrch.principalLabel();
        document.getElementById('composer-model-label').textContent = label;
        document.getElementById('composer-effort-label').classList.add('hidden');
        document.getElementById('composer-mode-label').textContent = '';
        const button = document.getElementById('composer-model-btn');
        button.dataset.modelLabel = `${LoroI18n.t('Orchestrator')} · ${label} · ${LoroI18n.t('Set up orchestrator')}`;
        syncComposerQuota();
        const projLabel = (projectsList.find(p => p.path === activeWorkdir) || {}).label || activeWorkdir.split('/').pop() || '—';
        const workdir = document.getElementById('top-workdir');
        workdir.textContent = activeWorkdir ? `${projLabel} — ${activeWorkdir}` : projLabel;
        workdir.parentElement.title = workdir.textContent;
        return;
      }
      const groups = groupBaseModels(modelsList);
      const grp = getActiveModelGroup(groups);
      const activeVar = grp ? (grp.variants.find(v => v.item.id === activeModel) || grp.variants[0]) : null;
      const baseLabel = grp && (holdsActive(grp) || !activeModel) ? grp.baseName : (LoroModels.name(activeModel) || LoroI18n.t('Model'));
      const effLabel = activeVar && activeVar.level !== 'Default'
        ? activeVar.level
        : (activeEngine === 'opencode' ? '' : activeEffort.charAt(0).toUpperCase() + activeEffort.slice(1));
      if (activeEngine !== 'opencode' && activeVar && activeVar.level !== 'Default' && activeVar.levelLower !== activeEffort) {
        activeEffort = activeVar.levelLower;
      }
      const modeNames = { auto: 'Auto', plan: 'Plan', 'accept-edits': LoroI18n.t('Accept Edits') };
      const modeLabel = modeNames[activeMode] || activeMode;
      document.getElementById('composer-model-label').textContent = baseLabel;
      const effort = document.getElementById('composer-effort-label');
      effort.textContent = effLabel || '';
      effort.classList.toggle('hidden', !effLabel);
      document.getElementById('composer-mode-label').textContent = `· ${modeLabel}`;
      const modelButton = document.getElementById('composer-model-btn');
      modelButton.dataset.modelLabel = [baseLabel, effLabel, modeLabel].filter(Boolean).join(' · ');
      // The server counts per model: after a model change, ask again instead of keeping the old number.
      if (usageModel !== activeModel) loadUsageSummary();
      else syncComposerQuota();

      const proj = projectsList.find(p => p.path === activeWorkdir);
      const projLabel = proj ? proj.label : (activeWorkdir.split('/').pop() || activeWorkdir || '—');
      const workdir = document.getElementById('top-workdir');
      workdir.textContent = activeWorkdir ? `${projLabel} — ${activeWorkdir}` : projLabel;
      workdir.parentElement.title = workdir.textContent;
      const toolsProject = document.getElementById('rp-project');
      toolsProject.textContent = projLabel;
      toolsProject.title = activeWorkdir;
      applyProjectPanel();
      document.getElementById('live-context-pill').textContent = `${projLabel} • ${baseLabel}`;
    }

    // The state that needs the user most comes first.
    const ACTIVITY_STATES = ['waiting', 'running', 'changes', 'failed', 'done'];

    function statusMark(state) {
      const marks = {
        waiting: ['pan_tool', 'text-tertiary animate-pulse', LoroI18n.t('Waiting for you')],
        running: ['progress_activity', 'text-primary animate-spin', LoroI18n.t('Working')],
        changes: ['difference', 'text-tertiary', LoroI18n.t('Changes waiting for your approval')],
        failed: ['error', 'text-error', LoroI18n.t('Ended with a problem')],
        done: ['check_circle', 'text-primary', LoroI18n.t('Finished')],
      };
      const mark = marks[state];
      if (state === 'running') {
        return `<span class="lo-squares text-primary" title="${esc(mark[2])}" role="img" aria-label="${esc(mark[2])}"><i></i><i></i><i></i><i></i></span>`;
      }
      return mark ? `<span class="material-symbols-outlined text-[13px] leading-none shrink-0 ${mark[1]}" title="${esc(mark[2])}" role="img" aria-label="${esc(mark[2])}">${mark[0]}</span>` : '';
    }

    function engineState(engine) {
      const states = activity.filter(item => item.engine === engine).map(item => item.state);
      return ACTIVITY_STATES.find(state => states.includes(state)) || '';
    }

    function renderEngineSwitcher() {
      document.querySelectorAll('[data-agy-only]').forEach(el => {
        el.classList.toggle('hidden', activeEngine !== 'agy');
      });
      document.querySelectorAll('[data-orch-only]').forEach(el => {
        el.classList.toggle('hidden', activeEngine !== LoroOrch.ID);
        el.classList.toggle('inline-flex', activeEngine === LoroOrch.ID);
      });
      updatePendingProposalsBadge();  // the badge moves between «Set up orchestrator» and the loose icon
      // The orchestration tab only makes sense while the orchestrator is the active engine.
      const orchestrating = activeEngine === LoroOrch.ID;
      document.querySelectorAll('[data-orch-tab]').forEach(el => el.classList.toggle('hidden', !orchestrating));
      if (!orchestrating && document.getElementById('rp-tab-orchestration')?.getAttribute('aria-selected') === 'true') switchRightTab('diff');
      const box = document.getElementById('engine-switcher');
      const codex = enginesList.find(e => e.id === 'codex');
      document.getElementById('engine-notice').textContent = !enginesList.length
        ? LoroI18n.t('Could not get the server\'s engine list.')
        : !codex ? LoroI18n.t('This server does not offer Codex CLI yet. Update Loro on the server.')
        : !codex.available ? LoroI18n.t('Codex CLI is not available. Check its path in Settings on the server.')
        : enginesList.some(e => e.id === 'claude' && !e.available) ? LoroI18n.t('Claude Code is not available. Check its path in Settings on the server.')
        : '';
      const hidden = LoroPresentation.hiddenEngines();
      box.innerHTML = enginesList.filter(e => !hidden.includes(e.id)).map(e => {
        const active = e.id === activeEngine;
        const disabled = !e.available || isSwitchingEngine;
        const cls = active ? 'btn-secondary' : '';
        return `<button type="button" aria-pressed="${active}" ${disabled ? 'disabled' : `onclick="selectEngine(${jsArg(e.id)})"`} class="btn btn-sm w-full min-w-0 justify-start gap-1.5 ${cls} ${!e.available ? 'opacity-40 cursor-not-allowed' : ''}">
          <span class="inline-flex shrink-0 items-center">${engineIconMarkup(e.id)}</span>
          <span class="truncate">${esc(e.name)}</span>${statusMark(engineState(e.id))}
        </button>`;
      }).join('');
      const orchCard = document.getElementById('orchestrator-card');
      if (orchCard) {
        const orchActive = activeEngine === LoroOrch.ID;
        const firstAvailable = (enginesList.find(e => e.available) || {}).id;
        const toggleTarget = orchActive ? firstAvailable : LoroOrch.ID;
        const disabled = isSwitchingEngine || !toggleTarget;
        orchCard.innerHTML = `<button type="button" aria-pressed="${orchActive}" ${disabled ? 'disabled' : `onclick="selectEngine(${jsArg(toggleTarget)})"`} class="btn btn-sm w-full flex-nowrap justify-start gap-2.5 text-left ${orchActive ? 'btn-secondary' : ''} ${disabled ? 'opacity-50 cursor-not-allowed' : ''}">
          <span class="lo-orch-icon text-[18px] ${orchActive ? 'text-on-primary-container' : 'text-primary'} shrink-0" aria-hidden="true"></span>
          <div class="min-w-0 flex-1">
            <div class="font-label text-[12px] font-semibold leading-tight flex items-center gap-1.5">${LoroI18n.t('Orchestrator')}${statusMark(engineState(LoroOrch.ID))}</div>
            <div class="text-[11px] ${orchActive ? 'text-on-primary-container/80' : 'text-on-surface-variant'} truncate">${orchActive ? LoroI18n.t('Active · Principal and team') : LoroI18n.t('Principal + executors')}</div>
          </div>
        </button>`;
      }
    }

    async function selectEngine(eid, { restoreChat = true, conversationId = null } = {}) {
      if (eid === activeEngine || isSwitchingEngine) return;
      leaveRunningChat();
      if (eid === LoroOrch.ID) { await enterOrchestrator(conversationId); return; }
      if (activeEngine === LoroOrch.ID) { LoroOrch.leave(); LoroOrch.stopFollowing(); }
      saveDraftForConversation(activeConversationId);
      isSwitchingEngine = true;
      conversationsLoading = true;
      chatLoading = true;  // the chat shows its skeleton until the new engine's conversation (or its absence) is known
      engineChange++;
      clearTimeout(searchDebounceTimer);
      renderEngineSwitcher();
      renderSidebarLists();
      updateButtons();
      let errorMessage = '';
      try {
        // A conversation to open goes in the same request: the server never lands on the engine's old conversation first.
        const session = await updateSession(conversationId ? { engine: eid, conversation_id: conversationId } : { engine: eid });
        if (!session) {
          if (conversationId && lastSessionStatus === 404) {
            LoroTabs.forget(conversationId, eid);
            throw new Error(LoroI18n.t('That conversation no longer exists.'));
          }
          throw new Error(LoroI18n.t('Could not switch engine. Check the server.'));
        }
        document.getElementById('sidebar-search').value = '';
        renderProjectsSection();
        remoteSearchResults = null;
        conversationsList = [];
        activeConversationId = restoreChat || conversationId ? (session.conversation_id || null) : null;
        messages = [];
        restoreDraftForConversation(activeConversationId);
        renderEngineSwitcher();
        renderMessages();
        if (rightPanelOpen && rightPanelTab === 'diff') loadRightDiff(null);
        const results = await Promise.allSettled([
          loadConversations(true).finally(() => {
            conversationsLoading = false;
            renderSidebarLists();
          }),
          loadContext({ restoreChat: false }),
          (restoreChat || conversationId) && activeConversationId && openConversation(activeConversationId, false),
        ]);
        const failed = results.find(result => result.status === 'rejected');
        if (failed) throw failed.reason;
      } catch (error) {
        errorMessage = error.message || LoroI18n.t('Could not switch engine.');
      } finally {
        isSwitchingEngine = false;
        conversationsLoading = false;
        chatLoading = false;
        if (!messages.length) renderMessages();
        renderEngineSwitcher();
        if (errorMessage) document.getElementById('engine-notice').textContent = errorMessage;
        renderSidebarLists();
        updateButtons();
        flushQueue();
        syncActiveChat();  // N-32: the conversation brought back may still be working: its turn is followed again
      }
    }

    /** Switch the chat to the orchestrator: no server session change, its own conversations. */
    async function enterOrchestrator(conversationId = null) {
      saveDraftForConversation(activeConversationId);
      isSwitchingEngine = true;
      conversationsLoading = true;
      engineChange++;
      LoroOrch.enter();
      setActiveEngine(LoroOrch.ID);
      document.getElementById('sidebar-search').value = '';
      remoteSearchResults = null;
      conversationsList = [];
      activeConversationId = conversationId || LoroOrch.lastConversation();  // the one asked for, else the last one
      messages = [];
      renderEngineSwitcher();
      renderMessages();
      renderSidebarLists();
      updateButtons();
      try {
        await LoroOrch.loadProfile();
        updateHeaderLabels();
        await loadConversations(true);
        if (!conversationId && activeConversationId && !conversationsList.some(c => c.id === activeConversationId)) activeConversationId = null;
        restoreDraftForConversation(activeConversationId);
        conversationsLoading = false;
        if (activeConversationId) await openConversation(activeConversationId, false);
      } catch (error) {
        document.getElementById('engine-notice').textContent = LoroDialog.readable(error.message) || LoroI18n.t('Could not open the orchestrator.');
      } finally {
        isSwitchingEngine = false;
        conversationsLoading = false;
        renderEngineSwitcher();
        renderSidebarLists();
        updateButtons();
      }
    }

    function renderProjectsSection(searching = false) {
      const expanded = !projectsCollapsed || searching;
      const list = document.getElementById('project-list');
      list.hidden = !expanded;
      list.classList.toggle('flex', expanded);
      document.getElementById('projects-toggle').setAttribute('aria-expanded', String(expanded));
      document.getElementById('projects-chevron').textContent = expanded ? 'expand_more' : 'chevron_right';
    }

    /** The engine picker folds like the projects; it starts open and remembers what the user chose. */
    function renderEnginesSection() {
      const body = document.getElementById('engines-body');
      body.classList.toggle('hidden', enginesCollapsed);
      document.getElementById('engines-toggle').setAttribute('aria-expanded', String(!enginesCollapsed));
      document.getElementById('engines-chevron').textContent = enginesCollapsed ? 'chevron_right' : 'expand_more';
    }

    function toggleEnginesSection() {
      enginesCollapsed = !enginesCollapsed;
      setUiPreference('engines_collapsed', enginesCollapsed);
      renderEnginesSection();
    }

    renderEnginesSection();

    function toggleProjectsSection() {
      projectsCollapsed = document.getElementById('projects-toggle').getAttribute('aria-expanded') === 'true';
      setUiPreference('projects_collapsed', projectsCollapsed);
      renderProjectsSection();
    }

    renderProjectsSection();

    let searchDebounceTimer = null;
    let remoteSearchResults = null;

    // CAP-4: «branch · N files +a −d» over the composer; it opens the Diffs tab.
    function syncChangesChip() {
      const box = document.getElementById('changes-chip');
      if (!box) return;
      const ch = (conversationsList.find(c => c.id === activeConversationId) || {}).changes;
      const show = Boolean(ch && (ch.files || ch.additions || ch.deletions));
      box.classList.toggle('hidden', !show);
      if (!show) { box.innerHTML = ''; return; }
      box.innerHTML = `<button type="button" onclick="toggleRightPanel(true, 'diff')" class="btn btn-sm inline-flex items-center gap-1.5 tabular-nums text-on-surface-variant" title="${esc(LoroI18n.t('Open the changes'))}">
        <span class="material-symbols-outlined text-[14px]" aria-hidden="true">difference</span>
        ${ch.branch ? `<span class="max-w-[10rem] truncate">${esc(ch.branch)}</span> · ` : ''}${esc(LoroI18n.t(ch.files === 1 ? '1 file' : '{} files').replace('{}', ch.files))}
        <span class="text-primary">+${ch.additions}</span> <span class="text-error">−${ch.deletions}</span></button>
        <button type="button" onclick="LoroCheckpoints.open()" class="btn btn-sm btn-square ml-1.5 inline-flex items-center gap-1 text-on-surface-variant" title="${esc(LoroI18n.t('Checkpoints'))}"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">history</span></button>`;
    }

    async function loadConversations(duringSwitch = false) {
      if (isSwitchingEngine && !duringSwitch) return;
      const requestEngineChange = engineChange;
      if (LoroOrch.isActive()) {
        let list;
        try { list = await LoroOrch.listConversations(); } catch (error) { if (duringSwitch) throw error; return; }
        if (requestEngineChange !== engineChange) return;
        conversationsList = list;
        renderSidebarLists();
        return;
      }
      const res = await apiFetch(`/conversations?limit=40${myEngine() ? `&engine=${encodeURIComponent(myEngine())}` : ''}`);
      if (!res.ok) {
        if (duringSwitch) throw new Error(LoroI18n.t('Could not load conversations.'));
        return;
      }
      const data = await res.json();
      if (requestEngineChange !== engineChange) return;
      conversationsList = data.conversations || [];
      renderSidebarLists();
    }

    function onSidebarSearchInput() {
      if (isSwitchingEngine) return;
      const requestEngineChange = engineChange;
      const q = (document.getElementById('sidebar-search').value || '').trim();
      clearTimeout(searchDebounceTimer);
      renderProjectsSection(Boolean(q));
      if (q.length < 2) {
        remoteSearchResults = null;
        renderSidebarLists();
        return;
      }
      renderSidebarLists();
      searchDebounceTimer = setTimeout(async () => {
        try {
          const res = await apiFetch(`/conversations/search?q=${encodeURIComponent(q)}&limit=30${LoroOrch.isActive() ? '' : '&all_engines=true'}`);
          if (!res.ok) return;
          const data = await res.json();
          const curQ = (document.getElementById('sidebar-search').value || '').trim();
          if (curQ === q && requestEngineChange === engineChange) {
            remoteSearchResults = data.conversations || [];
            renderSidebarLists();
          }
        } catch {}
      }, 240);
    }

    function syncChatTabs() {
      window.LoroChatSplit?.sync();  // ESC-20b: the second column follows the project, engine and open chat
      if (LoroOrch.isActive()) { document.getElementById('chat-tabs')?.classList.add('hidden'); return; }
      LoroTabs.sync();
    }

    function renderSidebarLists() {
      renderSidebarListsNow();
      syncChatTabs();
    }

    function renderSidebarListsNow() {
      const q = (document.getElementById('sidebar-search').value || '').trim().toLowerCase();

      const pBox = document.getElementById('project-list');
      const filteredProjs = LoroRecency.sorted(projectsList.filter(p => !q || p.label.toLowerCase().includes(q) || p.path.toLowerCase().includes(q)), 'projects', p => p.label, p => p.last_used);
      pBox.innerHTML = filteredProjs.map(p => {
        const active = p.path === activeWorkdir;
        return `<button type="button" onclick="selectProject(${jsArg(p.path)})" class="btn btn-sm w-full flex-nowrap justify-between gap-2 text-left font-normal ${active ? 'btn-active' : 'btn-ghost'}">
          <div class="flex items-center gap-2 min-w-0">
            <span class="material-symbols-outlined text-[17px] ${active ? 'text-primary' : ''} shrink-0" style="${active ? "font-variation-settings: 'FILL' 1;" : ''}" aria-hidden="true">${active ? 'folder_open' : 'folder'}</span>
            <span class="font-body text-[13px] truncate">${esc(p.label)}</span>
          </div>
          <span class="flex shrink-0 items-center gap-1.5">
            ${p.last_used ? `<span class="conv-age" title="${esc(LoroRecency.fullDate(p.last_used))}">${LoroRecency.age(p.last_used)}</span>` : ''}
            ${active ? '<span class="w-1.5 h-1.5 rounded-full bg-primary shrink-0" aria-hidden="true"></span>' : ''}
          </span>
        </button>`;
      }).join('');

      const cBox = document.getElementById('conv-list');
      cBox.setAttribute('aria-busy', String(conversationsLoading));
      if (conversationsLoading) {
        cBox.innerHTML = `<div role="status"><span class="sr-only">${LoroI18n.t('Loading conversations…')}</span>
          <div aria-hidden="true" class="flex flex-col gap-2 px-3 py-1">${[70, 55, 80, 60, 45].map((w) => `<div class="skeleton h-7 rounded-btn" style="width:${w}%"></div>`).join('')}</div></div>`;
        return;
      }
      const sourceConvs = (q.length >= 2 && remoteSearchResults !== null)
        ? remoteSearchResults
        : conversationsList.filter(c => !q || (c.title || c.id).toLowerCase().includes(q));
      if (!sourceConvs.length) {
        cBox.innerHTML = q
          ? `<div class="px-3 py-2 text-[12px] text-on-surface-variant">${LoroI18n.t('No conversations')}</div>`
          : `<div class="flex flex-col items-start gap-2 px-3 py-3 text-[12px] text-on-surface-variant">
              <span>${LoroI18n.t('No conversations yet in this project.')}</span>
              <button type="button" onclick="newConversation()" class="btn btn-ghost btn-sm inline-flex items-center gap-1.5 text-primary">
                <span class="material-symbols-outlined text-[16px]" aria-hidden="true">add_comment</span>${LoroI18n.t('Start one')}
              </button>
            </div>`;
        return;
      }
      const archivedCount = sourceConvs.filter(c => c.archived).length;
      const orderedConvs = LoroRecency.sorted(sourceConvs, 'conversations', c => c.title || c.id, c => c.last_used, c => c.pinned);
      const shownConvs = [...orderedConvs.filter(c => !c.archived), ...(showArchived ? orderedConvs.filter(c => c.archived) : [])];
      const archivedRow = archivedCount && !LoroOrch.isActive()
        ? `<button type="button" onclick="toggleArchivedList()" aria-expanded="${showArchived}" class="btn btn-ghost btn-sm flex items-center gap-1.5 text-left text-on-surface-variant justify-start">
            <span class="material-symbols-outlined text-[16px]" aria-hidden="true">${showArchived ? 'expand_less' : 'archive'}</span>
            ${showArchived ? LoroI18n.t('Hide archived') : `${LoroI18n.t('Archived')} (${archivedCount})`}
          </button>` : '';
      const unfolded = openChildren();
      const childMarks = {
        stopped: ['stop_circle', 'text-on-surface-variant', LoroI18n.t('Stopped')],
        queued: ['schedule', 'text-on-surface-variant', LoroI18n.t('Queued')],
        done_with_problems: ['report', 'text-tertiary', LoroI18n.t('Done with problems')],
        not_done: ['cancel', 'text-error', LoroI18n.t('Not done')],
      };
      const childMark = (state) => {
        const mark = childMarks[state];
        if (!mark) return statusMark(state === 'not_done' ? 'failed' : state);
        return `<span class="material-symbols-outlined text-[13px] leading-none shrink-0 ${mark[1]}" title="${esc(mark[2])}" role="img" aria-label="${esc(mark[2])}">${mark[0]}</span>`;
      };
      // CAP-2: one task of an orchestration under its row: how it is going, engine, what it does and how long it took.
      const childRow = (c, k) => {
        const live = k.state === 'running' || k.state === 'waiting';
        const start = (Date.parse(k.started_at) || 0) / 1000;
        const end = live ? Date.now() / 1000 : (Date.parse(k.ended_at) || 0) / 1000;
        const took = start ? LoroRecency.age(start, end) : '';
        const name = (enginesList.find(e => e.id === k.engine) || {}).name || k.engine || k.executor_id;
        const title = k.review ? LoroI18n.t('Final review') : (k.title || k.executor_id);
        return `<div role="button" tabindex="0" data-child="${esc(k.delegation_id)}" onclick="openConversationChild(${jsArg(c.id)}, ${jsArg(k.delegation_id)})" onkeydown="if (event.key === 'Enter') this.click()" title="${esc(`${name} · ${title}`)}" class="conv-child flex min-h-[30px] cursor-pointer items-center gap-1.5 rounded-btn py-1 pl-7 pr-3 text-on-surface-variant hover:bg-surface-container">
          <span class="material-symbols-outlined text-[14px] text-on-surface-variant/70 shrink-0" aria-hidden="true">subdirectory_arrow_right</span>
          ${childMark(k.state)}
          <span class="min-w-0 flex-1 truncate font-body text-[12px]"><span class="text-primary/80">${esc(name)}</span> · ${esc(title)}</span>
          ${took ? `<span class="conv-age shrink-0 tabular-nums" title="${esc(LoroRecency.fullDate(start))}">${took}</span>` : ''}
        </div>`;
      };
      const childrenHtml = (c) => {
        const kids = c.children || [];
        const open = unfolded.has(c.id);
        return kids.filter(k => open || ['running', 'waiting', 'queued'].includes(k.state)).map(k => childRow(c, k)).join('');
      };
      const childrenToggle = (c) => {
        const kids = c.children || [];
        if (!kids.length) return '';
        const open = unfolded.has(c.id);
        const label = open ? LoroI18n.t('Hide the tasks') : LoroI18n.t('Show the tasks');
        return `<button type="button" onclick="event.stopPropagation(); toggleConversationChildren(${jsArg(c.id)})" aria-expanded="${open}" aria-label="${esc(label)}" title="${esc(label)}" class="btn btn-ghost btn-sm conv-kids -ml-1.5 shrink-0 inline-flex items-center tabular-nums text-on-surface-variant">
            <span class="material-symbols-outlined text-[16px]" aria-hidden="true">${open ? 'expand_more' : 'chevron_right'}</span>${kids.length}
          </button>`;
      };
      // CAP-3: what the project changed (branch, files, lines) under the title of the rows that work or were the last of it.
      const changesLine = (c) => {
        const ch = c.changes;
        if (!ch || !(ch.files || ch.additions || ch.deletions)) return '';
        return `<div class="text-[11px] text-on-surface-variant/80 truncate mt-0.5 tabular-nums" title="${esc(ch.branch || '')}">${ch.branch ? `<span class="material-symbols-outlined text-[12px] align-[-2px]" aria-hidden="true">fork_right</span> ${esc(ch.branch)} · ` : ''}${esc(LoroI18n.t(ch.files === 1 ? '1 file' : '{} files').replace('{}', ch.files))} <span class="text-primary">+${ch.additions}</span> <span class="text-error">−${ch.deletions}</span></div>`;
      };
      const convRow = (c) => {
        const active = c.id === activeConversationId;
        const statusDot = statusMark(activity.find(item => item.conversation_id === c.id)?.state
          || (c.running ? 'running' : c.has_unread ? 'done' : ''));
        const snippetHtml = (q.length >= 2 && c.match_snippet)
          ? `<div class="text-[11px] text-on-surface-variant/80 truncate mt-0.5">${esc(c.match_snippet)}</div>`
          : (c.subtitle ? `<div class="text-[11px] text-on-surface-variant/80 truncate mt-0.5">${esc(c.subtitle)}</div>` : '');
        return `<div data-cid="${esc(c.id)}" role="button" tabindex="0" onkeydown="if (event.target === this && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); this.click(); }" onclick="openSearchResult(${jsArg(c.id)}, ${jsArg(c.engine || '')})" ${active ? 'data-active' : ''} class="conv-row group relative flex items-center justify-between gap-1 ${c.archived ? 'opacity-60' : ''} rounded-btn py-1.5 px-3 cursor-pointer transition-colors ${active ? 'bg-surface-container text-on-surface' : 'text-on-surface-variant hover:bg-surface-container'}">
          <div class="flex items-start gap-1.5 min-w-0 flex-1">
            <div class="flex items-center gap-1.5 pt-0.5 shrink-0">
              ${childrenToggle(c)}${statusDot}
              ${c.pinned ? '<span class="material-symbols-outlined text-[14px] text-primary shrink-0" style="font-variation-settings: \'FILL\' 1;" aria-hidden="true">push_pin</span>' : ''}
            </div>
            <div class="min-w-0 flex-1">
              <div class="flex items-baseline gap-2"><span class="font-body text-[13px] truncate">${esc(c.title || c.id)}</span>${c.last_used ? `<span class="conv-age ml-auto" title="${esc(LoroRecency.fullDate(c.last_used))}">${LoroRecency.age(c.last_used)}</span>` : ''}</div>
              ${c.engine && q.length >= 2 ? `<div class="text-[10px] uppercase tracking-wide text-primary/80 mt-0.5">${esc((enginesList.find(e => e.id === c.engine) || {}).name || c.engine)}</div>` : ''}
              ${snippetHtml}${changesLine(c)}
            </div>
          </div>
          <button type="button" onclick="event.stopPropagation(); openConversationMenu(this, ${jsArg(c.id)})" aria-label="${esc(LoroI18n.t('Conversation options'))}" aria-haspopup="menu" class="btn btn-ghost btn-sm btn-square conv-more shrink-0 inline-flex items-center justify-center text-on-surface-variant">
            <span class="material-symbols-outlined text-[20px]" aria-hidden="true">more_vert</span>
          </button>
        </div>${childrenHtml(c)}`;
      };
      // CAP-1: what needs the user comes first, then what works, what waits for a review, the pinned ones and the rest.
      const stateOf = (c) => activity.find(item => item.conversation_id === c.id)?.state || (c.running ? 'running' : c.has_unread ? 'done' : '');
      const bucketOf = (c) => {
        const state = stateOf(c);
        if (state === 'waiting' || state === 'failed') return 'needs';
        if (state === 'running') return 'working';
        if (state === 'changes' || state === 'done') return 'review';
        return c.pinned ? 'pinned' : 'rest';
      };
      const BUCKETS = [
        ['needs', 'pan_tool', LoroI18n.t('Need you')],
        ['working', 'progress_activity', LoroI18n.t('Working now')],
        ['review', 'rate_review', LoroI18n.t('To review')],
        ['pinned', 'push_pin', LoroI18n.t('Pinned chats')],
        ['rest', 'history', LoroI18n.t('Recent')],
      ];
      const rank = (c) => BUCKETS.findIndex(b => b[0] === bucketOf(c));
      const byState = (list) => list.map((c, i) => [c, i]).sort((x, y) => rank(x[0]) - rank(y[0]) || x[1] - y[1]).map(x => x[0]);
      const collapsed = collapsedGroups();
      const bucketHeader = (key, icon, label, count, folded) => `<button type="button" onclick="toggleConversationGroup(${jsArg('state:' + key)})" aria-expanded="${!folded}" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap justify-start conv-group flex w-full items-center gap-1.5 text-on-surface-variant">
          <span class="material-symbols-outlined text-[15px]" aria-hidden="true">${folded ? 'chevron_right' : 'expand_more'}</span>
          <span class="material-symbols-outlined text-[15px]" aria-hidden="true">${icon}</span>
          <span class="min-w-0 flex-1 truncate normal-case tracking-normal">${esc(label)}</span>
          <span class="shrink-0 tabular-nums">${count}</span>
        </button>`;
      let listHtml;
      if (groupByProject() && q.length < 2) {
        // One group on top with what needs you in every project; each project keeps its rows by state.
        const needs = shownConvs.filter(c => bucketOf(c) === 'needs');
        const needsFolded = collapsed.has('state:needs');
        const needsHtml = needs.length
          ? bucketHeader('needs', 'pan_tool', LoroI18n.t('Need you'), needs.length, needsFolded) + (needsFolded ? '' : needs.map(convRow).join(''))
          : '';
        const groups = new Map();
        for (const c of shownConvs) {
          if (bucketOf(c) === 'needs') continue;
          const key = c.workdir || '';
          if (!groups.has(key)) groups.set(key, []);
          groups.get(key).push(c);
        }
        const newest = (list) => Math.max(0, ...list.map(c => c.last_used || 0));
        listHtml = needsHtml + [...groups.entries()].sort((x, y) => newest(y[1]) - newest(x[1])).map(([path, list]) => {
          const label = path ? ((projectsList.find(pr => pr.path === path) || {}).label || path.split('/').filter(Boolean).pop() || path) : LoroI18n.t('No project');
          const folded = collapsed.has(path);
          const states = list.map(stateOf);
          const dot = statusMark(['waiting', 'changes', 'failed', 'running', 'done'].find(st => states.includes(st)) || '');
          return `<button type="button" onclick="toggleConversationGroup(${jsArg(path)})" aria-expanded="${!folded}" title="${esc(path)}" class="btn btn-ghost btn-sm h-auto min-h-8 text-left font-normal flex-nowrap justify-start conv-group flex w-full items-center gap-1.5 text-on-surface-variant">
              <span class="material-symbols-outlined text-[15px]" aria-hidden="true">${folded ? 'chevron_right' : 'expand_more'}</span>
              <span class="material-symbols-outlined text-[15px]" aria-hidden="true">folder</span>
              <span class="min-w-0 flex-1 truncate normal-case tracking-normal">${esc(label)}</span>${dot}
              <span class="shrink-0 tabular-nums">${list.length}</span>
            </button>${folded ? '' : byState(list).map(convRow).join('')}`;
        }).join('');
      } else if (q.length < 2 && shownConvs.some(c => bucketOf(c) !== 'rest')) {
        listHtml = BUCKETS.map(([key, icon, label]) => {
          const list = shownConvs.filter(c => bucketOf(c) === key);
          if (!list.length) return '';
          const folded = collapsed.has('state:' + key);
          return bucketHeader(key, icon, label, list.length, folded) + (folded ? '' : list.map(convRow).join(''));
        }).join('');
      } else {
        listHtml = shownConvs.map(convRow).join('');
      }
      cBox.innerHTML = listHtml + archivedRow;
      syncChangesChip();
    }
