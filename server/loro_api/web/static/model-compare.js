// Comparing models with your own tasks (block 11): a section of Bots. Loro replays some of your recent tasks with two
// models, in copies, and runs the checks those tasks passed. The first comparison only calibrates what one costs.
const LoroCompare = (() => {
  const esc = (text) => LoroSafe.esc(String(text ?? ''));
  const t = (key) => LoroI18n.t(key);
  const fill = (key, ...values) => values.reduce((text, value) => text.replace('{}', value), t(key));
  const CONCLUSION = { calibration: 'Calibration', orientative: 'Only orientative', nothing: 'Nothing to compare', wins: 'One model won', tie: 'Tie', stopped: 'Comparison stopped' };

  async function request(path, options = {}) {
    const response = await apiFetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Error ${response.status}`);
    return data;
  }

  const load = () => request('/models/comparisons').catch(() => null);

  function figures(report) {
    const all = report.verdict?.figures || {};
    return report.sides.map(side => {
      const f = all[side.key];
      const won = report.verdict?.winner === side.key;
      return `<li class="${won ? 'font-semibold text-on-surface' : 'text-on-surface-variant'}" data-side="${esc(side.key)}">${won ? '★ ' : ''}${esc(side.label)}: ${f
        ? esc(fill('{} of {} passed · {} min each · {} tokens each', f.passed, f.runs, f.minutes_each, f.tokens_each))
        : esc(t('not measured'))}</li>`;
    }).join('');
  }

  function method(report) {
    const cases = (report.cases || []).map(c => `<li class="break-words">• «${esc(c.request)}» · ${esc(c.checks.join(', '))}</li>`).join('');
    return `<details class="text-[12px] text-on-surface-variant" data-method><summary class="cursor-pointer">${esc(t('Method and cases'))}</summary>
      <p class="mt-1">${esc(fill('{} cases, {} repetitions each, in copies of the project. A run passes when it changed files and the checks the original task passed still pass.', (report.cases || []).length, report.repetitions))}</p>
      <p>${esc(fill('Left out: {} without a check Loro can repeat, {} whose check fails even on the original.', report.left_out, report.not_reproducible))}</p>
      ${cases ? `<ul class="mt-1 flex flex-col gap-1">${cases}</ul>` : ''}
      <p class="mt-1">${esc(t('Not measured: how good the code is beyond the checks, and tasks without a check.'))}</p></details>`;
  }

  function proposal(report) {
    const p = report.proposal;
    if (!p || p.state !== 'open') return p?.state === 'adopted' ? `<p class="text-[12px] text-on-surface-variant" data-proposal-done>${esc(t('You accepted it.'))}</p>` : '';
    const ui = LoroDialog.ui;
    return `<div class="rounded-lg bg-surface-container-high p-2 flex flex-col gap-1" data-proposal>
      <p class="text-[13px] text-on-surface">${esc(fill('Loro proposes using {} in: {}.', LoroModels.name(p.model) || t('Default'), p.posts.map(post => post.name).join(', ')))}</p>
      <div class="flex flex-wrap gap-1">${ui.button(ui.primary, 'check', t('Use it in those posts'), `data-adopt="${esc(report.id)}"`)}
      ${ui.button(ui.secondary, 'close', t('Not now'), `data-dismiss-proposal="${esc(report.id)}"`)}</div></div>`;
  }

  function card(report) {
    const ui = LoroDialog.ui;
    const kind = report.origin === 'new_model' ? t('New model') : t('You asked for it');
    return `<article class="${ui.card} flex flex-col gap-1" data-comparison="${esc(report.id)}" data-conclusion="${esc(report.verdict?.conclusion || '')}">
      <p class="font-semibold text-on-surface break-words">${esc(report.sides.map(s => s.label).join(' · vs · '))}</p>
      <p class="text-[12px] text-on-surface-variant">${esc(report.started.replace('T', ' '))} · ${esc(report.project.split('/').pop())} · ${esc(kind)} · ${esc(t(CONCLUSION[report.verdict?.conclusion] || 'Comparison running'))}</p>
      ${report.headline ? `<p class="text-[13px] text-on-surface break-words" data-headline>${esc(report.headline)}</p>` : ''}
      <ul class="flex flex-col gap-1 text-[13px]">${figures(report)}</ul>
      ${method(report)}${proposal(report)}</article>`;
  }

  function html(data) {
    if (!data) return '';
    const ui = LoroDialog.ui;
    const running = data.running;
    return `<section class="mt-3 flex flex-col gap-2" data-group="compare">
      ${ui.sectionHead(t('Compare models'), 'compare_arrows', running ? '' : ui.button(ui.secondary, 'add', t('Compare two models'), 'data-compare-start'))}
      <p class="${ui.note()}">${esc(t('Loro repeats some of your recent tasks with two models, in copies of the project, and runs the checks those tasks passed. The first time it only calibrates what it costs. It spends quota of both.'))}</p>
      <label class="flex items-start gap-2 text-[13px] text-on-surface"><input type="checkbox" data-compare-new class="checkbox checkbox-sm mt-1 w-5 h-5" ${data.enabled ? 'checked' : ''}>
        <span>${esc(t('Try new models at night'))}<span class="block text-[12px] text-on-surface-variant">${esc(t('When an engine brings a model Loro did not know, it compares it that night with the one you use, and the morning report says how it went. It changes nothing without you.'))}</span></span></label>
      ${running ? `<p class="flex items-center gap-2 text-[13px] text-on-surface" data-compare-running><span class="loading loading-spinner loading-xs" aria-hidden="true"></span>${esc(fill('Comparing: {} of {} runs', running.done, running.total || '…'))}
        ${ui.button(ui.secondary, 'stop', t('Stop'), 'data-compare-stop')}</p>` : ''}
      ${data.reports.length ? data.reports.map(card).join('') : `<p class="text-[13px] text-on-surface-variant">${esc(t('No comparisons yet.'))}</p>`}
    </section>`;
  }

  async function startForm() {
    const engines = enginesList.filter(e => e.available !== false).map(e => [e.id, e.name]);
    const loadModels = async (engine) => {
      try { return (await (await apiFetch(`/orchestrator/models/${encodeURIComponent(engine)}`)).json()).models || []; }
      catch (_) { return []; }
    };
    const options = (list) => [['', t('Default')], ...list.map(item => [item.id, item.name || item.id])];
    const first = await loadModels(activeEngine);
    const modelField = (side) => ({ name: `model_${side}`, type: 'select', label: `${t('Model')} ${side.toUpperCase()}`, value: '', options: options(first) });
    const engineField = (side) => ({ name: `engine_${side}`, type: 'select', label: `${t('Engine')} ${side.toUpperCase()}`, value: activeEngine, options: engines,
      onChange: async (engine, root) => {
        const models = await loadModels(engine);
        if (root.querySelector(`[name="engine_${side}"]`)?.value !== engine) return;
        root.querySelector(`[name="model_${side}"]`).innerHTML = options(models).map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('');
      } });
    const values = await LoroDialog.form({
      title: t('Compare two models'), ok: t('Compare'),
      fields: [
        { name: 'note', type: 'note', label: fill('With the tasks of {} that passed a check. Each one runs twice per model.', (activeWorkdir || '').split('/').pop()) },
        engineField('a'), modelField('a'), engineField('b'), modelField('b'),
        { name: 'cases', inputType: 'number', label: t('How many tasks (1 to 6)'), value: '4' },
      ],
    });
    if (!values) return false;
    await request('/models/comparisons', { method: 'POST', body: JSON.stringify({
      project: activeWorkdir, cases: Math.max(1, Math.min(6, Number(values.cases) || 4)),
      a: { engine: values.engine_a, model: values.model_a }, b: { engine: values.engine_b, model: values.model_b } }) });
    return true;
  }

  // A click inside Bots: true when it was one of ours (the caller reloads).
  async function onClick(button) {
    const d = button.dataset;
    if (d.compareStart !== undefined) return await startForm();
    if (d.compareStop !== undefined) { await request('/models/comparisons/stop', { method: 'POST' }); return true; }
    if (d.adopt) { await request(`/models/comparisons/${encodeURIComponent(d.adopt)}/adopt`, { method: 'POST' }); return true; }
    if (d.dismissProposal) { await request(`/models/comparisons/${encodeURIComponent(d.dismissProposal)}/dismiss`, { method: 'POST' }); return true; }
    return false;
  }

  async function onChange(input) {
    if (input.dataset.compareNew === undefined) return false;
    await request('/config', { method: 'PUT', body: JSON.stringify({ automation: { compare_new_models: input.checked } }) });
    return true;
  }

  return { load, html, onClick, onChange };
})();
