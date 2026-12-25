// The tabs of the tools panel that were dialogs before (ESC-15): the session context, scheduled tasks and usage.
// They read the page's own state (`activeEngine`, `messages`, …) when they are drawn.
window.LoroToolsTabs = (() => {
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const t = (text) => LoroI18n.t(text);
  const gauges = new Map(); // conversation id -> what the last answer said about its window

  function noteGauge(conversationId, gauge) {
    if (conversationId && gauge) gauges.set(conversationId, gauge);
  }

  const gaugeOf = (conversationId) => gauges.get(conversationId);

  const fmt = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)} M` : n >= 1e3 ? `${Math.round(n / 1e3)} k` : String(n));

  function row(label, value) {
    return `<div class="flex items-baseline justify-between gap-3 py-1.5 text-[13px]"><dt class="text-on-surface-variant">${esc(label)}</dt><dd class="min-w-0 truncate text-right text-on-surface" title="${esc(value)}">${esc(value)}</dd></div>`;
  }

  function context(host) {
    const ui = LoroDialog.ui;
    const conversation = conversationsList.find((c) => c.id === activeConversationId);
    const engine = enginesList.find((e) => e.id === activeEngine);
    const gauge = gauges.get(activeConversationId);
    // What the picker shows, not the values the server uses («default», «medium»).
    const model = (modelsList || []).find((m) => m.id === activeModel)?.name || LoroModels.name(activeModel);
    const efforts = { low: t('Low'), medium: t('Medium'), high: t('High'), xhigh: t('Very high'), max: 'Max' };
    const modes = { auto: 'Auto', 'accept-edits': LoroI18n.t('Accept Edits'), plan: 'Plan' };
    const full = !!gauge && (gauge.percent >= 70 || gauge.tokens >= 200000);
    const canCompact = ['agy', 'claude'].includes(activeEngine);
    const meter = gauge
      ? `<section class="${ui.card} flex flex-col gap-2" aria-label="${esc(t('Conversation memory'))}">
          <div class="flex items-baseline justify-between"><h3 class="font-title text-[14px] font-semibold text-on-surface">${esc(t('Conversation memory'))}</h3>
            <span class="font-title text-[18px] font-semibold ${gauge.percent >= 70 ? 'text-warning' : 'text-primary'}">${gauge.percent}%</span></div>
          <progress class="progress ${gauge.percent >= 70 ? 'progress-warning' : 'progress-primary'} w-full" value="${gauge.percent}" max="100"></progress>
          <p class="text-[12px] text-on-surface-variant">${esc(fmt(gauge.tokens))} / ${esc(fmt(gauge.window))} ${esc(t('tokens in the window'))}</p>
          ${full ? `<div class="mt-1 flex flex-col gap-2 rounded-2xl border border-warning/50 bg-warning/10 p-3" role="alert">
            <p class="text-[12px] text-on-surface">${esc(canCompact ? t('Compacting it makes each turn cheaper.') : t('A new conversation makes each turn cheaper.'))}</p>
            <div class="flex flex-wrap gap-2">${canCompact ? '' : `<button type="button" data-relay-now class="${ui.secondary}">${esc(t('Continue with another agent'))}</button>`}
            <button type="button" data-compact-now class="${ui.primary}">${esc(canCompact ? t('Compact now') : t('New conversation'))}</button></div></div>` : ''}
        </section>`
      : `<p class="${ui.note()}">${esc(t('How full the conversation is shows after the next answer.'))}</p>`;
    host.innerHTML = `<div class="flex flex-col gap-3 p-3">
      ${meter}
      <section class="${ui.card}"><dl class="divide-y divide-outline-variant/50">
        ${row(t('Project'), activeWorkdir || '—')}
        ${row(t('Conversation'), conversation?.title || (activeConversationId ? activeConversationId : t('New conversation')))}
        ${row(t('Engine'), engine?.name || activeEngine || '—')}
        ${row(t('Model'), model || '—')}
        ${row(t('Mode'), modes[activeMode] || activeMode || '—')}
        ${row(t('Effort'), efforts[activeEffort] || activeEffort || '—')}
        ${row(t('Messages'), String(messages.length))}
      </dl></section>
      <div class="flex flex-wrap gap-1.5">
        <button type="button" class="${ui.secondary}" onclick="openModelModal()">${esc(t('Change model and effort'))}</button>
        <button type="button" class="${ui.secondary}" onclick="toggleChatSearch(true)">${esc(t('Search in this conversation'))}</button>
      </div></div>`;
    host.querySelector('[data-relay-now]')?.addEventListener('click', () => LoroRelay.open());
    host.querySelector('[data-compact-now]')?.addEventListener('click', () => runCompaction({ can_compact: canCompact, engine: activeEngine }, activeConversationId));
  }

  async function tasks(host) {
    host.innerHTML = '';
    const list = await LoroSchedules.mount(host);
    return list;
  }

  function usage(host) {
    return LoroMetrics.mount(host);
  }

  function memory(host) {
    LoroDialog.dock(host);
    return LoroKnowledge.open();
  }

  // The browser of the project: the tabs left open last time, or the last port previewed.
  async function preview(host) {
    const saved = localStorage.getItem(`loro_preview_tabs@${activeWorkdir}`);
    const ports = saved ? [] : await fetch_ports();
    return LoroPreview.open(activeWorkdir, ports[0] || null, '', host);
  }

  async function fetch_ports() {
    try {
      const response = await apiFetch(`/preview-ports?${new URLSearchParams({ project: activeWorkdir })}`);
      return (await response.json()).ports || [];
    } catch (_) { return []; }
  }

  function orchestration(host) {
    LoroDialog.dock(host, () => switchRightTab('orchestration'));
    return LoroOrch.configure();
  }

  return { context, tasks, usage, memory, preview, orchestration, noteGauge, gaugeOf };
})();
