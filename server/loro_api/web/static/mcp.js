/* LoroI18n.t('MCP tools'): which of Loro's tools the agents get, and what the project's
   lint / test / build / deploy actions run (GET/PUT /mcp/config). */
window.LoroMcp = (() => {
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const LABELS = { lint: LoroI18n.t('Lint (check code)'), test: 'Tests', build: LoroI18n.t('Build'), deploy: LoroI18n.t('Deploy') };
  let data = null;
  const HELP = [
    { text: LoroI18n.t('Write what you would type in a terminal inside the project folder. Examples:') },
    { text: 'Python', command: 'ruff check .' },
    { text: 'Node', command: 'npm run lint' },
    { text: 'Android', command: './gradlew --console=plain -q testDebugUnitTest' },
    { text: LoroI18n.t('If you get «command not found», the program is not in the server PATH: use its full path. To find it (macOS and Linux; on Windows use «where»):'), command: 'which ruff' },
    { text: LoroI18n.t('If the action takes longer than the limit, raise it.') },
  ];

  async function request(options) {
    const res = await apiFetch('/mcp/config', options);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `Error ${res.status}`);
    return body;
  }

  function draw(view, message, isError) {
    const ui = LoroDialog.ui;
    const project = data.project || { actions: [] };
    view.body.innerHTML = `
      ${message ? `<p class="${ui.note(isError ? 'error' : undefined)}">${esc(message)}</p>` : ''}
      <section class="${ui.card} flex flex-col gap-3">
        <div><h2 class="font-title text-[14px] font-semibold text-on-surface">${LoroI18n.t('Project actions')}</h2>
          <p class="font-body text-[12px] text-on-surface-variant break-all">${esc(project.root)}</p>
          <p class="font-body text-[12px] text-on-surface-variant">${LoroI18n.t('Saved in .loro.json. Terminal commands the agent can run; not used in Plan mode. Empty = autodetect.')}</p></div>
        <details class="collapse collapse-arrow border border-base-300 bg-base-100"><summary class="collapse-title">${LoroI18n.t('How to fill it in and what to do if it fails')}</summary>
          <div class="collapse-content flex flex-col gap-2">${voxHelp(HELP)}</div></details>
        ${project.actions.map((a) => `<label class="flex flex-col gap-1">
          <span class="font-label text-[12px] text-on-surface">${esc(LABELS[a.action] || a.action)}</span>
          <input class="${ui.input} font-code" data-action="${esc(a.action)}" value="${esc(a.command)}" placeholder="${esc(a.effective && !a.command ? `${LoroI18n.t('Autodetected')}: ${a.effective}` : LoroI18n.t('Not set'))}" spellcheck="false" autocomplete="off">
        </label>`).join('')}
        <label class="flex flex-col gap-1">
          <span class="font-label text-[12px] text-on-surface">${LoroI18n.t('Time limit per action (seconds, 30–900)')}</span>
          <input class="${ui.input}" id="mcp-timeout" type="number" min="30" max="900" value="${Number(data.action_timeout) || 240}">
        </label>
      </section>
      <section class="${ui.card} flex flex-col gap-2">
        <h2 class="font-title text-[14px] font-semibold text-on-surface">${LoroI18n.t('Tools available to agents')}</h2>
        ${data.tools.map((t) => `<label class="flex items-start justify-between gap-3 py-1">
          <span class="min-w-0"><span class="block font-body text-[13px] text-on-surface">${esc(t.title)}</span>
            <span class="block font-body text-[11px] text-on-surface-variant">${esc(t.description)}</span></span>
          <input type="checkbox" data-tool="${esc(t.name)}" ${t.enabled ? 'checked' : ''} class="checkbox checkbox-sm mt-1 w-5 h-5 shrink-0">
        </label>`).join('')}
      </section>
      <button type="button" data-save class="${ui.primary} self-end">${LoroI18n.t('Save')}</button>`;
  }

  async function save(view) {
    const body = {
      disabled_tools: [...view.body.querySelectorAll('[data-tool]')].filter((el) => !el.checked).map((el) => el.dataset.tool),
      action_timeout: Number(view.body.querySelector('#mcp-timeout').value),
    };
    // Only the commands that changed are written to the project's file.
    const changed = {};
    for (const el of view.body.querySelectorAll('[data-action]')) {
      const before = (data.project.actions.find((a) => a.action === el.dataset.action) || {}).command || '';
      if (el.value.trim() !== before) changed[el.dataset.action] = el.value.trim();
    }
    if (Object.keys(changed).length) Object.assign(body, { actions: changed, root: data.project.root });
    try {
      data = await request({ method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      draw(view, LoroI18n.t('Saved. It applies on the next turn.'));
    } catch (err) {
      draw(view, LoroI18n.t(`Could not save: ${err.message}`), true);
    }
  }

  async function open() {
    const view = LoroDialog.panel({ title: LoroI18n.t('MCP tools'), icon: 'build', width: 720,
      subtitle: LoroI18n.t('Which Loro tools agents use and how your project is tested.') });
    view.dialog.addEventListener('click', (event) => {
      if (event.target.closest('[data-save]')) save(view);
    });
    view.body.innerHTML = LoroLoading.block(LoroI18n.t('Loading…'));
    try {
      data = await request();
      draw(view);
    } catch (err) {
      view.body.innerHTML = `<p class="${LoroDialog.ui.note('error')}">${LoroI18n.t('Could not load:')} ${esc(err.message)}</p>`;
    }
  }

  return { open };
})();
