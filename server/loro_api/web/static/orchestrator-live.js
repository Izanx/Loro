/**
 * ORQ-VISTA: the orchestrator's «Worktree» tab, next to its settings in the tools panel.
 * ORQ-VISTA-2: two sub-tabs. «Current run» (always first) shows one run, a message of the owner with everything it
 * set off (`runs` of the live view): its participants, graph, tasks, cost and team conversation. Several running:
 * chips on top to switch (the newest by default); none running: the last one, «Last run · finished at HH:MM».
 * «History» is everything, as before. The tab carries a badge when something in the orchestration waits for you.
 * On top, a Git-like graph (CAP-26): one lane per participant and one dot per task, which leaves the principal
 * when it is delegated and comes back with the report; colour by state. Below, a short summary, the
 * orchestrator's home (CAP-8: running, planned and closed tasks) and what the team says to each other.
 * Tapping a participant or a task opens its card (CAP-9). Wide: the card sits beside the map, with a divider;
 * narrow: it takes the pane, with «Back». Also the small team window over the chat (CAP-12).
 * Everything comes from `GET /orchestrations/{id}/live`; the socket says when to read it again (no polling).
 * SUB-WEB: «conversation» mode (`open(pane, 'conversation')`) is the «Team» tab of an ordinary conversation: the
 * same view over `GET /conversations/{id}/team` (the subagents as participants and tasks). It leaves out what has no
 * meaning there (stop a task, the team's talk, quota, export) and reads each finished subagent's actions from
 * `/conversations/{id}/team/tasks/{task}/activity`. The chat's `subagent` events refresh it (`onSubagent`).
 * Uses chat.html globals: apiFetch, activeConversationId, activeEngine, enginesList, rightPanelOpen, rightPanelTab,
 * toggleRightPanel, switchRightTab; and LoroOrch, LoroSplit.
 */
window.LoroOrchLive = (() => {
  const t = (text) => LoroI18n.t(text);
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const icon = (name, cls = '') => `<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;
  // Lane colours, the same as the repository graph: readable on the dark and the light themes.
  const LANE_COLORS = ['#5B9BF8', '#E8A33D', '#45B883', '#DB70B8', '#9784F2', '#E5735F', '#33B6C4', '#A9B83F'];
  const laneColor = (lane) => LANE_COLORS[lane % LANE_COLORS.length];
  // [theme token, words, icon, finished?] per task or participant state.
  const STATES = {
    queued: ['on-surface-variant', 'Queued', 'schedule', false],
    running: ['primary', 'In progress', 'progress_activity', false],
    working: ['primary', 'At work', 'progress_activity', false],
    waiting_tasks: ['primary', 'Waiting for its tasks', 'hourglass_top', false],
    waiting_answer: ['warning', 'Waiting for an answer', 'front_hand', false],
    waiting_quota: ['secondary', 'Waiting for quota', 'battery_alert', false],
    done_waiting: ['success', 'Done, waiting for the rest', 'task_alt', false],  // its engine ended; the batch reports together
    done: ['success', 'Completed', 'check_circle', true],
    done_with_problems: ['warning', 'Done with problems', 'error', true],
    failed: ['error', 'Failed', 'cancel', true],
    stopped: ['on-surface-variant', 'Stopped', 'stop_circle', true],
    not_started: ['on-surface-variant', 'Not started', 'block', true],  // 74: only as a timeline detail
    idle: ['on-surface-variant', 'Idle', 'pause_circle', true],
  };
  const stateOf = (code) => STATES[code] || STATES.idle;
  /** C-64: a task the owner stopped says «Stopped by you». */
  const taskStateWords = (task) => (task.stopped_by_owner ? t('Stopped by you')
    : t(task.state === 'waiting_answer' && task.now?.waiting ? 'Waiting for your permission' : stateOf(task.state)[1]));
  /** 72: an executor whose task waits for the owner's permission says so, not «Waiting for an answer». */
  const personStateWords = (p, data) => {
    const mine = new Set(p.task_ids?.length ? p.task_ids : [p.task_id].filter(Boolean));
    const asks = p.role !== 'principal' && p.state === 'waiting_answer' && (data?.tasks || []).some((task) =>
      (mine.has(task.id) || task.executor_id === p.id) && task.state === 'waiting_answer' && task.now?.waiting);
    return asks ? t('Waiting for your permission') : '';
  };
  const stateColor = (code) => `rgb(var(--lo-${stateOf(code)[0]}))`;
  const pill = (code, words = '') => {
    const [tone, own, glyph] = stateOf(code);
    return `<span class="orch-live-state" style="--orch-live-tone:var(--lo-${tone})">${icon(glyph, glyph === 'progress_activity' ? 'animate-spin' : '')}${esc(words || t(own))}</span>`;
  };

  const view = { pane: null, data: null, id: '', selected: null, request: 0, timer: null, wide: false, mode: 'run', run: null,
    pendingTask: '', activity: {}, activityRequest: {}, ticker: null, expanded: new Set(), full: {},
    source: 'orchestration', names: {} };
  /** SUB-WEB: the tab shows the subagents of an ordinary conversation, not an orchestration. */
  const conversational = () => view.source === 'conversation';
  /** A subagent's id is its tool call: the tab shows its name (the description it was given) instead. */
  const disp = (id) => view.names[id] || id;
  const sourceTab = (source = view.source) => (source === 'conversation' ? 'team' : 'live');
  // The team chip remembers whether the owner left it open (localStorage), also after reloading.
  const FLOAT_KEY = 'loro_orch_team_float_open';
  const float = { box: null, open: (() => { try { return localStorage.getItem(FLOAT_KEY) === '1'; } catch (_) { return false; } })(),
    data: null, dataId: '', loading: false, request: 0 };
  function setFloatOpen(open) {
    float.open = open;
    try { localStorage.setItem(FLOAT_KEY, open ? '1' : '0'); } catch (_) { /* private mode: it lasts this page */ }
  }

  // ---------- small pieces ----------

  const engineName = (id) => (enginesList.find((e) => e.id === id) || {}).name || id || '';
  function clock(iso) {
    const date = new Date(iso || '');
    return Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString(LoroI18n.locale(), { hour: '2-digit', minute: '2-digit' });
  }
  /** C-63: «14:05», or «11/12 14:05» when it is not today. Pure but for the clock: the web test runs it. */
  function stamp(iso, now = new Date()) {
    const date = new Date(iso || '');
    if (Number.isNaN(date.getTime())) return '';
    const time = date.toLocaleTimeString(LoroI18n.locale(), { hour: '2-digit', minute: '2-digit' });
    if (date.toDateString() === now.toDateString()) return time;
    return `${String(date.getDate()).padStart(2, '0')}/${String(date.getMonth() + 1).padStart(2, '0')} ${time}`;
  }
  /** C-61: «In progress · 22 min», counted here from when it started (the server is not asked again). */
  function runningFor(iso, now = Date.now()) {
    const start = Date.parse(iso || '');
    const minutes = Number.isNaN(start) ? 0 : Math.max(0, Math.floor((now - start) / 60000));
    return minutes < 60 ? t(`In progress · ${minutes} min`) : t(`In progress · ${Math.floor(minutes / 60)} h ${minutes % 60} min`);
  }
  /** A span the ticker keeps up to date with «In progress · N min». */
  const sinceSpan = (task, cls = 'orch-live-row__meta') => `<span class="${cls}" data-since="${esc(task.started_at || task.created_at)}">${esc(runningFor(task.started_at || task.created_at))}</span>`;
  const OPEN = new Set(['running', 'waiting_answer']);
  const isOpen = (task) => OPEN.has(task?.state);
  /** The coloured name of who does a task; none while a queued task has no executor yet (74, FALLA 7b). */
  const whoTag = (who, lane) => (who ? `<span class="orch-live-who" style="--orch-live-lane:${laneColor(lane)}">${esc(disp(who))}</span>` : '');
  /** C-64: the «Stop» button of a task still working (rows, card). */
  const stopButton = (task, small = true) => (isOpen(task) && task.executor_id && !conversational() ? `<button type="button" class="${small ? 'orch-live-stop' : `${LoroDialog.ui.secondary} gap-1.5 text-error`}" data-stop-task="${esc(task.id)}" aria-label="${esc(t('Stop this task'))}" title="${esc(t('Stop this task'))}">${icon('stop_circle', small ? 'text-[16px]' : 'text-[16px] mr-1')}${small ? '' : esc(t('Stop'))}</button>` : '');
  function duration(seconds) {
    const s = Math.max(0, Math.round(Number(seconds) || 0));
    if (s < 60) return t(`${s} s`);
    const m = Math.round(s / 60);
    return m < 60 ? t(`${m} min`) : t(`${Math.floor(m / 60)} h ${m % 60} min`);
  }
  const tokens = (n) => new Intl.NumberFormat(LoroI18n.locale(), { notation: 'compact' }).format(Number(n) || 0);
  const participantsById = (data) => Object.fromEntries((data?.participants || []).map((p) => [p.id, p]));
  /** «Principal», an executor's id, «You» or «Loro»: who says something in the team conversation. */
  function who(id) {
    if (id === 'principal') return t('Principal');
    if (id === 'owner') return t('You');
    if (id === 'loro' || id === 'voxnode') return 'Loro'; // compat: «voxnode» in items saved before the rename
    if (id === 'team') return t('Team');
    return id || t('Executor');
  }
  const laneOf = (id, data) => participantsById(data)[id]?.lane ?? 0;
  const modelLine = (p) => [engineName(p.engine), LoroModels.current(p.model)].filter(Boolean).join(' · ');
  /**
   * Newest first by a time field (C-67: every list of the tab goes like the graph). The server sends its lists
   * oldest first and its times to the second, so the list is turned round before sorting: equal times stay newest
   * first. Pure.
   */
  const newestFirst = (list, field = 'at') => (list || []).slice().reverse()
    .sort((a, b) => (Date.parse(b?.[field] || '') || 0) - (Date.parse(a?.[field] || '') || 0));

  // ---------- C-67: what agents write, as Markdown, and cut with «Show more» when long ----------

  /** Markdown as the chat formats it (`formatSimpleMd` escapes the text first: no HTML of the agent gets through). */
  const markdown = (text) => (typeof formatSimpleMd === 'function' ? formatSimpleMd(String(text ?? '')) : `<p>${esc(text)}</p>`);
  /** A short text an agent wrote (a question, an option line), formatted, never cut. */
  const mdLine = (text, muted = false) => `<div class="orch-live-md${muted ? ' orch-live-md--muted' : ''}" data-no-i18n>${markdown(text)}</div>`;
  /**
   * A text an agent wrote, formatted. When it is taller than a few lines it is cut with a fade and «Show more»
   * opens it whole (`clipped`: the server sent only its start, the rest is read on opening). `key` keeps it open
   * across the live refreshes.
   */
  function longText(key, text, clipped = false) {
    const open = view.expanded.has(key);
    const shown = open && view.full[key] != null ? view.full[key] : text;
    return `<div class="orch-live-clip${open ? ' is-open' : ''}" data-clip="${esc(key)}"${clipped && view.full[key] == null ? ' data-clipped' : ''}>
      <div class="orch-live-md" data-no-i18n>${markdown(shown)}</div>
      <button type="button" class="orch-live-link btn btn-ghost btn-sm orch-live-clip__more" data-clip-toggle="${esc(key)}" aria-expanded="${open}" hidden>${icon(open ? 'expand_less' : 'expand_more', 'text-[15px]')}${esc(t(open ? 'Show less' : 'Show more'))}</button></div>`;
  }
  /** Shows «Show more» only where a text is really cut; texts inside a folded section are measured when it opens. */
  function markClips(root) {
    root?.querySelectorAll('.orch-live-clip').forEach((box) => {
      const body = box.firstElementChild;
      const button = box.querySelector('[data-clip-toggle]');
      if (!body || !button || !body.getClientRects().length) return;
      const open = box.classList.contains('is-open');
      const cut = !open && body.scrollHeight > body.clientHeight + 2;
      box.classList.toggle('is-cut', cut);
      button.hidden = !(open || cut || box.hasAttribute('data-clipped'));
    });
    if (root && typeof renderMermaidBlocks === 'function') renderMermaidBlocks(root);  // the chat's diagrams, too
  }

  // ---------- folding sections (the repository's side groups pattern: a header button, aria-expanded, hidden) ----------

  const FOLDS_KEY = 'loro_live_folds';
  const RECENT = 5;
  /** The owner's choices, `{key: open}` and `{"key:all": true}`; read again on every draw, so live refreshes keep them. */
  const folds = (() => {
    try {
      const saved = JSON.parse(localStorage.getItem(FOLDS_KEY) || '{}');
      return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {};
    } catch (_) { return {}; }
  })();
  function saveFolds() {
    try { localStorage.setItem(FOLDS_KEY, JSON.stringify(folds)); } catch (_) { /* private mode: it lasts this page */ }
  }
  /** How a section starts before the owner chooses: open, but «Closed» past 5 and the full instruction folded. Pure. */
  function foldDefault(key, count, limit = 5) {
    if (key === 'card-instruction' || key === 'free') return false;  // the free participants start folded
    return !(key === 'closed' && count > limit);
  }
  /** Whether a section shows: the owner's last choice, else its default. Pure. */
  function foldOpen(saved, key, count) {
    return Object.prototype.hasOwnProperty.call(saved || {}, key) ? Boolean(saved[key]) : foldDefault(key, count);
  }
  /** The newest `limit` of a long list (its tail, or its head when it goes newest first), or all of it. Pure. */
  function recent(items, all, newestFirst = false, limit = 5) {
    const list = items || [];
    if (all || list.length <= limit) return list;
    return newestFirst ? list.slice(0, limit) : list.slice(-limit);
  }
  /** A section that folds: «Closed · 29» with its arrow; the body stays in the page, hidden. */
  function fold(key, title, count, body, cls = '', note = '') {
    const open = foldOpen(folds, key, count ?? 0);
    const id = `orch-live-fold-${key}`;
    return `<section class="orch-live-fold ${cls}" data-fold="${esc(key)}">
      <button type="button" class="btn btn-ghost btn-sm orch-live-fold__head" data-fold-toggle="${esc(key)}" aria-expanded="${open}" aria-controls="${esc(id)}">
        ${icon('chevron_right', 'orch-live-fold__chev')}<span class="orch-live-fold__title">${esc(title)}</span>${count == null ? '' : `<span class="orch-live-fold__count">· ${esc(count)}</span>`}${note ? `<span class="orch-live-fold__count">· ${esc(note)}</span>` : ''}</button>
      <div class="orch-live-fold__body" id="${esc(id)}"${open ? '' : ' hidden'}>${body}</div></section>`;
  }
  /** A long list: its 5 newest and «Show all (N)», or all of it and «Show fewer»; `render` draws the rows. */
  function limited(key, items, render, { newestFirst = false, tasks = false } = {}) {
    const list = items || [];
    const all = Boolean(folds[`${key}:all`]);
    const more = list.length > RECENT
      ? `<button type="button" class="orch-live-link btn btn-ghost btn-sm orch-live-more" data-fold-all="${esc(key)}" aria-expanded="${all}">${icon(all ? 'unfold_less' : 'unfold_more', 'text-[15px]')}${esc(all ? t('Show fewer') : t(tasks ? `Show all tasks (${list.length})` : `Show all (${list.length})`))}</button>`
      : '';
    return more + render(recent(list, all, newestFirst));
  }

  // ---------- the graph (CAP-26) ----------

  /**
   * The rows of the map, newest first (C-63): a `fork` when a task leaves the principal, a `merge` when its report
   * comes back, and one `now` row per task still open. Each row says which lanes pass through it (`through`).
   * Pure: the web test runs it on its own.
   */
  function graphRows(tasks, laneOfExecutor, base) {
    const CLOSED = new Set(['done', 'done_with_problems', 'failed', 'stopped']);
    const MAX_EXTRA = 6;  // C-95: extra columns beyond the participants', for tasks of one executor open together
    const events = [];
    for (const task of tasks || []) {
      const lane = laneOfExecutor(task.executor_id);
      events.push({ kind: 'fork', task, lane, at: Date.parse(task.created_at) || 0, order: 0 });
      // A task closed without an end time (stopped, or never launched) closes at its last known time: its line must
      // not run on forever.
      const closedAt = task.ended_at || task.started_at || task.created_at;
      if (CLOSED.has(task.state)) events.push({ kind: 'merge', task, lane, at: Date.parse(closedAt) || 0, order: 1 });
    }
    events.sort((a, b) => a.at - b.at || a.order - b.order);
    // C-95: a task is drawn in its executor's own column when no open task uses it; otherwise in the first free extra
    // column from `firstExtra` on. Extra columns are shared by ALL executors: one frees when its task closes and the
    // next task that needs one reuses the first free. `lane` stays the colour; `col` is where it is drawn.
    const firstExtra = base != null ? base : Math.max(0, ...(tasks || []).map((task) => laneOfExecutor(task.executor_id))) + 1;
    const colOf = new Map();    // task id -> column
    const open = new Map();     // task id -> {lane, col}, while its line runs
    const rows = [];
    for (const ev of events) {
      if (ev.kind === 'merge') open.delete(ev.task.id);
      else {
        const used = new Set([...open.values()].map((o) => o.col));
        let col = ev.lane;
        if (used.has(col)) {
          col = firstExtra + MAX_EXTRA - 1;
          for (let c = firstExtra; c < firstExtra + MAX_EXTRA; c += 1) if (!used.has(c)) { col = c; break; }
        }
        colOf.set(ev.task.id, col);
      }
      const col = colOf.get(ev.task.id);
      rows.push({ kind: ev.kind, task: ev.task, lane: ev.lane, col,
        through: [...open.entries()].map(([id, o]) => ({ id, lane: o.lane, col: o.col })) });
      if (ev.kind === 'fork') open.set(ev.task.id, { lane: ev.lane, col });
    }
    // C-63: each task still open has its own row, on its lane, to open its card. The rows are flipped below, so a
    // later one sits higher: only the lines of the tasks whose row is above pass through this one.
    const still = (tasks || []).filter((task) => open.has(task.id) && !CLOSED.has(task.state));
    still.forEach((task, index) => {
      const lane = laneOfExecutor(task.executor_id);
      rows.push({ kind: 'now', task, lane, col: colOf.get(task.id),
        through: still.slice(index + 1).map((other) => ({ id: other.id, lane: laneOfExecutor(other.executor_id), col: colOf.get(other.id) })) });
    });
    return rows.reverse();  // C-63: newest first, like `git log`
  }

  /** C-95: how many columns the graph needs: the participants' lanes plus the extra ones. Pure. */
  function graphColumns(rows, participants) {
    let n = Math.max(1, participants);
    for (const row of rows || []) n = Math.max(n, row.col + 1, ...row.through.map((o) => o.col + 1));
    return n;
  }

  const ROW = 30;
  const LANE = 16;
  const laneX = (lane) => 10 + lane * LANE;

  function graphCell(row, lanes, data) {
    const width = laneX(Math.max(lanes, 1) - 1) + 10;
    const mid = ROW / 2;
    const x0 = laneX(0);
    const line = (x, y0, y1, color, dashed) => `<path d="M${x} ${y0}V${y1}" stroke="${color}"${dashed ? ' stroke-dasharray="3 3"' : ''}/>`;
    const curve = (xa, ya, xb, yb, color) => `<path d="M${xa} ${ya}C${xa} ${(ya + yb) / 2} ${xb} ${(ya + yb) / 2} ${xb} ${yb}" stroke="${color}"/>`;
    const dashedOf = (id) => (data.tasks || []).find((task) => task.id === id)?.state === 'queued';
    let paths = line(x0, 0, ROW, laneColor(0));
    paths += row.through.map((open) => line(laneX(open.col), 0, ROW, laneColor(open.lane), dashedOf(open.id))).join('');
    let dots = '';
    const x = laneX(row.col);
    if (row.kind === 'fork') {
      paths += curve(x0, mid, x, ROW, laneColor(row.lane));
      dots = `<circle cx="${x0}" cy="${mid}" r="3.5" fill="${laneColor(0)}"/>`;
    } else if (row.kind === 'merge') {
      paths += line(x, 0, mid, laneColor(row.lane)) + curve(x, mid, x0, ROW, laneColor(row.lane));
      dots = `<circle cx="${x}" cy="${mid}" r="5" fill="${stateColor(row.task.state)}"/>`;
    } else {
      paths += line(x, 0, mid, laneColor(row.lane), row.task.state === 'queued');
      dots = `<circle class="orch-live-pulse" cx="${x}" cy="${mid}" r="5" fill="rgb(var(--lo-surface))" stroke="${stateColor(row.task.state)}" stroke-width="2.5"/>`;
    }
    // Drawn oldest-to-newest downwards and flipped, as the rows go newest first (C-63).
    return `<svg class="orch-live-graph" width="${width}" viewBox="0 0 ${width} ${ROW}" preserveAspectRatio="none" aria-hidden="true">
      <g fill="none" stroke-width="2" stroke-linecap="round" transform="matrix(1 0 0 -1 0 ${ROW})">${paths}</g>${dots}</svg>`;
  }

  function graphLabel(row, data) {
    const task = row.task;
    // 74: a queued task may have no executor yet: no empty name before its title.
    const who = task.executor_id || engineName(task.engine);
    const name = whoTag(who, row.lane);
    if (row.kind === 'now') {  // C-61/C-63: what it does now and for how long
      const doing = task.state === 'running' ? task.now?.progress || task.now?.step || '' : taskStateWords(task);
      return `${name}<span class="orch-live-row__text"><span class="orch-live-row__title" data-no-i18n>${esc(task.title)}</span>${doing ? `<span class="orch-live-row__detail" data-no-i18n>${esc(doing)}</span>` : ''}</span>
        ${isOpen(task) ? sinceSpan(task) : ''}`;
    }
    if (row.kind === 'fork') {
      return `${name}<span class="orch-live-row__text" data-no-i18n>${esc(task.title)}</span><span class="orch-live-row__meta">${esc(stamp(task.created_at))}</span>`;
    }
    return `${name}<span class="orch-live-row__text">${esc(taskStateWords(task))}${task.report?.files?.length ? ` · ${esc(t(`${task.report.files.length} file(s)`))}` : ''}</span>
      <span class="orch-live-row__meta">${esc(duration(task.seconds))} · ${esc(stamp(task.ended_at))}</span>`;
  }

  function graph(data) {
    const people = data.participants || [];
    const base = Math.max(1, people.length, ...people.map((p) => (p.lane || 0) + 1));
    const rows = graphRows(data.tasks, (id) => laneOf(id, data), base);
    const lanes = graphColumns(rows, base);
    if (!rows.length) return `<p class="orch-live-empty">${esc(t('No tasks yet. When the principal delegates, each task shows here.'))}</p>`;
    // The diagram folds too (open by default): with many tasks it pushes everything else down.
    return fold('graph', t('Diagram'), (data.tasks || []).length, `<div class="orch-live-map">${data.tasks_total > (data.tasks || []).length ? `<p class="orch-live-muted px-2">${esc(t(`Last ${data.tasks.length} of ${data.tasks_total} tasks`))}</p>` : ''}
      <div class="orch-live-rows" role="list">${rows.map((row) => {
        const target = row.task.id;
        // C-63/C-64: every row opens its task; one still working also carries «Stop» (so it is not a <button>).
        return `<div class="orch-live-row${view.selected?.[1] === target ? ' is-selected' : ''}" role="button" tabindex="0" data-task="${esc(target)}">
          ${graphCell(row, lanes, data)}${graphLabel(row, data)}${row.kind === 'now' ? stopButton(row.task) : ''}</div>`;
      }).join('')}</div></div>`, 'orch-live-fold--top');
  }

  // ---------- participants, summary and home ----------

  // The card it came from, if any: «Back» returns there instead of closing the detail.
  function backButton() {
    const from = view.history?.at(-1);
    return `<button type="button" class="btn btn-ghost btn-sm orch-live-back" data-back${from ? ' data-back-to' : ''} aria-label="${esc(t('Back'))}">${icon('arrow_back')}</button>`;
  }

  function quotaBar(q) {
    if (!q) return '';
    const pct = q.percent;
    if (pct == null) return `<span class="orch-live-muted">${esc(t('No quota data'))}</span>`;
    const tone = pct >= 50 ? 'success' : pct >= 20 ? 'warning' : 'error';
    return `<span class="orch-live-quota" title="${esc([q.group, q.window].filter(Boolean).join(' · '))}">
      <span class="orch-quota-bar" aria-hidden="true"><span style="display:block;height:100%;width:${Math.max(0, Math.min(100, pct))}%;background:rgb(var(--lo-${tone}))"></span></span>${esc(`${pct}%`)}</span>`;
  }

  /** The short name of a participant, as the menu of executors shows it: «Principal», or its id (a subagent: its name). Pure. */
  const shortName = (p) => (p.role === 'principal' ? t('Principal') : disp(p.id));
  /** Free = an executor with nothing in hand (idle, no task). The principal always stays with those who work. Pure. */
  const isFree = (p) => p.role !== 'principal' && (p.state || 'idle') === 'idle' && !(p.task_ids?.length) && !p.task_id;
  /** Listed in «Team»: in the current profile or still on a task. An old server sends no flag: all are listed. Pure. */
  const isListed = (p) => p.listed !== false;
  /** Who works and who is free, in their order; those no longer in the team stay out (their lanes remain in the diagram). Pure. */
  const splitPeople = (people) => {
    const listed = (people || []).filter(isListed);
    return { busy: listed.filter((p) => !isFree(p)), free: listed.filter(isFree) };
  };

  /** A compact card: name, state and a thin quota bar; two per row, also on a phone. The model is in its tooltip. */
  function personCard(p, data) {
    const name = shortName(p);
    return `<button type="button" class="orch-live-person${view.selected?.[1] === p.id ? ' is-selected' : ''}" data-participant="${esc(p.id)}" title="${esc([name, modelLine(p)].filter(Boolean).join(' · '))}" style="--orch-live-lane:${laneColor(p.lane)}">
        <span class="orch-live-person__top"><span class="orch-live-person__dot" aria-hidden="true"></span>
        <span class="orch-live-person__name">${esc(name)}</span></span>
        ${pill(p.state, personStateWords(p, data))}${quotaBar(p.quota)}
      </button>`;
  }

  /** The participants: those at work in a two-column grid, and the free ones under a fold «Free · N» (closed at first, remembered). */
  function participantChips(data) {
    const { busy, free } = splitPeople(data.participants);
    return `<div class="orch-live-people-wrap">${busy.length ? `<div class="orch-live-people">${busy.map((p) => personCard(p, data)).join('')}</div>` : ''}
      ${free.length ? fold('free', t('Free'), free.length, `<div class="orch-live-people">${free.map((p) => personCard(p, data)).join('')}</div>`) : ''}</div>`;
  }

  function summary(data) {
    const s = data.summary || {};
    const items = [
      ['check_circle', 'success', t(`Completed: ${s.done || 0}`)],
      s.done_with_problems ? ['error', 'warning', t(`With problems: ${s.done_with_problems}`)] : null,
      s.failed ? ['cancel', 'error', t(`Failed: ${s.failed}`)] : null,
      ['progress_activity', 'primary', t(`In progress: ${s.running || 0}`)],
      ['schedule', 'on-surface-variant', t(`Pending: ${s.pending || 0}`)],
      s.rounds ? ['replay', 'on-surface-variant', t(`Round ${s.rounds}`)] : null,
      s.seconds ? ['timer', 'on-surface-variant', duration(s.seconds)] : null,
      s.tokens ? ['token', 'on-surface-variant', t(`${tokens(s.tokens)} tokens`)] : null,
    ].filter(Boolean);
    return `<div class="orch-live-summary">${items.map(([glyph, tone, text]) => `<span class="orch-live-chip" style="--orch-live-tone:var(--lo-${tone})">${icon(glyph)}${esc(text)}</span>`).join('')}</div>`;
  }

  // ---------- cost (71) ----------

  /** «≈12% of Claude quota (5 h)»: how much of an engine's counting window went down; always approximate. */
  function quotaWords(q) {
    const where = [q.group, q.window].filter(Boolean).join(' · ');
    const name = engineName(q.engine);
    return where ? t(`≈${q.percent}% of ${name} quota (${where})`) : t(`≈${q.percent}% of ${name} quota`);
  }
  const tokenWords = (part) => (part?.input_tokens || part?.output_tokens
    ? t(`${tokens(part.tokens)} tokens (in ${tokens(part.input_tokens)} · out ${tokens(part.output_tokens)})`)
    : t(`${tokens(part?.tokens)} tokens`));
  /** One line for a whole orchestration: its tokens, each executor's and the quota. Also used by «Activity». */
  function costLine(cost) {
    if (!cost) return '';
    const principal = cost.principal_tokens ?? cost.principal?.tokens ?? 0;
    return [
      t(`${tokens(cost.tokens)} tokens`),
      principal ? t(`Principal: ${tokens(principal)} tokens`) : '',
      ...(cost.executors || []).map((row) => t(`${row.id}: ${tokens(row.tokens)} tokens`)),
      ...(cost.quota || []).map(quotaWords),
    ].filter(Boolean).join(' · ');
  }
  const APPROXIMATE = 'Approximate: quota readings come in steps and include anything else the account did meanwhile.';

  function costBlock(data) {
    const cost = data.cost;
    if (!cost || (!cost.tokens && !(cost.quota || []).length)) return '';
    const budget = cost.budget || {};
    const people = [
      cost.principal?.tokens ? `<li><span class="orch-live-who" style="--orch-live-lane:${laneColor(0)}">${esc(t('Principal'))}</span><span class="orch-live-row__text">${esc(tokenWords(cost.principal))}</span></li>` : '',
      ...(cost.executors || []).map((row) => `<li><span class="orch-live-who" style="--orch-live-lane:${laneColor(laneOf(row.id, data))}">${esc(disp(row.id))}</span>
        <span class="orch-live-row__text">${esc([t(`${tokens(row.tokens)} tokens in ${row.tasks} task(s)`), ...(row.quota || []).map(quotaWords)].join(' · '))}</span></li>`),
      cost.other_tokens ? `<li><span class="orch-live-who">${esc(t('Final review'))}</span><span class="orch-live-row__text">${esc(t(`${tokens(cost.other_tokens)} tokens`))}</span></li>` : '',
    ].filter(Boolean).join('');
    const caps = [
      budget.task_cap_percent ? t(`Cap per task: ${budget.task_cap_percent}%`) : '',
      budget.orchestration_cap_percent ? t(`Cap per orchestration: ${budget.orchestration_cap_percent}%`) : '',
    ].filter(Boolean).join(' · ');
    const reached = (budget.reached || []).map((q) => `<p class="text-error">${esc(t(`Cap reached for ${engineName(q.engine)}: no new tasks go to it`))}</p>`).join('');
    return fold('cost', t('Cost'), null, `<div class="orch-live-cost">
      <p class="orch-live-line">${icon('token')}<span class="orch-live-row__text">${esc(tokenWords(cost))}</span></p>
      ${(cost.quota || []).length ? `<p class="orch-live-line">${icon('data_usage')}<span class="orch-live-row__text">${esc(cost.quota.map(quotaWords).join(' · '))}</span></p>
        <p class="orch-live-muted">${esc(t(APPROXIMATE))}</p>` : ''}
      ${people ? `<ul class="orch-live-cost__people">${people}</ul>` : ''}
      ${caps ? `<p class="orch-live-muted">${icon('savings')} ${esc(caps)}</p>` : ''}${reached}
    </div>`, 'orch-live-fold--top');
  }

  function taskCost(task) {
    const cost = task.cost;
    if (!cost || (!cost.tokens && !(cost.quota || []).length && !cost.stopped_by_budget)) return '';
    return `${cost.tokens ? `<p>${esc(tokenWords(cost))}</p>` : ''}
      ${(cost.quota || []).length ? `<p>${esc(cost.quota.map(quotaWords).join(' · '))}</p><p class="orch-live-muted">${esc(t(APPROXIMATE))}</p>` : ''}
      ${cost.stopped_by_budget ? `<p class="text-error">${esc(t('Stopped by the quota budget.'))}</p>` : ''}`;
  }

  function participantCost(p, data) {
    const cost = data.cost;
    if (!cost) return '';
    const part = p.role === 'principal' ? cost.principal : (cost.executors || []).find((row) => row.id === p.id);
    if (!part || (!part.tokens && !(part.quota || []).length)) return '';
    return `<p>${esc(tokenWords(part))}</p>${(part.quota || []).length ? `<p>${esc(part.quota.map(quotaWords).join(' · '))}</p><p class="orch-live-muted">${esc(t(APPROXIMATE))}</p>` : ''}`;
  }

  // ORQ-VISTA-2: how a task ended, in one word, for its row.
  const RESULTS = { done: 'Result: done', done_with_problems: 'Result: with problems', failed: 'Result: failed', stopped: 'Result: stopped',
    queued: 'Queued', waiting_quota: 'Waiting for quota' };  // 74: one waiting its turn has not started
  const resultWords = (state, task = {}) => (task.stopped_by_owner ? t('Result: stopped by you') : t(RESULTS[state] || 'Result: in progress'));
  /** «Done · 4 min · 3 file(s)»: what a task's row says under its title. */
  function taskFacts(task) {
    const files = task.report?.files?.length || 0;
    if (isOpen(task)) return [taskStateWords(task), task.now?.progress || task.now?.step || ''].filter(Boolean).join(' · ');
    return [resultWords(task.state, task), task.seconds ? duration(task.seconds) : '', files ? t(`${files} file(s)`) : '',
      conversational() && task.tool_count ? t('{} tools').replace('{}', task.tool_count) : '',
      conversational() && task.tokens ? t('{} tokens').replace('{}', tokens(task.tokens)) : ''].filter(Boolean).join(' · ');
  }

  function taskLine(task, data) {
    const lane = laneOf(task.executor_id, data);
    // 74: a task that still waits for others of its turn says for which ones.
    const when = task.state === 'queued' && task.after?.length ? esc(t(`Waits for: ${task.after.join(', ')}`))
      : isOpen(task) ? sinceSpan(task, '') : esc(task.ended_at ? stamp(task.ended_at) : stamp(task.started_at || task.created_at));
    return `<div role="button" tabindex="0" class="orch-live-task${view.selected?.[1] === task.id ? ' is-selected' : ''}" data-task="${esc(task.id)}">
      <span class="orch-live-task__dot" style="background:${stateColor(task.state)}" aria-hidden="true"></span>
      ${whoTag(task.executor_id, lane)}
      <span class="orch-live-task__body"><span class="orch-live-row__text" data-no-i18n>${esc(task.title)}</span>
        <span class="orch-live-task__facts" style="--orch-live-tone:var(--lo-${stateOf(task.state)[0]})" data-no-i18n>${esc(taskFacts(task))}</span></span>
      <span class="orch-live-row__meta">${when}</span>${stopButton(task)}</div>`;
  }

  const dayKey = (iso) => { const d = new Date(iso || ''); return Number.isNaN(d.getTime()) ? '' : d.toDateString(); };
  /** «Today», «Yesterday» or the date: the header of a day's tasks. */
  function dayLabel(iso, now = new Date()) {
    const key = dayKey(iso);
    if (!key) return '';
    if (key === now.toDateString()) return t('Today');
    const yesterday = new Date(now);
    yesterday.setDate(now.getDate() - 1);
    if (key === yesterday.toDateString()) return t('Yesterday');
    return new Date(iso).toLocaleDateString(LoroI18n.locale(), { weekday: 'long', day: 'numeric', month: 'long' });
  }
  /** Task rows in the order given, with a day header each time the day changes (ORQ-VISTA-2). */
  function taskLines(list, data) {
    let last = null;
    return list.map((task) => {
      const day = dayKey(task.created_at);
      const head = day !== last ? `<p class="orch-live-day">${esc(dayLabel(task.created_at))}</p>` : '';
      last = day;
      return head + taskLine(task, data);
    }).join('');
  }

  function home(data) {
    const byId = Object.fromEntries((data.tasks || []).map((task) => [task.id, task]));
    const place = new Map((data.tasks || []).map((task, i) => [task.id, i]));  // `tasks` go oldest first
    // Each group folds with its count; a long one shows its 5 newest and «Show all tasks (N)». C-67: all of them
    // newest first, like the graph (before, only «Closed»).
    const group = (key, title, ids, empty, extra = []) => {
      const list = (ids || []).map((id) => byId[id]).filter(Boolean).sort((a, b) => place.get(b.id) - place.get(a.id));
      const count = list.length + extra.length;
      const body = count ? limited(key, list, (shown) => taskLines(shown, data), { newestFirst: true, tasks: true }) + extra.join('')
        : `<p class="orch-live-muted">${esc(empty)}</p>`;
      return fold(key, title, count, body, 'orch-live-group');
    };
    const h = data.home || {};
    // 73: the tasks of the plan that waits for «Go ahead»; none of them has run.
    const planned = (h.plan?.items || []).map((item) => `<p class="orch-live-line" data-plan-item="${esc(item.n)}">${icon('checklist')}
      <span class="orch-live-who" style="--orch-live-lane:${laneColor(laneOf(item.executor_id, data))}">${esc(item.executor_id || '—')}</span>
      <span class="orch-live-row__text">${esc(item.title)}</span><span class="orch-live-row__meta">${esc(t(`Step ${item.step}`))}${item.after?.length ? ` · ${esc(t(`Waits for: ${item.after.join(', ')}`))}` : ''}</span></p>`);
    const scheduled = (h.scheduled || []).length ? fold('scheduled', t('Scheduled'), h.scheduled.length, h.scheduled.map((task) => `
      <p class="orch-live-line">${icon('event_repeat')}<span class="orch-live-row__text">${esc(task.prompt)}</span><span class="orch-live-row__meta">${esc(stamp(task.next_run))}</span></p>`).join(''), 'orch-live-group') : '';
    return `<div class="orch-live-home">${group('running', t('In progress'), h.running, t('Nothing running.'))}${group('planned', t('Planned'), h.planned, t('Nothing waiting.'), planned)}${group('closed', t('Closed'), h.closed, t('Nothing closed yet.'))}${scheduled}</div>`;
  }

  // ---------- the team conversation ----------

  const KIND_ICONS = {
    owner: 'person', principal: 'smart_toy', question: 'help', instruction: 'assignment', report: 'assignment_turned_in',
    failure: 'report', review: 'rate_review', not_launched: 'block', note: 'sticky_note_2', warning: 'warning',
    substitution: 'swap_horiz', error: 'error', notice: 'info',
    // CAP-13: what the team says to each other
    board_note: 'sticky_note_2', team_question: 'contact_support', team_answer: 'reply', team_message: 'chat',
    owner_card: 'front_hand', owner_answer: 'person', decision: 'gavel', decision_closed: 'task_alt', team_notice: 'info',
  };
  // CAP-13: Loro's own team lines carry a code, worded here.
  const TEAM_NOTICES = {
    timeout: 'No answer in time: it chooses the most prudent option',
    owner_timeout: 'No answer from you in time: that part stopped',
    owner_dismissed: 'You left it for later: that part stopped',
    board_closed: 'The team board closed for this round',
  };
  const DECISION_STATES = { pending_review: ['warning', 'Pending review', 'pending'], closed: ['success', 'Reviewed', 'task_alt'] };
  function decisionPill(status) {
    const [tone, words, glyph] = DECISION_STATES[status] || DECISION_STATES.pending_review;
    return `<span class="orch-live-state" style="--orch-live-tone:var(--lo-${tone})">${icon(glyph)}${esc(t(words))}</span>`;
  }
  /** The tags of a team line: it reached you as a card, it was heard while working, a decision's state. */
  function sayTags(m) {
    const tags = [];
    if (m.to_owner) tags.push(`<span class="orch-live-muted">${icon('front_hand', 'text-[14px]')} ${esc(t('Card for you'))}</span>`);
    if (m.delivered === 'injected') tags.push(`<span class="orch-live-muted">${esc(t('Heard while working'))}</span>`);
    if (m.kind === 'decision') tags.push(decisionPill(m.status));
    return tags.length ? `<p class="orch-live-say__tags">${tags.join(' ')}</p>` : '';
  }
  function sayText(m) {
    if (m.kind === 'team_notice') return `<p class="orch-live-say__text">${esc(t(TEAM_NOTICES[m.detail] || 'Team notice'))}</p>`;
    if (m.kind === 'decision') {
      return `<p class="orch-live-say__text" data-no-i18n>${esc(m.question)} → ${esc(m.text || t('(not stated)'))}</p>${(m.files || []).length ? `<p class="orch-live-muted" data-no-i18n>${esc(m.files.join(', '))}</p>` : ''}`;
    }
    if (m.kind === 'decision_closed' && !m.text) return `<p class="orch-live-say__text">${esc(t('Decision reviewed'))}</p>`;
    // C-67: as Markdown; the server already ends a clipped text with «…», «Show more» reads it whole.
    return longText(m.seq != null ? `msg:${m.seq}` : `note:${m.task_id || ''}:${m.at || ''}`, m.text, Boolean(m.truncated && m.seq != null));
  }
  /** The team conversation, or only what `only` says and hears (newest first, C-67). */
  const messageList = (data, only = '') => newestFirst((data.messages || []).filter((m) => !only || m.from === only || m.to === only
    || (only !== 'principal' && (data.tasks || []).some((task) => task.id === m.task_id && task.executor_id === only))));
  /** The conversation as a section that folds, with its 5 newest lines and «Show all (N)». */
  function messages(data, only = '', key = 'talk', title = t('Team conversation'), cls = 'orch-live-fold--top') {
    const list = messageList(data, only);
    const body = list.length ? limited(key, list, (shown) => talk(shown, data), { newestFirst: true }) : `<p class="orch-live-muted">${esc(t('Nothing said yet.'))}</p>`;
    return fold(key, title, list.length, body, cls);
  }
  function talk(list, data) {
    return `<ol class="orch-live-talk">${list.map((m) => `
      <li class="orch-live-say orch-live-say--${esc(m.kind)}">
        <div class="orch-live-say__head">${icon(KIND_ICONS[m.kind] || 'chat')}
          <span class="orch-live-say__who">${esc(who(m.from))} → ${esc(who(m.to))}</span>
          ${m.task_id && (data.tasks || []).some((task) => task.id === m.task_id) ? `<button type="button" class="orch-live-link btn btn-ghost btn-sm" data-task="${esc(m.task_id)}">${esc(t('View task'))}</button>` : ''}
          <span class="orch-live-row__meta">${esc(stamp(m.at))}</span></div>
        ${sayText(m)}${sayTags(m)}
        ${(m.options || []).length ? `<p class="orch-live-muted" data-no-i18n>${esc(m.options.join(' / '))}</p>` : ''}
        ${(m.questions || []).map((q) => mdLine(`${q.question}${(q.options || []).length ? ` — ${q.options.join(' / ')}` : ''}`, true)).join('')}
      </li>`).join('')}</ol>`;
  }

  // ---------- CAP-13: what waits for the owner and the decisions to review ----------

  function decisionRow(d, data) {
    const linked = d.task_id && (data.tasks || []).some((task) => task.id === d.task_id);
    return `<div class="orch-live-qa">
      ${mdLine(d.question)}
      <p>${esc(t('Chosen:'))} <span data-no-i18n>${esc(d.chosen || t('(not stated)'))}</span></p>
      ${(d.files || []).length ? `<p class="orch-live-muted" data-no-i18n>${esc(d.files.join(', '))}</p>` : ''}
      ${d.note ? `<p class="orch-live-muted">${esc(t('Review:'))} <span data-no-i18n>${esc(d.note)}</span></p>` : ''}
      <p class="orch-live-say__tags">${decisionPill(d.status)} <span class="orch-live-muted">${esc(d.executor_id)} · ${esc(stamp(d.at))}</span>
        ${linked ? `<button type="button" class="orch-live-link btn btn-ghost btn-sm" data-task="${esc(d.task_id)}">${esc(t('View task'))}</button>` : ''}</p>
    </div>`;
  }

  function ownerCard(q) {
    return `<div class="orch-live-qa">
      ${mdLine(q.question)}
      ${(q.options || []).length ? `<p class="orch-live-muted" data-no-i18n>${esc(q.options.join(' / '))}</p>` : ''}
      <p class="orch-live-muted">${esc(q.executor_id)} · ${esc(stamp(q.at))}${q.stopped ? ` · ${esc(t('That part stopped until you answer'))}` : ''}</p>
      <div class="orch-live-actions"><button type="button" class="${LoroDialog.ui.primary} gap-1.5" data-team-answer="${esc(q.id)}">${icon('reply', 'text-[16px] mr-1')}${esc(t('Reply'))}</button></div>
    </div>`;
  }

  /** The team block of the main view: cards that wait for the owner and the decisions taken without an answer. */
  function teamBlock(data) {
    const team = data.team || {};
    const cards = newestFirst(team.owner_questions);
    const decisions = newestFirst(team.decisions);  // newest first
    return (cards.length ? fold('owner', t('The team asks you'), cards.length, cards.map(ownerCard).join(''), 'orch-live-fold--top') : '')
      + (decisions.length ? fold('decisions', t('Decisions without an answer'), decisions.length,
        limited('decisions', decisions, (shown) => shown.map((d) => decisionRow(d, data)).join(''), { newestFirst: true }), 'orch-live-fold--top',
        team.pending_review ? t(`${team.pending_review} pending review`) : '') : '');
  }

  function taskTeam(task, data) {
    const team = task.team;
    if (!team || !(team.questions || team.writes || team.notes || (team.decisions || []).length)) return '';
    const limits = data.team?.limits || {};
    const counts = [t(`Questions: ${team.questions}/${limits.questions ?? 5}`), t(`Messages from the principal: ${team.writes}/${limits.writes ?? 5}`),
      t(`Board notes: ${team.notes}/${limits.notes ?? 5}`)].map(esc).join(' · ');
    return `<p class="orch-live-muted">${counts}</p>${newestFirst(team.decisions).map((d) => decisionRow(d, data)).join('')}`;
  }

  /**
   * CAP-13: the owner answers a question of the team that reached them as a card: one of its options or their own
   * words. Also used by «Waiting for you». True when the answer was sent.
   */
  async function answerTeamQuestion(orchestrationId, question) {
    const own = '__own__';
    let answer = null;
    if ((question.options || []).length) {
      const picked = await LoroDialog.choose({
        title: t('The team asks you'), message: question.question,
        options: [...question.options.map((o, i) => ({ value: o, label: o, primary: i === 0 })), { value: own, label: t('Write my answer') }],
      });
      if (!picked) return false;
      if (picked !== own) answer = picked;
    }
    if (answer === null) answer = await LoroDialog.ask({ title: t('The team asks you'), label: question.question, placeholder: t('Your answer'), ok: t('Send') });
    if (!answer) return false;
    try {
      const response = await apiFetch(`/orchestrations/${encodeURIComponent(orchestrationId)}/team/questions/${encodeURIComponent(question.id || question.question_id)}/answer`,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answer }) });
      if (response.status === 409) {  // C-77: it ended already; the caller drops its row
        LoroToast.show({ icon: 'info', message: t('This task already ended.') });
        return 'ended';
      }
      if (!response.ok) {
        const why = (await response.json().catch(() => ({}))).detail;
        LoroToast.show({ icon: 'error', message: typeof why === 'string' && why ? why : t('Could not send the answer.') });
        return false;
      }
    } catch (_) {
      LoroToast.show({ icon: 'error', message: t('Could not send the answer.') });
      return false;
    }
    LoroToast.show({ icon: 'check', message: t('Answer sent to the team.') });
    return true;
  }

  // ---------- cards (CAP-9) ----------

  /** A titled part of a card; with a `key` it folds (and remembers it), with a `count` its header says how many. */
  function section(title, body, key = '', count = null) {
    if (!body) return '';
    return key ? fold(key, title, count, body, 'orch-live-card__section')
      : `<section class="orch-live-card__section"><h4>${esc(title)}</h4>${body}</section>`;
  }
  const TIMELINE = {
    created: ['add_circle', 'Delegated'], started: ['play_circle', 'Started work'], attempt_failed: ['report', 'Attempt failed'],
    finished: ['flag', 'Delivered'], applied: ['done_all', 'Changes applied'], patch_kept: ['inventory_2', 'Changes kept in a patch'],
    commits: ['commit', 'Commits linked'], scope_warning: ['warning', 'Touched outside its scope'],
    stopped_by_owner: ['stop_circle', 'Stopped by you'],  // C-64: the owner's reason as detail
  };
  function timeline(task) {  // C-67: newest first
    return `<ol class="orch-live-timeline">${(task.timeline || []).slice().reverse().map((e) => {
      const [glyph, words] = TIMELINE[e.kind] || ['circle', e.kind];
      const detail = e.kind === 'finished' ? t(stateOf({ not_done: 'failed' }[e.detail] || e.detail)[1])
        : e.kind === 'applied' ? t(`${e.detail} file(s)`) : e.detail || '';
      return `<li>${icon(glyph)}<span>${esc(t(words))}${detail ? ` · <span data-no-i18n>${esc(detail)}</span>` : ''}</span><span class="orch-live-row__meta">${esc(stamp(e.at))}</span></li>`;
    }).join('')}</ol>`;
  }

  // ---------- C-61/C-65: what an executor says and does ----------

  /** A path as its file name (the whole path stays in its tooltip and in «Activity»). */
  const fileName = (detail) => (/^\S*\/\S+$/.test(detail || '') ? String(detail).replace(/\/+$/, '').split('/').pop() : detail || '');
  /** One action: a tool with its file or command (and whether it ended), or what it said. */
  function actionItem(a, short = false) {
    if (a.kind === 'text') return `<li class="orch-live-act orch-live-act--text">${icon('chat_bubble', 'text-[15px]')}${longText(a.key || '', a.text)}</li>`;
    const mark = a.state === 'running' ? icon('progress_activity', 'animate-spin text-[14px] text-primary')
      : a.state === 'failed' ? icon('cancel', 'text-[14px] text-error') : icon('check_circle', 'text-[14px] text-success');
    const detail = short ? fileName(a.detail) : a.detail;
    return `<li class="orch-live-act">${icon(a.icon || 'bolt', 'text-[15px]')}<span class="orch-live-act__what"><span>${esc(a.label)}</span>${detail ? ` <code data-no-i18n title="${esc(a.detail)}">${esc(detail)}</code>` : ''}</span>${mark}</li>`;
  }
  const actionList = (items, short = false) => `<ol class="orch-live-acts">${items.map((a) => actionItem(a, short)).join('')}</ol>`;

  /** «Right now» of a task at work: its real step and, under it, its last actions (newest first). */
  function taskNow(task) {
    const now = task.now;
    if (!now) return '';
    const head = [now.waiting ? t('Waiting for your permission') : '', now.stalled ? t('No recent sign') : '', now.progress, now.step]
      .filter(Boolean).map((part) => `<span data-no-i18n>${esc(part)}</span>`).join(' · ');
    return `${head ? `<p class="orch-live-now">${head}</p>` : ''}${(now.recent || []).length ? actionList(now.recent, true) : ''}`;
  }

  /** A finished conversation of the executor (`GET …/delegations/{id}`), as actions and texts. */
  function transcriptItems(detail) {
    const items = [];
    for (const m of detail.messages || []) {
      if (m.role === 'user') continue;  // Loro's task to it is already in «Full instruction»
      for (const step of m.steps || []) {
        if (step.tool_name) items.push({ kind: 'tool', label: step.label || step.tool_name, icon: step.icon, detail: step.detail || '', state: String(step.step_state || 'DONE').toUpperCase() === 'FAILED' ? 'failed' : 'done' });
      }
      if (m.text) items.push({ kind: 'text', text: m.text, key: `said:${items.length}` });
    }
    return items;
  }

  /** C-65: «Activity» of the card: live while it works (also in the background); its conversation once it ended. */
  function taskActivity(task) {
    if (conversational()) return subagentActivity(task);
    const full = `<div class="orch-live-actions"><button type="button" class="${LoroDialog.ui.secondary} gap-1.5" data-full-activity="${esc(task.id)}">${icon('open_in_full', 'text-[16px] mr-1')}${esc(t('View full screen'))}</button></div>`;
    if (isOpen(task)) {  // oldest first from the server; C-67: shown newest first, each text keeps its key
      const items = (task.now?.activity || []).map((a, i) => ({ ...a, key: `act:${task.id}:${i}` }));
      return (items.length ? actionList(items.reverse()) : `<p class="orch-live-muted">${esc(t('Nothing yet: it has just started.'))}</p>`) + full;
    }
    if (!task.executor_id || task.state === 'queued') return '';
    const loaded = view.activity[task.id];
    if (!loaded) { loadActivity(task.id); return LoroLoading.block(); }
    if (loaded.error) return `<p class="orch-live-muted">${esc(t('Could not load its conversation.'))} ${esc(loaded.error)}</p>`;
    const items = transcriptItems(loaded).map((a) => ({ ...a, key: `${task.id}:${a.key || ''}` })).reverse();  // C-67
    return (items.length ? actionList(items) : `<p class="orch-live-muted">${esc(t('Its conversation is not available.'))}</p>`) + full;
  }

  /** SUB-WEB: a subagent's actions: live while it works (from the view), read once from the server when it ended. */
  function subagentActivity(task) {
    if (isOpen(task)) {
      const live = (task.now?.activity || []).slice().reverse();
      return live.length ? actionList(live) : `<p class="orch-live-muted">${esc(t('Nothing yet: it has just started.'))}</p>`;
    }
    const loaded = view.activity[task.id];
    if (!loaded) { loadActivity(task.id); return LoroLoading.block(); }
    if (loaded.error) return `<p class="orch-live-muted">${esc(t('Could not load its activity.'))} ${esc(loaded.error)}</p>`;
    const items = (loaded.activity || []).slice().reverse();  // oldest first from the server; newest first here
    return items.length ? actionList(items) : `<p class="orch-live-muted">${esc(t('Its activity was not recorded.'))}</p>`;
  }

  /** The address of one task's activity: an orchestration's delegation, or a conversation's subagent. */
  function activityUrl(id, taskId) {
    return conversational()
      ? `/conversations/${encodeURIComponent(id)}/team/tasks/${encodeURIComponent(taskId)}/activity?engine=${encodeURIComponent(activeEngine)}`
      : `/orchestrations/${encodeURIComponent(id)}/delegations/${encodeURIComponent(taskId)}`;
  }

  /** Reads a finished task's conversation once per card (it no longer changes). */
  async function loadActivity(taskId) {
    if (view.activityRequest[taskId]) return;
    view.activityRequest[taskId] = true;
    const id = view.id;
    try {
      const response = await apiFetch(activityUrl(id, taskId), { cache: 'no-store' });
      const body = await response.json().catch(() => ({}));
      view.activity[taskId] = response.ok ? body : { error: typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}` };
    } catch (error) {
      view.activity[taskId] = { error: error.message };
    }
    if (id === view.id && view.selected?.[1] === taskId) drawDetail();
  }

  /**
   * C-64: stop ONE task still working, with an optional reason the principal gets («The owner stopped this task:
   * …»). Only that executor stops; what it did is kept as a patch. Also used by the chat's task card.
   */
  async function stopTask(orchestrationId, task) {
    const reason = await LoroDialog.ask({
      title: t('Stop this task?'),
      label: t(`${task.executor_id || t('The executor')} stops «${task.title || ''}». What it did so far is kept as a patch, not applied. Why? The principal gets it and decides what to do instead (optional).`),
      placeholder: t('Reason (optional)'), ok: t('Stop'), allowEmpty: true,
    });
    if (reason === null) return false;
    try {
      const response = await apiFetch(`/orchestrations/${encodeURIComponent(orchestrationId)}/delegations/${encodeURIComponent(task.id)}/stop`,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reason: reason.trim() }) });
      if (!response.ok) {
        const why = (await response.json().catch(() => ({}))).detail;
        LoroToast.show({ icon: 'error', message: typeof why === 'string' && why ? why : t('Could not stop the task. Try again.') });
        return false;
      }
    } catch (_) {
      LoroToast.show({ icon: 'error', message: t('Could not stop the task. Try again.') });
      return false;
    }
    LoroToast.show({ icon: 'stop_circle', message: t('Task stopped. The principal will decide what to do.') });
    return true;
  }

  function taskCard(task, data) {
    const lane = laneOf(task.executor_id, data);
    const report = task.report;
    const files = report?.files?.length ? `<ul class="orch-live-files">${report.files.map((f) => `<li data-no-i18n>${esc(f)}</li>`).join('')}</ul>` : '';
    const outcome = report ? [
      // C-67: «applied» with no file changed is not news (its text already says «No file changes»).
      report.applied && report.files?.length ? t('Changes applied to the project.') : report.patch ? t('Changes kept in a patch.') : '',
      report.commits ? t(`${report.commits} commit(s) linked.`) : '',
      report.conflicts?.length ? t(`${report.conflicts.length} file(s) in conflict.`) : '',
      // A parallel report already ends with «Changes applied to the project.»: say it once (Observación 3).
    ].filter((line) => line && !String(report.text || '').includes(line)).join(' ') : '';
    const stopped = task.stopped_by_owner ? section(t('Stopped by you'), `<p>${task.stop_reason ? `${esc(t('Reason:'))} <span data-no-i18n>${esc(task.stop_reason)}</span>` : esc(t('Without a reason: the principal asks you.'))}</p>`) : '';
    return `<header class="orch-live-card__head">
        ${backButton()}
        <div class="min-w-0 flex-1"><h3 data-no-i18n>${esc(task.title)}</h3>
          <p class="orch-live-muted">${whoTag(task.executor_id, lane)} ${esc(modelLine(task))}${task.round ? ` · ${esc(t(`Round ${task.round}`))}` : ''}${task.area ? ` · <span data-no-i18n>${esc(task.area)}</span>` : ''}</p>
          ${isOpen(task) ? `<p class="orch-live-muted">${sinceSpan(task, '')}</p>` : ''}
          ${task.after?.length ? `<p class="orch-live-muted">${icon('hourglass_top')} ${esc(t(`Waits for: ${task.after.join(', ')}`))}</p>` : ''}</div>
        ${pill(task.state, taskStateWords(task))}</header>
      ${isOpen(task) && !conversational() ? `<div class="orch-live-actions">${stopButton(task, false)}</div>` : ''}
      ${section(t('Doing now'), taskNow(task), 'card-now')}
      ${stopped}
      ${task.state === 'waiting_quota' && task.reset_at ? section(t('Waiting for quota'), `<p>${esc(t(`Back at ${clock(task.reset_at)}`))}</p>`) : ''}
      ${conversational() ? '' : section(t('Done means'), task.verification || task.constraints ? `${task.verification ? `<p>${esc(t('Check:'))} <code data-no-i18n>${esc(task.verification)}</code></p>` : ''}${task.constraints ? `<p>${esc(t('Do not touch:'))} <span data-no-i18n>${esc(task.constraints)}</span></p>` : ''}` : `<p class="orch-live-muted">${esc(t('No check was asked for this task.'))}</p>`)}
      ${section(t('Activity'), taskActivity(task), 'card-activity')}
      ${section(t('Report'), report ? `${longText(`report:${task.id}`, report.text, Boolean(report.truncated))}${conversational() && report.truncated ? `<p class="orch-live-muted">${esc(t('The report was cut short.'))}</p>` : ''}${outcome ? `<p class="orch-live-muted">${esc(outcome)}</p>` : ''}${files}` : '', 'card-report')}
      ${section(t('Cost'), taskCost(task))}
      ${section(t('Team'), taskTeam(task, data), 'card-team')}
      ${section(t('Team board notes'), (task.notes || []).length ? `<ul class="orch-live-notes">${newestFirst(task.notes).map((n) => `<li>${longText(`bnote:${task.id}:${n.at}`, n.text)}<span class="orch-live-row__meta">${esc(stamp(n.at))}</span></li>`).join('')}</ul>` : '', 'card-notes', (task.notes || []).length)}
      ${section(t('Timeline'), timeline(task), 'card-timeline', (task.timeline || []).length)}
      ${conversational() ? '' : section(t('Full instruction'), longText(`instr:${task.id}`, task.instruction), 'card-instruction')}`;
  }

  function participantCard(p, data) {
    const mine = (data.tasks || []).filter((task) => task.executor_id === p.id);
    // C-63: every task it works on now, each one opening its card.
    const working = (p.task_ids || (p.task_id ? [p.task_id] : [])).map((id) => mine.find((task) => task.id === id)).filter(Boolean);
    const q = p.quota;
    const quota = q ? `<p>${quotaBar(q)} <span class="orch-live-muted">${esc([q.group, q.window].filter(Boolean).join(' · '))}</span></p>
      ${q.below_reserve ? `<p class="text-error">${esc(t(`Below its reserve (${q.reserve}%)`))}${q.falls_to ? ` · ${esc(t(`Its work goes to ${q.falls_to}`))}` : ''}</p>` : ''}` : '';
    const doing = p.role === 'principal' ? (p.step ? `<p data-no-i18n>${esc(p.step)}</p>` : '')
      : working.map((task) => taskLine(task, data)).join('');
    const questions = p.role === 'principal' ? newestFirst(data.questions) : [];  // C-67: newest first
    const asked = questions.length ? limited('p-qa', questions, (shown) => shown.map((item) => `<div class="orch-live-qa">
        ${item.questions.map((question, i) => longText(`qa:${item.seq}:${i}`, question.question)).join('')}
        ${item.answer ? `<p class="orch-live-muted">${esc(t('Answer:'))}</p>${longText(`qa:${item.seq}:answer`, item.answer.text)}`
    : `<p class="orch-live-muted">${esc(t('Not answered yet'))}</p>`}</div>`).join(''), { newestFirst: true }) : '';
    return `<header class="orch-live-card__head">
        ${backButton()}
        <div class="min-w-0 flex-1"><h3><span class="orch-live-who" style="--orch-live-lane:${laneColor(p.lane)}">${esc(p.role === 'principal' ? t('Principal') : disp(p.id))}</span></h3>
          <p class="orch-live-muted">${esc(modelLine(p))}${p.removed ? ` · ${esc(t('No longer in the profile'))}` : ''}</p></div>
        ${pill(p.state, personStateWords(p, data))}</header>
      ${section(t('Quota'), quota)}
      ${section(t('Cost'), participantCost(p, data))}
      ${p.state === 'waiting_quota' && p.reset_at ? section(t('Waiting for quota'), `<p>${esc(t(`Back at ${clock(p.reset_at)}`))}</p>`) : ''}
      ${section(t('Doing now'), doing, 'card-now')}
      ${section(t('Questions and answers'), asked, 'p-qa', questions.length)}
      ${p.role === 'executor' ? section(t('Its tasks'), mine.length ? limited('p-tasks', newestFirst(mine, 'created_at'), (shown) => taskLines(shown, data), { newestFirst: true, tasks: true })
        : `<p class="orch-live-muted">${esc(t('No tasks yet.'))}</p>`, 'p-tasks', mine.length) : ''}
      ${conversational() ? '' : messages(data, p.id, 'p-says', t('What it says and hears'), 'orch-live-card__section')}`;
  }

  // ---------- the tab ----------

  function shell() {
    view.pane.innerHTML = `<div class="orch-live">
      <div class="orch-live-body">
        <section class="orch-live-main" aria-label="${esc(t(conversational() ? 'Team' : 'Worktree'))}"></section>
        <section class="orch-live-detail" aria-label="${esc(t('Detail'))}"></section>
      </div></div>`;
    const body = view.pane.querySelector('.orch-live-body');
    LoroSplit.attach(body, { name: 'orch-live-detail', label: t('Width of the detail'), min: 280, minRest: 340, edge: 'end', target: '.orch-live-detail' });
    view.pane.querySelector('.orch-live').addEventListener('click', onClick);
    view.pane.querySelector('.orch-live').addEventListener('keydown', (event) => {  // rows that are not <button>
      if ((event.key === 'Enter' || event.key === ' ') && event.target.matches?.('[role="button"][data-task]')) {
        event.preventDefault();
        onClick(event);
      }
    });
    new ResizeObserver(() => {
      const wide = view.pane.offsetWidth >= 760;
      if (wide !== view.wide) { view.wide = wide; view.pane.querySelector('.orch-live')?.classList.toggle('orch-live--wide', wide); }
      markClips(view.pane);  // another width wraps the texts again
    }).observe(view.pane);
  }

  function drawMain() {
    const main = view.pane?.querySelector('.orch-live-main');
    if (!main) return;
    const data = view.data;
    if (!data) { main.innerHTML = LoroLoading.block(); return; }
    const top = main.scrollTop;
    const working = { running: t(conversational() ? 'The agent is working' : 'The principal is working'), background: t('Working in the background'),
      waiting_answer: t('Waiting for your answer'), idle: t('Nothing working now') }[data.state] || '';
    main.innerHTML = `
      <div class="orch-live-top">
        <p class="orch-live-title"><span class="orch-live-state-dot${data.state === 'running' || data.state === 'background' ? ' orch-live-pulse' : ''}" style="--orch-live-tone:var(--lo-${data.state === 'idle' ? 'outline' : data.state === 'waiting_answer' ? 'warning' : 'primary'})" aria-hidden="true"></span>${esc(working)}</p>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-refresh aria-label="${esc(t('Refresh'))}" title="${esc(t('Refresh'))}">${icon('refresh')}</button>
        ${conversational() ? '' : `<button type="button" class="btn btn-ghost btn-sm btn-square" data-export="html" aria-label="${esc(t('Export report'))}" title="${esc(t('Export report'))}">${icon('download')}</button>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-export="svg" aria-label="${esc(t('Download diagram (SVG)'))}" title="${esc(t('Download diagram (SVG)'))}">${icon('account_tree')}</button>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-settings aria-label="${esc(t('Set up orchestrator'))}" title="${esc(t('Set up orchestrator'))}">${icon('tune')}</button>`}
      </div>
      ${modeTabs()}${conversational() ? '' : suggestionsNote()}
      ${view.mode === 'history' ? history(data) : currentRun(data)}`;
    main.scrollTop = top;
    markClips(main);
    if (!conversational()) setBadge(data);
  }

  /** Everything the orchestration did, as the tab always showed it. */
  function history(data) {
    return `${participantChips(data)}
      ${graph(data)}
      ${summary(data)}
      ${costBlock(data)}
      <h3 class="orch-live-h">${esc(t('Delegated tasks'))}</h3>
      ${home(data)}
      ${conversational() ? '' : teamBlock(data) + messages(data)}`;
  }

  // ---------- ORQ-VISTA-2: the current run ----------

  function modeTabs() {
    const ui = LoroDialog.ui;
    return `<div class="${ui.segments} grid-cols-2 orch-live-modes" role="tablist">${[['run', 'Current run'], ['history', 'History']].map(([id, words]) => `
      <button type="button" role="tab" aria-selected="${view.mode === id}" data-mode="${id}" class="${ui.segment(view.mode === id)}">${esc(t(words))}</button>`).join('')}</div>`;
  }

  /**
   * The run «Current run» shows: the chosen one if it still runs, else the newest running one, else the last one.
   * Pure: the web test runs it on its own.
   */
  function pickRun(runs, current, chosen) {
    const list = runs || [];
    const running = (current || []).filter((id) => list.some((r) => r.id === id));
    if (running.includes(chosen)) return list.find((r) => r.id === chosen);
    if (running.length) return list.find((r) => r.id === Math.max(...running));
    return list[list.length - 1] || null;
  }

  /** The live view cut to one run: its tasks, participants, messages, cost and what waits in it. Pure. */
  function runView(data, run) {
    const ids = new Set(run.tasks || []);
    const tasks = (data.tasks || []).filter((task) => ids.has(task.id));
    const people = new Set(run.participants || []);
    const counts = {};
    for (const task of tasks) counts[task.state] = (counts[task.state] || 0) + 1;
    const team = data.team || {};
    const decisions = (team.decisions || []).filter((d) => ids.has(d.task_id));
    return {
      ...data,
      tasks, tasks_total: tasks.length,
      participants: (data.participants || []).filter((p) => people.has(p.id)),
      messages: (data.messages || []).filter((m) => m.run === run.id),
      cost: run.cost || null,
      summary: {
        done: counts.done || 0, done_with_problems: counts.done_with_problems || 0, failed: counts.failed || 0,
        running: (counts.running || 0) + (counts.waiting_answer || 0), pending: (counts.queued || 0) + (counts.waiting_quota || 0),
        rounds: Math.max(0, ...tasks.map((task) => task.round || 0)), seconds: run.seconds, tokens: run.cost?.tokens || 0,
      },
      home: {
        running: tasks.filter((task) => ['running', 'waiting_answer'].includes(task.state)).map((task) => task.id),
        planned: tasks.filter((task) => ['queued', 'waiting_quota'].includes(task.state)).map((task) => task.id),
        closed: tasks.filter((task) => ['done', 'done_with_problems', 'failed', 'stopped'].includes(task.state)).reverse().map((task) => task.id),
        // 73: a plan waiting for «Go ahead» belongs to the newest run, whose principal turn already ended.
        scheduled: [], plan: run.state === 'running' || run.id === Math.max(...(data.runs || []).map((r) => r.id))
          ? data.home?.plan || null : null,
      },
      team: { ...team, decisions, pending_review: decisions.filter((d) => d.status === 'pending_review').length,
        owner_questions: (team.owner_questions || []).filter((q) => ids.has(q.task_id)) },
    };
  }

  function currentRun(data) {
    const runs = data.runs || [];
    const run = pickRun(runs, data.current_runs, view.run);
    if (!run) return `<p class="orch-live-empty">${esc(t(conversational() ? 'No subagents yet. When the agent launches some, each one shows here.' : 'No runs yet. Each message you send and everything it sets off shows here.'))}</p>`;
    view.run = run.id;
    const running = (data.current_runs || []).map((id) => runs.find((r) => r.id === id)).filter(Boolean).reverse();
    const chips = running.length > 1 ? `<div class="orch-live-runs" role="tablist" aria-label="${esc(t('Runs in progress'))}">${running.map((r) => `
      <button type="button" role="tab" aria-selected="${r.id === run.id}" class="orch-live-chip orch-live-run${r.id === run.id ? ' is-selected' : ''}" data-run="${esc(r.id)}" style="--orch-live-tone:var(--lo-primary)">
        ${icon('progress_activity', 'animate-spin')}<span data-no-i18n>${esc(r.title || t('Untitled run'))}</span></button>`).join('')}</div>` : '';
    const live = run.state === 'running';
    const head = live ? `<p class="orch-live-run-title"><span data-no-i18n>${esc(run.title)}</span></p>
        <p class="orch-live-muted">${pill('running')} ${esc(t(`Started at ${clock(run.started_at)}`))} · ${esc(duration(run.seconds))}</p>`
      : `<p class="orch-live-h">${esc(t(`Last run · finished at ${clock(run.ended_at)}`))}</p>
        <p class="orch-live-run-title"><span data-no-i18n>${esc(run.title)}</span></p>
        <p class="orch-live-muted">${pill(run.state)} ${esc(duration(run.seconds))}</p>`;
    const sub = runView(data, run);
    return `${chips}<div class="orch-live-run-head">${head}</div>
      ${participantChips(sub)}
      ${graph(sub)}
      ${summary(sub)}
      ${costBlock(sub)}
      <h3 class="orch-live-h">${esc(t(conversational() ? 'Subagents' : 'Delegated tasks'))}</h3>
      ${sub.tasks.length ? home(sub) : `<p class="orch-live-muted">${esc(t(conversational() ? 'This turn launched no subagents.' : 'This run delegated nothing.'))}</p>`}
      ${conversational() ? '' : teamBlock(sub) + messages(sub)}`;
  }

  // ---------- ORQ-VISTA-2: the tab's badge ----------

  /** What waits for the owner in this orchestration: its cards, an unanswered question, a plan, a permission. Pure. */
  function attention(data) {
    if (!data) return 0;
    return (data.team?.owner_questions || []).length + (data.state === 'waiting_answer' ? 1 : 0) + (data.home?.plan ? 1 : 0)
      + (data.tasks || []).filter((task) => task.now?.waiting).length;
  }
  const suggestions = () => Number(window.voxPendingProposals?.orchestrator || 0);
  /** The orchestrator's suggestions to review (the badge of its icon on top) also show in the tab, with a way there. */
  function suggestionsNote() {
    const n = suggestions();
    if (!n) return '';
    return `<p class="${LoroDialog.ui.note('warning')} orch-live-line">${icon('tips_and_updates')}<span class="orch-live-row__text whitespace-normal">${esc(t(`The orchestrator has ${n} suggestion(s) to review`))}</span>
      <button type="button" class="${LoroDialog.ui.secondary}" data-suggestions>${esc(t('Review'))}</button></p>`;
  }
  const badge = { id: '', data: null, request: 0, watched: false };
  /** The Worktree tab's badge: the same mark as the orchestrator's icon on top, plus what waits in this orchestration. */
  function setBadge(data = badge.data) {
    badge.data = data;
    const tab = document.getElementById('rp-tab-live');
    const mark = tab?.querySelector('.rp-tab-badge');
    if (!mark) return;
    const count = (LoroOrch.isActive() && activeConversationId && data?.orchestration_id === activeConversationId ? attention(data) : 0) + suggestions();
    mark.textContent = count > 99 ? '99+' : String(count);
    mark.classList.toggle('hidden', !count);
    const base = tab.dataset.baseLabel || tab.getAttribute('aria-label');
    tab.dataset.baseLabel = base;
    tab.setAttribute('aria-label', count ? `${base} (${count})` : base);
  }
  /** Reads the active orchestration's view for the badge when the tab is not on screen. */
  async function loadBadge() {
    const id = LoroOrch.isActive() ? activeConversationId : '';
    badge.id = id;
    if (!id) { setBadge(null); return; }
    const ticket = ++badge.request;
    try {
      const data = await load(id, 'orchestration');
      if (ticket === badge.request && id === badge.id) setBadge(data);
    } catch (_) { /* the badge stays as it was */ }
  }
  function watchSuggestions() {
    if (badge.watched) return;
    const top = document.getElementById('orch-pending-badge');
    if (!top) return;
    badge.watched = true;
    new MutationObserver(() => { setBadge(); if (tabShown()) drawMain(); }).observe(top, { childList: true, characterData: true, subtree: true, attributes: true });
  }

  function drawDetail() {
    const root = view.pane?.querySelector('.orch-live');
    const box = view.pane?.querySelector('.orch-live-detail');
    if (!root || !box) return;
    const data = view.data;
    const [kind, id] = view.selected || [];
    const item = !data ? null : kind === 'task' ? (data.tasks || []).find((task) => task.id === id)
      : (data.participants || []).find((p) => p.id === id);
    root.toggleAttribute('data-detail-open', Boolean(item));
    if (!item) {
      box.innerHTML = `<p class="orch-live-empty">${esc(t('Tap a participant or a task to see its card.'))}</p>`;
      return;
    }
    const top = box.scrollTop;
    box.innerHTML = `<div class="orch-live-card">${kind === 'task' ? taskCard(item, data) : participantCard(item, data)}</div>`;
    markClips(box);
    box.scrollTop = top;
  }

  function draw() { drawMain(); drawDetail(); }

  function onClick(event) {
    const target = event.target.closest('[data-clip-toggle], [data-fold-toggle], [data-fold-all], [data-stop-task], [data-full-activity], [data-task], [data-participant], [data-back], [data-refresh], [data-settings], [data-export], [data-team-answer], [data-mode], [data-run], [data-suggestions]');
    if (!target) return;
    if (target.dataset.foldToggle) {  // folds in place, like the repository's groups: focus and scroll stay
      const key = target.dataset.foldToggle;
      const open = target.getAttribute('aria-expanded') !== 'true';
      folds[key] = open;
      saveFolds();
      target.setAttribute('aria-expanded', String(open));
      const body = document.getElementById(target.getAttribute('aria-controls'));
      if (body) body.hidden = !open;
      if (open) markClips(body);  // its long texts could not be measured while hidden
      return;
    }
    if (target.dataset.clipToggle) { toggleClip(target.dataset.clipToggle); return; }
    if (target.dataset.foldAll) {  // «Show all (N)» / «Show fewer»: drawn again, the focus goes back to it
      const key = target.dataset.foldAll;
      folds[`${key}:all`] = !folds[`${key}:all`];
      saveFolds();
      draw();
      view.pane.querySelector(`[data-fold-all="${CSS.escape(key)}"]`)?.focus();
      return;
    }
    if (target.dataset.stopTask) {  // C-64
      const task = (view.data?.tasks || []).find((item) => item.id === target.dataset.stopTask);
      if (task) stopTask(view.id, task).then((done) => { if (done) refresh(); });
      return;
    }
    if (target.dataset.fullActivity) { LoroOrch.showDelegation(target.dataset.fullActivity); return; }  // C-65
    if (target.dataset.mode) { view.mode = target.dataset.mode; drawMain(); view.pane.querySelector('.orch-live-main').scrollTop = 0; return; }
    if (target.dataset.run) { view.run = Number(target.dataset.run); drawMain(); return; }
    if (target.hasAttribute('data-suggestions')) { LoroOrch.openSettings(); return; }
    if (target.dataset.teamAnswer) {
      const question = (view.data?.team?.owner_questions || []).find((q) => q.id === target.dataset.teamAnswer);
      if (question) answerTeamQuestion(view.id, question).then((sent) => { if (sent) refresh(); });
      return;
    }
    if (target.dataset.export) { exportFile(target.dataset.export, target); return; }
    if (target.hasAttribute('data-back')) { view.selected = view.history?.pop() || null; draw(); return; }
    if (target.hasAttribute('data-refresh')) { refresh(); return; }
    if (target.hasAttribute('data-settings')) { switchRightTab('orchestration'); return; }
    const next = target.dataset.task ? ['task', target.dataset.task] : ['participant', target.dataset.participant];
    // From inside a card, remember it so «Back» returns there; from the list, start again.
    if (view.selected && target.closest('.orch-live-detail') && next.join() !== view.selected.join()) (view.history ||= []).push(view.selected);
    else if (!target.closest('.orch-live-detail')) view.history = [];
    view.selected = next;
    draw();
    view.pane.querySelector('.orch-live-detail').scrollTop = 0;
  }

  /**
   * C-67: «Show more» / «Show less» of a long text. A text the server clipped is read whole first: a line of the
   * team conversation by its `seq`, a report from its task. The choice lasts while this orchestration is open.
   */
  async function toggleClip(key) {
    if (view.expanded.has(key)) view.expanded.delete(key);
    else {
      view.expanded.add(key);
      if (view.full[key] == null && !conversational() && view.pane.querySelector(`[data-clip="${CSS.escape(key)}"][data-clipped]`)) await loadFull(key);
    }
    draw();
    view.pane.querySelector(`[data-clip-toggle="${CSS.escape(key)}"]`)?.focus();
  }
  async function loadFull(key) {
    const [kind, ...rest] = key.split(':');
    const ref = rest.join(':');
    const id = view.id;
    const url = kind === 'msg' ? `/orchestrations/${encodeURIComponent(id)}/messages/${encodeURIComponent(ref)}`
      : kind === 'report' ? `/orchestrations/${encodeURIComponent(id)}/delegations/${encodeURIComponent(ref)}` : '';
    if (!url) return;
    try {
      const response = await apiFetch(url, { cache: 'no-store' });
      const body = await response.json().catch(() => ({}));
      const text = kind === 'msg' ? body.text : body.report;
      if (response.ok && typeof text === 'string' && text && id === view.id) view.full[key] = text;
    } catch (_) { /* it opens with what it had */ }
  }

  /**
   * 58: downloads the orchestration as a self-contained HTML report (printable to PDF) or its diagram as SVG.
   * The server builds both (`GET /orchestrations/{id}/export`); the file name comes from its header.
   */
  async function exportFile(kind, button) {
    const id = view.id;
    if (!id || button.disabled) return;
    button.disabled = true;
    try {
      const response = await apiFetch(`/orchestrations/${encodeURIComponent(id)}/export?format=${encodeURIComponent(kind)}`, { cache: 'no-store' });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`);
      }
      const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1]
        || `loro-orchestration.${kind === 'svg' ? 'svg' : 'html'}`;
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = name;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      await LoroDialog.alert({ title: t(kind === 'svg' ? 'Could not download the diagram' : 'Could not export the report'), message: error.message });
    } finally {
      button.disabled = false;
    }
  }

  /**
   * SUB-WEB: `GET /conversations/{id}/team` has the orchestration's shape, with what has no meaning there left empty
   * or missing; this fills the gaps so the same drawing code runs, and puts the runs oldest first as the view expects
   * (the server sends the newest first). `names` maps each subagent's id to the description it was given. Pure.
   */
  function conversationView(data) {
    const src = data || {};
    const list = (value) => (Array.isArray(value) ? value : []);
    const participants = list(src.participants);
    const tasks = list(src.tasks).map((task) => ({
      ...task, after: list(task.after), notes: [], instruction: '', verification: '', constraints: '', stopped_by_owner: false,
      report: task.report ? { ...task.report, files: [] } : null,
    }));
    const cost = src.cost ? { ...src.cost, quota: [], executors: list(src.cost.executors) } : null;
    return {
      ...src, source: 'conversation', participants, tasks, tasks_total: src.tasks_total ?? tasks.length, cost,
      runs: list(src.runs).slice().sort((a, b) => a.id - b.id), current_runs: list(src.current_runs),
      messages: [], questions: [],
      team: { decisions: [], owner_questions: [], pending_review: 0 },
      home: { running: [], planned: [], closed: [], scheduled: [], plan: null, ...(src.home || {}) },
      summary: src.summary || {},
      names: Object.fromEntries(participants.filter((p) => p.name).map((p) => [p.id, p.name])),
    };
  }

  async function load(id, source = view.source) {
    const conversation = source === 'conversation';
    const url = conversation ? `/conversations/${encodeURIComponent(id)}/team?engine=${encodeURIComponent(activeEngine)}`
      : `/orchestrations/${encodeURIComponent(id)}/live`;
    const response = await apiFetch(url, { cache: 'no-store' });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`);
    return conversation ? conversationView(body) : body;
  }

  /** The conversation or orchestration the tab shows now ('' when there is none). */
  const currentId = () => (conversational() ? activeConversationId || '' : (LoroOrch.isActive() ? activeConversationId : ''));

  async function refresh() {
    if (!view.pane) return;
    const id = currentId();
    if (id !== view.id) {
      view.id = id; view.data = null; view.names = {}; view.selected = null; view.history = []; view.mode = 'run'; view.run = null; view.activity = {}; view.activityRequest = {};
      view.expanded = new Set(); view.full = {};
    }
    if (!id) {
      view.pane.querySelector('.orch-live-main').innerHTML = `<p class="orch-live-empty">${esc(t(conversational() ? 'No subagents yet. When the agent launches some, each one shows here.' : 'Open or start an orchestration to see its team live.'))}</p>`;
      drawDetail();
      return;
    }
    if (!view.data) drawMain();
    const ticket = ++view.request;
    try {
      const data = await load(id);
      if (ticket !== view.request || id !== view.id) return;
      view.data = data;
      view.names = data.names || {};
      showPendingTask();
      draw();
    } catch (error) {
      if (ticket !== view.request) return;
      view.pane.querySelector('.orch-live-main').innerHTML = `<p class="orch-live-empty">${esc(t('Could not load the live view.'))} ${esc(error.message)}</p>`;
    }
  }

  /** The tools panel opens the tab: `source` is 'orchestration' (the Worktree tab) or 'conversation' (the Team tab). */
  function open(pane, source = 'orchestration') {
    if (view.source !== source) { view.source = source; view.pane = null; view.id = ''; view.data = null; view.names = {}; }
    if (view.pane !== pane) { view.pane = pane; shell(); }
    view.mode = 'run';  // ORQ-VISTA-2: the tab always opens on the current run
    view.run = null;
    tick();
    return refresh();
  }

  /** C-62: a task asked from the chat opens with its card, on the run it belongs to. */
  function showPendingTask() {
    const id = view.pendingTask;
    const task = id && (view.data?.tasks || []).find((item) => item.id === id);
    if (!task) return;
    view.pendingTask = '';
    view.history = [];
    view.selected = ['task', id];
    view.mode = 'run';
    view.run = task.batch || null;
    const detail = view.pane?.querySelector('.orch-live-detail');
    if (detail) detail.scrollTop = 0;
  }

  /** C-62: «View task» in the chat opens the Worktree tab with that task's card. */
  function openTask(taskId, source = 'orchestration') {
    if (!taskId) return;
    view.pendingTask = String(taskId);
    if (tabShown() && view.source === source) { view.mode = 'run'; refresh(); return; }
    toggleRightPanel(true, sourceTab(source));
  }
  /** SUB-WEB: «View activity» of a subagent in the chat opens the Team tab on its card. */
  const openSubagent = (id) => openTask(id, 'conversation');

  /** C-61: the «In progress · N min» on screen move on their own; nothing is asked of the server. */
  function tick() {
    clearTimeout(view.ticker);
    view.ticker = setTimeout(() => {
      if (!view.pane?.isConnected) return;
      const now = Date.now();
      view.pane.querySelectorAll('[data-since]').forEach((el) => { el.textContent = runningFor(el.dataset.since, now); });
      tick();
    }, 20000);
  }

  const tabShown = () => typeof rightPanelOpen !== 'undefined' && rightPanelOpen && rightPanelTab === sourceTab() && view.pane;

  /** A socket event (`team`, `orchestration_live`, `orchestration_update`): read again what is on screen, at most every 0.4 s. */
  function onSocket(ev) {
    if (!ev || !LoroOrch.isActive() || ev.orchestration_id !== activeConversationId) return;
    clearTimeout(view.timer);
    view.timer = setTimeout(() => {
      if (tabShown()) refresh();
      else loadBadge();
      if (float.open) loadFloat();
      syncFloat();
    }, 400);
  }

  /** SUB-WEB: a `subagent` event of the chat (or the end of the turn): read the Team tab again, at most every 0.4 s. */
  function onSubagent() {
    if (!tabShown() || !conversational()) return;
    clearTimeout(view.timer);
    view.timer = setTimeout(() => { if (tabShown() && conversational()) refresh(); }, 400);
  }
  /** SUB-WEB: another conversation took the chat while the Team tab is on screen. */
  function conversationMoved() {
    if (tabShown() && conversational() && view.id !== (activeConversationId || '')) refresh();
  }

  // ---------- CAP-12: the team window over the chat ----------

  /** One compact cell of the team window: dot, short name and state on one line; the full model is in its tooltip. */
  function floatRow(p, data) {
    const name = shortName(p);
    return `<div class="orch-float-row" title="${esc([name, modelLine(p)].filter(Boolean).join(' · '))}" style="--orch-live-lane:${laneColor(p.lane)}">
      <span class="orch-live-person__dot" aria-hidden="true"></span>
      <span class="orch-float-name">${esc(name)}</span>${pill(p.state, personStateWords(p, data))}</div>`;
  }
  /** The team window's list: who works in two columns, the free ones under the same «Free · N» fold as the live view. */
  function floatPeople(data) {
    const { busy, free } = splitPeople(data.participants);
    const grid = (list) => `<div class="orch-float-grid">${list.map((p) => floatRow(p, data)).join('')}</div>`;
    return `${busy.length ? grid(busy) : ''}${free.length ? fold('free', t('Free'), free.length, grid(free)) : ''}`;
  }

  function syncFloat() {
    float.box ||= document.getElementById('orch-team-float');
    const box = float.box;
    if (!box) return;
    const executors = LoroOrch.participants().filter((p) => p.role === 'executor');
    const show = LoroOrch.isActive() && Boolean(activeConversationId) && executors.length > 0 && !tabShown();
    if (tabShown() && view.id !== activeConversationId) refresh();  // another orchestration opened with the tab on screen
    watchSuggestions();
    if ((LoroOrch.isActive() ? activeConversationId : '') !== badge.id) loadBadge();
    box.classList.toggle('hidden', !show);
    // The chip floats over the top of the chat: its row is kept free, or it covers the first card (a cancelled run, for one).
    if (box.parentElement) box.parentElement.style.height = show ? '2.5rem' : '';
    if (!show) { box.innerHTML = ''; return; }  // hidden for now: the owner's choice stays for when it shows again
    if (float.open && float.dataId !== activeConversationId) { float.data = null; if (!float.loading || float.loadingId !== activeConversationId) loadFloat(); }  // WEB-FU-02: a load for another orchestration does not stand in for this one
    const busy = LoroOrch.teamRows().length > 0 || (typeof isStreaming !== 'undefined' && isStreaming);
    const chip = `<button type="button" class="btn btn-ghost btn-sm orch-float-chip" data-float-toggle aria-expanded="${float.open}" aria-label="${esc(t('Team'))}">
      ${icon('groups', 'text-[16px]')}<span>${esc(t(`Team · ${executors.length}`))}</span>${busy ? '<span class="orch-live-state-dot orch-live-pulse" style="--orch-live-tone:var(--lo-primary)" aria-hidden="true"></span>' : ''}
      ${icon(float.open ? 'expand_more' : 'chevron_right', 'text-[16px]')}</button>`;
    const people = (float.data?.participants || []).filter(isListed);
    const card = float.open ? `<div class="orch-float-card" role="dialog" aria-label="${esc(t('Team'))}">
      ${people.length ? floatPeople(float.data) : LoroLoading.block()}
      <button type="button" class="${LoroDialog.ui.secondary} gap-1.5" data-float-open>${icon('monitoring', 'text-[16px] mr-1')}${esc(t('Open the live view'))}</button>
    </div>` : '';
    box.innerHTML = chip + card;
  }

  async function loadFloat() {
    const id = activeConversationId;
    const ticket = ++float.request;
    float.loading = true;
    float.loadingId = id;
    try {
      const data = await load(id, 'orchestration');
      if (ticket === float.request && id === activeConversationId) { float.data = data; float.dataId = id; syncFloat(); }
    } catch (_) { /* the chip stays as it was */ } finally { if (ticket === float.request) float.loading = false; }
  }

  document.addEventListener('click', (event) => {
    const box = float.box;
    if (!box || !box.contains(event.target)) {
      if (float.open && box && !box.contains(event.target)) { setFloatOpen(false); syncFloat(); }
      return;
    }
    const foldHead = event.target.closest('[data-fold-toggle]');
    if (foldHead) {  // the «Free · N» fold: the same preference as the live view's
      const open = foldHead.getAttribute('aria-expanded') !== 'true';
      folds[foldHead.dataset.foldToggle] = open;
      saveFolds();
      foldHead.setAttribute('aria-expanded', String(open));
      // Its own panel is the next sibling: the live view may also be in the page with the same fold ids.
      const body = foldHead.nextElementSibling;
      if (body) body.hidden = !open;
    } else if (event.target.closest('[data-float-toggle]')) {
      setFloatOpen(!float.open);
      if (float.open) { float.data = null; loadFloat(); }
      syncFloat();
    } else if (event.target.closest('[data-float-open]')) {
      setFloatOpen(false);
      toggleRightPanel(true, 'live');
      syncFloat();
    }
  });

  return { open, refresh, onSocket, syncFloat, graphRows, graphColumns, costLine, answerTeamQuestion, pickRun, runView, attention, dayLabel,
    openTask, openSubagent, onSubagent, conversationMoved, conversationView, stopTask, runningFor, stamp, foldDefault, foldOpen, recent };
})();
