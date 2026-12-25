// CAP-23: the artifacts of the project (files its agents named), to reopen them from any conversation.
window.LoroArtifacts = (() => {
  const t = (text) => LoroI18n.t(text);
  const esc = LoroSafe.esc;
  let host = null;
  let rows = [];
  let query = '';
  let loading = 0;

  const size = (bytes) => bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  const titleOf = (cid) => (conversationsList.find((c) => c.id === cid) || {}).title || '';

  function render() {
    if (!host) return;
    const ui = LoroDialog.ui;
    const needle = query.trim().toLowerCase();
    const shown = rows.filter((row) => !needle || row.name.toLowerCase().includes(needle));
    const empty = rows.length
      ? t('No artifact matches your search.')
      : t('No artifacts yet. When an agent creates a document for this project, it will be listed here.');
    host.innerHTML = `<input type="search" data-search value="${esc(query)}" placeholder="${esc(t('Search artifacts…'))}" aria-label="${esc(t('Search artifacts…'))}" class="${ui.input}">
      ${shown.length ? '' : `<p class="${ui.note()}">${esc(empty)}</p>`}
      ${shown.map((row) => {
        const origin = row.conversation_id ? titleOf(row.conversation_id) || t('Conversation') : '';
        return `<article class="${ui.card} flex flex-col gap-1.5 ${row.exists ? '' : 'opacity-60'}">
          <div class="flex items-baseline gap-2"><span class="font-code text-[13px] truncate" title="${esc(row.path)}">${esc(row.name)}</span>
            <span class="conv-age ml-auto" title="${esc(LoroRecency.fullDate(row.updated_at))}">${LoroRecency.age(row.updated_at)}</span></div>
          <p class="text-[12px] text-on-surface-variant">${row.exists ? esc(size(row.size)) : esc(t('The file no longer exists'))}${origin ? ` · <button type="button" data-conv="${esc(row.conversation_id)}" data-engine="${esc(row.engine || '')}" class="btn btn-ghost btn-sm">${esc(origin)}</button>` : ''}</p>
          <div class="flex flex-wrap gap-1">
            ${row.exists ? `<button type="button" data-open="${esc(row.id)}" class="${ui.secondary}">${esc(t('Open'))}</button>` : ''}
            <button type="button" data-remove="${esc(row.id)}" class="${ui.danger}">${esc(t('Remove from the list'))}</button>
          </div></article>`;
      }).join('')}`;
    const search = host.querySelector('[data-search]');
    search.addEventListener('input', () => {
      query = search.value;
      const at = search.selectionStart;
      render();
      const again = host.querySelector('[data-search]');
      again.focus();
      again.setSelectionRange(at, at);
    });
  }

  async function load() {
    if (!host) return;
    const mine = ++loading;
    try {
      const response = await apiFetch(`/artifacts?${new URLSearchParams({ workdir: activeWorkdir || '' })}`);
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Error ${response.status}`);
      if (mine !== loading) return;
      rows = data.artifacts || [];
      render();
    } catch (error) {
      if (mine !== loading) return;
      rows = [];
      host.innerHTML = `<p class="${LoroDialog.ui.note('error')}">${esc(LoroDialog.readable(error.message) || t('Could not load the artifacts.'))}</p>`;
    }
  }

  async function remove(id) {
    const row = rows.find((r) => r.id === id);
    if (!row) return;
    const ok = await LoroDialog.confirm({
      title: t('Remove from the list'), danger: true, ok: t('Remove'),
      message: t(`«${row.name}» leaves the gallery, but the file stays on your disk.`),
    });
    if (!ok) return;
    const response = await apiFetch(`/artifacts/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      LoroToast.show({ icon: 'error', message: LoroDialog.readable(data.detail) || t('Could not remove the artifact.') });
      return;
    }
    await load();
  }

  function mount(pane) {
    if (host !== pane) {
      host = pane;
      host.addEventListener('click', (event) => {
        const open = event.target.closest('[data-open]');
        const remove_ = event.target.closest('[data-remove]');
        const conv = event.target.closest('[data-conv]');
        if (open) { const row = rows.find((r) => r.id === open.dataset.open); if (row) openArtifactModal(row.path); }
        else if (remove_) remove(remove_.dataset.remove);
        else if (conv) openSearchResult(conv.dataset.conv, conv.dataset.engine || '');
      });
    }
    return load();
  }

  /** A new artifact arrived: the list follows while it is on screen. */
  function changed() {
    if (host && rightPanelOpen && rightPanelTab === 'artifacts') load();
  }

  return { mount, changed };
})();
