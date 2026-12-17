// CAP-16: the pull request of the branch in the Git actions of the changes panel: its checks, «Create» and «Merge».
const LoroPullRequest = (() => {
  const esc = LoroSafe.esc;
  const t = (text) => LoroI18n.t(text);
  const MARK = { passed: ['check_circle', 'text-success'], failed: ['cancel', 'text-error'], pending: ['pending', 'text-warning'] };
  let asked = '';

  async function call(path, data) {
    const response = await apiFetch(path, data ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ workdir: activeWorkdir, ...data }),
    } : {});
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || t('Git error.'));
    return payload;
  }

  function html(found) {
    if (!found.available) return `<p class="text-[11.5px] text-on-surface-variant">${esc(found.message || '')}</p>`;
    if (!found.pr) {
      return `<div class="flex items-center gap-2"><span class="text-[12px] text-on-surface-variant">${esc(found.message || t('No pull request for this branch.'))}</span>
        <button type="button" data-pr-create class="btn btn-ghost btn-sm">${esc(t('Create pull request'))}</button></div>`;
    }
    const pr = found.pr;
    const checks = pr.checks.map(check => {
      const [icon, tone] = MARK[check.state];
      return `<a ${LoroSafe.safeHttpUrl(check.url) ? `href="${esc(LoroSafe.safeHttpUrl(check.url))}" target="_blank" rel="noopener"` : ''} class="inline-flex items-center gap-1 text-[11.5px] text-on-surface-variant hover:text-on-surface"><span class="material-symbols-outlined text-[14px] ${tone}" aria-hidden="true">${icon}</span>${esc(check.name)}</a>`;
    }).join('');
    const canMerge = pr.state === 'open' && !pr.draft && pr.mergeable === 'mergeable' && ['passed', 'none'].includes(pr.checks_state);  // ADR-32: unknown and pending wait
    return `<div class="flex flex-col gap-1.5">
      <div class="flex items-center gap-2 flex-wrap"><a href="${esc(LoroSafe.safeHttpUrl(pr.url))}" target="_blank" rel="noopener" class="font-label text-[12.5px] font-semibold text-primary hover:underline">#${pr.number} ${esc(pr.title)}</a>
        <span class="text-[11px] text-on-surface-variant">${esc(pr.branch)} → ${esc(pr.base)} · ${esc(t(pr.state === 'open' ? 'Open' : pr.state === 'merged' ? 'Merged' : 'Closed'))}${pr.draft ? ` · ${esc(t('Draft'))}` : ''}${pr.mergeable === 'conflicting' ? ` · ${esc(t('Has conflicts'))}` : ''}</span>
        ${pr.state === 'open' ? `<button type="button" data-pr-merge class="btn btn-ghost btn-sm" ${canMerge ? '' : 'disabled'}>${esc(t('Merge'))}</button>` : ''}</div>
      ${checks ? `<div class="flex flex-wrap gap-x-3 gap-y-1">${checks}</div>` : ''}</div>`;
  }

  async function refresh() {
    const card = document.getElementById('rp-pr-card');
    if (!card) return;
    const workdir = activeWorkdir;
    asked = workdir;
    try {
      const found = await call(`/git/pr?${new URLSearchParams({ workdir })}`);
      if (workdir !== asked) return;
      card.classList.remove('hidden');
      card.innerHTML = html(found);
    } catch (_) { card.classList.add('hidden'); }
  }

  document.addEventListener('click', async (event) => {
    const create = event.target.closest('[data-pr-create]');
    const merge = event.target.closest('[data-pr-merge]');
    if (!create && !merge) return;
    try {
      if (create) {
        const title = await LoroDialog.ask({ title: t('Create pull request'), label: t('Title (empty: from the commits)'), ok: t('Create'), allowEmpty: true });
        if (title === null || title === undefined) return;
        await call('/git/pr', { title });
      } else {
        const go = await LoroDialog.confirm({ title: t('Merge this pull request?'), message: t('It is squashed into the base branch on GitHub.'), ok: t('Merge') });
        if (!go) return;
        await call('/git/pr/merge', { method: 'squash' });
      }
    } catch (error) {
      if (window.LoroToast) window.LoroToast.show({ message: String(error.message || error), icon: 'error', duration: 8000 });
    }
    refresh();
  });

  return { refresh };
})();
