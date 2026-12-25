/* LoroI18n.t('Updates'): versions of the Loro server, the Android app and the agent CLIs (GET /updates). */
window.LoroUpdates = (() => {
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const OS = { Darwin: 'macOS', Windows: 'Windows', Linux: 'Linux' };
  let data = null;
  let busy = false;
  // The engine being updated, and how each update ended: shown in that engine's own row, so the panel neither
  // jumps to the top nor looks frozen while the server installs it (21-dic).
  let updating = null;
  const engineResults = {};
  // «How to fix it» is open by default; the choice the user leaves is kept (loro_updates_help_open).
  const HELP_OPEN_KEY = 'loro_updates_help_open';
  function helpOpen() {
    try { return localStorage.getItem(HELP_OPEN_KEY) !== '0'; }
    catch (_) { return true; }
  }
  function rememberHelpOpen(open) {
    try { localStorage.setItem(HELP_OPEN_KEY, open ? '1' : '0'); }
    catch (_) {}
  }

  async function request(path, options) {
    const res = await apiFetch(path, options);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `Error ${res.status}`);
    return body;
  }

  const row = (title, detail, extra) => `<div class="flex items-center justify-between gap-3 py-1">
      <span class="min-w-0"><span class="block font-body text-[13px] text-on-surface">${esc(title)}</span>
        <span class="block font-body text-[12px] text-on-surface-variant">${esc(detail)}</span></span>${extra || ''}</div>`;

  const megabytes = (bytes) => `${Math.round(bytes / 1e6)} MB`;

  /** The models downloaded for dictation and the voice: they are updated from here as well. */
  function speechSection(ui) {
    if (!(data.speech || []).length) return '';
    const rows = data.speech.map((model) => {
      const progress = model.downloading ? `${LoroI18n.t('Downloading…')} ${Math.min(99, Math.round(model.received / model.size * 100))} %` : '';
      const detail = [
        progress || (model.installed ? `${LoroI18n.t('Downloaded')} · ${megabytes(model.size)}`
          : model.outdated ? LoroI18n.t('A new version is ready: update to get it') : `${LoroI18n.t('Not downloaded')} · ${megabytes(model.size)}`),
        !progress && model.error ? `${LoroI18n.t('The download failed')}: ${model.error}` : '',
        model.newer ? LoroI18n.t('A newer version is published ({}); it will be offered in a Loro update').replace('{}', model.newer) : '',
      ].filter(Boolean).join(' · ');
      const action = model.downloading || model.installed || !data.speech_available ? ''
        : `<button type="button" data-speech="${esc(model.id)}" class="${ui.primary}" ${busy ? 'disabled' : ''}>${LoroI18n.t(model.outdated ? 'Refresh' : 'Download')}</button>`;
      return row(model.name, detail, action);
    }).join('');
    return `<section class="${ui.card} flex flex-col gap-2">
        <h2 class="font-title text-[14px] font-semibold text-on-surface">${LoroI18n.t('Speech and dictation models')}</h2>${rows}</section>`;
  }

  async function updateSpeech(view, id) {
    busy = true;
    try {
      let status = await request(`/speech/models/${encodeURIComponent(id)}`, { method: 'POST' });
      while (Object.values(status.models).some((model) => model.downloading)) {
        data.speech = data.speech.map((model) => ({ ...model, ...status.models[model.id] }));
        draw(view);
        await new Promise((resolve) => setTimeout(resolve, 2000));
        status = await request('/speech');
      }
      busy = false;
      await load(view);
    } catch (err) {
      busy = false;
      draw(view, err.message, true);
    }
  }

  /** One engine: its versions, and while it updates a spinner and what is happening instead of the button. */
  function engineRow(e, ui) {
    if (updating === e.id) {
      return `<div class="flex items-center justify-between gap-3 py-1" role="status" aria-live="polite">
        <span class="min-w-0"><span class="block font-body text-[13px] text-on-surface">${esc(e.name)}</span>
          <span class="block font-body text-[12px] text-primary">${esc(LoroI18n.t('Updating to {}… It may take a few minutes.').replace('{}', e.latest || ''))}</span></span>
        <span class="lo-spinner shrink-0" aria-hidden="true"></span></div>`;
    }
    const detail = !e.available ? LoroI18n.t('Not installed')
      : `${LoroI18n.t('Installed')} ${e.installed || '?'}${e.latest ? ` ${LoroI18n.t('· latest {}').replace('{}', e.latest)}` : ''}${e.blocked ? ` ${LoroI18n.t('· blocked: Loro has not tested that major version yet')}` : e.update_available ? ` ${LoroI18n.t('· update available')}` : e.latest ? ` ${LoroI18n.t('· up to date')}` : ''}`;
    const button = e.update_available && !e.blocked
      ? `<button type="button" data-engine="${esc(e.id)}" class="${ui.primary}" ${busy ? 'disabled' : ''}><span class="material-symbols-outlined text-[16px]" aria-hidden="true">system_update_alt</span>${LoroI18n.t('Update')}</button>` : '';
    const done = engineResults[e.id];
    const result = !done ? '' : `<div class="flex flex-col gap-1 pb-2">
        ${done.ok ? `<p class="flex items-center gap-1 font-body text-[12px] text-primary"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">check_circle</span>${esc(LoroI18n.t('Updated to {}.').replace('{}', e.installed || ''))}</p>`
          : `<p class="${ui.note('error')}">${esc(LoroI18n.t('The update failed.'))}</p>`}
        ${done.output ? `<details class="font-body text-[12px] text-on-surface-variant"${done.ok ? '' : ' open'}><summary class="cursor-pointer">${LoroI18n.t('Details')}</summary>
          <pre class="mt-1 whitespace-pre-wrap break-words font-code text-[11px]">${esc(done.output)}</pre></details>` : ''}</div>`;
    return row(e.name, detail, button) + result;
  }

  function draw(view, message, isError) {
    const ui = LoroDialog.ui;
    const scrolled = view.body.scrollTop;  // redrawing must not take the reader back to the top
    const server = data.server;
    const serverDetail = server.latest
      ? `${LoroI18n.t('Installed')} ${server.version} · ${LoroI18n.t('published')} ${server.latest}${server.update_available ? LoroI18n.t(' · a new version is available') : ` ${LoroI18n.t('· up to date')}`}`
      : `${LoroI18n.t('Installed')} ${server.version}`;
    view.body.innerHTML = `
      ${message ? `<p class="${ui.note(isError ? 'error' : undefined)} whitespace-pre-wrap">${esc(message)}</p>` : ''}
      <section class="${ui.card} flex flex-col gap-2">
        <h2 class="font-title text-[14px] font-semibold text-on-surface">Loro</h2>
        ${row(LoroI18n.t('Server ({})').replace('{}', OS[server.platform] || server.platform), serverDetail,
          server.update_available && server.can_self_update ? `<button type="button" data-server-update class="${ui.primary}" ${busy ? 'disabled' : ''}>${LoroI18n.t('Update now')}</button>` : '')}
        ${server.update_available && !server.can_self_update ? `<p class="${ui.note()}">${LoroI18n.t('This installation cannot update itself. To update, run the installer again: it keeps your data.')}</p>` : ''}
        ${server.can_self_update ? `<label class="flex items-center gap-2 py-1 font-body text-[13px] text-on-surface"><input type="checkbox" data-auto-update class="checkbox checkbox-sm" ${server.auto_update ? 'checked' : ''}>
          <span>${LoroI18n.t('Update by itself when the server is idle')}<span class="block text-[12px] text-on-surface-variant">${LoroI18n.t('Off by default. It downloads and installs the new version from the project repository and restarts the server.')}</span></span></label>` : ''}
        ${row(LoroI18n.t('Android app'), data.app.latest ? LoroI18n.t(`Latest published ${data.app.latest} (compare it on your phone)`) : LoroI18n.t('No published version'))}
        <p class="font-body text-[12px] text-on-surface-variant">${LoroI18n.t('To find new versions, the server reads the tags of the project\'s git repository.')}</p>
        ${data.repository_error ? `<p class="${ui.note('error')}">${esc(data.repository_error)}</p>` : ''}
        ${(data.repository_help || []).length ? `<details data-help-details class="collapse collapse-arrow border border-base-300 bg-base-100"${helpOpen() ? ' open' : ''}><summary class="collapse-title">How to fix it</summary>
          <div class="collapse-content flex flex-col gap-2">${voxHelp(data.repository_help)}</div></details>` : ''}
        <label class="flex flex-col gap-1"><span class="font-label text-[12px] text-on-surface">${LoroI18n.t('Project repository')}</span>
          <span class="flex gap-2"><input id="up-repo" class="${ui.input} font-code" value="${esc(data.repository)}" placeholder="https://…/Loro.git" spellcheck="false" autocomplete="off">
            <button type="button" data-save class="${ui.secondary}">${LoroI18n.t('Save')}</button></span></label>
      </section>
      <section class="${ui.card} flex flex-col gap-2">
        <h2 class="font-title text-[14px] font-semibold text-on-surface">${LoroI18n.t('Engines')}</h2>
        ${data.engines.map((e) => engineRow(e, ui)
          + (e.help ? `<div class="flex flex-col gap-2 pb-2">${voxHelp(e.help)}</div>` : '')).join('')}
      </section>
      ${speechSection(ui)}
      <button type="button" data-refresh class="${ui.secondary} self-end" ${busy ? 'disabled' : ''}>${LoroI18n.t('Check again')}</button>`;
    view.body.scrollTop = scrolled;
  }

  async function load(view, options) {
    view.body.innerHTML = LoroLoading.block(LoroI18n.t('Checking versions…'));
    try {
      data = await request('/updates', options);
      draw(view);
    } catch (err) {
      view.body.innerHTML = `<p class="${LoroDialog.ui.note('error')}">${LoroI18n.t('Could not check:')} ${esc(err.message)}</p>`;
    }
  }

  async function updateEngine(view, id) {
    const engine = data.engines.find((e) => e.id === id);
    const ok = await LoroDialog.confirm({ title: `${LoroI18n.t('Update')} ${engine.name}`,
      message: LoroI18n.t(`Version ${engine.latest} will be installed on the server computer. You cannot start tasks meanwhile.`), ok: LoroI18n.t('Update') });
    if (!ok) return;
    busy = true;
    updating = id;
    delete engineResults[id];
    draw(view);
    try {
      const result = await request(`/updates/engines/${encodeURIComponent(id)}`, { method: 'POST' });
      data.engines = data.engines.map((e) => (e.id === id ? result.engine : e));
      engineResults[id] = { ok: result.ok, output: result.output || '' };
    } catch (err) {
      engineResults[id] = { ok: false, output: err.message };
    }
    busy = false;
    updating = null;
    draw(view);
  }

  async function updateServer(view) {
    const ok = await LoroDialog.confirm({ title: LoroI18n.t('Update Loro'),
      message: LoroI18n.t('Version {} will be installed and the server will restart. You cannot start tasks meanwhile.').replace('{}', data.server.latest), ok: LoroI18n.t('Update') });
    if (!ok) return;
    busy = true;
    draw(view, LoroI18n.t('Updating Loro…'));
    try {
      const result = await request('/updates/server', { method: 'POST' });
      busy = false;
      if (!result.ok) return draw(view, `${LoroI18n.t('The update failed.')}\n${result.output}`, true);
      draw(view, LoroI18n.t('Updated. The server is restarting: the page reloads by itself.'));
      setTimeout(() => location.reload(), 8000);
    } catch (err) {
      busy = false;
      draw(view, err.message, true);
    }
  }

  function open() {
    const view = LoroDialog.panel({ title: LoroI18n.t('Updates'), icon: 'system_update', width: 640,
      subtitle: LoroI18n.t('Versions of Loro and the agents on the server.') });
    // `toggle` does not bubble: the capture listener on the dialog still sees it from the «How to fix it» section.
    view.dialog.addEventListener('toggle', (event) => {
      if (event.target.matches?.('[data-help-details]')) rememberHelpOpen(event.target.open);
    }, true);
    view.dialog.addEventListener('click', (event) => {
      if (event.target.closest('[data-server-update]')) return updateServer(view);
      const engine = event.target.closest('[data-engine]');
      if (engine) return updateEngine(view, engine.dataset.engine);
      const speech = event.target.closest('[data-speech]');
      if (speech) return updateSpeech(view, speech.dataset.speech);
      if (event.target.closest('[data-refresh]')) return load(view);
      const auto = event.target.closest('[data-auto-update]');
      if (auto) return load(view, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ auto_update: auto.checked }) });
      if (event.target.closest('[data-save]')) {
        const repository = view.body.querySelector('#up-repo').value.trim();
        return load(view, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ repository }) });
      }
    });
    load(view);
  }

  return { open };
})();
