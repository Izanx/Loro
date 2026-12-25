/* Engine cards shared by /setup and /welcome. Data comes from GET /api/setup/engines, so every
   engine (agy, Codex, Claude Code) is shown and configured the same way. Requires dialog.js. */
window.LoroEngines = (() => {
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const RISK = {
    safe: { get label() { return LoroI18n.lang() === 'es' ? 'Seguro' : 'Safe'; }, cls: 'bg-success-container text-on-success-container', ring: 'border-success/60' },
    medium: { get label() { return LoroI18n.lang() === 'es' ? 'Equilibrado' : 'Balanced'; }, cls: 'bg-warning-container text-on-warning-container', ring: 'border-warning/60' },
    danger: { get label() { return LoroI18n.lang() === 'es' ? 'Arriesgado' : 'Risky'; }, cls: 'bg-error-container text-on-error-container', ring: 'border-error/60' },
  };
  let engines = [];
  let onChange = () => {};

  async function api(path, options = {}) {
    let res;
    try { res = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...options }); }
    catch (_) { throw new Error(LoroI18n.t('Loro is not answering. It may have been closed: open it again (Loro Setup) and reload this page.')); }  // the server is not there (closed): not a bare «Failed to fetch»
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
    return data;
  }

  async function load() {
    engines = (await api('/api/setup/engines')).engines || [];
    return engines;
  }

  const ready = (e) => e.status.installed && e.status.logged_in !== false;

  function badge(ok, okText, badText, unknown = false) {
    const cls = unknown ? 'bg-surface-container-highest text-on-surface-variant'
      : ok ? 'bg-success-container text-on-success-container' : 'bg-warning-container text-on-warning-container';
    const icon = unknown ? 'help' : ok ? 'check_circle' : 'error';
    return `<span class="inline-flex items-center gap-1 rounded-btn px-2.5 py-1 font-label text-[11px] font-semibold ${cls}">
      <span class="material-symbols-outlined text-[14px]" aria-hidden="true">${icon}</span>${esc(ok ? okText : badText)}</span>`;
  }

  function commandBox(command) {
    if (!command) return '';
    return `<div class="mt-2 flex flex-wrap items-center gap-2 rounded-DEFAULT bg-surface-container-high border border-outline-variant px-3 py-2">
      <code class="flex-1 min-w-[9rem] break-words font-code text-[12.5px] text-primary">${esc(command)}</code>
      <button type="button" data-engine-action="copy" data-copy="${esc(command)}" class="btn btn-sm shrink-0 gap-1">
        <span class="material-symbols-outlined text-[14px]" aria-hidden="true">content_copy</span>${LoroI18n.t('Copy')}</button></div>`;
  }

  function stepBox(number, title, explain, command, url) {
    return `<div class="flex gap-3 rounded-md border border-outline-variant bg-surface-container p-3.5">
      <span class="shrink-0 grid place-items-center w-7 h-7 rounded-full bg-primary text-on-primary font-title text-[13px] font-bold">${number}</span>
      <div class="min-w-0 flex-1">
        <p class="font-title text-[14px] font-semibold text-on-surface">${esc(title)}</p>
        <p class="mt-0.5 text-[13px] leading-relaxed text-on-surface-variant">${esc(explain)}</p>
        ${commandBox(command)}
        ${window.LoroSafe.safeHttpUrl(url) ? `<a href="${esc(window.LoroSafe.safeHttpUrl(url))}" target="_blank" rel="noopener" class="mt-2 inline-flex items-center gap-1 font-label text-[12px] text-primary hover:underline">${LoroI18n.t('See the official instructions')}<span class="material-symbols-outlined text-[14px]" aria-hidden="true">open_in_new</span></a>` : ''}
      </div></div>`;
  }

  function pendingSteps(e) {
    const steps = [];
    if (!e.status.installed) steps.push(stepBox(1, LoroI18n.t('Install {}').replace('{}', e.name), e.install.explain, e.install.command, e.install.url));
    if (!e.status.installed || e.status.logged_in === false) {
      steps.push(stepBox(steps.length + 1, LoroI18n.t('Sign in'), e.login.explain, e.login.command, ''));
    }
    if (!steps.length) return '';
    return `<div class="flex flex-col gap-2">${steps.join('')}
      <p class="text-[12px] text-on-surface-variant">${LoroI18n.t('When you finish, press')} <strong>${LoroI18n.t('Check again')}</strong>.</p></div>`;
  }

  function permissionCards(e) {
    return `<fieldset class="flex flex-col gap-2">
      <legend class="mb-1 font-label text-[12px] font-semibold text-on-surface">${LoroI18n.t('How much freedom does the agent get?')}</legend>
      ${e.permissions.map((p) => {
        const risk = RISK[p.risk] || RISK.medium;
        const checked = e.settings.permission === p.value;
        return `<label class="flex gap-3 cursor-pointer rounded-md border p-3 transition-colors ${checked ? `${risk.ring} bg-surface-container` : 'border-outline-variant hover:bg-surface-container'}">
          <input type="radio" name="perm-${e.id}" value="${esc(p.value)}" data-engine-field="permission" data-risk="${p.risk}" ${checked ? 'checked' : ''} class="radio radio-sm mt-1" />
          <span class="min-w-0"><span class="flex flex-wrap items-center gap-2"><span class="font-title text-[14px] font-semibold text-on-surface">${esc(p.label)}</span>
            <span class="rounded-btn px-2 py-0.5 font-label text-[10.5px] font-semibold ${risk.cls}">${risk.label}</span></span>
          <span class="mt-0.5 block text-[12.5px] leading-relaxed text-on-surface-variant">${esc(p.explain)}</span></span></label>`;
      }).join('')}
      ${e.sandbox ? `<label class="flex items-start gap-3 cursor-pointer rounded-md border border-outline-variant p-3 hover:bg-surface-container">
        <input type="checkbox" data-engine-field="sandbox" ${e.settings.sandbox ? 'checked' : ''} class="checkbox checkbox-sm mt-1" />
        <span><span class="font-title text-[14px] font-semibold text-on-surface">${esc(e.sandbox.label)}</span>
        <span class="mt-0.5 block text-[12.5px] text-on-surface-variant">${esc(e.sandbox.explain)}</span></span></label>` : ''}
    </fieldset>`;
  }

  const inputCls = 'input input-bordered input-sm w-full font-code';
  const selectCls = 'select select-bordered select-sm w-full';

  function advancedFields(e) {
    const s = e.settings;
    return `<div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
      <label class="sm:col-span-2 flex flex-col gap-1"><span class="font-label text-[12px] font-semibold text-on-surface">${LoroI18n.t('Program')}</span>
        <div class="flex gap-2"><input data-engine-field="bin" value="${esc(s.bin)}" placeholder="Automatic detection" class="${inputCls}" />
        <button type="button" data-engine-action="detect" class="btn btn-sm shrink-0">${LoroI18n.t('Detect')}</button></div>
        <span class="text-[12px] text-on-surface-variant">${LoroI18n.t('Leave it empty and Loro finds it. Only needed if you installed it somewhere unusual.')}</span></label>
      <label class="flex flex-col gap-1"><span class="font-label text-[12px] font-semibold text-on-surface">${LoroI18n.t('Default model')}</span>
        <input data-engine-field="default_model" value="${esc(s.default_model)}" placeholder="Default" class="${inputCls}" />
        <span class="text-[12px] text-on-surface-variant">${esc(e.models_hint)}</span></label>
      <label class="flex flex-col gap-1"><span class="font-label text-[12px] font-semibold text-on-surface">${LoroI18n.t('Default reasoning')}</span>
        <select data-engine-field="default_effort" class="${selectCls}">
          <option value="">${LoroI18n.t('Default')}</option>
          ${e.efforts.map((level) => `<option value="${level}" ${s.default_effort === level ? 'selected' : ''}>${esc({ low: LoroI18n.t('Low (fast)'), medium: LoroI18n.t('Medium'), high: LoroI18n.t('High'), xhigh: LoroI18n.t('Very high'), max: LoroI18n.t('Maximum (slow)') }[level] || level)}</option>`).join('')}
        </select>
        <span class="text-[12px] text-on-surface-variant">${LoroI18n.t('More reasoning = more considered answers, but slower and using more.')}</span></label>
      <label class="flex flex-col gap-1"><span class="font-label text-[12px] font-semibold text-on-surface">${LoroI18n.t('Longest silence allowed')}</span>
        <div class="flex items-center gap-2"><input type="number" min="1" max="120" data-engine-field="timeout_minutes" value="${Math.round(s.timeout_seconds / 60)}" class="${inputCls} w-24" />
        <span class="text-[13px] text-on-surface-variant">${LoroI18n.t('minutes')}</span></div>
        <span class="text-[12px] text-on-surface-variant">${LoroI18n.t('A task can run as long as it needs. It is only stopped if the agent writes nothing for this long.')}</span></label>
    </div>`;
  }

  /** mode: 'setup' (full settings) or 'wizard' (status, steps and permissions). */
  function card(e, mode) {
    const st = e.status;
    const installedWord = LoroI18n.lang() === 'es' ? 'Instalado' : 'Installed';
    const versionText = st.version ? `${installedWord} · ${st.version}` : installedWord;
    const login = st.installed ? badge(st.logged_in === true, st.account ? LoroI18n.t(`Account: ${st.account}`) : LoroI18n.t('Signed in'), LoroI18n.t('Not signed in'), st.logged_in == null) : '';
    return `<article data-engine="${e.id}" class="rounded-xl border ${ready(e) ? 'border-outline-variant' : 'border-warning/50'} bg-surface-container-low p-5 flex flex-col gap-4">
      <header class="flex items-start gap-3">
        <span class="shrink-0 grid place-items-center w-11 h-11 rounded-md bg-primary-container text-on-primary-container"><span class="material-symbols-outlined text-[24px]" aria-hidden="true">${esc(e.icon)}</span></span>
        <div class="min-w-0 flex-1">
          <h3 class="font-title text-[17px] font-semibold text-on-surface">${esc(e.name)} <span class="font-body text-[12px] font-normal text-on-surface-variant">de ${esc(e.vendor)}</span></h3>
          <div class="mt-1.5 flex flex-wrap gap-1.5">${badge(st.installed, versionText, LoroI18n.t('Not installed'))}${login}</div>
        </div>
      </header>
      <p class="text-[13.5px] leading-relaxed text-on-surface-variant">${esc(e.summary)}</p>
      ${pendingSteps(e)}
      ${st.installed ? permissionCards(e) : ''}
      ${mode === 'setup' ? `<details class="collapse collapse-arrow border border-base-300 bg-base-100"><summary class="collapse-title font-semibold">${LoroI18n.t('Advanced settings')}</summary><div class="collapse-content">${advancedFields(e)}</div></details>` : ''}
      <div data-engine-result class="hidden rounded-md px-3 py-2 text-[13px]"></div>
      <div class="flex flex-wrap gap-2">
        ${mode === 'setup' && st.installed ? `<button type="button" data-engine-action="save" class="btn btn-primary btn-sm">Save</button>` : ''}
        ${st.installed && st.logged_in !== false ? `<button type="button" data-engine-action="test" class="btn btn-sm gap-1.5"><span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">play_arrow</span>${LoroI18n.t('Test')}</button>` : ''}
        <button type="button" data-engine-action="recheck" class="btn btn-sm gap-1.5"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">refresh</span>${LoroI18n.t('Check again')}</button>
      </div>
    </article>`;
  }

  function render(container, mode) {
    container.innerHTML = engines.map((e) => card(e, mode)).join('');
  }

  function showResult(cardEl, ok, html) {
    const box = cardEl.querySelector('[data-engine-result]');
    box.className = `rounded-md px-3 py-2 text-[13px] ${ok ? 'bg-success-container text-on-success-container' : 'bg-error-container text-on-error-container'}`;
    box.innerHTML = html;
  }

  function collect(cardEl) {
    const patch = {};
    const perm = cardEl.querySelector('[data-engine-field="permission"]:checked');
    if (perm) patch.permission = perm.value;
    cardEl.querySelectorAll('[data-engine-field]').forEach((el) => {
      const field = el.dataset.engineField;
      if (field === 'permission') return;
      if (field === 'sandbox') patch.sandbox = el.checked;
      else if (field === 'timeout_minutes') patch.timeout_seconds = Math.max(1, parseInt(el.value, 10) || 15) * 60;
      else patch[field] = el.value.trim();
    });
    return patch;
  }

  async function save(id, patch) {
    await api('/api/setup/config', { method: 'POST', body: JSON.stringify({ engines: { [id]: patch } }) });
  }

  /** Wire clicks inside `container`. `mode` decides whether permission changes save instantly. */
  function bind(container, mode, changed = () => {}) {
    onChange = changed;
    container.addEventListener('change', async (event) => {
      const input = event.target.closest('[data-engine-field="permission"]');
      if (!input) return;
      const cardEl = input.closest('[data-engine]');
      const id = cardEl.dataset.engine;
      const engine = engines.find((e) => e.id === id);
      if (input.dataset.risk === 'danger') {
        const sure = await LoroDialog.confirm({
          title: LoroI18n.t('Remove the restrictions?'),
          message: LoroI18n.t(`With this option, ${engine.name} can run any command and change any file on this computer without asking. Only on test or isolated computers.`),
          ok: LoroI18n.t('Yes, I understand'), danger: true,
        });
        if (!sure) { render(container, mode); return; }
      }
      engine.settings.permission = input.value;
      if (mode === 'wizard') {
        try { await save(id, { permission: input.value }); } catch (err) { showResult(cardEl, false, esc(err.message)); }
      }
      render(container, mode);
    });
    container.addEventListener('click', async (event) => {
      const button = event.target.closest('[data-engine-action]');
      if (!button) return;
      const cardEl = button.closest('[data-engine]');
      const id = cardEl?.dataset.engine;
      const action = button.dataset.engineAction;
      if (action === 'copy') {
        button.lastChild.textContent = LoroI18n.t((await LoroSafe.copy(button.dataset.copy)) ? 'Copied' : 'Could not copy');
        return;
      }
      button.disabled = true;
      try {
        if (action === 'recheck') {
          await load(); render(container, mode); onChange(engines);
        } else if (action === 'detect') {
          const res = await api(`/api/setup/engines/${id}/detect`, { method: 'POST' });
          if (res.found) { cardEl.querySelector('[data-engine-field="bin"]').value = res.path; showResult(cardEl, true, `Encontrado en <code>${esc(res.path)}</code>`); }
          else showResult(cardEl, false, LoroI18n.t('Not found in the usual places. Is it installed?'));
        } else if (action === 'save') {
          await save(id, collect(cardEl));
          await load(); render(container, mode); onChange(engines);
          showResult(container.querySelector(`[data-engine="${id}"]`), true, LoroI18n.t('Settings saved.'));
        } else if (action === 'test') {
          showResult(cardEl, true, `<span class="inline-flex items-center gap-2"><span class="loading loading-spinner loading-xs" aria-hidden="true"></span>${LoroI18n.t('Sending a test message… it may take a few seconds.')}</span>`);
          const res = await api(`/api/setup/engines/${id}/test`, { method: 'POST' });
          showResult(cardEl, res.ok, res.ok
            ? LoroI18n.t(`It works! It answered in ${res.seconds} s.`)
            : `No ha respondido bien. <span class="block mt-1 font-code text-[12px] whitespace-pre-wrap break-words">${esc(res.error)}</span>`);
        }
      } catch (err) {
        showResult(cardEl, false, esc(err.message));
      } finally {
        button.disabled = false;
      }
    });
  }

  return { load, render, bind, ready, list: () => engines };
})();
