/* LoroI18n.t('Statistics'): how the relay / knowledge / orchestrator features are used (GET /metrics).
   Counts only, to improve the setup (which engines run out of quota, who gets the work). */
window.LoroMetrics = (() => {
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const NAMES = { agy: 'Antigravity', codex: 'Codex', claude: 'Claude Code', opencode: 'OpenCode', orchestrator: LoroI18n.t('Orchestrator') };
  const name = (id) => NAMES[id] || window.voxEngineNames?.[id] || id;
  /** «claude · default» as the owner reads it: the engine's name and its model's. */
  const labelName = (key) => String(key).split(' · ').map((part) => part === 'default' ? LoroI18n.t('Default') : NAMES[part] || LoroModels.name(part)).join(' · ');
  let days = Number(LoroPresentation.get('stats_days')) || 30;  // the period it opens with (Settings > Chat)

  // One colour per engine, the same in every chart. The class names are written whole so Tailwind keeps them.
  const ENGINE_BG = { claude: 'bg-warning', agy: 'bg-primary', codex: 'bg-accent', opencode: 'bg-secondary', orchestrator: 'bg-success' };
  const TURN_BG = ['bg-primary', 'bg-secondary', 'bg-accent', 'bg-warning', 'bg-success'];
  const engineBg = (id) => ENGINE_BG[id] || 'bg-base-content/40';
  const fmt = (n) => {
    n = Number(n) || 0;
    if (n >= 1e9) return `${(n / 1e9).toFixed(1)} G`;
    if (n >= 1e6) return `${(n / 1e6).toFixed(1)} M`;
    if (n >= 1e3) return `${(n / 1e3).toFixed(1)} k`;
    return String(n);
  };

  /** One bar split in parts: what share each has, at a glance. */
  const shareBar = (parts) => `<div class="flex h-3 w-full overflow-hidden rounded-full bg-base-300" role="img">${parts.filter((p) => p.value > 0)
    .map((p) => `<div class="${p.bg}" style="flex:${p.value} 1 0" title="${esc(p.name)}"></div>`).join('')}</div>`;
  const legend = (parts, show) => {
    const total = parts.reduce((sum, p) => sum + p.value, 0) || 1;
    return `<ul class="flex flex-wrap gap-x-4 gap-y-1">${parts.map((p) => `<li class="flex items-center gap-1.5 font-label text-[12px] text-on-surface-variant">
      <span class="inline-block h-2 w-2 rounded-full ${p.bg}" aria-hidden="true"></span>${esc(p.name)} ${show(p.value)} · ${Math.round(p.value * 100 / total)} %</li>`).join('')}</ul>`;
  };
  /** Names with a bar each, the longest for the biggest. */
  const rankBars = (parts, show) => {
    const biggest = Math.max(1, ...parts.map((p) => p.value));
    return `<div class="flex flex-col gap-2">${parts.map((p) => `<div><div class="flex justify-between gap-2 font-label text-[12px]">
      <span class="truncate text-on-surface">${esc(p.name)}</span><span class="text-on-surface-variant">${show(p.value)}</span></div>
      <div class="mt-0.5 h-1.5 w-full rounded-full bg-base-300"><div class="h-full rounded-full ${p.bg}" style="width:${(p.value * 100 / biggest).toFixed(1)}%"></div></div></div>`).join('')}</div>`;
  };
  const sectionLabel = (text) => `<p class="mt-1 font-label text-[12px] text-on-surface-variant">${esc(text)}</p>`;
  const tile = (value, label, accent) => `<div class="flex-1 rounded-xl bg-base-300 px-3 py-2">
    <div class="font-title text-[20px] font-semibold ${accent ? 'text-primary' : 'text-on-surface'}">${esc(value)}</div>
    <div class="font-label text-[11px] text-on-surface-variant">${esc(label)}</div></div>`;
  /** Tokens per day as bars, oldest on the left; today's is the brightest. */
  const dayBars = (days) => {
    const ordered = [...days].reverse();
    const biggest = Math.max(1, ...ordered.map((d) => d.new_tokens));
    const short = (key) => String(key || '').slice(-5);
    return `<div class="flex h-24 items-end gap-px md:gap-0.5">${ordered.map((d, i) => `<div class="flex-1 rounded-t bg-primary ${i === ordered.length - 1 ? '' : 'opacity-60'}"
      style="height:${Math.max(3, d.new_tokens * 100 / biggest).toFixed(1)}%" title="${esc(d.key)} · ${fmt(d.new_tokens)}"></div>`).join('')}</div>
      <div class="flex justify-between font-label text-[11px] text-on-surface-variant"><span>${esc(short(ordered[0]?.key))}</span>
      <span>max ${fmt(biggest)}</span><span>${esc(short(ordered[ordered.length - 1]?.key))}</span></div>`;
  };

  const tokensCard = (t) => {
    if (!t || !t.turns) return '';
    const engines = (t.by_engine || []).map((r) => ({ name: name(r.key), value: r.new_tokens, bg: engineBg(r.key) }));
    const models = (t.by_model || []).slice(0, 6).map((r, i) => ({ name: name(r.key), value: r.new_tokens, bg: TURN_BG[i % 5] }));
    return `<section class="${LoroDialog.ui.card} flex flex-col gap-3 mb-3">
      <h2 class="font-title text-[14px] font-semibold text-on-surface">${LoroI18n.t('Tokens used')}</h2>
      <div class="flex gap-2">${tile(fmt(t.new_tokens), LoroI18n.t('New tokens'), true)}${tile(String(t.turns), LoroI18n.t('Turns'))}${tile(fmt(t.processed_tokens), LoroI18n.t('With cache'))}</div>
      ${(t.by_day || []).length > 1 && LoroPresentation.get('stats_day_chart') === 'true' ? sectionLabel(LoroI18n.t('Tokens per day')) + dayBars(t.by_day) : ''}
      ${engines.length ? sectionLabel(LoroI18n.t('By engine')) + shareBar(engines) + legend(engines, fmt) : ''}
      ${models.length && LoroPresentation.get('stats_by_model') === 'true' ? sectionLabel(LoroI18n.t('By model')) + rankBars(models, fmt) : ''}</section>`;
  };

  const metricCard = (m) => {
    const engines = Object.entries(m.by_engine || {}).sort((a, b) => b[1] - a[1]).slice(0, 5)
      .map(([k, n]) => ({ name: name(k), value: n, bg: engineBg(k) }));
    const labels = Object.entries(m.by_label || {}).sort((a, b) => b[1] - a[1]).slice(0, 4)
      .map(([k, n], i) => ({ name: labelName(k), value: n, bg: TURN_BG[i % 5] }));
    return `<section class="${LoroDialog.ui.card} flex flex-col gap-2">
      <div class="flex items-baseline justify-between gap-2"><h2 class="font-title text-[14px] font-semibold text-on-surface">${esc(m.title)}</h2>
        <span class="font-title text-[24px] font-semibold text-primary">${m.total}</span></div>
      ${engines.length ? shareBar(engines) + legend(engines, String) : ''}
      ${labels.length ? sectionLabel(LoroI18n.t(m.kind.startsWith('encargo') ? 'By executor' : 'Detail')) + rankBars(labels, String) : ''}</section>`;
  };

  async function render(view) {
    const ui = LoroDialog.ui;
    view.body.innerHTML = `<div class="${ui.segments} grid-cols-3">${[7, 30, 90].map((d) => `<button type="button" data-days="${d}" class="${ui.segment(days === d)}">${LoroI18n.t(`${d} days`)}</button>`).join('')}</div>
      ${LoroLoading.block(LoroI18n.t('Loading…'))}`;
    let data;
    try {
      const res = await apiFetch(`/metrics?days=${days}`);
      data = await res.json();
      if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
    } catch (err) {
      view.body.lastElementChild.outerHTML = `<p class="${ui.note('error')}">${LoroI18n.t('Could not load them:')} ${esc(err.message)}</p>`;
      return;
    }
    const items = data.metrics || [];
    view.body.lastElementChild.outerHTML = tokensCard(data.tokens) + (items.length
      ? `<div class="grid grid-cols-1 md:grid-cols-2 gap-3">${items.map(metricCard).join('')}</div>`
      : data.tokens?.turns ? '' : `<p class="${ui.note()}">${LoroI18n.t('No data in this period yet. It fills up as you use handovers, memory and the orchestrator.')}</p>`);
  }

  function open() {
    const view = LoroDialog.panel({ title: LoroI18n.t('Statistics'), icon: 'monitoring', width: 760,
      subtitle: LoroI18n.t('Handovers, quotas, tasks and proposals. Only counts are kept, never content.') });
    view.dialog.addEventListener('click', (event) => {
      const button = event.target.closest('[data-days]');
      if (!button) return;
      days = Number(button.dataset.days);
      render(view);
    });
    render(view);
  }

  // The same statistics inside a page area (the tools panel) instead of a dialog.
  let mounted = null;
  function mount(host) {
    const view = { body: host, dialog: host };
    if (mounted !== host) {
      mounted = host;
      host.addEventListener('click', (event) => {
        const button = event.target.closest('[data-days]');
        if (!button) return;
        days = Number(button.dataset.days);
        render(view);
      });
    }
    return render(view);
  }

  return { open, mount };
})();
