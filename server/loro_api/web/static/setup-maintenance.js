/* Settings page: Storage, logs controls, restart and voice preference listeners. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    const STORAGE = { attachments: 'Attached files', logs: 'Server logs', removed_copies: 'Changes of removed copies', skill_backups: 'Previous versions of skills' };
    const size = (bytes) => bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
    function showStorage(data) {
      $('storage-rows').innerHTML = data.categories.map(row => `<div class="flex items-center justify-between gap-3">
        <span>${LoroI18n.t(STORAGE[row.id])} · ${size(row.bytes)}</span>
        <button type="button" data-clean="${row.id}" ${row.files ? '' : 'disabled'} class="btn btn-outline btn-sm text-error">${LoroI18n.t('Clear')}</button></div>`).join('');
    }
    api('/maintenance/storage').then(showStorage).catch(reportFailure('setup-storage'));
    $('storage-rows').addEventListener('click', async (event) => {
      const category = event.target.closest('[data-clean]')?.dataset.clean;
      if (!category || !(await LoroDialog.confirm({ title: `${LoroI18n.t('Clear')}: ${LoroI18n.t(STORAGE[category])}?`, message: LoroI18n.t('It cannot be undone.'), ok: LoroI18n.t('Clear'), danger: true }))) return;
      try { showStorage(await api('/maintenance/clean', { method: 'POST', body: JSON.stringify({ category }) })); }
      catch (err) { banner(err.message, false); }
    });
    $('logs-refresh').addEventListener('click', loadLogs);
    $('logs-filter').addEventListener('input', renderFilteredLogs);
    ['log-level', 'log-max-mb', 'log-backups', 'log-retention', 'log-cat-http', 'log-cat-agents', 'log-cat-orchestrator', 'log-cat-client', 'log-privacy']
      .forEach((id) => $(id).addEventListener('change', saveLogConfig));
    $('logs-download').addEventListener('click', () => { window.location.href = '/api/setup/logs/download'; });
    $('logs-clear').addEventListener('click', async () => {
      if (!(await LoroDialog.confirm({ title: LoroI18n.t('Clear the server logs?'), message: LoroI18n.t('The active file and rotated copies will be deleted.'), ok: LoroI18n.t('Clear'), danger: true }))) return;
      const res = await api('/api/setup/logs/clear', { method: 'POST' }).catch(() => null);
      if (res) { cachedLogLines = []; applyLogsUiData(res); renderFilteredLogs(); }
    });
    $('restart').addEventListener('click', async () => {
      if (!(await LoroDialog.confirm({ title: LoroI18n.t('Restart the server?'), message: LoroI18n.t('Any running task will be cut.'), ok: LoroI18n.t('Restart') }))) return;
      await api('/api/setup/restart', { method: 'POST' }).catch(() => {});
      banner(LoroI18n.t('Restarting… the page reloads by itself.'));
      setTimeout(() => location.reload(), 4000);
    });
    ['pref-auto-tts', 'pref-voice', 'pref-rate', 'pref-speech-detail', 'pref-countdown', 'pref-pause', 'pref-dictation', 'pref-barge-in', 'pref-voice-source'].forEach((id) => $(id).addEventListener('input', saveVoice));
