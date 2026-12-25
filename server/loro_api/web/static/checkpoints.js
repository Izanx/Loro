// 52: the turns that changed the project, each a point it can go back to («Back to before this turn»).
const LoroCheckpoints = (() => {
  const esc = LoroSafe.esc;
  const t = (text) => LoroI18n.t(text);

  async function call(path, data) {
    const response = await apiFetch(path, data ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    } : {});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || t('Git error.'));
    return payload;
  }

  const when = (seconds) => (seconds ? new Date(seconds * 1000).toLocaleString(LoroI18n.locale(), { dateStyle: 'short', timeStyle: 'short' }) : t('Earlier'));

  function rows(list) {
    if (!list.length) return `<p class="p-2 text-sm text-on-surface-variant">${esc(t('No turn of this conversation has changed the project yet.'))}</p>`;
    return list.map((item, position) => `<div class="flex items-start gap-2 rounded-lg border border-outline-variant/60 bg-surface-container-low px-3 py-2">
      <div class="min-w-0 flex-1"><div class="font-label text-[12.5px] text-on-surface">${esc(when(item.at))}${position === 0 ? ` · ${esc(t('last'))}` : ''}</div>
        <div class="truncate font-code text-[11px] text-on-surface-variant">${esc(item.files.map(f => f.path.split('/').pop()).join(', '))}${item.count > item.files.length ? ` +${item.count - item.files.length}` : ''}</div></div>
      <button type="button" data-restore="${item.index}" class="${LoroDialog.ui.secondary} shrink-0">${esc(t('Back to before this turn'))}</button>
    </div>`).join('');
  }

  async function open() {
    if (!activeConversationId) return;
    const { dialog, heading, box } = LoroDialog.create(t('Checkpoints'), 'wide');
    const form = document.createElement('form');
    form.method = 'dialog';
    form.append(heading);
    form.insertAdjacentHTML('beforeend', `<p class="mb-2 text-[12.5px] text-on-surface-variant">${esc(t('Going back changes the files of the project to how they were before that turn, and also undoes the turns after it. What is there now is kept as one more turn, so you can undo this too.'))}</p>
      <div data-list class="flex max-h-[55vh] flex-col gap-1.5 overflow-y-auto">${LoroLoading.block()}</div>
      <div class="modal-action gap-2"><button value="" class="btn btn-sm" autofocus>${esc(t('Close'))}</button></div>`);
    box.append(form);
    document.body.append(dialog);
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    dialog.showModal();
    const list = dialog.querySelector('[data-list]');
    const query = () => new URLSearchParams({ conversation_id: activeConversationId, workdir: activeWorkdir });
    async function load() {
      try {
        const found = await call(`/turns/checkpoints?${query()}`);
        list.innerHTML = rows(found.checkpoints) + (found.turn_running ? `<p class="p-2 text-[12px] text-warning">${esc(t('A turn is working now: going back waits for it.'))}</p>` : '');
      } catch (error) { list.innerHTML = `<p class="p-2 text-sm text-error">${esc(String(error.message || error))}</p>`; }
    }
    list.addEventListener('click', async (event) => {
      const button = event.target.closest('[data-restore]');
      if (!button) return;
      const go = await LoroDialog.confirm({
        title: t('Go back to before this turn?'),
        message: t('The files of the project change on disk. Later turns are undone too, and the current state stays in the list.'),
        ok: t('Go back'), danger: true,
      });
      if (!go) return;
      // «Why?» (only with the learning switch on): closing it goes back anyway, without a reason.
      const reason = (await LoroCorrections.ask(t('Why go back?'), t('Go back'))) || '';
      try {
        const result = await call('/turns/restore', { conversation_id: activeConversationId, workdir: activeWorkdir, index: Number(button.dataset.restore), reason });
        if (window.LoroToast) window.LoroToast.show({ message: t('{} files restored').replace('{}', result.restored), icon: 'history', duration: 6000 });
        if (typeof loadRightDiff === 'function' && rightPanelOpen) loadRightDiff(null, true);
        load();
      } catch (error) {
        if (window.LoroToast) window.LoroToast.show({ message: String(error.message || error), icon: 'error', duration: 8000 });
      }
    });
    load();
  }

  return { open };
})();
