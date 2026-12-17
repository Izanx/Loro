/**
 * «Activity» cards: a short title, a state pill, one row of compact pills and the rest folded under «Details».
 * Also the rows of «Working in the background»: one per running task, three at most and «+N more» folded.
 * The pure helpers (tokens, quota, duration, grouping) have no DOM, so a test can run them with Node.
 * Folds remember what the owner left in localStorage.
 */
window.LoroActivityCards = (() => {
  const t = (text) => (window.LoroI18n ? LoroI18n.t(text) : text);
  const esc = (text) => (window.LoroSafe ? LoroSafe.esc(text) : String(text ?? ''));
  const COLORS = ['#5B9BF8', '#E8A33D', '#45B883', '#DB70B8', '#9784F2', '#E5735F', '#33B6C4', '#A9B83F'];
  const SHOWN_TASKS = 3;
  const FOLD_KEY = 'loro.activityFolds';

  /** 15200000 → «15.2M», 1300 → «1.3K»: at most one decimal, never a trailing «.0». Pure. */
  function tokens(n) {
    const value = Number(n) || 0;
    const units = [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
    for (const [size, mark] of units) {
      if (value >= size) return `${(Math.round(value / size * 10) / 10).toString()}${mark}`;
    }
    return String(Math.round(value));
  }

  /** «≈42 %»; past 100 it says «>100 %»: a figure above the whole quota means nothing to the owner. Pure. */
  function quotaPercent(percent) {
    const value = Math.round(Number(percent) || 0);
    return value > 100 ? '>100 %' : `≈${value} %`;
  }

  /** «45 s», «12 min», «2 h 05 min» between two ISO times (`end` empty: until `now`); '' when it cannot be known. Pure. */
  function duration(start, end, now = Date.now()) {
    const from = Date.parse(start || '');
    const to = end ? Date.parse(end) : now;
    if (!from || !to || to < from) return '';
    const seconds = Math.round((to - from) / 1000);
    if (seconds < 60) return `${seconds} s`;
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes} min`;
    return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')} min`;
  }

  /** The colour of an executor, the same for the same id everywhere. Pure. */
  function colorOf(id) {
    let hash = 0;
    for (const ch of String(id || '')) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
    return COLORS[hash % COLORS.length];
  }

  /** The first rows of a list and how many stay folded. Pure. */
  function split(rows, open, limit = SHOWN_TASKS) {
    const list = rows || [];
    return open || list.length <= limit ? { shown: list, hidden: 0 } : { shown: list.slice(0, limit), hidden: list.length - limit };
  }

  /** The rows of the breakdown: «name · share of the biggest · figure», biggest first, with the principal and executors. Pure. */
  function breakdown(cost) {
    if (!cost) return [];
    const rows = [];
    if (cost.principal_tokens) rows.push({ id: 'principal', name: t('Principal'), tokens: cost.principal_tokens });
    for (const row of cost.executors || []) rows.push({ id: row.id, name: row.id, tokens: row.tokens || 0 });
    const top = Math.max(1, ...rows.map((row) => row.tokens));
    return rows.filter((row) => row.tokens > 0).sort((a, b) => b.tokens - a.tokens)
      .map((row) => ({ ...row, share: Math.max(4, Math.round(row.tokens / top * 100)) }));
  }

  const saved = () => { try { return JSON.parse(localStorage.getItem(FOLD_KEY) || '{}') || {}; } catch (_) { return {}; } };
  const isOpen = (key) => Boolean(saved()[key]);
  function toggle(key) {
    const next = { ...saved(), [key]: !isOpen(key) };
    try { localStorage.setItem(FOLD_KEY, JSON.stringify(next)); } catch (_) { /* private mode: it just does not remember */ }
    return next[key];
  }

  const icon = (name, cls = '') => `<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;
  const pill = (inner, extra = '') => `<span class="act-pill"${extra}>${inner}</span>`;
  const engineMark = (id) => (window.LoroEngineIcons && LoroEngineIcons[id]) || icon('smart_toy', 'text-[15px]');

  /** A fold with the usual arrow (open down, closed to the right). */
  function fold(key, title, body) {
    const open = isOpen(key);
    return `<div class="act-fold"><button type="button" class="act-fold__head" data-act-fold="${esc(key)}" aria-expanded="${open}">
      ${icon('chevron_right', 'act-fold__chev')}<span>${esc(title)}</span></button>
      <div class="act-fold__body"${open ? '' : ' hidden'}>${body}</div></div>`;
  }

  /** The tone of the state pill. */
  const tone = (state) => (['failed', 'interrupted', 'alert'].includes(state) ? 'error' : state === 'running' ? 'primary' : state === 'finished' ? 'success' : 'neutral');

  function detailsBody(entry, engineName) {
    const cost = entry.cost;
    const meta = [entry.label, entry.project, entry.engine ? engineName(entry.engine) : '', entry.had_effects ? t('Changed files') : '']
      .filter(Boolean).join(' · ');
    const rows = breakdown(cost).map((row) => `<li class="act-bar"><span class="act-bar__name">${esc(row.name)}</span>
      <span class="act-bar__track"><span class="act-bar__fill" style="width:${row.share}%;background:${row.id === 'principal' ? 'rgb(var(--lo-primary))' : colorOf(row.id)}"></span></span>
      <span class="act-bar__value">${esc(tokens(row.tokens))}</span></li>`).join('');
    const quota = (cost?.quota || []).map((q) => `<li class="act-bar"><span class="act-bar__name">${esc(engineName(q.engine))}${q.window ? ` · ${esc(q.window)}` : ''}</span>
      <span class="act-bar__track"><span class="act-bar__fill" style="width:${Math.min(100, Math.max(2, Number(q.percent) || 0))}%;background:${Number(q.percent) > 100 ? 'rgb(var(--lo-error))' : 'rgb(var(--lo-primary))'}"></span></span>
      <span class="act-bar__value">${esc(quotaPercent(q.percent))}</span></li>`).join('');
    return `${meta ? `<p class="act-meta">${esc(meta)}</p>` : ''}
      ${rows ? `<p class="act-sub">${esc(t('Tokens'))}</p><ul class="act-bars">${rows}</ul>` : ''}
      ${quota ? `<p class="act-sub">${esc(t('Quota'))}</p><ul class="act-bars">${quota}</ul>
        <p class="act-meta">${esc(t('Approximate: sum of several readings.'))}</p>` : ''}`;
  }

  /** One card of «What has happened». `entry` is a row of `/activity`; `i` its index for the click; `age` the text «5m». */
  function historyCard(entry, i, { engineName, age, fullDate, openable }) {
    const cost = entry.cost;
    const engines = cost?.engines?.length ? cost.engines : entry.engine ? [entry.engine] : [];
    // Without an end it only counts while it runs: a stale entry must not grow a made-up duration.
    const taken = entry.ended_at || entry.state === 'running' ? duration(entry.at, entry.ended_at) : '';
    const pills = [
      ...engines.map((id) => pill(`${engineMark(id)}<span>${esc(engineName(id))}</span>`)),
      cost?.task_count ? pill(`${icon('task_alt', 'text-[15px]')}<span>${esc(t(`${cost.task_count} task(s)`))}</span>`) : '',
      taken ? pill(`${icon('schedule', 'text-[15px]')}<span>${esc(taken)}</span>`) : '',
      cost?.tokens ? pill(`${icon('token', 'text-[15px]')}<span>${esc(tokens(cost.tokens))}</span>`, ` title="${esc(t('Tokens'))}"`) : '',
    ].join('');
    return `<article class="act-card${openable ? ' is-openable' : ''}" ${openable ? `data-history="${i}"` : ''}>
      <header class="act-card__head">
        <h3 class="act-card__title">${esc(entry.title || entry.label)}</h3>
        <span class="act-card__when" title="${esc(fullDate)}">${esc(age)}</span>
      </header>
      <div class="act-pills">
        ${entry.state_label ? `<span class="act-state act-state--${tone(entry.state)}">${esc(entry.state_label)}</span>` : ''}${pills}
      </div>
      ${fold(`card:${entry.id}`, t('Details'), detailsBody(entry, engineName))}
    </article>`;
  }

  /** The rows of a «Working in the background» card: dot, executor, title and time; three at most and «+N more». */
  function teamRows(item, engineName, now = Date.now()) {
    const rows = (item.team || []).filter((row) => !row.finished);
    if (!rows.length) return '';
    const key = `team:${item.conversation_id}`;
    const { shown, hidden } = split(rows, isOpen(key));
    const line = (row) => {
      const who = row.executor_id || engineName(row.engine);
      const taken = row.pending ? '' : duration(row.started_at, '', now);
      return `<li class="act-task"><span class="act-dot" style="background:${colorOf(who)}"></span>
        <span class="act-task__who">${esc(who)}</span><span class="act-task__title">${esc(row.title)}</span>
        <span class="act-task__time">${esc(taken)}</span></li>`;
    };
    const more = hidden ? `<button type="button" class="act-more" data-act-fold="${esc(key)}" aria-expanded="false">${esc(t(`+${hidden} more`))}</button>`
      : rows.length > SHOWN_TASKS ? `<button type="button" class="act-more" data-act-fold="${esc(key)}" aria-expanded="true">${esc(t('Show fewer'))}</button>` : '';
    return `<ul class="act-tasks">${shown.map(line).join('')}</ul>${more}`;
  }

  return { tokens, quotaPercent, duration, colorOf, split, breakdown, isOpen, toggle, historyCard, teamRows };
})();
