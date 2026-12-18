// Scheduled tasks: prompts that run on their own, each in a copy of the project.
const LoroSchedules = (() => {
  const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  const STATUS = { started: 'Started', error: 'It could not start', not_started: 'It could not start', no_git: 'The project no longer has Git', unchanged: 'Skipped: the project has not changed' };
  let panel = null;
  let tasks = [];

  async function request(path, options = {}) {
    const response = await apiFetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Error ${response.status}`);
    return data;
  }

  const when = (task) => task.kind === 'daily' ? `${LoroI18n.t('Every day')} ${task.time}`
    : task.kind === 'weekly' ? `${LoroI18n.t(DAYS[task.weekday])} ${task.time}`
      : task.kind === 'hours' ? `${LoroI18n.t('Hours between runs')}: ${task.every}`
        : `${LoroI18n.t('Once')} · ${task.at.replace('T', ' ')}`;

  function render() {
    if (!panel) return;
    const ui = LoroDialog.ui;
    const esc = LoroSafe.esc;
    panel.body.innerHTML = `<p class="${ui.note()}">${esc(LoroI18n.t('They run in a copy of the project: what they change waits for your approval. The computer must be on; a run missed while it slept happens once on waking.'))}</p>
      <button type="button" data-new class="self-start ${ui.primary}">${LoroI18n.t('New task')}</button>
      ${tasks.map(task => `<article class="${ui.card} flex flex-col gap-1.5 ${task.enabled ? '' : 'opacity-60'}">
        <button type="button" data-edit="${task.id}" class="btn btn-ghost btn-sm h-auto min-h-8 w-full justify-start py-1 text-left font-normal"><span class="line-clamp-3 whitespace-pre-wrap break-words">${esc(task.prompt)}</span></button>
        <p class="text-[12px] text-on-surface-variant">${esc(when(task))} · ${esc(task.project.split('/').pop())} · ${esc(window.voxEngineNames?.[task.engine] || task.engine)}</p>
        <p class="text-[12px] text-on-surface-variant">${task.enabled ? `${LoroI18n.t('Next')}: ${esc(task.next_run.replace('T', ' '))}` : LoroI18n.t('Paused')}${task.last_run ? ` · ${LoroI18n.t('Last')}: ${esc(task.last_run.replace('T', ' '))} (${esc(LoroI18n.t(STATUS[task.last_status] || task.last_status))})` : ''}</p>
        <div class="flex flex-wrap gap-1">
          <button type="button" data-edit="${task.id}" class="${ui.secondary}">${LoroI18n.t('View and edit')}</button>
          <button type="button" data-run="${task.id}" class="${ui.secondary}">${LoroI18n.t('Run now')}</button>
          <button type="button" data-toggle="${task.id}" class="${ui.secondary}">${LoroI18n.t(task.enabled ? 'Pause' : 'Resume')}</button>
          <button type="button" data-delete="${task.id}" class="${ui.danger}">${LoroI18n.t('Delete')}</button>
        </div></article>`).join('')}`;
  }

  async function load() {
    tasks = (await request('/schedules')).tasks;
    render();
  }

  // The same form creates a task and edits one: `task` holds what to start from.
  async function taskForm(task = null) {
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 11) + '09:00';
    const start = task || { prompt: '', engine: activeEngine, model: '', effort: '', mode: 'auto', kind: 'daily', time: '09:00', weekday: 0, at: tomorrow, every: 6, same_conversation: false, only_if_changed: false };
    const engines = enginesList.filter(e => e.available !== false).map(e => [e.id, e.name]);
    if (!engines.some(([id]) => id === start.engine)) engines.push([start.engine, window.voxEngineNames?.[start.engine] || start.engine]);
    // The models belong to the engine chosen in the form, so they are listed again when it changes.
    // WEB-FU-03: the model saved in the task is always an option, so a failed catalogue (or one that no longer lists it) does not blank it on Save.
    const modelOptions = (list, current = '') => [['', LoroI18n.t('Default')], ...list.map(item => [item.id, item.name || item.id]),
      ...(current && !list.some(item => item.id === current) ? [[current, current]] : [])];
    const loadModels = async (engine) => {
      try { return (await (await apiFetch(`/orchestrator/models/${encodeURIComponent(engine)}`)).json()).models || []; }
      catch (_) { return []; }
    };
    const firstModels = await loadModels(start.engine);
    const efforts = [['', LoroI18n.t('Default')], ['low', LoroI18n.t('Low')], ['medium', LoroI18n.t('Medium')], ['high', LoroI18n.t('High')]];
    const values = await LoroDialog.form({
      title: LoroI18n.t(task ? 'Edit task' : 'New task'),
      ok: LoroI18n.t(task ? 'Save' : 'Create'),
      fields: [
        { name: 'prompt', type: 'textarea', label: LoroI18n.t('What to ask'), value: start.prompt },
        { name: 'engine', type: 'select', label: LoroI18n.t('Engine'), value: start.engine, options: engines,
          onChange: async (engine, root) => {
            const select = root.querySelector('[name="model"]');
            const models = await loadModels(engine);
            if (root.querySelector('[name="engine"]')?.value !== engine) return;  // a later change of engine is already loading its own list
            const keep = engine === start.engine ? start.model || '' : '';
            select.innerHTML = modelOptions(models, keep).map(([value, label]) => `<option value="${LoroSafe.esc(value)}">${LoroSafe.esc(label)}</option>`).join('');
            select.value = keep;
          } },
        { name: 'model', type: 'select', label: LoroI18n.t('Model'), value: start.model || '', options: modelOptions(firstModels, start.model || '') },
        { name: 'effort', type: 'select', label: LoroI18n.t('Effort'), value: start.effort || '', options: efforts },
        { name: 'mode', type: 'select', label: LoroI18n.t('Mode'), value: start.mode || 'auto', options: [['auto', 'Auto'], ['accept-edits', LoroI18n.t('Accept Edits')], ['plan', 'Plan']] },
        { name: 'kind', type: 'select', label: LoroI18n.t('When'), value: start.kind, options: [['once', LoroI18n.t('Once')], ['daily', LoroI18n.t('Every day')], ['weekly', LoroI18n.t('Every week')], ['hours', LoroI18n.t('Every few hours')]] },
        { name: 'time', inputType: 'time', label: LoroI18n.t('Time (daily or weekly)'), value: start.time || '09:00' },
        { name: 'weekday', type: 'select', label: LoroI18n.t('Day (weekly)'), value: String(start.weekday || 0), options: DAYS.map((day, index) => [String(index), LoroI18n.t(day)]) },
        { name: 'at', inputType: 'datetime-local', label: LoroI18n.t('Date and time (once)'), value: start.at || tomorrow },
        { name: 'every', inputType: 'number', label: LoroI18n.t('Hours between runs'), value: String(start.every || 6) },
        { name: 'same_conversation', type: 'checkbox', label: LoroI18n.t('Always continue in the same conversation'), checked: Boolean(start.same_conversation) },
        { name: 'only_if_changed', type: 'checkbox', label: LoroI18n.t('Only if the project has changed since the last run'), checked: Boolean(start.only_if_changed) },
      ],
    });
    if (!values) return null;
    return { ...values, project: task ? task.project : activeWorkdir, weekday: Number(values.weekday), every: Number(values.every) || 1, same_conversation: Boolean(values.same_conversation), only_if_changed: Boolean(values.only_if_changed) };
  }

  async function create() {
    const body = await taskForm();
    if (body) await request('/schedules', { method: 'POST', body: JSON.stringify(body) });
  }

  async function edit(id) {
    const task = tasks.find(t => t.id === id);
    const body = task && await taskForm(task);
    if (body) await request(`/schedules/${id}`, { method: 'PUT', body: JSON.stringify(body) });
  }

  async function onClick(event) {
    const button = event.target.closest('button');
    if (!button) return;
    const { run, toggle, delete: remove, edit: editId } = button.dataset;
    try {
      if (button.dataset.new !== undefined) await create();
      else if (editId) await edit(editId);
      else if (run) { await request(`/schedules/${run}/run`, { method: 'POST' }); window.LoroToast?.show({ message: LoroI18n.t('Task started.'), icon: 'schedule' }); }
      else if (toggle) await request(`/schedules/${toggle}`, { method: 'PATCH', body: JSON.stringify({ enabled: !tasks.find(t => t.id === toggle).enabled }) });
      else if (remove) {
        if (!await LoroDialog.confirm({ title: LoroI18n.t('Delete this task?'), ok: LoroI18n.t('Delete'), danger: true })) return;
        await request(`/schedules/${remove}`, { method: 'DELETE' });
      } else return;
      await load();
    } catch (error) { LoroDialog.alert({ title: error.message }); }
  }

  async function open() {
    panel?.dialog.close();
    panel = LoroDialog.panel({ title: LoroI18n.t('Scheduled tasks'), icon: 'schedule', width: 680 });
    const mine = panel;
    mine.dialog.addEventListener('close', () => { if (panel === mine) panel = null; }, { once: true });
    mine.dialog.addEventListener('click', onClick);
    if (!mine.dialog.open) mine.dialog.showModal();
    await load().catch(error => LoroDialog.alert({ title: error.message }));
  }

  // The same list inside a page area (the tools panel) instead of a dialog.
  let mounted = null;
  async function mount(host) {
    panel = { body: host, dialog: { close() {} } };
    if (mounted !== host) {
      mounted = host;
      host.addEventListener('click', onClick);
    }
    await load().catch(error => { host.textContent = LoroDialog.readable(error.message); });
    return tasks;
  }

  // What is new, once after each update.
  async function news(always = false) {
    try {
      const latest = await request('/news');
      if (!always && localStorage.getItem('loro_news_seen') === latest.id) return;
      localStorage.setItem('loro_news_seen', latest.id);
      await LoroDialog.alert({ title: LoroI18n.t('What is new'), message: latest.items.map(item => `• ${item}`).join('\n') });
    } catch (_) { /* News can wait. */ }
  }

  return { open, news, mount, count: () => tasks.filter(task => task.enabled).length };
})();
