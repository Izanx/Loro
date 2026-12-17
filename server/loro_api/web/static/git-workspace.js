const LoroGit = (() => {
  const panel = document.getElementById('rp-diff-files');
  const status = document.getElementById('rp-git-status');

  async function request(url, data) {
    const response = await apiFetch(url, data ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ workdir: activeWorkdir, ...data }),
    } : {});
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || LoroI18n.t('Git error.'));
    return payload;
  }

  // «↑2 ↓1» beside the actions: commits to push and to pull, as of the last time the remote was checked.
  async function syncBadge() {
    const badge = document.getElementById('rp-git-sync');
    const workdir = activeWorkdir;
    badge.textContent = '';
    if (typeof LoroPullRequest !== 'undefined') LoroPullRequest.refresh();
    try {
      const { ahead, behind } = await request(`/git/workspace?${new URLSearchParams({ workdir })}`);
      if (workdir === activeWorkdir && (ahead || behind)) badge.textContent = `↑${ahead} ↓${behind}`;
    } catch (_) { /* The panel already reports Git errors. */ }
  }

  // Stage, unstage or discard one block of a file (only in the «staged» and «unstaged» views).
  function addHunkActions(body, path, scope, lines) {
    const blocks = [];
    let block = null;
    for (const line of lines) {
      if (line.startsWith('@@')) blocks.push(block = [line]);
      else if (line.startsWith('diff --git')) block = null;
      else block?.push(line);
    }
    const actions = scope === 'index' ? [['unstage', 'Unstage']] : [['stage', 'Stage block'], ['discard', 'Discard block']];
    body.querySelectorAll('.diff-hunk').forEach((row, index) => {
      for (const [action, label] of actions) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `ml-2 rounded-btn border border-outline-variant bg-surface-container px-2 text-[11px] ${action === 'discard' ? 'text-error' : 'text-on-surface'}`;
        button.textContent = LoroI18n.t(label);
        button.onclick = async () => {
          if (action === 'discard' && !await LoroDialog.confirm({
            title: LoroI18n.t('Discard this block?'), message: LoroI18n.t('These lines go back to how they were. It cannot be undone.'),
            ok: LoroI18n.t('Discard'), danger: true,
          })) return;
          button.disabled = true;
          try {
            await request('/git/hunk', { path, hunk: blocks[index].join('\n'), action });
            await loadRightDiff(path);
          } catch (error) {
            document.getElementById('rp-diff-error').textContent = LoroDialog.readable(error.message);
            button.disabled = false;
          }
        };
        row.append(button);
      }
    });
  }

  // MOV-06: lines added and removed per file. A response about one file only knows that file, so the rest keep what was seen.
  const seen = new Map();
  const remember = (files) => { for (const file of files) if (file.additions != null) seen.set(file.path, { added: file.additions, removed: file.deletions }); };
  const statOf = (file) => (file.additions != null ? { added: file.additions, removed: file.deletions } : seen.get(file.path));
  const statBadge = (file) => {
    const stat = statOf(file);
    return stat ? `<span class="lo-diff-stat" aria-label="${esc(`${stat.added} ${LoroI18n.t('added')}, ${stat.removed} ${LoroI18n.t('removed')}`)}"><span class="lo-diff-stat__add">+${stat.added}</span><span class="lo-diff-stat__del">−${stat.removed}</span></span>` : '';
  };
  /** CAP-14: the files under their folders, each folder folding away with its count and lines added and removed.
   * `pathOf` gives a file's path (relative to the project when it can) and `rowOf` its row. */
  function byFolder(files, pathOf, rowOf) {
    const folders = new Map();
    for (const file of files) {
      const path = pathOf(file);
      const folder = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';
      if (!folders.has(folder)) folders.set(folder, []);
      folders.get(folder).push(file);
    }
    if (folders.size < 2) return files.map(rowOf).join('');  // one folder: a tree would add nothing
    return [...folders.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([folder, list]) => {
      const total = list.map(statOf).filter(Boolean).reduce((sum, stat) => ({ added: sum.added + stat.added, removed: sum.removed + stat.removed }), { added: 0, removed: 0 });
      const known = list.some(statOf);
      return `<details open class="w-full"><summary class="flex cursor-pointer items-center gap-2 px-2 py-1 text-xs text-on-surface-variant">
        <span class="material-symbols-outlined text-[15px]" aria-hidden="true">folder</span>
        <span class="min-w-0 flex-1 truncate" title="${esc(folder || '.')}">${esc(folder || '.')}</span>
        <span class="tabular-nums">${list.length}</span>${known ? `<span class="lo-diff-stat"><span class="lo-diff-stat__add">+${total.added}</span><span class="lo-diff-stat__del">−${total.removed}</span></span>` : ''}
      </summary>${list.map(rowOf).join('')}</details>`;
    }).join('');
  }

  /** «3 files · +20 −4» for a list of files. */
  function summary(files) {
    const unique = [...new Map(files.map((file) => [file.path, file])).values()];
    const known = unique.map(statOf).filter(Boolean);
    const total = known.reduce((sum, stat) => ({ added: sum.added + stat.added, removed: sum.removed + stat.removed }), { added: 0, removed: 0 });
    const count = `${unique.length} ${LoroI18n.t(unique.length === 1 ? 'file' : 'files')}`;
    return `<p class="lo-diff-summary">${esc(count)}${known.length ? ` · <span class="lo-diff-stat__add">+${total.added}</span> <span class="lo-diff-stat__del">−${total.removed}</span>` : ''}</p>`;
  }

  function renderFiles(container, files, selected) {
    remember(files);
    const pill = (text, attrs = '') => `<button type="button" ${attrs} class="btn btn-ghost btn-sm">${esc(text)}</button>`;
    const action = (icon, label, attrs, danger = false) => `<button type="button" ${attrs}
      class="btn btn-ghost btn-sm btn-square shrink-0${danger ? ' text-error' : ''}" title="${esc(label)}" aria-label="${esc(label)}">
      <span class="material-symbols-outlined" aria-hidden="true">${icon}</span></button>`;
    const group = (title, items, scope, isNew = false) => items.length ? `
      <section class="w-full"><h3 class="px-2 py-1 text-xs text-on-surface-variant">${title} · ${items.length}</h3>
      ${byFolder(items, file => file.path, file => {
        const path = `data-git-path="${esc(file.path)}"`;
        const select = `data-git-action="diff" data-git-scope="${scope}" ${path}`;
        const staged = scope === 'index';
        const stage = `data-git-action="${staged ? 'unstage' : 'stage'}" ${path}`;
        const chosen = selected === file.path && gitDiffScope === scope;
        const name = file.path.split('/').pop();
        const folder = file.path.slice(0, Math.max(0, file.path.lastIndexOf('/')));
        return `<div class="lo-file-row flex items-center gap-2 py-1 min-w-0 ${chosen ? 'bg-primary-container/50 rounded-xl' : ''}">
          <button type="button" ${select} class="btn btn-ghost btn-sm flex-1 min-w-0 text-left justify-start" title="${esc(file.path)}" aria-pressed="${chosen}">
            <span class="min-w-0 flex-1">
              <span class="lo-file-name block text-sm">${esc(name)}</span>
              ${folder ? `<span class="lo-file-name block text-xs text-on-surface-variant">${esc(folder)}</span>` : ''}
            </span>
          </button>
          ${statBadge(file)}
          ${action(staged ? 'remove' : 'add', `${staged ? LoroI18n.t('Unstage') : LoroI18n.t('Stage')} ${file.path}`, stage)}
          ${scope === 'worktree' ? action(isNew ? 'delete' : 'undo', `${isNew ? LoroI18n.t('Delete') : LoroI18n.t('Discard')} ${file.path}`,
            `data-git-action="discard" data-git-new="${isNew ? 1 : 0}" ${path}`, true) : ''}
        </div>`;
      })}</section>` : '';
    container.innerHTML = pill(LoroI18n.t('All'), 'data-git-action="diff" data-git-scope="combined"') + (files.length ? summary(files) : '') +
      group(LoroI18n.t('Staged'), files.filter(file => file.staged), 'index') +
      group(LoroI18n.t('Unstaged'), files.filter(file => file.unstaged), 'worktree') +
      group(LoroI18n.t('Untracked'), files.filter(file => file.untracked), 'worktree', true) +
      (files.length ? '' : `<span class="p-2 text-xs text-on-surface-variant">${LoroI18n.t('Working tree clean.')}</span>`);
  }

  panel.addEventListener('click', async event => {
    const button = event.target.closest('[data-git-action]');
    if (!button) return;
    const { gitAction, gitPath, gitScope } = button.dataset;
    if (gitAction === 'diff') {
      gitDiffScope = gitScope;
      await loadRightDiff(gitPath || null, !gitPath);
      return;
    }
    if (gitAction === 'discard') {
      const isNew = button.dataset.gitNew === '1';
      const confirmed = await LoroDialog.confirm({
        title: isNew ? LoroI18n.t(`Delete ${gitPath}?`) : LoroI18n.t(`Discard the changes in ${gitPath}?`),
        message: isNew ? LoroI18n.t('The new file will be deleted from the project.') : LoroI18n.t('Unstaged changes in this file will be lost.'),
        ok: isNew ? LoroI18n.t('Delete') : LoroI18n.t('Discard'), danger: true,
      });
      if (!confirmed) return;
      try {
        await request('/git/revert', { path: gitPath });
        await loadRightDiff(null);
      } catch (error) { status.textContent = LoroDialog.readable(error.message); }
      return;
    }
    button.disabled = true;
    try {
      await request('/git/stage', { path: gitPath, staged: gitAction === 'stage' });
      await loadRightDiff(null);
    } catch (error) {
      status.textContent = LoroDialog.readable(error.message);
      button.disabled = false;
    }
  });

  return { renderFiles, syncBadge, addHunkActions, remember, statBadge, summary, byFolder, resetStats: () => seen.clear() };
})();
