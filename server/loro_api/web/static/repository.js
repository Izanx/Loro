/**
 * «Repository» tab (REPO-3): a Git client in the style of the desktop ones, with Loro's look.
 * Side list (branches, remotes, tags, stash, working copies), history with its lane graph and the commit in detail.
 * Wide: three areas. Narrow: one column, the sections as pills and the commit on the whole pane.
 * The server works out the lanes (`/git/history`); this only draws what each row says.
 */
const LoroRepo = (() => {
  const t = (text) => LoroI18n.t(text);
  const PAGE = 200;
  // Lane colours (the server cycles through 8): readable on the dark and the light themes.
  const LANE_COLORS = ['#5B9BF8', '#E8A33D', '#45B883', '#DB70B8', '#9784F2', '#E5735F', '#33B6C4', '#A9B83F'];
  const state = {
    pane: null, workdir: '', repo: null, history: null, limit: PAGE, everyBranch: true, filter: '',
    selected: null, detail: null, section: 'history', fileOpen: null, busy: false, request: 0,
  };

  async function request(url, data) {
    const response = await apiFetch(url, data ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ workdir: state.workdir, ...data }),
    } : { cache: 'no-store' });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || t('Git error.'));
    return payload;
  }
  const query = (extra = {}) => new URLSearchParams({ workdir: state.workdir, ...extra });

  // The changed file the user left open, per project (loro_repo_file_open@<project>). '' = closed; null = never chosen.
  const fileOpenKey = () => `repo_file_open@${state.workdir}`;
  const rememberedFile = () => getUiPreference(fileOpenKey(), null);
  const rememberFileOpen = (path) => setUiPreference(fileOpenKey(), path || '');

  // ---------- small pieces ----------

  const icon = (name, cls = '') => `<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;
  function when(iso, long = false) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return '';
    if (long) return date.toLocaleString(LoroI18n.locale(), { dateStyle: 'long', timeStyle: 'short' });
    const seconds = (Date.now() - date.getTime()) / 1000;
    const rtf = new Intl.RelativeTimeFormat(LoroI18n.locale(), { numeric: 'auto' });
    if (seconds < 3600) return rtf.format(-Math.max(1, Math.round(seconds / 60)), 'minute');
    if (seconds < 86400) return rtf.format(-Math.round(seconds / 3600), 'hour');
    if (seconds < 86400 * 7) return rtf.format(-Math.round(seconds / 86400), 'day');
    return date.toLocaleDateString(LoroI18n.locale(), { day: 'numeric', month: 'short', year: seconds > 86400 * 300 ? 'numeric' : undefined });
  }
  function initials(name) {
    const words = String(name || '?').trim().split(/\s+/);
    return ((words[0]?.[0] || '?') + (words.length > 1 ? words[words.length - 1][0] : '')).toUpperCase();
  }
  function avatar(name, size = 'md') {
    let hash = 0;
    for (const ch of String(name)) hash = (hash * 31 + ch.charCodeAt(0)) | 0;
    return `<span class="repo-avatar repo-avatar--${size}" style="--repo-avatar:${LANE_COLORS[Math.abs(hash) % LANE_COLORS.length]}" aria-hidden="true">${esc(initials(name))}</span>`;
  }
  function refChip(ref, color) {
    const kinds = { head: ['check_circle', 'repo-ref--head'], branch: ['alt_route', ''], remote: ['cloud', 'repo-ref--remote'], tag: ['sell', 'repo-ref--tag'] };
    const [glyph, cls] = kinds[ref.kind] || kinds.branch;
    const label = ref.kind === 'head' ? t('Current branch') : ref.kind === 'tag' ? t('Tag') : ref.kind === 'remote' ? t('Remote branch') : t('Branch');
    return `<span class="repo-ref badge badge-sm gap-1 ${cls}" style="--repo-lane:${color}" title="${esc(`${label}: ${ref.name}`)}">${icon(glyph)}<span class="truncate">${esc(ref.name)}</span></span>`;
  }
  const statusInfo = {
    A: ['add', 'repo-status--add', 'Added'], M: ['edit', 'repo-status--mod', 'Modified'], D: ['remove', 'repo-status--del', 'Deleted'],
    R: ['drive_file_rename_outline', 'repo-status--ren', 'Renamed'], C: ['content_copy', 'repo-status--ren', 'Copied'], T: ['swap_horiz', 'repo-status--mod', 'Type changed'],
  };
  function statusBadge(status) {
    const [glyph, cls, label] = statusInfo[status] || statusInfo.M;
    return `<span class="repo-status ${cls}" title="${esc(t(label))}" aria-label="${esc(t(label))}">${icon(glyph)}</span>`;
  }
  function stat(file) {
    if (file.additions == null) return `<span class="lo-diff-stat">${esc(t('binary'))}</span>`;
    return `<span class="lo-diff-stat"><span class="lo-diff-stat__add">+${file.additions}</span><span class="lo-diff-stat__del">−${file.deletions}</span></span>`;
  }

  // ---------- the lane graph ----------

  const LANE = 14;
  const laneX = (lane) => 9 + lane * LANE;
  /** One row of the graph: the lines from the row above to the dot, the dot, and the lines down to the next row. */
  function graphCell(commit, width, height, isHead) {
    const mid = height / 2;
    const color = (index) => LANE_COLORS[index % LANE_COLORS.length];
    const path = (from, to, y0, y1, c) => {
      const x0 = laneX(from); const x1 = laneX(to);
      const d = x0 === x1 ? `M${x0} ${y0}V${y1}` : `M${x0} ${y0}C${x0} ${(y0 + y1) / 2} ${x1} ${(y0 + y1) / 2} ${x1} ${y1}`;
      return `<path d="${d}" stroke="${color(c)}" />`;
    };
    const lines = [
      ...commit.up.map(([from, to, c]) => path(from, to, 0, mid, c)),
      ...commit.down.map(([from, to, c]) => path(from, to, mid, height, c)),
    ].join('');
    const x = laneX(commit.lane);
    const c = color(commit.color);
    const merge = commit.parents.length > 1;
    const dot = isHead
      ? `<circle cx="${x}" cy="${mid}" r="6" fill="rgb(var(--lo-surface))" stroke="${c}" stroke-width="2.5"/><circle cx="${x}" cy="${mid}" r="2.5" fill="${c}"/>`
      : merge ? `<circle cx="${x}" cy="${mid}" r="4.5" fill="rgb(var(--lo-surface))" stroke="${c}" stroke-width="2"/>`
        : `<circle cx="${x}" cy="${mid}" r="4.5" fill="${c}"/>`;
    const w = laneX(Math.max(width, 1) - 1) + 9;
    return `<svg class="repo-graph" width="${w}" height="${height}" viewBox="0 0 ${w} ${height}" aria-hidden="true">
      <g fill="none" stroke-width="2" stroke-linecap="round">${lines}</g>${dot}</svg>`;
  }

  // ---------- layout ----------

  function shell() {
    state.pane.innerHTML = `
      <div class="repo" data-section="${state.section}">
        <header class="repo-bar">
          <button type="button" class="repo-branch" data-repo="branches" title="${esc(t('Branches'))}"></button>
          <div class="repo-actions" role="toolbar" aria-label="${esc(t('Repository actions'))}">
            ${[['fetch', 'sync', 'Fetch'], ['pull', 'download', 'Pull'], ['push', 'upload', 'Push'],
              ['stash', 'inventory_2', 'Stash'], ['new-branch', 'add', 'New branch'], ['reload', 'refresh', 'Reload']]
              .map(([action, glyph, label]) => `<button type="button" class="repo-action btn btn-ghost btn-sm" data-repo="${action}" title="${esc(t(label))}" aria-label="${esc(t(label))}">
                ${icon(glyph)}<span class="repo-action__label">${esc(t(label))}</span><span class="repo-action__badge" hidden></span></button>`).join('')}
          </div>
        </header>
        <p class="repo-note" role="status" hidden></p>
        <nav class="repo-sections" aria-label="${esc(t('Sections'))}">
          ${[['history', 'History'], ['branches', 'Branches'], ['remotes', 'Remotes'], ['tags', 'Tags'], ['stash', 'Stash'], ['worktrees', 'Working copies']]
            .map(([id, label]) => `<button type="button" class="repo-pill btn btn-sm" data-section="${id}" aria-pressed="${state.section === id}">${esc(t(label))}<span class="repo-pill__count"></span></button>`).join('')}
        </nav>
        <div class="repo-body">
          <aside class="repo-side" aria-label="${esc(t('Branches, remotes and tags'))}"></aside>
          <section class="repo-main" aria-label="${esc(t('History'))}">
            <div class="repo-filter">
              <label class="input input-bordered input-sm flex flex-1 items-center gap-2">${icon('search')}<input type="search" class="grow min-w-0 border-0 bg-transparent p-0 focus:outline-none focus:ring-0" data-repo-filter placeholder="${esc(t('Filter by message, author or SHA'))}" value="${esc(state.filter)}"></label>
              <button type="button" class="btn btn-ghost btn-sm" data-repo="scope" aria-pressed="${!state.everyBranch}">${icon('filter_alt')}${esc(t('Only this branch'))}</button>
            </div>
            <div class="repo-changes" hidden></div>
            <div class="repo-list" role="listbox" aria-label="${esc(t('Commits'))}" tabindex="0" data-no-i18n></div>
          </section>
          <section class="repo-detail" aria-label="${esc(t('Commit'))}" data-no-i18n></section>
          <section class="repo-panel" data-no-i18n></section>
        </div>
      </div>`;
    const body = state.pane.querySelector('.repo-body');
    // Each splitter leaves the history at least 480px beside whatever the other column takes.
    const besides = (selector) => () => 480 + (state.pane.querySelector('.repo')?.classList.contains('repo--wide') ? body.querySelector(selector).offsetWidth : 0);
    LoroSplit.attach(body, { name: 'repo-side', label: t('Width of the branch list'), min: 160, minRest: besides('.repo-detail'), target: '.repo-side' });
    LoroSplit.attach(body, { name: 'repo-detail', label: t('Width of the commit detail'), min: 300, minRest: () => 480 + body.querySelector('.repo-side').offsetWidth, edge: 'end', target: '.repo-detail' });
    state.pane.querySelector('.repo').addEventListener('click', onClick);
    state.pane.querySelector('[data-repo-filter]').addEventListener('input', (event) => {
      state.filter = event.target.value.trim().toLowerCase();
      drawList();
    });
    state.pane.querySelector('.repo-list').addEventListener('keydown', onListKey);
  }

  function note(text, error = false) {
    const el = state.pane?.querySelector('.repo-note');
    if (!el) return;
    el.hidden = !text;
    el.textContent = text || '';
    el.classList.toggle('repo-note--error', error);
  }

  // ---------- drawing ----------

  function drawBar() {
    const repo = state.repo;
    const chip = state.pane.querySelector('.repo-branch');
    const current = repo.branches.find((b) => b.current);
    chip.innerHTML = `${icon('alt_route')}<span class="repo-branch__name">${esc(repo.branch || t('Detached HEAD'))}</span>
      ${current?.ahead ? `<span class="repo-sync repo-sync--ahead" title="${esc(t('Commits to push'))}">↑${current.ahead}</span>` : ''}
      ${current?.behind ? `<span class="repo-sync repo-sync--behind" title="${esc(t('Commits to pull'))}">↓${current.behind}</span>` : ''}
      ${icon('expand_more', 'repo-branch__more')}`;
    const badge = (action, count) => {
      const el = state.pane.querySelector(`[data-repo="${action}"] .repo-action__badge`);
      el.hidden = !count;
      el.textContent = count || '';
    };
    badge('push', current?.ahead || 0);
    badge('pull', current?.behind || 0);
    badge('stash', repo.stashes.length);
    const counts = { branches: repo.branches.length, remotes: repo.remotes.reduce((n, r) => n + r.branches.length, 0), tags: repo.tags.length, stash: repo.stashes.length, worktrees: repo.worktrees.length };
    state.pane.querySelectorAll('.repo-pill').forEach((pill) => {
      pill.querySelector('.repo-pill__count').textContent = counts[pill.dataset.section] ? ` ${counts[pill.dataset.section]}` : '';
    });
    const changes = state.pane.querySelector('.repo-changes');
    changes.hidden = !repo.changes;
    changes.innerHTML = repo.changes ? `<button type="button" class="repo-changes__button" data-repo="open-diffs">
      ${icon('edit_note')}<span>${esc(t(repo.changes === 1 ? '1 file changed, not committed' : '{} files changed, not committed').replace('{}', repo.changes))}</span>
      <span class="repo-changes__go">${esc(t('See in Diffs'))}${icon('chevron_right')}</span></button>` : '';
  }

  /** Side list groups (in wide layout) or the section the pills chose (narrow). */
  function groups() {
    const repo = state.repo;
    const row = (attrs, glyph, label, extra = '', actions = '', cls = '', sub = null) => `<div class="repo-item ${cls}${sub ? ' repo-item--rich' : ''}">
      <button type="button" class="repo-item__main" ${attrs}>${icon(glyph)}<span class="repo-item__text"><span class="repo-item__line"><span class="repo-item__name">${esc(label)}</span>${extra}</span>${sub ? lastCommit(sub) : ''}</span></button>${actions}</div>`;
    // The last commit of a branch, under its name: message, then author, when and SHA.
    const lastCommit = (c) => (c.subject ? `<span class="repo-item__subject">${esc(c.subject)}</span>` : '') +
      `<span class="repo-item__meta-line">${c.author ? avatar(c.author, 'sm') + esc(c.author) + ' · ' : ''}${esc(when(c.date))}${c.commit ? ` <code>${esc(c.commit)}</code>` : ''}</span>`;
    const act = (attrs, glyph, label, danger = false) => `<button type="button" class="repo-item__act btn btn-ghost btn-sm btn-square${danger ? ' repo-item__act--danger' : ''}" ${attrs} title="${esc(label)}" aria-label="${esc(label)}">${icon(glyph)}</button>`;
    const branches = repo.branches.map((b) => row(
      `data-repo="jump" data-ref="${esc(b.name)}"`, b.current ? 'check_circle' : 'alt_route', b.name,
      `${b.ahead ? `<span class="repo-sync repo-sync--ahead">↑${b.ahead}</span>` : ''}${b.behind ? `<span class="repo-sync repo-sync--behind">↓${b.behind}</span>` : ''}${b.gone ? `<span class="repo-sync" title="${esc(t('Its remote branch was deleted'))}">⌀</span>` : ''}`,
      b.current ? '' : act(`data-repo="switch" data-ref="${esc(b.name)}"`, 'swap_horiz', `${t('Switch to')} ${b.name}`) + act(`data-repo="delete-branch" data-ref="${esc(b.name)}"`, 'delete', `${t('Delete branch')} ${b.name}`, true),
      b.current ? 'repo-item--current' : '', b)).join('');
    const remotes = repo.remotes.map((remote) => `<div class="repo-remote">${icon('cloud')}
        <div><strong>${esc(remote.name)}</strong>
          ${remote.url ? `<span class="path-start"><bdi>${esc(remote.url)}</bdi></span>` : ''}
          <span>${esc(repo.fetched_at ? `${t('Checked')} ${when(repo.fetched_at)}` : t('Never checked from here'))}</span></div></div>` +
      (remote.details || remote.branches.map((name) => ({ name }))).map((rb) => row(
        `data-repo="jump" data-ref="${esc(`${remote.name}/${rb.name}`)}"`, 'alt_route', rb.name,
        rb.local ? (rb.ahead || rb.behind
          ? `${rb.ahead ? `<span class="repo-sync repo-sync--ahead">↑${rb.ahead}</span>` : ''}${rb.behind ? `<span class="repo-sync repo-sync--behind">↓${rb.behind}</span>` : ''}`
          : `<span class="repo-item__meta repo-item__ok">${esc(t('Up to date'))}</span>`) : `<span class="repo-item__meta">${esc(t('Remote only'))}</span>`,
        rb.local ? '' : act(`data-repo="checkout-remote" data-ref="${esc(rb.name)}"`, 'download_for_offline', `${t('Work on')} ${rb.name}`),
        'repo-item--nested', rb.subject !== undefined ? rb : null)).join('')).join('');
    const tags = repo.tags.map((tag) => row(`data-repo="jump" data-ref="${esc(tag.name)}"`, 'sell', tag.name, `<span class="repo-item__meta">${esc(tag.commit)}</span>`)).join('');
    const stashes = repo.stashes.map((stash, index) => row(`data-repo="noop"`, 'inventory_2', stash.message, '',
      act(`data-repo="stash-pop" data-index="${index}"`, 'unarchive', t('Bring back')) + act(`data-repo="stash-drop" data-index="${index}"`, 'delete', t('Delete'), true))).join('');
    const trees = repo.worktrees.map((tree, index) => row(`data-repo="noop" title="${esc(tree.path)}"`, tree.current ? 'folder_open' : 'folder', tree.branch || 'HEAD',
      `${tree.current ? `<span class="repo-item__meta">${esc(t('Current'))}</span>` : ''}${tree.managed ? `<span class="repo-item__meta">${esc(t('Loro copy'))}</span>` : ''}`,
      (tree.current || tree.managed ? '' : act(`data-repo="tree-open" data-index="${index}"`, 'open_in_new', t('Open'))) +
      (tree.current || tree.managed || tree.main ? '' : act(`data-repo="tree-remove" data-index="${index}"`, 'delete', t('Remove'), true)))).join('');
    const empty = (text) => `<p class="repo-empty">${esc(t(text))}</p>`;
    return {
      branches: ['Branches', branches || empty('No branches yet.')],
      remotes: ['Remotes', remotes || empty('No remote repository.')],
      tags: ['Tags', tags || empty('No tags.')],
      stash: ['Stash', (stashes || empty('Nothing set aside.')) + `<button type="button" class="btn btn-ghost btn-sm repo-group__add" data-repo="stash">${icon('inventory_2')}${esc(t('Set current changes aside'))}</button>`],
      worktrees: ['Working copies', trees + `<button type="button" class="btn btn-ghost btn-sm repo-group__add" data-repo="tree-add">${icon('add')}${esc(t('New copy on a branch'))}</button>`],
    };
  }

  const collapsed = new Set((() => {  // WEB-04: a damaged saved value (or no storage) must not take the whole tab down
    try { const saved = JSON.parse(localStorage.getItem('loro_repo_collapsed') || '["tags"]'); return Array.isArray(saved) ? saved : ['tags']; } catch (_) { return ['tags']; }
  })());
  function drawSide() {
    const all = groups();
    state.pane.querySelector('.repo-side').innerHTML = Object.entries(all).map(([id, [title, body]]) => `
      <section class="repo-group" data-group="${id}">
        <button type="button" class="repo-group__head" data-repo="toggle-group" data-group="${id}" aria-expanded="${!collapsed.has(id)}">
          ${icon('chevron_right', 'repo-group__chev')}<span>${esc(t(title))}</span></button>
        <div class="repo-group__body" ${collapsed.has(id) ? 'hidden' : ''}>${body}</div>
      </section>`).join('');
    const panel = state.pane.querySelector('.repo-panel');
    panel.innerHTML = state.section !== 'history' && all[state.section] ? `<div class="repo-group__body">${all[state.section][1]}</div>` : '';
  }

  function visibleCommits() {
    const commits = state.history?.commits || [];
    if (!state.filter) return commits;
    return commits.filter((c) => `${c.subject} ${c.author} ${c.id} ${c.refs.map((r) => r.name).join(' ')}`.toLowerCase().includes(state.filter));
  }

  function drawList() {
    const list = state.pane.querySelector('.repo-list');
    const history = state.history;
    if (!history) { list.innerHTML = LoroLoading.block(); return; }
    const compact = state.pane.querySelector('.repo').classList.contains('repo--narrow');
    const height = compact ? 52 : 34;
    const filtering = Boolean(state.filter);
    const commits = visibleCommits();
    const headId = history.commits.find((c) => c.refs.some((r) => r.kind === 'head'))?.id;
    list.innerHTML = commits.map((c) => {
      const graph = filtering ? '' : graphCell(c, history.width, height, c.id === headId);
      const color = LANE_COLORS[c.color % LANE_COLORS.length];
      const refs = c.refs.map((ref) => refChip(ref, color)).join('');
      return `<div class="repo-row${c.id === state.selected ? ' repo-row--selected' : ''}" role="option" aria-selected="${c.id === state.selected}" data-commit="${c.id}" style="height:${height}px">
        ${graph}
        <div class="repo-row__text">
          <div class="repo-row__line">${refs}<span class="repo-row__subject">${esc(c.subject || t('(no message)'))}</span></div>
          <div class="repo-row__meta">${avatar(c.author, 'sm')}<span>${esc(c.author)}</span><span>·</span><span title="${esc(when(c.date, true))}">${esc(when(c.date))}</span><span class="repo-row__sha">${esc(c.short)}</span></div>
        </div>
        <span class="repo-row__author">${avatar(c.author, 'sm')}${esc(c.author)}</span>
        <span class="repo-row__sha repo-row__sha--col">${esc(c.short)}</span>
        <span class="repo-row__date" title="${esc(when(c.date, true))}">${esc(when(c.date))}</span>
      </div>`;
    }).join('') + (history.more && !filtering ? `<button type="button" class="btn btn-ghost btn-sm repo-more" data-repo="more">${icon('expand_more')}${esc(t('Load more commits'))}</button>` : '')
      + (!commits.length ? `<p class="repo-empty">${esc(t(filtering ? 'No commit matches.' : 'No commits yet.'))}</p>` : '');
  }

  function drawDetail() {
    const box = state.pane.querySelector('.repo-detail');
    const repoEl = state.pane.querySelector('.repo');
    repoEl.toggleAttribute('data-commit-open', Boolean(state.selected));
    const d = state.detail;
    if (!state.selected) {
      box.innerHTML = `<div class="repo-detail__empty">${icon('commit')}<p>${esc(t('Choose a commit to see its changes.'))}</p></div>`;
      return;
    }
    if (!d || d.id !== state.selected) { box.innerHTML = LoroLoading.block(); return; }
    const commit = state.history?.commits.find((c) => c.id === d.id);
    const color = LANE_COLORS[(commit?.color || 0) % LANE_COLORS.length];
    const totals = d.files.reduce((sum, f) => ({ add: sum.add + (f.additions || 0), del: sum.del + (f.deletions || 0) }), { add: 0, del: 0 });
    box.innerHTML = `
      <div class="repo-detail__top">
        <button type="button" class="btn btn-ghost btn-sm btn-square repo-detail__back" data-repo="close-detail" title="${esc(t('Back to history'))}" aria-label="${esc(t('Back to history'))}">${icon('arrow_back')}</button>
        <span class="repo-detail__title">${esc(t('Commit'))} <code>${esc(d.short)}</code></span>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-repo="branch-here" title="${esc(t('New branch here'))}" aria-label="${esc(t('New branch here'))}">${icon('add_circle')}</button>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-repo="copy-sha" title="${esc(t('Copy SHA'))}" aria-label="${esc(t('Copy SHA'))}">${icon('content_copy')}</button>
      </div>
      <div class="repo-detail__scroll">
        <article class="repo-card">
          <div class="repo-card__author">${avatar(d.author, 'lg')}
            <div><strong>${esc(d.author)}</strong><span>${esc(when(d.date, true))}</span>
            ${d.committer && d.committer !== d.author ? `<span>${esc(t('Committed by'))} ${esc(d.committer)}</span>` : ''}</div>
          </div>
          <h3 class="repo-card__subject">${esc(d.subject || t('(no message)'))}</h3>
          ${d.body ? `<pre class="repo-card__body">${esc(d.body)}</pre>` : ''}
          ${d.refs.length ? `<div class="repo-card__refs">${d.refs.map((r) => refChip(r, color)).join('')}</div>` : ''}
          <dl class="repo-card__facts">
            <dt>SHA</dt><dd><code>${esc(d.id)}</code></dd>
            <dt>${esc(t(d.parents.length > 1 ? 'Parents' : 'Parent'))}</dt>
            <dd>${d.parents.map((p) => `<button type="button" class="repo-link" data-repo="select" data-commit="${p}"><code>${esc(p.slice(0, 7))}</code></button>`).join(' ') || esc(t('None (first commit)'))}</dd>
          </dl>
        </article>
        <div class="repo-files__head"><span>${esc(t(d.files.length === 1 ? '1 file' : '{} files').replace('{}', d.files.length))}</span>
          <span class="lo-diff-stat"><span class="lo-diff-stat__add">+${totals.add}</span><span class="lo-diff-stat__del">−${totals.del}</span></span>
          <button type="button" class="btn btn-ghost btn-sm" data-repo="whole-diff">${icon('open_in_full')}${esc(t('Whole diff'))}</button></div>
        <ul class="repo-files">${d.files.map((f, index) => `
          <li class="repo-file${state.fileOpen === f.path ? ' repo-file--open' : ''}">
            <button type="button" class="repo-file__row" data-repo="file" data-index="${index}" aria-expanded="${state.fileOpen === f.path}">
              ${statusBadge(f.status)}
              <span class="repo-file__path"><span class="repo-file__name">${esc(f.path.split('/').pop())}</span>
                <span class="repo-file__dir path-start"><bdi>${esc(f.previous_path ? `${f.previous_path} → ` : '')}${esc(f.path.includes('/') ? f.path.slice(0, f.path.lastIndexOf('/')) : '')}</bdi></span></span>
              ${stat(f)}${icon('expand_more', 'repo-file__chev')}
            </button>
            ${state.fileOpen === f.path ? `<div class="repo-file__diff diff-wrap" data-file-diff>${LoroLoading.block()}</div>` : ''}
          </li>`).join('')}</ul>
      </div>`;
    if (state.fileOpen) loadFileDiff(state.fileOpen);
  }

  async function loadFileDiff(path) {
    const sha = state.selected;
    try {
      const { diff } = await request(`/git/commit-diff?${query({ commit: sha, path })}`);
      const box = state.pane.querySelector('[data-file-diff]');
      if (box && state.selected === sha && state.fileOpen === path) box.innerHTML = LoroDiff.render(diff, esc) || `<p class="repo-empty">${esc(t('No text changes.'))}</p>`;
    } catch (error) { note(LoroDialog.readable(error.message), true); }
  }

  // ---------- loading ----------

  async function loadAll() {
    const ticket = ++state.request;
    note('');
    try {
      const [repo, history] = await Promise.all([
        request(`/git/repository?${query()}`),
        request(`/git/history?${query({ limit: state.limit, every_branch: state.everyBranch })}`),
      ]);
      if (ticket !== state.request) return;
      state.repo = repo;
      state.history = history;
      drawBar();
      drawSide();
      drawList();
      drawDetail();
    } catch (error) {
      if (ticket !== state.request) return;
      state.pane.querySelector('.repo-list').innerHTML = `<p class="repo-empty">${esc(LoroDialog.readable(error.message))}</p>`;
    }
  }

  async function select(sha) {
    state.selected = sha;
    state.fileOpen = null;
    state.pane.querySelectorAll('.repo-row').forEach((row) => {
      const on = row.dataset.commit === sha;
      row.classList.toggle('repo-row--selected', on);
      row.setAttribute('aria-selected', String(on));
    });
    drawDetail();
    try {
      const detail = await request(`/git/commit?${query({ commit: sha })}`);
      if (state.selected !== sha) return;
      state.detail = detail;
      const remembered = rememberedFile();
      if (remembered && detail.files.some((file) => file.path === remembered)) state.fileOpen = remembered;
      else if (remembered === null && detail.files.length === 1) state.fileOpen = detail.files[0].path;
      drawDetail();
    } catch (error) { note(LoroDialog.readable(error.message), true); }
  }

  function jumpTo(refName) {
    const commit = state.history?.commits.find((c) => c.refs.some((r) => r.name === refName));
    if (!commit) { note(t('That commit is further back in the history. Load more commits.')); return; }
    setSection('history');
    state.filter = '';
    state.pane.querySelector('[data-repo-filter]').value = '';
    drawList();
    select(commit.id);
    state.pane.querySelector(`.repo-row[data-commit="${commit.id}"]`)?.scrollIntoView({ block: 'center' });
  }

  function setSection(section) {
    state.section = section;
    const repoEl = state.pane.querySelector('.repo');
    repoEl.dataset.section = section;
    state.pane.querySelectorAll('.repo-pill').forEach((p) => p.setAttribute('aria-pressed', String(p.dataset.section === section)));
    if (state.repo) drawSide();
  }

  // ---------- actions ----------

  /** Runs a Git action with the bar disabled, says how it went and reloads. */
  async function run(work, done) {
    if (state.busy) return;
    state.busy = true;
    state.pane.querySelector('.repo').classList.add('repo--busy');
    note(t('Working…'));
    try {
      const result = await work();
      if (result === false) { note(''); return; }
      note(done || result?.output || t('Done.'));
      await loadAll();
      if (typeof loadRightDiff === 'function' && rightPanelTab === 'diff') loadRightDiff(null);
      note(done || result?.output || t('Done.'));
    } catch (error) {
      note(LoroDialog.readable(error.message), true);
    } finally {
      state.busy = false;
      state.pane?.querySelector('.repo')?.classList.remove('repo--busy');
    }
  }

  async function onClick(event) {
    const row = event.target.closest('.repo-row');
    if (row) { select(row.dataset.commit); return; }
    const pill = event.target.closest('.repo-pill');
    if (pill) { setSection(pill.dataset.section); return; }
    const target = event.target.closest('[data-repo]');
    if (!target) return;
    const { repo: action, ref, index } = target.dataset;
    const repo = state.repo;
    switch (action) {
      case 'branches': setSection(state.section === 'branches' ? 'history' : 'branches'); break;
      case 'reload': loadAll(); break;
      case 'scope':
        state.everyBranch = !state.everyBranch;
        target.setAttribute('aria-pressed', String(!state.everyBranch));
        state.history = null; drawList(); loadAll(); break;
      case 'more': state.limit += PAGE; target.disabled = true; loadAll(); break;
      case 'fetch': run(() => request('/git/remote', { action: 'fetch' }), t('Remote checked.')); break;
      case 'pull': run(() => request('/git/remote', { action: 'pull' })); break;
      case 'push': run(() => request('/git/push', {})); break;
      case 'stash': run(() => request('/git/stash', { action: 'push' })); break;
      case 'new-branch': run(async () => {
        const branch = await LoroDialog.ask({ title: t('New branch'), label: t('Branch name'), ok: t('Create') });
        if (!branch) return false;
        return request('/git/branch', { branch, create: true });
      }, t('Branch created.')); break;
      case 'switch': run(async () => {
        if (repo.changes && !await LoroDialog.confirm({ title: t('Switch branch with changes not committed?'),
          message: t('Git keeps them if they do not clash with the other branch; if they do, it refuses and nothing changes.'), ok: t('Switch') })) return false;
        return request('/git/branch', { branch: ref });
      }, t('Branch switched.')); break;
      case 'checkout-remote': run(() => request('/git/branch', { branch: ref }), t('Branch switched.')); break;
      case 'delete-branch': run(async () => {
        if (!await LoroDialog.confirm({ title: `${t('Delete branch')} ${ref}?`, message: t('Only if it is already merged: Git refuses to lose commits.'), ok: t('Delete'), danger: true })) return false;
        return request('/git/branch/delete', { name: ref });
      }, t('Branch deleted.')); break;
      case 'stash-pop': case 'stash-drop': run(async () => {
        const saved = repo.stashes[index];
        if (action === 'stash-drop' && !await LoroDialog.confirm({ title: t('Delete these changes set aside?'), message: saved.message, ok: t('Delete'), danger: true })) return false;
        return request('/git/stash', { action: action === 'stash-pop' ? 'pop' : 'drop', ref: saved.ref, id: saved.id });
      }); break;
      case 'tree-add': run(async () => {
        const branch = await LoroDialog.ask({ title: t('New copy on a branch'), label: t('Branch name'), ok: t('Create') });
        if (!branch) return false;
        return request('/git/worktree', { action: 'add', branch });
      }); break;
      case 'tree-remove': run(async () => {
        if (!await LoroDialog.confirm({ title: t('Remove this copy?'), message: t('Its folder is deleted. The branch and its commits stay.'), ok: t('Remove'), danger: true })) return false;
        return request('/git/worktree', { action: 'remove', path: repo.worktrees[index].path });
      }); break;
      case 'tree-open': {
        const path = repo.worktrees[index].path;
        try {
          await request('/projects/add', { path });
          await selectProject(path);
          await loadContext();
        } catch (error) { note(LoroDialog.readable(error.message), true); }
        break;
      }
      case 'toggle-group': {
        const id = target.dataset.group;
        if (collapsed.has(id)) collapsed.delete(id); else collapsed.add(id);
        localStorage.setItem('loro_repo_collapsed', JSON.stringify([...collapsed]));
        target.setAttribute('aria-expanded', String(!collapsed.has(id)));
        target.nextElementSibling.hidden = collapsed.has(id);
        break;
      }
      case 'jump': jumpTo(ref); break;
      case 'open-diffs': if (typeof setDiffSource === 'function') { switchRightTab('diff'); setDiffSource('git'); } break;
      case 'select': select(target.dataset.commit); break;
      case 'close-detail': state.selected = null; state.detail = null; drawDetail(); drawList(); break;
      case 'copy-sha':
        navigator.clipboard?.writeText(state.detail?.id || '').then(() => note(t('SHA copied.'))).catch(() => {});
        break;
      case 'branch-here': run(async () => {
        const name = await LoroDialog.ask({ title: t('New branch here'), label: t('Branch name'), ok: t('Create') });
        if (!name) return false;
        return request('/git/branch/at', { name, commit: state.selected, switch: false });
      }, t('Branch created.')); break;
      case 'file': {
        const file = state.detail.files[index];
        state.fileOpen = state.fileOpen === file.path ? null : file.path;
        rememberFileOpen(state.fileOpen);
        drawDetail();
        break;
      }
      case 'whole-diff': try {
        const { diff } = await request(`/git/commit-diff?${query({ commit: state.selected })}`);
        LoroDiff.openFullscreen(`${state.detail.short} · ${state.detail.subject}`, diff, esc);
      } catch (error) { note(LoroDialog.readable(error.message), true); } break;
      default: break;
    }
  }

  function onListKey(event) {
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    const commits = visibleCommits();
    const at = commits.findIndex((c) => c.id === state.selected);
    const next = commits[Math.min(commits.length - 1, Math.max(0, at + (event.key === 'ArrowDown' ? 1 : -1)))];
    if (!next) return;
    event.preventDefault();
    select(next.id);
    state.pane.querySelector(`.repo-row[data-commit="${next.id}"]`)?.scrollIntoView({ block: 'nearest' });
  }

  // Width decides the layout (the panel can be narrow on a wide screen): the class follows the pane, not the window.
  let observer = null;
  function watchWidth() {
    observer?.disconnect();
    observer = new ResizeObserver(() => {
      const repoEl = state.pane?.querySelector('.repo');
      if (!repoEl) return;
      const width = state.pane.clientWidth;
      const narrow = width < 640;
      const changed = repoEl.classList.contains('repo--narrow') !== narrow;
      repoEl.classList.toggle('repo--narrow', narrow);
      repoEl.classList.toggle('repo--wide', width >= 1000);
      if (changed && state.history) drawList();
    });
    observer.observe(state.pane);
  }

  /** Opens the tab: the same project keeps what was chosen; another one starts again. */
  async function open(pane) {
    const workdir = activeWorkdir || '';
    if (state.pane !== pane || state.workdir !== workdir || !pane.querySelector('.repo')) {
      Object.assign(state, { pane, workdir, repo: null, history: null, limit: PAGE, selected: null, detail: null, fileOpen: null, filter: '', section: 'history' });
      shell();
      watchWidth();
      drawList();
    }
    await loadAll();
  }

  return { open, refresh: () => (state.pane ? loadAll() : null) };
})();
