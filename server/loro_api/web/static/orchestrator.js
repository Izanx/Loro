/* The orchestrator as one more engine of the chat (design doc §6). When the LoroI18n.t('Orchestrator') chip
   is active, the normal chat shows orchestrations: the sidebar lists them, messages render in
   the same bubbles, and every delegation, executor step and report appears in the message's
   activity (like any tool step). Only the orchestrator-specific bits live here; chat.html calls
   in at a few points (engine switch, lists, open/new/delete, send, cancel).
   Uses chat.html globals: apiFetch, activeEngine, activeConversationId, activeWorkdir, messages,
   enginesList, isStreaming, renderMessages, handleWsEvent, formatStepEvent; and LoroDialog. */
window.LoroOrch = (() => {
  const ID = 'orchestrator';
  const MODE_KEY = 'loro_orchestrator_mode';
  const LAST_KEY = 'loro_last_orchestration';
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  let profile = null;
  let aborter = null;
  let following = null;  // orchestration id whose events this page is following

  const isActive = () => activeEngine === ID;
  const remembered = () => localStorage.getItem(MODE_KEY) === '1';
  const engineName = (id) => (id === ID ? LoroI18n.t('Orchestrator') : (enginesList.find((e) => e.id === id) || {}).name || id || '');

  async function json(path, options = {}) {
    const res = await apiFetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(typeof body.detail === 'string' ? body.detail : `Error ${res.status}`), { status: res.status, code: body.code, background: body.background });
    return body;
  }

  // CAP-28: the quota window that counts for the principal and each executor (server's `participant_quotas`).
  let quotas = null;
  async function loadProfile() {
    try {
      const data = await json('/orchestrator');
      profile = data.profile || null;
      quotas = data.participant_quotas || null;
    } catch (_) { profile = null; quotas = null; }
    return profile;
  }

  /** A member's reading: 'principal' or an executor id. Module level: the settings have their own `quotas`. */
  const memberQuota = (id) => (id === 'principal' ? quotas?.principal : quotas?.executors?.[id]) || null;
  const keepQuotas = (data) => { if (data && 'participant_quotas' in data) quotas = data.participant_quotas || null; };

  function resetText(iso) {
    const at = Date.parse(iso || '');
    if (!Number.isFinite(at) || iso.startsWith('1970')) return '';
    if (at <= Date.now()) return LoroI18n.t('Already reset');
    const clock = new Date(at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const mins = Math.max(1, Math.round((at - Date.now()) / 60000));
    const hrs = Math.floor(mins / 60);
    if (hrs >= 24) return LoroI18n.t(`Resets in ${Math.floor(hrs / 24)}d ${hrs % 24}h (${clock})`);
    if (hrs) return LoroI18n.t(`Resets in ${hrs}h ${mins % 60}m (${clock})`);
    return LoroI18n.t(`Resets in ${mins}m (${clock})`);
  }

  /** CAP-28, in the settings: bar, window, percent and reset under a member; under its reserve, who takes its work. */
  function quotaLine(id) {
    const q = memberQuota(id);
    if (!q) return '';
    const pct = q.percent;
    const tone = pct == null ? '' : pct >= 50 ? 'success' : pct >= 20 ? 'warning' : 'error';
    const fill = pct == null ? '' : `<span style="display:block;height:100%;width:${Math.max(0, Math.min(100, pct))}%;background:rgb(var(--lo-${tone}))"></span>`;
    const text = pct == null ? LoroI18n.t('No quota data')
      : [[q.group, q.window].filter(Boolean).join(' · '), `${pct}%`, resetText(q.reset_at)].filter(Boolean).join(' · ');
    const under = q.below_reserve ? `<span class="text-error">${esc(LoroI18n.t(`Below its reserve (${q.reserve}%)`))}${q.falls_to ? ` · ${esc(LoroI18n.t(`Its work goes to ${q.falls_to}`))}` : ''}</span>` : '';
    return `<p class="font-body text-[11px] text-on-surface-variant flex flex-wrap items-center gap-x-2 gap-y-1" data-quota-line="${esc(id)}">
      <span class="orch-quota-bar" aria-hidden="true" style="width:48px">${fill}</span><span>${esc(text)}</span>${under}</p>`;
  }

  /** The principal and each executor as `{label, model, quota}` for the composer's quota strip. */
  function participants() {
    if (!profile) return [];
    const item = (engine, model, quota, role) => ({ role, engine: engineName(engine), model: LoroModels.current(model), quota: quota || null });
    return [
      item(profile.principal?.engine, profile.principal?.model, quotas?.principal, 'principal'),
      ...(profile.executors || []).map((w) => ({ ...item(w.engine, w.model, quotas?.executors?.[w.id], 'executor'), id: w.id })),
    ];
  }

  /** C-68: the composer button in this mode: only the principal's engine and model. */
  function principalLabel() {
    if (!profile) return LoroI18n.t('Set up orchestrator');
    const [principal] = participants();
    return principal.model ? `${principal.engine} ${principal.model}` : principal.engine;
  }

  /** Label for the composer button that, in this mode, opens the configuration. */
  function summary() {
    if (!profile) return LoroI18n.t('Set up orchestrator');
    const all = participants();
    const name = (p) => p.model ? `${p.engine} ${p.model}` : p.engine;
    const executors = all.slice(1);
    return executors.length ? `${name(all[0])} → ${executors.map(name).join(' · ')}` : LoroI18n.t(`${name(all[0])} · no delegation`);
  }

  function enter() { localStorage.setItem(MODE_KEY, '1'); }
  function leave() { localStorage.removeItem(MODE_KEY); hideLongConversation(); setTeam([]); }
  const lastConversation = () => localStorage.getItem(LAST_KEY);

  async function listConversations() {
    const data = await json('/orchestrations?limit=60');
    return (data.orchestrations || []).map((o) => ({
      id: o.id, title: o.title, running: o.running, pinned: false, has_unread: false,
      subtitle: `${engineName(o.principal_engine)}${o.executor_engine ? ` → ${engineName(o.executor_engine)}` : ''}`,
      workdir: o.workdir, children: o.children || [],  // CAP-2: its tasks, nested under it in the list
    }));
  }

  // ----- what is happening now (A1) -------------------------------------------------------------

  const working = new Map();  // delegation -> engine
  let since = 0;
  let ticking = null;
  let statusText = '';  // C-92: what the status line says (the principal's text; empty when only background tasks remain)

  // 64: what each executor working in the background is doing (the server's `team`, kept fresh by the socket).
  // CAP-27: shown under the principal's last answer, live, until the tasks end.
  let team = [];
  let shownId = '';  // the orchestration on screen
  let runningTick = null;
  let runningKey = '';
  const answering = new Set();  // 72: executor permissions whose answer is on its way

  /** C-61: «In progress · 22 min» since `iso`, counted here (the 1 s tick of the card keeps it moving). */
  function runningFor(iso, now = Date.now()) {
    const minutes = Math.max(0, Math.floor((now - (Date.parse(iso) || now)) / 60000));
    return minutes < 60 ? LoroI18n.t(`In progress · ${minutes} min`)
      : LoroI18n.t(`In progress · ${Math.floor(minutes / 60)} h ${minutes % 60} min`);
  }

  /** Minutes the task has gone without a sign, once past the server's (provisional) threshold; else -1. */
  function quietMinutes(row, now = Date.now()) {
    if (row.waiting || row.pending || !row.stall_seconds) return -1;
    const quiet = now - (Date.parse(row.last_signal_at || row.started_at) || now);
    return quiet >= row.stall_seconds * 1000 ? Math.floor(quiet / 60000) : -1;
  }

  /** «codex-1 · Fix login · In progress · 4 min · Running tests», «… · Waiting for your permission» or «… · No sign for 12 min». */
  function teamRow(row, now = Date.now()) {
    // 74: a task that waits for others of its turn has no executor yet.
    if (row.pending) return [row.title, LoroI18n.t(`Waits for: ${(row.after || []).join(', ')}`)].filter(Boolean).join(' · ');
    const quiet = quietMinutes(row, now);
    const doing = row.failed ? LoroI18n.t('Failed') : row.finished ? LoroI18n.t('Done, waiting for the rest')
      : quiet >= 0 ? LoroI18n.t(`No sign for ${quiet} min`)
      : row.waiting ? LoroI18n.t('Waiting for your permission') : row.progress || row.step || '';
    return [row.executor_id || engineName(row.engine), row.title, row.finished ? '' : runningFor(row.started_at, now), doing].filter(Boolean).join(' · ');
  }

  /** C-92: the fold of the executors' rows under «Working in the background», remembered (folded until the owner opens it). */
  const TEAM_FOLD_KEY = 'loro.orchTeamFold';
  /** 72: an executor that asks the owner needs its card seen, so it opens by itself while it asks. That opening is not
   *  the owner's choice: folding it only hides it until another permission is asked, and saves nothing. */
  let hiddenPermissionIds = new Set();
  const permissionIds = () => team.map((row) => row.permission?.request_id).filter(Boolean);
  const savedOpen = () => localStorage.getItem(TEAM_FOLD_KEY) === '1';
  const askOpen = () => permissionIds().some((id) => !hiddenPermissionIds.has(id));
  const teamOpen = () => team.length > 0 && (savedOpen() || askOpen());

  function toggleTeam() {
    if (teamOpen()) {
      if (savedOpen()) localStorage.setItem(TEAM_FOLD_KEY, '0');
      hiddenPermissionIds = new Set(permissionIds());
    } else {
      localStorage.setItem(TEAM_FOLD_KEY, '1');
    }
    runningKey = '';
    drawRunning();
    renderStatus();
  }

  const teamRowTitle = (row) => row.pending ? row.title || ''
    : [row.executor_id || engineName(row.engine), row.title].filter(Boolean).join(' · ');
  const teamRowClock = (row, now) => !row.pending && !row.finished && Date.parse(row.started_at) ? runningFor(row.started_at, now) : '';

  function teamRowState(row, quiet) {
    if (row.pending) return LoroI18n.t(`Waits for: ${(row.after || []).join(', ')}`);
    if (row.failed) return LoroI18n.t('Failed');
    if (row.finished) return LoroI18n.t('Done, waiting for the rest');
    if (quiet >= 0) return LoroI18n.t(`No sign for ${quiet} min`);
    return row.waiting ? LoroI18n.t('Waiting for your permission') : '';
  }

  /** C-92: the rows of the executors in the background, in the fold under the status line (never a card of its own). */
  function drawRunning() {
    window.LoroOrchLive?.syncFloat();  // CAP-12: the team window follows the same moments
    const box = document.getElementById('orch-running');
    if (!box) return;
    const show = isActive() && teamOpen() && shownId === activeConversationId;
    // While there are tasks it keeps checking: the chat on screen may change.
    if (team.length && !runningTick) runningTick = setInterval(drawRunning, 1000);
    if (!team.length) { clearInterval(runningTick); runningTick = null; }
    if (!show) {
      runningKey = '';
      box.classList.add('hidden');
      box.classList.remove('flex');
      box.innerHTML = '';
      return;
    }
    const now = Date.now();
    // Keep the row and its buttons in place when only the elapsed times change.
    const rows = new Map(team.map((row) => [row.delegation_id, row]));
    const key = JSON.stringify(team.map((row) => [row.delegation_id, quietMinutes(row, now) >= 0,
      row.waiting, row.pending, row.finished, row.failed, row.after, teamRowTitle(row), Boolean(teamRowClock(row, now)),
      row.permission?.request_id || '', answering.has(row.permission?.request_id)]));
    if (key === runningKey) {
      box.querySelectorAll('[data-team-clock]').forEach((el) => {
        el.textContent = teamRowClock(rows.get(el.dataset.teamClock), now);
      });
      box.querySelectorAll('[data-team-state]').forEach((el) => {
        const row = rows.get(el.dataset.teamState);
        el.textContent = teamRowState(row, quietMinutes(row, now));
      });
      return;
    }
    runningKey = key;
    box.classList.remove('hidden');
    box.classList.add('flex');
    box.innerHTML = team.map((row) => {
      const quiet = quietMinutes(row, now);
      const warn = quiet >= 0 || row.waiting;
      const icon = row.failed ? 'cancel' : row.finished ? 'task_alt' : quiet >= 0 ? 'hourglass_disabled' : row.waiting ? 'front_hand' : row.pending ? 'hourglass_top' : 'engineering';
      const id = esc(JSON.stringify(row.delegation_id));
      const who = teamRowTitle(row);
      const clock = teamRowClock(row, now);
      const state = teamRowState(row, quiet);
      const rowId = esc(row.delegation_id);
      const tone = row.failed ? 'text-error' : warn ? 'text-warning' : row.pending ? 'text-on-surface-variant' : 'text-on-surface';
      // What the server and the agent wrote is shown as it is. Line one: who and the short title (cut with «…»).
      return `<div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 rounded-lg px-2 py-1 ${row.pending ? '' : 'hover:bg-surface-container'}">
          <span class="material-symbols-outlined text-[15px] ${row.failed ? 'text-error' : warn ? 'text-warning' : row.pending ? 'text-on-surface-variant' : 'text-primary'} shrink-0" aria-hidden="true">${icon}</span>
          <span class="flex min-w-0 flex-1 flex-col">
            <span class="truncate font-body text-[12.5px] ${tone}" title="${esc(who)}">${esc(who)}</span>
            <span class="truncate font-body text-[12px] ${warn ? 'text-warning' : 'text-on-surface-variant'}">${clock ? `<span data-team-clock="${rowId}">${esc(clock)}</span>` : ''}${clock && state ? ' · ' : ''}${state ? `<span data-team-state="${rowId}">${esc(state)}</span>` : ''}</span>
          </span>
          ${row.pending ? '' : `<button type="button" class="btn btn-ghost btn-sm shrink-0 text-primary" onclick="LoroOrchLive.openTask(${id})">${esc(LoroI18n.t('View task'))}</button>
          ${row.finished ? '' : `<button type="button" class="btn btn-ghost btn-sm shrink-0 text-error" onclick="LoroOrch.stopTask(${id})" aria-label="${esc(LoroI18n.t('Stop this task'))}">${esc(LoroI18n.t('Stop'))}</button>`}`}
          ${row.permission ? permissionCard(row.permission) : ''}
        </div>`;
    }).join('');
  }

  // ----- 72: what an executor working in the background asks the owner -----

  /** The card under the task: who asks, what, and Approve / Reject. Only the owner's clients see it. */
  function permissionCard(asked) {
    const id = esc(JSON.stringify(asked.request_id || ''));
    const sending = answering.has(asked.request_id);
    const off = sending ? ' disabled aria-disabled="true"' : '';
    const who = LoroI18n.t(`The ${engineName(asked.executor_engine)} executor asks for permission`);
    return `<div class="flex w-full flex-col gap-1.5 rounded-xl border border-outline-variant bg-surface-container p-2.5" role="group" aria-label="${esc(who)}">
        <span class="inline-flex items-center gap-2 font-label text-[12px] text-on-surface-variant"><span class="material-symbols-outlined text-[16px] text-warning" aria-hidden="true">shield</span>${esc(who)}</span>
        <span class="font-label text-[13px] font-semibold text-on-surface">${esc(asked.title || LoroI18n.t('Confirm action'))}</span>
        ${asked.detail ? `<pre class="font-code text-[11px] text-on-surface-variant bg-surface-container-low rounded-lg p-2 overflow-x-auto whitespace-pre-wrap break-all">${esc(asked.detail)}</pre>` : ''}
        <span class="flex items-center gap-2">
          <button type="button" onclick="LoroOrch.answerPermission(${id}, true)"${off} class="btn btn-primary btn-sm">${esc(LoroI18n.t('Approve'))}</button>
          <button type="button" onclick="LoroOrch.answerPermission(${id}, false)"${off} class="btn btn-error btn-sm">${esc(LoroI18n.t('Reject'))}</button>
          ${sending ? `<span class="material-symbols-outlined text-[18px] text-on-surface-variant animate-spin" role="status" aria-label="${esc(LoroI18n.t('Sending the answer…'))}">progress_activity</span>` : ''}
        </span>
      </div>`;
  }

  /** The answer only counts once the server says it reached the executor; the board then drops the card. */
  async function answerPermission(requestId, approved) {
    if (!requestId || answering.has(requestId)) return;
    answering.add(requestId);
    runningKey = '';
    drawRunning();
    let outcome = 'unreachable';
    try {
      const res = await apiFetch('/chat/permission', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: requestId, approved: Boolean(approved) }),
      });
      if (res.ok) outcome = (await res.json()).ok ? 'given' : 'stale';
    } catch (_) {}
    answering.delete(requestId);
    // Given or no longer pending: the card goes now, without waiting for the board's own event.
    const rows = outcome === 'unreachable' ? team : team.map((row) =>
      row.permission?.request_id === requestId ? { ...row, permission: null, waiting: false } : row);
    if (outcome === 'stale') window.LoroToast?.show({ icon: 'info', message: LoroI18n.t('This permission is no longer pending.') });
    if (outcome === 'unreachable') window.LoroToast?.show({ icon: 'error', message: LoroI18n.t("It didn't reach the Mac. Try again.") });
    setTeam(rows);
  }

  function setTeam(rows) {
    team = Array.isArray(rows) ? rows : [];
    hiddenPermissionIds = new Set(permissionIds().filter((id) => hiddenPermissionIds.has(id)));
    if (!team.length) {
      backgroundCount = 0;
      if (!statusText) since = 0;
    }
    runningKey = '';
    drawRunning();
    renderStatus();  // the arrow (and the line itself, with only background tasks left) follows the tasks
  }

  /** The `team` socket event: only the orchestration on screen changes what is shown. */
  function teamUpdated(ev) {
    window.LoroOrchLive?.onSocket(ev);  // ORQ-VISTA: the live view reads it again
    if (!isActive() || !ev || ev.orchestration_id !== shownId) return;
    setTeam(ev.team);
  }

  /** C-64: stop ONE task of the card (a quiet one too), with an optional reason; the others go on. */
  async function stopTask(delegationId) {
    const row = team.find((r) => r.delegation_id === delegationId);
    if (!row || !window.LoroOrchLive) return;
    const done = await LoroOrchLive.stopTask(shownId, { id: row.delegation_id, executor_id: row.executor_id || engineName(row.engine), title: row.title });
    if (done === 'ended') setTeam(team.filter((r) => r.delegation_id !== delegationId));  // C-77: it ended already
  }

  /** One line that says who is working and for how long; empty text = nothing is (but background tasks keep their line). */
  function setStatus(text, startedAt = text ? since || Date.now() : 0) {
    statusText = text || '';
    since = startedAt;
    drawRunning();  // the principal started or ended a turn: the tasks under its answer show or hide
    renderStatus();
  }

  const clock = () => {
    const seconds = Math.floor((Date.now() - since) / 1000);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  };

  /** Draws the line when its shape changes (text, fold, tasks); each second only the clock changes, so the button
   *  keeps its focus and its `aria-expanded`. */
  let statusKey = '';
  function renderStatus() {
    const box = document.getElementById('orch-status');
    clearInterval(ticking);
    ticking = null;
    if (!box) return;
    const text = statusText || (team.length ? `${LoroI18n.t('Working in the background')} (${team.length})` : '');
    if (!text) { box.innerHTML = ''; statusKey = ''; return; }
    const timed = since > 0;
    const open = teamOpen();
    const key = JSON.stringify([text, timed, team.length > 0, open]);
    if (key !== statusKey || !box.firstElementChild) {
      statusKey = key;
      const line = `<span class="lo-squares text-primary" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
        <span class="min-w-0 truncate">${esc(text)}${timed ? ' · <span data-status-clock></span>' : ''}</span>`;
      // C-92: with executors in the background the line folds their rows (remembered; folded by default).
      box.innerHTML = team.length
        ? `<button type="button" class="btn btn-ghost btn-sm inline-flex items-center gap-1.5 text-left justify-start" aria-expanded="${open}" aria-controls="orch-running" aria-label="${esc(LoroI18n.t('Executors in the background'))}" onclick="LoroOrch.toggleTeam()">${line}<span class="material-symbols-outlined text-[18px]" aria-hidden="true">${open ? 'expand_more' : 'chevron_right'}</span></button>`
        : line;
    }
    const tick = () => { const el = box.querySelector('[data-status-clock]'); if (el) el.textContent = clock(); };
    tick();
    if (timed) ticking = setInterval(tick, 1000);
  }

  const executorsText = () => `${LoroI18n.t('Executors working')} (${working.size}): ${[...working.values()].map(engineName).join(', ')}`;

  function trackStatus(ev) {
    if (ev.type === 'orchestration') { working.clear(); since = 0; setStatus(LoroI18n.t('The principal is working')); }
    else if (ev.type === 'delegation') { working.set(ev.delegation_id, ev.engine); setStatus(executorsText()); }
    else if (ev.type === 'report') {
      working.delete(ev.delegation_id);
      setStatus(working.size ? executorsText() : LoroI18n.t('The principal is reviewing the result…'));
    } else if (!ev.agent_role && ev.type === 'done') {
      working.clear();
      backgroundCount = ev.background || 0;
      setStatus('', backgroundCount ? Date.now() : 0);
    } else if (!ev.agent_role && (ev.type === 'error' || ev.type === 'cancelled')) { working.clear(); setStatus(''); }
  }

  /** «Second opinion» and «Committee»: one turn that only reads, with other engines. */
  async function review(kind) {
    if (kind === 'versions') return severalVersions();
    if (isStreaming) return;
    const input = document.getElementById('prompt-input');
    const text = input.value.trim();
    const second = kind === 'second_opinion';
    const ok = await LoroDialog.confirm({
      title: second ? LoroI18n.t('Second opinion') : LoroI18n.t('Committee'),
      message: second ? LoroI18n.t('Another engine reviews it without changing anything. It uses an extra turn of that engine.')
        : LoroI18n.t('Two different engines review it without changing anything. It uses extra turns of both.'),
      ok: LoroI18n.t('Ask'),
    });
    if (!ok) return;
    input.value = '';
    const asked = `${second ? LoroI18n.t('Second opinion') : LoroI18n.t('Committee')}: ${text || LoroI18n.t('what we have just discussed')}`;
    messages.push({ role: 'user', text: asked, atts: [], steps: [], streaming: false });
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: LoroI18n.t('Thinking…') });
    isStreaming = true;
    updateButtons();
    renderMessages();
    execute(text, { kind });
  }

  // ----- 67: «Several versions», the same task to several engines, each in its own copy ------------------
  // The reviewer only recommends one: the owner reads the columns and chooses which one goes into the project.

  /** The confirmation shows who would make each version and their quota before anything runs. */
  async function severalVersions() {
    if (isStreaming) return;
    const t = LoroI18n.t;
    const input = document.getElementById('prompt-input');
    const text = input.value.trim();
    if (!text) {
      await LoroDialog.alert({ title: t('Several versions'), message: t('First write the task each version has to do.') });
      return;
    }
    let preview;
    try {
      const query = new URLSearchParams({ count: '3', workdir: activeWorkdir || '', orchestration_id: activeConversationId || '' });
      preview = await json(`/orchestrator/versions/preview?${query}`);
    } catch (error) {
      await LoroDialog.alert({ title: t('Several versions'), message: error.message });
      return;
    }
    const who = preview.versions || [];
    if (who.length < 2) {
      await LoroDialog.alert({ title: t('Several versions'), message: preview.reason || t('Several versions need two executors of different engines available now.') });
      return;
    }
    const counts = (preview.counts || [2, 3]).filter((n) => n <= who.length);
    const first = Math.min(preview.default || 2, who.length);
    const quota = (v) => (v.remaining_percent == null ? t('quota unknown') : t(`${v.remaining_percent}% of quota left`));
    const costText = (n) => t(`Each version is the whole task done again by another engine, in its own copy: about ${n} times the cost of doing it once, plus one turn of the reviewer that compares them. Nothing is applied until you choose. Engines: ${who.slice(0, n).map((v) => `${engineName(v.engine)} (${quota(v)})`).join(', ')}.`);
    const answer = await LoroDialog.form({
      title: t('Several versions'), ok: t('Make the versions'),
      fields: [
        { type: 'note', label: costText(first) },
        ...(counts.length > 1 ? [{ name: 'count', type: 'select', label: t('How many versions'), value: String(first),
          options: counts.map((n) => [String(n), String(n)]),
          onChange: (value, node) => { const note = node.querySelector('.lo-modal__help'); if (note) note.textContent = costText(Number(value)); } }] : []),
        { name: 'verification', label: t('Check to run in each copy (optional)'), placeholder: t('For example: npm test') },
      ],
    });
    if (!answer) return;
    const count = Number(answer.count || first);
    input.value = '';
    messages.push({ role: 'user', text: `${t('Several versions')}: ${text}`, atts: [], steps: [], streaming: false });
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: t('Thinking…') });
    isStreaming = true;
    updateButtons();
    renderMessages();
    execute(text, { kind: 'versions', count, verification: String(answer.verification || '').trim() });
  }

  const versionTokens = (item) => Number((item.usage || {}).total_tokens || 0);
  const versionStatus = (set) => ({ applied: LoroI18n.t(`Version ${set.chosen} applied`), discarded: LoroI18n.t('All discarded') }[set.status] || LoroI18n.t('Waiting for your choice'));

  /** The card under the answer: how many versions, which one the reviewer recommends, and «Compare». */
  function versionsCard(m, idx) {
    const set = m.versions;
    if (!set || !(set.items || []).length) return '';
    const t = LoroI18n.t;
    const best = set.items.find((item) => item.n === set.recommended);
    const line = best ? t(`The reviewer recommends version ${best.n} (${engineName(best.engine)}). You decide.`) : t('The reviewer did not recommend any. You decide.');
    return `<div class="rounded-xl bg-surface-container border ${set.status === 'pending' ? 'border-primary/50' : 'border-outline-variant'} p-3 flex flex-col gap-2" data-orch-versions="${esc(set.id)}">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="inline-flex items-center gap-2 font-label text-[13px] font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">compare</span>${esc(t(`${set.items.length} versions`))}</span>
        <span class="text-[11px] text-on-surface-variant">${esc(versionStatus(set))}</span>
      </div>
      <span class="font-body text-[12.5px] text-on-surface-variant">${esc(line)}</span>
      ${set.message ? `<span class="font-body text-[12px] text-on-surface-variant break-words">${esc(set.message)}</span>` : ''}
      <div class="flex flex-wrap gap-2 pt-1">
        <button type="button" onclick="LoroOrch.openVersions(${idx})" class="btn btn-sm ${set.status === 'pending' ? 'btn-primary' : 'btn-outline'}">${esc(t('Compare versions'))}</button>
      </div>
    </div>`;
  }

  /** One column: engine, Git summary, check, tokens, report and diff, and «Apply this one». */
  function versionColumn(set, item, last) {
    const t = LoroI18n.t;
    const stat = item.stat || {};
    const recommended = item.n === set.recommended;
    const chosen = set.status === 'applied' && item.n === set.chosen;
    const canApply = set.status === 'pending' && (item.files || []).length > 0;
    const block = (title, body) => `<section class="flex flex-col gap-1"><h3 class="font-label text-[11px] uppercase tracking-wide text-on-surface-variant">${esc(title)}</h3>${body}</section>`;
    const pre = (text) => `<pre class="lo-version-pre font-code">${esc(text)}</pre>`;
    const summary = (item.files || []).length
      ? `<p class="font-body text-[12.5px] text-on-surface">${esc(t(`${stat.files} file(s) · +${stat.added} −${stat.removed}`))}</p>${pre(item.summary || '')}`
      : `<p class="font-body text-[12.5px] text-on-surface-variant">${esc(t('No file changes.'))}</p>`;
    return `<article class="lo-version${last ? ' lo-version-last' : ''}${recommended ? ' lo-version--recommended' : ''}" aria-label="${esc(t(`Version ${item.n}`))}">
      <header class="flex flex-col gap-1">
        <div class="flex flex-wrap items-center gap-2">
          <span class="font-label text-[14px] font-semibold text-on-surface">${esc(t(`Version ${item.n}`))}</span>
          ${recommended ? `<span class="badge badge-secondary badge-sm text-on-primary-container">${esc(t('Recommended'))}</span>` : ''}
          ${chosen ? `<span class="badge badge-info badge-sm text-on-secondary-container">${esc(t('This one was applied'))}</span>` : ''}
        </div>
        <span class="font-code text-[11.5px] text-on-surface-variant truncate">${esc([engineName(item.engine), LoroModels.current(item.model), item.executor_id].filter(Boolean).join(' · '))}</span>
        ${item.failed ? `<span class="font-body text-[12px] text-error break-words">${esc(t('The executor failed: {}').replace('{}', item.error || ''))}</span>` : ''}
      </header>
      ${block(t('Git summary'), summary)}
      ${block(t('Check'), item.check ? pre(item.check) : `<p class="font-body text-[12.5px] text-on-surface-variant">${esc(set.verification ? t('It did not run.') : t('No check was asked for.'))}</p>`)}
      ${block(t('Tokens'), `<p class="font-code text-[12.5px] text-on-surface">${versionTokens(item) ? versionTokens(item).toLocaleString() : '—'}</p>`)}
      <details class="lo-version-more"><summary>${esc(t('Its report'))}</summary>${pre(item.report || '')}</details>
      ${(item.files || []).length ? `<details class="lo-version-more"><summary>${esc(t('Its diff'))}</summary>${pre(item.diff || '')}${item.diff_clipped ? `<p class="font-body text-[11.5px] text-on-surface-variant">${esc(t('The diff is cut; the whole one is in its copy until you choose.'))}</p>` : ''}</details>` : ''}
      ${item.patch ? `<p class="font-body text-[11.5px] text-on-surface-variant break-all">${esc(t('Patch kept in {}').replace('{}', item.patch))}</p>` : ''}
      <div class="mt-auto pt-2">
        <button type="button" data-apply-version="${item.n}" ${canApply ? '' : 'disabled'} class="btn btn-primary btn-sm">${esc(t('Apply this one'))}</button>
      </div>
    </article>`;
  }

  /** The versions side by side, one per column with draggable dividers (stacked when the window is narrow). */
  function openVersions(idx) {
    const m = messages[idx];
    if (!m?.versions) return;
    const t = LoroI18n.t;
    // Panel width and the narrow breakpoint (decided on 2026-12-11); the narrow one is the same as the «Live view» tab.
    const view = LoroDialog.panel({ title: t('Several versions'), icon: 'compare', width: 1200, subtitle: m.versions.goal || '' });
    const draw = () => {
      const set = m.versions;
      const reviewer = set.reviewer?.engine ? t(`Recommendation of the reviewer (${engineName(set.reviewer.engine)}), who only read the versions. You decide.`) : '';
      view.body.innerHTML = `<div class="flex flex-col gap-3 min-h-0">
        <section class="card card-bordered bg-base-100 p-3 flex flex-col gap-1">
          <span class="font-label text-[12px] font-semibold text-on-surface">${esc(t('Recommendation'))} · <span class="font-normal text-on-surface-variant">${esc(versionStatus(set))}</span></span>
          ${reviewer ? `<span class="font-body text-[11.5px] text-on-surface-variant">${esc(reviewer)}</span>` : ''}
          <div class="font-body text-[13px] text-on-surface whitespace-pre-wrap break-words" data-no-i18n>${esc(set.recommendation || t('Nobody could compare the versions. Look at them and choose one.'))}</div>
          ${set.message ? `<span class="font-body text-[12px] text-on-surface-variant break-words">${esc(set.message)}</span>` : ''}
        </section>
        <div class="lo-versions" data-count="${set.items.length}" data-no-i18n>${set.items.map((item, i) => versionColumn(set, item, i === set.items.length - 1)).join('')}</div>
      </div>`;
      const grid = view.body.querySelector('.lo-versions');
      const wide = () => grid.classList.toggle('lo-versions--wide', grid.offsetWidth >= 760);
      new ResizeObserver(wide).observe(grid);
      wide();
      // Every divider is draggable: the first column from the left and, with three, the last from the right.
      LoroSplit.attach(grid, { name: 'versions-first', label: t('Width of the first version'), min: 240, minRest: () => 240 * (set.items.length - 1), target: '.lo-version' });
      if (set.items.length > 2) {
        LoroSplit.attach(grid, { name: 'versions-last', label: t('Width of the last version'), min: 240, minRest: () => 240 + grid.querySelector('.lo-version').offsetWidth, edge: 'end', target: '.lo-version-last' });
      }
      view.setFooter(set.status === 'pending'
        ? `<button type="button" data-discard-versions class="btn btn-error btn-sm">${esc(t('Discard all'))}</button>`
        : '');
    };
    const resolve = async (path, body) => {
      try {
        const data = await json(`/orchestrations/${encodeURIComponent(activeConversationId)}/versions/${encodeURIComponent(m.versions.id)}/${path}`,
          { method: 'POST', body: JSON.stringify(body || {}) });
        m.versions = data.versions;
        draw();
        renderMessages();
      } catch (error) {
        await LoroDialog.alert({ title: t('Could not complete'), message: error.message });
      }
    };
    view.dialog.addEventListener('click', async (event) => {
      const apply = event.target.closest('[data-apply-version]');
      if (apply && !apply.disabled) {
        const n = Number(apply.dataset.applyVersion);
        const sure = await LoroDialog.confirm({ title: t(`Apply version ${n}?`),
          message: t('Its changes go into the project. The other versions are kept as patches and every copy is removed.'), ok: t('Apply this one') });
        if (sure) await resolve('apply', { version: n });
        return;
      }
      if (event.target.closest('[data-discard-versions]')) {
        const sure = await LoroDialog.confirm({ title: t('Discard all the versions?'),
          message: t('Nothing goes into the project. Every version is kept as a patch and its copy is removed.'), ok: t('Discard all'), danger: true });
        if (sure) await resolve('discard');
      }
    });
    draw();
  }

  // ----- 73: the plan the owner approves before anything is delegated -----------------------------------

  /** The answer whose plan waits for the owner: the last message, finished. */
  function pendingPlanMessage() {
    const m = messages[messages.length - 1];
    return isActive() && m && m.role === 'assistant' && !m.streaming && m.plan?.status === 'pending' ? m : null;
  }

  /** The plan as a card under the principal's answer: its tasks by step, the engine of each and the estimated rounds;
   * while it waits, «Go ahead», «Change» and «Cancel». */
  function planCard(m, idx) {
    const plan = m.plan;
    if (!plan || !(plan.items || []).length) return '';
    const t = LoroI18n.t;
    const waiting = !isStreaming && pendingPlanMessage() === m && idx === messages.length - 1;
    const status = { approved: t('Plan approved'), cancelled: t('Plan cancelled'), replaced: t('Plan changed') }[plan.status] || t('Waiting for your answer');
    const steps = [...new Set(plan.items.map((item) => item.step))];
    const rows = steps.map((step) => {
      const items = plan.items.filter((item) => item.step === step);
      const together = items.length > 1 ? ` · ${esc(t('at the same time'))}` : '';
      return `<li class="flex flex-col gap-1"><span class="font-label text-[11px] uppercase tracking-wide text-on-surface-variant">${esc(t(`Step ${step}`))}${together}</span>
        ${items.map((item) => `<span class="flex items-start gap-2 rounded-lg border border-outline-variant/60 bg-surface-container-low px-2.5 py-1.5">
          <span class="font-code text-[11px] text-on-surface-variant shrink-0 pt-0.5">${esc(item.n)}</span>
          <span class="min-w-0 flex-1"><span class="block font-body text-[13px] text-on-surface break-words" title="${esc(item.instruction)}">${esc(item.title)}</span>
            <span class="block truncate font-code text-[11px] text-on-surface-variant">${esc([item.executor_id, engineName(item.engine), LoroModels.current(item.model)].filter(Boolean).join(' · ') || t('No executor available now'))}</span>
            ${item.after?.length ? `<span class="block font-body text-[11px] text-on-surface-variant">${esc(t(`Waits for: ${item.after.join(', ')}`))}</span>` : ''}
            ${item.unavailable ? `<span class="block font-body text-[11px] text-warning">${esc(item.unavailable)}</span>` : ''}</span></span>`).join('')}</li>`;
    }).join('');
    const buttons = waiting ? `<div class="flex flex-wrap gap-2 pt-1">
        <button type="button" onclick="LoroOrch.approvePlan()" class="btn btn-primary btn-sm">${esc(t('Go ahead'))}</button>
        <button type="button" onclick="LoroOrch.changePlan()" class="btn btn-outline btn-sm">${esc(t('Change'))}</button>
        <button type="button" onclick="LoroOrch.cancelPlan()" class="btn btn-error btn-sm">${esc(t('Cancel'))}</button>
      </div>` : '';
    return `<div class="rounded-xl bg-surface-container border ${waiting ? 'border-primary/50' : 'border-outline-variant'} p-3 flex flex-col gap-2" data-orch-plan="${esc(plan.id)}">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="inline-flex items-center gap-2 font-label text-[13px] font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">checklist</span>${esc(t('Plan'))}</span>
        <span class="text-[11px] text-on-surface-variant">${esc(status)}</span>
      </div>
      <ol class="flex flex-col gap-2">${rows}</ol>
      <span class="font-body text-[11px] text-on-surface-variant">${esc(t(`Estimated rounds: ${plan.rounds} of ${plan.max_rounds}`))}</span>
      ${buttons}
    </div>`;
  }

  /** «Go ahead»: the plan runs as it was shown. */
  function approvePlan() {
    const m = pendingPlanMessage();
    if (!m || isStreaming) return;
    m.plan = { ...m.plan, status: 'approved' };
    clearReplyTo();
    messages.push({ role: 'user', text: LoroI18n.t('Go ahead with the plan.'), atts: [], steps: [], streaming: false });
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: LoroI18n.t('Thinking…') });
    isStreaming = true;
    updateButtons();
    renderMessages();
    execute('', { plan_action: 'approve', plan_id: m.plan.id });
  }

  /** «Change»: what the owner writes or says next goes to the principal, which redoes the plan. */
  function changePlan() {
    const m = pendingPlanMessage();
    if (!m) return;
    replyTo = { message: m, question: LoroI18n.t('Change the plan'), plan: true };
    renderReplyTo();
    document.getElementById('prompt-input').focus();
  }

  /** «Cancel»: nothing of the plan runs. */
  async function cancelPlan() {
    const m = pendingPlanMessage();
    if (!m || !activeConversationId) return;
    try {
      await json(`/orchestrations/${encodeURIComponent(activeConversationId)}/plans/${encodeURIComponent(m.plan.id)}/cancel`, { method: 'POST' });
      m.plan = { ...m.plan, status: 'cancelled' };
      clearReplyTo();
      renderMessages();
    } catch (error) {
      await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: error.message });
    }
  }

  /** An executor's task, full report and conversation, to read them. */
  async function showDelegation(id) {
    let data;
    try {
      data = await json(`/orchestrations/${encodeURIComponent(activeConversationId)}/delegations/${encodeURIComponent(id)}`);
    } catch (error) {
      await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: error.message });
      return;
    }
    const view = LoroDialog.panel({ title: engineName(data.engine), subtitle: LoroI18n.t('Task, report and conversation of the executor'), icon: 'forum', width: 760 });
    const block = (title, text) => (text ? `<article class="${LoroDialog.ui.card}"><h3 class="font-title text-[13px] font-semibold text-primary">${esc(title)}</h3>
      <div class="mt-1 whitespace-pre-wrap break-words font-body text-[13px] text-on-surface">${esc(text)}</div></article>` : '');
    // C-65: a task still working shows what it said and did so far (also in the background), oldest first.
    const live = Array.isArray(data.activity) && data.activity.length
      ? block(LoroI18n.t('Activity'), data.activity.map((a) => (a.kind === 'text' ? a.text : `· ${a.label || ''} ${a.detail || ''}`)).join('\n\n')) : '';
    view.body.innerHTML = block(LoroI18n.t('Task'), data.instruction) + live + block(LoroI18n.t('Full report'), data.report)
      + (data.messages || []).map((m) => block(m.role === 'user' ? LoroI18n.t('Loro to the executor') : engineName(data.engine),
        [(m.steps || []).filter((s) => s.tool_name).map((s) => `· ${s.label || s.tool_name} ${s.detail || ''}`).join('\n'), m.text].filter(Boolean).join('\n\n'))).join('');
  }

  // ----- history → chat messages ---------------------------------------------------------------

  // CAP-11: what the orchestrator does (delegate, receive a report, apply changes, link commits) is one short
  // line in the bubble, with a chip that opens the task; the full text opens when the line is tapped.
  const eventLine = (icon, line, full, extra = {}) => ({
    kind: 'event', icon, label: line, detail: '', rawDetail: String(full || ''), tone: '',
    key: `orch-${Math.random().toString(36).slice(2)}`, ...extra,
  });

  /** The first line of a task, short: the line says what was delegated, the chip and the tap show all of it. */
  function shortTask(text) {
    const first = String(text || '').split('\n').map((l) => l.replace(/^[#>*\-\s]+/, '').trim()).find(Boolean) || '';
    return first.length > 80 ? `${first.slice(0, 79)}…` : first;
  }

  function usageShort(u) {
    if (!u || typeof u !== 'object') return '';
    const n = Number(u.new_tokens || u.total_tokens || 0);
    const p = Number(u.processed_tokens || 0);
    if (!n && !p) return '';
    const nf = new Intl.NumberFormat(LoroI18n.locale(), { notation: 'compact', maximumFractionDigits: 1 });
    return p > n ? `${nf.format(n)} ${LoroI18n.t('new')} / ${nf.format(p)} proc.` : `${nf.format(n || p)} tokens`;
  }

  /** «Delegated to Codex · <task>», from the live event or the saved row (same fields). */
  function delegationLine(d) {
    const why = [d.reason, d.selection_reason].filter(Boolean).join(' · ');
    const task = shortTask(d.title || d.instruction);  // ORQ-VISTA-2: the title the principal gave the task
    const waits = waitsFor(d);
    return eventLine('assignment', LoroI18n.t(`Delegated to ${engineName(d.engine)}`) + (task ? ` · ${task}` : '') + (waits ? ` · ${waits}` : ''),
      why ? `${why}\n\n${d.instruction}` : d.instruction, { delegationId: d.delegation_id });
  }

  /** 74: «Waits for: …», the tasks of its turn a task waits (or waited) for; '' when none. */
  function waitsFor(d) {
    const titles = (d.after_titles || []).map((title) => shortTask(title)).filter(Boolean);
    return titles.length ? LoroI18n.t(`Waits for: ${titles.join(', ')}`) : '';
  }

  /** 74: a task that waits for others of its turn; Loro starts it on its own when they end as done. */
  function waitingLine(d) {
    const task = shortTask(d.instruction);
    return eventLine('hourglass_top', waitsFor(d) + (task ? ` · ${task}` : ''), d.instruction);
  }

  const FINISHED = {
    done: ['check_circle', 'success', (name) => LoroI18n.t(`${name} finished · done`)],
    done_with_problems: ['report', 'warning', (name) => LoroI18n.t(`${name} finished · done with problems`)],
    not_done: ['cancel', 'error', (name) => LoroI18n.t(`${name} finished · not done`)],
  };

  /** A report as lines: how the executor finished, then the changes applied and the commits linked, if any. */
  function reportLines(r) {
    const name = engineName(r.engine);
    const files = r.files || [];
    const note = [LoroModels.name(r.model), usageShort(r.usage)].filter(Boolean).join(' · ');
    // The final review is not a task: its card has no «View task» (it would open another executor's task).
    const task = { delegationId: r.review ? undefined : r.delegation_id, note };
    if (r.skipped) return [eventLine('block', LoroI18n.t('Task not started'), r.text, { tone: 'warning' })];
    // The files go with «Applied…» when the changes were applied; otherwise with the report itself.
    const paths = r.applied && files.length ? [] : files;
    let first;
    // C-64: the owner stopped it with «Stop»: not a failure of its engine (Observación 1, pruebas web 2).
    if (r.stopped_by_owner) first = eventLine('stop_circle', LoroI18n.t('Stopped by you'), r.text, { ...task, paths });
    else if (r.failed) first = eventLine('error', LoroI18n.t(`${name} failed`), r.text, { ...task, tone: 'error', paths });
    else if (r.review) first = eventLine('rate_review', LoroI18n.t(`Final review by ${name}`), r.text, { ...task, paths });
    else {
      const [icon, tone, line] = FINISHED[r.status] || ['fact_check', '', (who) => LoroI18n.t(`${who} finished`)];
      first = eventLine(icon, line(name), r.text, { ...task, tone, paths });
    }
    const lines = [first];
    if (r.applied && files.length) {
      lines.push(eventLine('call_merge', LoroI18n.t(`Applied the changes of ${name} · ${files.length} file(s)`), '',
        { delegationId: r.delegation_id, paths: files, tone: 'success' }));
    }
    const commits = Number(r.commits) || 0;
    if (commits > 0) lines.push(eventLine('commit', LoroI18n.t(`Linked ${commits} commit(s) of ${name}`), '', { delegationId: r.delegation_id }));
    return lines;
  }

  /** A notice of the orchestrator (agent change, task not started, executor failed): its kind, then its first line. */
  function noticeLine(icon, label, text, tone) {
    const first = shortTask(text);
    return eventLine(icon, first ? `${label} · ${first}` : label, text, { tone });
  }

  /**
   * CAP-13: what the team says to each other, one short line each (live `team_message` events and saved `team`
   * rows carry the same fields). Texts are the agents' own: the line shows its start, the tap shows all of it.
   */
  function teamLine(e) {
    const who = e.executor_id || LoroI18n.t('Executor');
    const text = String(e.text || '');
    const task = { delegationId: e.delegation_id || undefined };
    const line = (icon, label, full = text, tone = '') => {
      const first = shortTask(text);
      return eventLine(icon, first ? `${label} · ${first}` : label, full, { ...task, tone });
    };
    switch (e.kind) {
      case 'note': return line('sticky_note_2', LoroI18n.t(`Board note from ${who}`));
      case 'question': return line('contact_support', LoroI18n.t(`${who} asks the principal`),
        (e.options || []).length ? `${text}\n\n${e.options.join(' / ')}` : text);
      case 'answer': return e.by === 'owner' ? line('person', LoroI18n.t(`You answered ${who}`)) : line('reply', LoroI18n.t(`The principal answers ${who}`));
      case 'message': return line('chat', LoroI18n.t(`The principal writes to ${who}`));
      case 'owner_question': return line('front_hand', LoroI18n.t('Question for you'),
        (e.options || []).length ? `${text}\n\n${e.options.join(' / ')}` : text, 'warning');
      case 'timeout': return line('timer_off', LoroI18n.t(`No answer for ${who}: it chooses the most prudent option`), '');
      case 'owner_timeout': return line('timer_off', LoroI18n.t(`No answer from you: that part of ${who} stopped`), '', 'warning');
      case 'owner_dismissed': return line('schedule', LoroI18n.t(`You left the question of ${who} for later`), '');
      case 'decision': {
        const full = [e.question ? `${e.question} → ${text || LoroI18n.t('(not stated)')}` : text, (e.files || []).join(', ')].filter(Boolean).join('\n');
        return eventLine('gavel', LoroI18n.t(`${who} decided without an answer`) + (text ? ` · ${shortTask(text)}` : ''), full, { ...task, tone: 'warning' });
      }
      case 'decision_closed': return line('task_alt', LoroI18n.t('Decision reviewed'), text, 'success');
      case 'board_closed': return line('block', LoroI18n.t('The team board closed for this round'), '');
      default: return line('groups', LoroI18n.t('Team notice'));
    }
  }


  /* C-82: files the principal sent in one answer. A file sent again (same name, say a new APK after a background
     report) replaces the earlier card instead of showing twice. */
  function withSentFiles(known, sent) {
    const key = (f) => f.filename || f.name || f.id;
    const names = new Set(sent.map(key));
    const out = known.filter((f) => !names.has(key(f)));
    for (const f of sent) if (!out.some((k) => k.id === f.id)) out.push(f);
    return out;
  }

  function historyLines(m) {
    const meta = m.meta || {};
    if (m.role === 'team') return [teamLine({ ...meta, text: m.text })];
    if (m.role === 'delegation') return [delegationLine({ ...meta, instruction: m.text })];
    if (m.role === 'waiting') return [waitingLine({ ...meta, instruction: m.text })];
    if (m.role === 'report') return reportLines({ ...meta, text: m.text });
    if (m.role === 'scope_warning') return [eventLine('warning', LoroI18n.t('Files outside the scope'), m.text, { tone: 'warning' })];
    if (m.role === 'notice') return [noticeStep(m.text, meta.context)];
    if (meta.substitution) return [noticeLine('swap_horiz', LoroI18n.t('Agent change'), m.text, '')];
    if (meta.quota_guard) return [noticeLine('block', LoroI18n.t('Task not started'), m.text, 'warning')];
    return [noticeLine('warning', LoroI18n.t('Notice'), m.text, 'warning')];
  }

  async function openConversation(id) {
    const data = await json(`/orchestrations/${encodeURIComponent(id)}`);
    localStorage.setItem(LAST_KEY, id);
    shownId = id;
    setTeam(data.team);
    const out = [];
    let assistant = null;
    const flush = () => { if (assistant) out.push(assistant); assistant = null; };
    const current = () => (assistant ||= { role: 'assistant', text: '', steps: [], streaming: false, atts: [] });
    for (const m of data.messages || []) {
      if (m.role === 'user') { flush(); out.push({ role: 'user', text: m.text, steps: [], atts: withSentFiles([], m.meta?.attachments || []) }); continue; }
      if (m.role === 'principal') {
        const a = current();
        a.text = a.text ? `${a.text}\n\n${m.text}` : m.text;
        // C-44: the card the principal asked with stays until the user answers; a later turn of the
        // principal (a report arriving, say) only replaces it when it asks again.
        if (m.meta?.questions?.length) a.questions = m.meta.questions;
        if (m.meta?.plan) a.plan = m.meta.plan;  // 73: the plan, with its status
        if (m.meta?.versions) a.versions = m.meta.versions;  // 67: the versions, with their status
        if (m.meta?.review_state) a.reviewState = m.meta.review_state;  // the badge of the adversarial review
        a.atts = withSentFiles(a.atts, m.meta?.attachments || []);  // C-47: files the principal sent, as downloads
        continue;
      }
      if (m.role === 'error' && !m.meta?.substitution && !m.meta?.quota_guard && !assistant) {
        current().text = `⚠️ ${m.text}`;
        continue;
      }
      current().steps.push(...historyLines(m));
    }
    flush();
    working.clear();
    backgroundCount = data.background || 0;
    const backgroundSince = data.background_since ? Date.parse(data.background_since) : 0;
    const startedAt = data.running ? Date.now() : backgroundCount ? backgroundSince || Date.now() : 0;
    setStatus(data.running ? LoroI18n.t('The principal is working') : '', startedAt);
    const answer = out[out.length - 1];
    if (data.sandbox && answer && answer.role === 'assistant') answer.sandbox = { ...data.sandbox, state: null };
    showMeter(data.context_usage);
    showBatches(data.batches);
    if (data.compact_hint && !data.running) offerLongConversation(data.compact_hint, id); else hideLongConversation();
    return { messages: out, orchestration: data.orchestration, running: data.running };
  }

  // ----- live events → the chat's own event handler ----------------------------------------------

  let segment = 0;  // where the principal's current text segment starts in the bubble

  function lastAssistant() {
    const last = messages[messages.length - 1];
    return last && last.role === 'assistant' ? last : null;
  }

  function onEvent(ev) {
    trackStatus(ev);
    const last = lastAssistant();
    const role = ev.agent_role;
    switch (ev.type) {
      case 'orchestration':
        if (shownId !== ev.orchestration_id) { shownId = ev.orchestration_id; setTeam([]); }
        activeConversationId = ev.orchestration_id;
        localStorage.setItem(LAST_KEY, ev.orchestration_id);
        // C-79: a new orchestration (or one continued from another agent) takes its folder right away.
        openOrchestrationWorkdir = LoroKnowledge.workdirOnStart(ev.orchestration_id, ev.workdir, sentWorkdir, openOrchestrationWorkdir);
        handleWsEvent({ type: 'init', conversation_id: ev.orchestration_id });
        LoroKnowledge.refresh();
        loadConversations();
        return;
      case 'principal_note':
        if (last) { last.text = ev.text || ''; segment = last.text.length; renderMessages(); }
        return;
      case 'plan':
        if (last) {
          last.plan = ev.plan;
          // 73: the new plan replaces the one that waited; the server already marked it «replaced».
          for (const other of messages) if (other !== last && other.plan?.status === 'pending') other.plan = { ...other.plan, status: 'replaced' };
          renderMessages();
        }
        return;
      case 'versions':
        if (last) { last.versions = ev.versions; renderMessages(); }
        return;
      case 'delegation':
        if (last) {
          last.steps.push(delegationLine(ev));
          last.status = LoroI18n.t(`${engineName(ev.engine)} is working…`);
          renderMessages();
        }
        return;
      case 'delegation_waiting':
        if (last) { last.steps.push(waitingLine(ev)); renderMessages(); }
        return;
      case 'delegation_not_started':
        if (last) { last.steps.push(noticeLine('block', LoroI18n.t('Task not started'), ev.message, 'warning')); renderMessages(); }
        return;
      case 'scope_warning':
        if (last) { last.steps.push(eventLine('warning', LoroI18n.t('Files outside the scope'), ev.message, { tone: 'warning' })); renderMessages(); }
        return;
      case 'team_message':  // CAP-13: what the team says while it works
        if (last) { last.steps.push(teamLine(ev)); renderMessages(); }
        return;
      case 'report':
        if (last) {
          if (ev.review) LoroReviewSteps.finish(last.steps);
          last.steps.push(...reportLines(ev));
          last.status = LoroI18n.t('The principal is reviewing the result…');
          segment = last.text.length;
          renderMessages();
        }
        return;
      case 'substitution':
      case 'quota_guard':
      case 'executor_unavailable':
      case 'executor_error':
        if (last) {
          const blocked = ev.type === 'quota_guard' || ev.type === 'executor_unavailable';
          const icon = ev.type === 'substitution' ? 'swap_horiz' : blocked ? 'block' : 'error';
          const label = ev.type === 'substitution' ? LoroI18n.t('Agent change') : blocked ? LoroI18n.t('Task not started') : LoroI18n.t('The executor failed');
          last.steps.push(noticeLine(icon, label, ev.message, ev.type === 'substitution' ? '' : blocked ? 'warning' : 'error'));
          renderMessages();
        }
        return;
      case 'status':
        if (role === 'executor' && last) {
          if (LoroReviewSteps.isGeneric(ev)) return;  // the engine's bare «agent response» marker is no step
          const formatted = formatStepEvent(ev.tool_name || ev.state || LoroI18n.t('Working'), ev.detail || '', ev.label, ev.icon);
          // Parallel tasks interleave their steps (even two of the same executor): the key is the task (`delegation_id`),
          // its attempt (each executor replacement) and the step; an old event without it falls back to executor + round.
          const key = ev.delegation_id
            ? `exec-${ev.delegation_id}-${ev.attempt ?? 0}-${ev.step_index ?? last.steps.length}`
            : `exec-${ev.executor_id || ''}-${ev.round}-${ev.step_index ?? last.steps.length}`;
          if (LoroReviewSteps.isReview(ev)) {  // the reviewer's steps fold into one «Final review · <engine>» line
            const engine = engineName(ev.executor_engine);
            const inner = { kind: 'tool', ...formatted, key, output: ev.output || '', paths: ev.paths || [], command: ev.command || '',
              exitCode: ev.exit_code, phase: ev.step_state || '' };
            LoroReviewSteps.fold(last.steps, ev, inner, engine ? `${LoroI18n.t('Final review')} · ${engine}` : LoroI18n.t('Final review'));
            last.status = LoroI18n.t('Final review');
            renderMessages();
            return;
          }
          const existing = last.steps.find((s) => s.key === key);
          const row = { kind: 'tool', ...formatted, label: `${ev.executor_id || LoroI18n.t('Executor')} · ${formatted.label}`, key, output: ev.output || '',
            paths: ev.paths || [], command: ev.command || '', exitCode: ev.exit_code, phase: ev.step_state || '' };
          if (existing) Object.assign(existing, row); else last.steps.push(row);
          last.status = `${LoroI18n.t('Executor')}: ${formatted.shortStatus}`;
          renderMessages();
          return;
        }
        handleWsEvent(ev);
        return;
      case 'delta':
        if (role === 'executor') return;  // the executor's text arrives as its report
        if (last && segment && last.text.length === segment) last.text += '\n\n';
        handleWsEvent(ev);
        return;
      case 'init':
        return;  // child sessions: the conversation here is the orchestration
      case 'context_notice':
        // A compaction says it in the bubble itself; a new conversation is a step of the answer.
        if (last && ev.context !== 'compacted') { last.steps.push(noticeStep(ev.message, ev.context)); renderMessages(); }
        showMeter(null);
        return;
      case 'done': {
        if (last) LoroReviewSteps.finish(last.steps);  // a review that could not run leaves no verdict: its spinner stops
        if (last && ev.review_state) last.reviewState = ev.review_state;  // the badge of the adversarial review
        // The orchestrator shows its own meter and notice (C-48), not the chat's ones.
        const { compact_hint: hint, context_usage: gauge, context_notice: notice, ...rest } = ev;
        handleWsEvent({ ...rest, conversation_id: ev.orchestration_id || activeConversationId });
        drawRunning();  // CAP-27: the principal's answer is complete; the tasks it left show under it
        if (notice) showMeter(null); else if (gauge) showMeter(gauge);
        if (hint && !notice) offerLongConversation(hint, ev.orchestration_id || activeConversationId);
        refreshBatches(ev.orchestration_id || activeConversationId);
        checkSuggestions();
        return;
      }
      default:
        handleWsEvent(ev);
    }
  }

  /**
   * One SSE request of a turn. [resuming] is the recovery (C-81) that follows the same turn again after a drop: it
   * keeps the bubble and its segment, and only it may go on with the recovery; any other stream replaces it.
   */
  async function stream(path, options, confirmedPrincipal = false, resuming = null) {
    if (!resuming) stopRecovery();
    aborter = new AbortController();
    const mine = aborter;
    if (resuming) resuming.aborter = mine;  // a newer stream stops this one (never two followers)
    else segment = 0;
    let ended = false;
    let dropped = false;  // the connection broke while following: the turn may still be running
    let accepted = false;
    const reattaching = path.includes('/events');
    const seqAtStart = lastSeq;
    try {
      const res = await apiFetch(path, { ...options, signal: aborter.signal });
      if (!res.ok) {
        const problem = await res.json().catch(() => ({}));
        if (res.headers.get('X-Loro-Error') === 'orchestration_working' && lastSent && isActive()) {
          // Still working (C-32): the message goes back to the queue instead of being lost behind an error.
          ended = true;
          queueWhatWasRefused();
          return;
        }
        if (problem.code === 'principal_changed' && !confirmedPrincipal) {
          // The profile now names another principal: the user decides whether this conversation moves to it.
          const sure = await LoroDialog.confirm({
            title: LoroI18n.t('Change the principal?'),
            message: LoroI18n.t('The orchestrator profile now uses another principal ({}). This conversation would continue with it, with a summary of what happened. Continue?').replace('{}', engineName(problem.to)),
            ok: LoroI18n.t('Change and continue'),
          });
          if (sure) {
            const body = { ...JSON.parse(options.body), confirm_principal_change: true };
            ended = true;  // the repeated request reports its own end
            return stream(path, { ...options, body: JSON.stringify(body) }, true);
          }
          throw new Error(LoroI18n.t('Not sent: the principal of the profile changed.'));
        }
        if (problem.code === 'work_running' && !confirmedPrincipal) {
          backgroundCount = problem.background || 1;
          if (await confirmWithWork('compact')) {
            ended = true;
            return stream(path, { ...options, body: JSON.stringify({ ...JSON.parse(options.body || '{}'), confirm: true }) }, true);
          }
          throw new Error(LoroI18n.t('Not compacted: tasks are still working in the background.'));
        }
        throw new Error(problem.detail || `Error ${res.status}`);
      }
      accepted = true;
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.seq) lastSeq = Math.max(lastSeq, Number(ev.seq) || 0);
          if (['done', 'error', 'cancelled'].includes(ev.type)) ended = true;
          if (isActive()) onEvent(ev);
        }
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        window.LoroReport?.('orquestador', err.message);
        // C-81: a turn the server took (accepted, or a re-attach) may still run: it is followed again.
        if (accepted || reattaching) dropped = true;
        else {
          if (isActive()) handleWsEvent({ type: 'error', message: err.message });
          ended = true;
        }
      }
    } finally {
      // A stream that a newer one replaced leaves `aborter` and `following` to it.
      if (aborter === mine) { aborter = null; following = null; }
      if (!ended && isActive()) afterDrop({ dropped: dropped || (accepted && !mine.signal.aborted), reattaching, resuming, progressed: lastSeq > seqAtStart });
    }
  }

  // ----- C-81: a dropped stream follows the same turn again -------------------------------------------

  const REATTACH_DELAYS_MS = [1000, 2000, 4000, 8000, 15000];
  const REATTACH_STEADY_MS = 30000;
  const REATTACH_GIVE_UP_MS = 120000;

  /** The wait before attempt number `attempt` (0 = the first): 1, 2, 4, 8 and 15 s, then every 30 s. */
  function reattachDelay(attempt) {
    return attempt < REATTACH_DELAYS_MS.length ? REATTACH_DELAYS_MS[attempt] : REATTACH_STEADY_MS;
  }

  /**
   * After asking the server about the orchestration: `running` is its flag, or null when the server could not be
   * reached; `unreachableMs` is how long it has been unreachable. 'reattach' follows the same turn by its events,
   * 'reload' reopens the history (the turn ended), 'wait' asks again later, 'give_up' shows the usual notice.
   */
  function reattachStep(running, unreachableMs) {
    if (running === true) return 'reattach';
    if (running === false) return 'reload';
    return unreachableMs >= REATTACH_GIVE_UP_MS ? 'give_up' : 'wait';
  }

  /** Back in touch with the server: whether the open orchestration must be reopened (it re-attaches a running turn). */
  function reopenOnReconnect(running, following, hasMessages, broken) {
    return !following && (running || !hasMessages || broken);
  }

  let recovery = null;  // { id, attempt, unreachableSince, timer, aborter }: the dropped turn being followed again
  let brokenByDrop = null;  // the orchestration whose answer a drop left with the connection notice

  function stopRecovery() {
    if (!recovery) return;
    const r = recovery;
    recovery = null;
    clearTimeout(r.timer);
    r.aborter?.abort();
  }

  const dropNotice = () => LoroI18n.t('The connection dropped. Open the conversation to reattach.');

  function showReconnecting() {
    const last = lastAssistant();
    if (!last) return;
    last.streaming = true;
    last.status = LoroI18n.t('Reconnecting…');
    renderMessages();
  }

  /** The stream ended without the end of the turn. */
  function afterDrop({ dropped, reattaching, resuming, progressed }) {
    if (resuming) {
      if (recovery !== resuming) return;  // a newer stream took over
      following = resuming.id;
      if (progressed) resuming.attempt = 0;  // it was following again: a new drop starts with the short waits
      showReconnecting();
      scheduleRetry(resuming);
      return;
    }
    const id = activeConversationId;
    // A new turn whose request got no events cannot be followed: its message could be lost behind a reload.
    if (!dropped || !id || !(reattaching || lastSeq > 0)) {
      handleWsEvent({ type: 'error', message: dropNotice() });
      return;
    }
    recovery = { id, attempt: 0, unreachableSince: 0, timer: null, aborter: null };
    following = id;  // follow() must not open a second stream meanwhile
    isStreaming = true;
    updateButtons();
    showReconnecting();
    scheduleRetry(recovery);
  }

  function scheduleRetry(r, now = false) {
    clearTimeout(r.timer);
    r.timer = setTimeout(() => retryOnce(r), now ? 0 : reattachDelay(r.attempt++));
  }

  async function retryOnce(r) {
    if (recovery !== r) return;
    if (!isActive() || activeConversationId !== r.id) { stopRecovery(); following = null; return; }
    let running = null;
    try {
      const res = await apiFetch(`/orchestrations/${encodeURIComponent(r.id)}`, { cache: 'no-store' });
      if (res.ok) running = Boolean((await res.json()).running);
      else if (res.status === 404) running = false;
    } catch (_) { /* unreachable: running stays null */ }
    if (recovery !== r) return;
    const now = Date.now();
    r.unreachableSince = running === null ? (r.unreachableSince || now) : 0;
    const step = reattachStep(running, r.unreachableSince ? now - r.unreachableSince : 0);
    if (step === 'wait') { scheduleRetry(r); return; }
    recovery = null;
    following = null;
    if (step === 'give_up') {
      brokenByDrop = r.id;
      handleWsEvent({ type: 'error', message: dropNotice() });
    } else if (step === 'reload') {
      await reloadAfterDrop(r.id);
    } else {
      recovery = r;
      following = r.id;
      // The same turn, by its events after the last one shown (never the send path: the message is not sent again).
      stream(`/orchestrations/${encodeURIComponent(r.id)}/events?after_seq=${lastSeq}`, {}, false, r);
    }
  }

  /** The turn ended while the stream was down: its history has the final answer, without a duplicated bubble. */
  async function reloadAfterDrop(id) {
    isStreaming = false;
    rewind();
    runSeqShown = 0;
    try {
      await openOrchestration(id, false);
      if (brokenByDrop === id) brokenByDrop = null;
    } catch (_) {
      brokenByDrop = id;
      isStreaming = true;  // the bubble is still the streaming one: the error closes it
      handleWsEvent({ type: 'error', message: dropNotice() });
      return;
    }
    updateButtons();
    flushQueue();
  }

  /**
   * C-81: back in touch with the server (the socket reconnects, the page is shown again) with orchestration `id`
   * open. A recovery waiting to retry goes now; with nothing following, a running turn is re-attached and an answer
   * a drop left broken is reloaded from the history, even when the chat already shows messages.
   */
  async function resumeOnReconnect(id) {
    if (!isActive() || !id || id !== activeConversationId || isSwitchingEngine) return;
    if (recovery) { if (recovery.id === id) scheduleRetry(recovery, true); return; }
    if (aborter || following) return;  // a stream already follows this turn
    const last = messages[messages.length - 1];
    const broken = brokenByDrop === id || Boolean(last && last.role === 'assistant' && last.streaming);
    let running = false;
    if (messages.length && !broken) {
      try {
        const res = await apiFetch(`/orchestrations/${encodeURIComponent(id)}`, { cache: 'no-store' });
        if (!res.ok) return;
        running = Boolean((await res.json()).running);
      } catch (_) { return; }
      if (id !== activeConversationId || !isActive() || isStreaming) return;
    }
    if (!reopenOnReconnect(running, Boolean(aborter || following || recovery), messages.length > 0, broken)) return;
    if (broken) isStreaming = false;
    rewind();
    runSeqShown = 0;
    try { await openOrchestration(id, false); } catch (_) { return; }
    if (brokenByDrop === id) brokenByDrop = null;
    updateButtons();
    if (!isStreaming) flushQueue();
  }

  // Back in the foreground (a phone that suspended the page): a turn nothing follows is re-attached.
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && typeof sessionReady !== 'undefined' && sessionReady && isActive()) resumeOnReconnect(activeConversationId);
  });

  let lastSeq = 0;
  let sentWorkdir = ''; // the folder the last turn was sent with (C-79)

  /** Send a prompt from the chat composer (messages were already pushed by executePrompt). */
  function execute(prompt, extra = {}) {
    lastSeq = 0;
    sentWorkdir = extra.workdir || activeWorkdir || '';
    following = activeConversationId;
    stream('/orchestrations/stream', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ orchestration_id: activeConversationId || null, prompt, workdir: activeWorkdir || null, ...extra }),
    });
  }

  /** Re-attach to an orchestration that is still running (resumes from lastSeq). */
  function follow(id) {
    if (following === id) return;
    following = id;
    sentWorkdir = ''; // an existing orchestration: its own folder is already known
    isStreaming = true;
    updateButtons();
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: LoroI18n.t('Reconnecting…') });
    renderMessages();
    stream(`/orchestrations/${encodeURIComponent(id)}/events?after_seq=${lastSeq}`, {});
  }

  function stopFollowing() { stopRecovery(); aborter?.abort(); working.clear(); setStatus(''); }

  /** A turn started by the server numbers its events from the beginning. */
  function rewind() { lastSeq = 0; }

  async function cancel() {
    await apiFetch(`/chat/cancel?conversation_id=${encodeURIComponent(activeConversationId || '')}&workdir=${encodeURIComponent(activeWorkdir || '')}`, { method: 'POST' }).catch(() => {});
  }

  async function deleteConversation(id) {
    await json(`/orchestrations/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (localStorage.getItem(LAST_KEY) === id) localStorage.removeItem(LAST_KEY);
  }

  /** Enter from LoroI18n.t('Continue with another agent'): the reviewed packet is the first request. */
  async function startFromRelay({ packet, goal, workdir, source }) {
    if (!isActive()) await selectEngine(ID);
    activeConversationId = null;
    localStorage.removeItem(LAST_KEY);
    messages = [];
    isStreaming = true;
    updateButtons();
    messages.push({ role: 'user', text: packet, atts: [], steps: [], streaming: false });
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: LoroI18n.t('Thinking…') });
    renderMessages();
    execute(packet, { goal, workdir, source });
  }

  // ----- the principal's long conversation (C-48) ------------------------------------------------
  // The principal is a conversation of its engine that rereads its whole history each turn: the bar of the
  // orchestrator says how full it is, and past the chat's threshold a notice offers to compact it (engines that
  // can) or to continue in a new conversation that starts with a summary.

  let backgroundCount = 0;  // tasks working in the background in the open orchestration
  const dismissedHints = new Set();  // orchestrations whose notice the user put off («Not now»)

  const noticeStep = (text, kind) => noticeLine(kind === 'compacted' ? 'compress' : 'restart_alt', LoroI18n.t("Principal's conversation"), text, '');

  function showMeter(gauge) {
    const button = document.getElementById('orch-context');
    if (!button) return;
    button.classList.toggle('hidden', !gauge);
    button.classList.toggle('inline-flex', Boolean(gauge));
    if (!gauge) return;
    // C-68: an icon and the percent; the name and the tokens go in the tooltip and to a screen reader.
    const tone = gauge.percent >= 70 ? 'error' : gauge.percent >= 50 ? 'warning' : 'primary';
    const nf = new Intl.NumberFormat(LoroI18n.locale(), { notation: 'compact', maximumFractionDigits: 1 });
    button.dataset.tone = tone;
    button.style.setProperty('--orch-tone', `var(--lo-${tone})`);
    button.innerHTML = `<span class="material-symbols-outlined" aria-hidden="true">memory</span><span>${gauge.percent} %</span>`;
    button.title = `${LoroI18n.t("Principal's conversation")} ${gauge.percent} %: ${nf.format(gauge.tokens)} / ${nf.format(gauge.window)} tokens`;
    button.setAttribute('aria-label', button.title);
  }

  // ----- C-51: one line per batch (time, tokens, tasks, retries, parallel work) --------------------

  let batchList = [];

  function compactTokens(n) {
    const value = Number(n) || 0;
    if (value < 1000) return String(value);
    if (value < 1e6) return `${Math.round(value / 1000)}k`;
    return `${(value / 1e6).toLocaleString(LoroI18n.locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })}M`;
  }

  function batchDuration(seconds) {
    const s = Math.max(0, Number(seconds) || 0);
    if (s < 60) return `${s} s`;
    const minutes = Math.round(s / 60);
    return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  }

  // «Batch 3 · 12 min · 84k tokens · 5 tasks (4 alone, 1 by hand) · 1 retry · parallel ×1.8», as in the app.
  function batchLine(b) {
    const t = LoroI18n.t;
    const plural = (n, one, many) => t(n === 1 ? one : many.replace('{}', n));
    const outcomes = [
      b.applied_auto ? t(`${b.applied_auto} alone`) : '',
      b.applied_by_hand ? t(`${b.applied_by_hand} by hand`) : '',
      b.failed ? plural(b.failed, '1 with errors', '{} with errors') : '',
      b.not_launched ? t(`${b.not_launched} not launched`) : '',
      b.running ? t(`${b.running} still working`) : '',
    ].filter(Boolean).join(', ');
    const parallel = (Number(b.parallelism) || 0).toLocaleString(LoroI18n.locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    return [
      t(`Batch ${b.index}`), batchDuration(b.seconds), `${compactTokens(b.tokens)} tokens`,
      plural(b.delegations, '1 task', '{} tasks') + (outcomes ? ` (${outcomes})` : ''),
      b.retries ? plural(b.retries, '1 retry', '{} retries') : '',
      t(`parallel ×${parallel}`),
    ].filter(Boolean).join(' · ');
  }

  function showBatches(list) {
    batchList = Array.isArray(list) ? list : [];
    const button = document.getElementById('orch-batches');
    if (!button) return;
    button.classList.toggle('hidden', !batchList.length);
    button.classList.toggle('inline-flex', Boolean(batchList.length));
    button.innerHTML = `<span class="material-symbols-outlined" aria-hidden="true">insights</span><span>${batchList.length}</span>`;
    button.title = LoroI18n.t(`Batches (${batchList.length})`);
    button.setAttribute('aria-label', button.title);
  }

  async function refreshBatches(id) {
    if (!id) return;
    try { showBatches((await json(`/orchestrations/${encodeURIComponent(id)}`)).batches); } catch (_) { /* the button keeps its last list */ }
  }

  // One card per batch: its numbers as badges and a bar with what became of its tasks (alone, by hand, errors, not launched, working).
  function batchCard(b) {
    const t = LoroI18n.t;
    const plural = (n, one, many) => t(n === 1 ? one : many.replace('{}', n));
    const parallel = (Number(b.parallelism) || 0).toLocaleString(LoroI18n.locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    const parts = [
      [b.applied_auto, 'bg-success', t(`${b.applied_auto} alone`)],
      [b.applied_by_hand, 'bg-warning', t(`${b.applied_by_hand} by hand`)],
      [b.failed, 'bg-error', plural(b.failed, '1 with errors', '{} with errors')],
      [b.not_launched, 'bg-base-content/40', t(`${b.not_launched} not launched`)],
      [b.running, 'bg-primary', t(`${b.running} still working`)],
    ].filter(([n]) => n > 0);
    const bar = parts.length
      ? `<div class="flex h-2 gap-0.5 overflow-hidden rounded-full">${parts.map(([n, color]) => `<span class="${color}" style="flex:${n}"></span>`).join('')}</div>
         <div class="font-body text-[11px] text-on-surface-variant">${esc(parts.map(([, , label]) => label).join(', '))}</div>`
      : '';
    return `<li class="flex flex-col gap-2 rounded-xl border border-outline-variant/40 bg-surface-container p-3">
      <div class="flex items-center gap-2">
        <span class="font-body text-[14px] font-semibold text-on-surface">${esc(t(`Batch ${b.index}`))}</span>
        <span class="badge badge-info badge-sm ml-auto">${esc(batchDuration(b.seconds))}</span>
      </div>
      <div class="flex flex-wrap gap-1.5">
        <span class="badge badge-outline badge-sm">${esc(`${compactTokens(b.tokens)} tokens`)}</span>
        <span class="badge badge-outline badge-sm">${esc(plural(b.delegations, '1 task', '{} tasks'))}</span>
        <span class="badge badge-outline badge-sm">${esc(t(`parallel ×${parallel}`))}</span>
        ${b.retries ? `<span class="badge badge-warning badge-sm">${esc(plural(b.retries, '1 retry', '{} retries'))}</span>` : ''}
      </div>
      ${bar}
    </li>`;
  }

  function batchesPanel() {
    const view = LoroDialog.panel({ title: LoroI18n.t('Batches'), icon: 'insights', width: 620 });
    view.body.innerHTML = `<p class="font-body text-[12px] text-on-surface-variant">${esc(LoroI18n.t('Each message and all the work it started. «Alone»: Loro applied the changes; «by hand»: they were left in a patch. Parallel: executor time divided by the batch time.'))}</p>
      <ul class="flex flex-col gap-2.5">${[...batchList].sort((a, b) => b.index - a.index).map(batchCard).join('')}</ul>`;
  }

  /** Tapping the model pill in this mode: the quota of the principal and of each executor, none repeated. */
  function quotasPanel() {
    const seen = new Set();
    const rows = participants().filter((p) => {
      const q = p.quota || {};
      const key = [p.engine, p.model, q.percent, q.window, q.group, q.reset_at].join('|');
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    const view = LoroDialog.panel({ title: LoroI18n.t('Quota'), icon: 'speed', width: 460 });
    // The same look as the limits of a normal conversation: window and percent, a bar, and when it renews.
    view.body.innerHTML = rows.map((p) => {
      const q = p.quota;
      const name = `${p.engine}${p.model ? ` ${p.model}` : ''}${q && q.below_reserve ? ' ⚠' : ''}`;
      const pct = q && Number.isFinite(q.percent) ? Math.round(Math.max(0, Math.min(100, q.percent))) : null;
      let card = `<p class="font-body text-[11px] text-on-surface-variant">${esc(LoroI18n.t('No quota data'))}</p>`;
      if (pct !== null) {
        const tone = pct >= 50 ? 'success' : pct >= 20 ? 'warning' : 'error';
        const title = [q.group, q.window].filter(Boolean).join(' · ');
        const reset = resetText(q.reset_at);
        const under = q.below_reserve ? `<span class="text-[11px] text-error">${esc(LoroI18n.t(`Below its reserve (${q.reserve}%)`))}${q.falls_to ? ` · ${esc(LoroI18n.t(`Its work goes to ${q.falls_to}`))}` : ''}</span>` : '';
        card = `<div class="flex flex-col gap-1" style="--quota-color:rgb(var(--lo-${tone}))">
          <div class="flex items-center justify-between gap-2 text-xs"><span class="min-w-0 break-words">${esc(title)}</span><strong class="lo-quota-value">${pct}%</strong></div>
          <div aria-hidden="true"><progress class="progress lo-quota-bar w-full" value="${pct}" max="100"></progress></div>
          ${reset ? `<span class="text-[11px] text-on-surface-variant">${esc(reset)}</span>` : ''}${under}</div>`;
      }
      return `<section class="flex flex-col gap-1.5"><h2 class="font-label text-[12px] text-on-surface-variant">${esc(name)}</h2><div class="rounded-2xl border border-outline-variant bg-surface-container p-3">${card}</div></section>`;
    }).join('');
    view.setFooter(`<button type="button" data-settings class="btn btn-sm btn-ghost">${esc(LoroI18n.t('Orchestrator settings'))}</button>`);
    view.footer.querySelector('[data-settings]').addEventListener('click', () => {
      view.dialog.close();
      if (typeof showOrchestrationSettings === 'function') showOrchestrationSettings();
    });
  }

  function hideLongConversation() {
    if (typeof hideCompaction === 'function') hideCompaction();
  }

  function offerLongConversation(hint, id) {
    const bar = document.getElementById('compact-bar');
    if (!bar || !hint || !id || dismissedHints.has(id) || LoroPresentation.get('compact_notice') !== 'true') return;
    const ui = LoroDialog.ui;
    const size = new Intl.NumberFormat(LoroI18n.locale(), { notation: 'compact' }).format(hint.tokens);
    bar.innerHTML = `<span class="font-body text-[12.5px] text-on-surface-variant flex-1 min-w-[220px]"><strong class="font-semibold text-on-surface">${esc(LoroI18n.t('Long conversation'))}.</strong>
        ${esc(LoroI18n.t('The principal already carries'))} ${size} tokens (${hint.percent} %) ${esc(LoroI18n.t('and rereads them every turn.'))}</span>
      <span class="flex flex-wrap gap-2">${hint.can_compact ? `<button type="button" data-orch-compact class="${ui.primary}">${esc(LoroI18n.t('Compact'))}</button>` : ''}
        <button type="button" data-orch-fresh class="${hint.can_compact ? ui.secondary : ui.primary}">${esc(LoroI18n.t('Continue in a new conversation'))}</button>
        <button type="button" data-later class="${ui.secondary}">${esc(LoroI18n.t('Not now'))}</button></span>`;
    bar.querySelector('[data-later]').onclick = () => { dismissedHints.add(id); hideLongConversation(); };
    bar.querySelector('[data-orch-compact]')?.addEventListener('click', () => compactPrincipal());
    bar.querySelector('[data-orch-fresh]').onclick = () => freshPrincipal();
    bar.classList.remove('hidden');
    bar.classList.add('flex');
  }

  /** With tasks in the background the user decides: their report reaches a shortened (or new) conversation. */
  async function confirmWithWork(kind) {
    if (!backgroundCount) return true;
    return LoroDialog.confirm({
      title: kind === 'compact' ? LoroI18n.t('Compact with tasks working?') : LoroI18n.t('New conversation with tasks working?'),
      message: kind === 'compact'
        ? LoroI18n.t('There are tasks working in the background. Their report will reach the principal in the compacted conversation, which keeps only a summary of what came before.')
        : LoroI18n.t('There are tasks working in the background. Their report will reach the principal in the new conversation, which starts with a summary of this one and the list of tasks.'),
      ok: kind === 'compact' ? LoroI18n.t('Compact') : LoroI18n.t('Continue in a new conversation'),
    });
  }

  /** Whether the open orchestration's principal can compact (Claude and Antigravity do). */
  const principalCanCompact = () => ['claude', 'agy'].includes(profile?.principal?.engine);

  /** «Compact»: the engine's own /compact in the principal's conversation, followed like a turn. */
  async function compactPrincipal() {
    const id = activeConversationId;
    if (!id || isStreaming) return;
    const confirmed = Boolean(backgroundCount);
    if (!(await confirmWithWork('compact'))) return;
    hideLongConversation();
    messages.push({ role: 'assistant', text: '', steps: [], streaming: true, status: LoroI18n.t('Compacting the principal…') });
    isStreaming = true;
    updateButtons();
    renderMessages();
    lastSeq = 0;
    runSeqShown = 0;  // a new run numbers its events from 1: the chat must not take them as already shown
    following = id;
    sentWorkdir = '';
    stream(`/orchestrations/${encodeURIComponent(id)}/compact`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: confirmed }),
    });
  }

  /** «Continue in a new conversation»: the principal's next turn starts one, with a summary. */
  async function freshPrincipal(confirmed = false) {
    const id = activeConversationId;
    if (!id || isStreaming) return;
    if (!confirmed && backgroundCount) {
      if (!(await confirmWithWork('fresh'))) return;
      confirmed = true;
    }
    hideLongConversation();
    try {
      const res = await json(`/orchestrations/${encodeURIComponent(id)}/new-conversation`, { method: 'POST', body: JSON.stringify({ confirm: confirmed }) });
      const last = lastAssistant();
      if (last && res.notice) { last.steps.push(noticeStep(res.notice.message, res.notice.context)); renderMessages(); }
      showMeter(null);
      window.LoroToast?.show({ icon: 'restart_alt', message: LoroI18n.t('The principal will start a new conversation in its next turn.') });
    } catch (err) {
      if (err.code === 'work_running' && !confirmed) { backgroundCount = err.background || 1; freshPrincipal(); return; }
      await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: err.message });
    }
  }

  /** The meter button: what the principal's conversation carries and the two ways to shorten it. */
  async function contextMenu() {
    const id = activeConversationId;
    if (!id) return;
    let data;
    try { data = await json(`/orchestrations/${encodeURIComponent(id)}`); } catch (err) { await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: err.message }); return; }
    backgroundCount = data.background || 0;
    const gauge = data.context_usage;
    const engine = data.orchestration?.profile?.principal?.engine || '';
    const canCompact = ['agy', 'claude'].includes(engine) && Boolean(data.orchestration?.principal_conversation_id);
    const view = LoroDialog.panel({ title: LoroI18n.t("Principal's conversation"), icon: 'memory', width: 520 });
    const ui = LoroDialog.ui;
    const nf = new Intl.NumberFormat(LoroI18n.locale(), { notation: 'compact', maximumFractionDigits: 1 });
    view.body.innerHTML = `<p class="font-body text-[13px] text-on-surface">${gauge
        ? `${esc(engineName(engine))}: ${nf.format(gauge.tokens)} / ${nf.format(gauge.window)} tokens (${gauge.percent} %).`
        : esc(LoroI18n.t('No measure yet: it appears after the next answer of the principal.'))}</p>
      <p class="font-body text-[12px] text-on-surface-variant">${esc(LoroI18n.t('Each turn the principal rereads its whole conversation. Compacting it, or continuing in a new conversation that starts with a summary, makes each turn cheaper.'))}</p>
      ${backgroundCount ? `<p class="${ui.note('warning')}">${esc(LoroI18n.t('There are tasks working in the background: you will be asked to confirm.'))}</p>` : ''}
      <div class="flex flex-wrap justify-end gap-2">${canCompact ? `<button type="button" data-orch-compact class="${ui.primary}">${esc(LoroI18n.t('Compact'))}</button>` : ''}
        <button type="button" data-orch-fresh class="${canCompact ? ui.secondary : ui.primary}">${esc(LoroI18n.t('Continue in a new conversation'))}</button></div>`;
    const close = () => view.dialog.close?.();
    view.body.querySelector('[data-orch-compact]')?.addEventListener('click', () => { close(); compactPrincipal(); });
    view.body.querySelector('[data-orch-fresh]').addEventListener('click', () => { close(); freshPrincipal(); });
  }

  // ----- configuration (house panel) ----------------------------------------------------------

  const EFFORTS = [['', 'Auto'], ['low', LoroI18n.t('Low')], ['medium', LoroI18n.t('Medium')], ['high', LoroI18n.t('High')], ['xhigh', LoroI18n.t('Very high')]];
  const AREA_NAMES = { interfaz: 'Interfaces', 'codigo-complejo': LoroI18n.t('Complex code'), 'codigo-sencillo': LoroI18n.t('Simple code'),
    comandos: LoroI18n.t('Commands'), revision: LoroI18n.t('Review'), pruebas: LoroI18n.t('Testing'), documentacion: LoroI18n.t('Documentation'),
    investigacion: LoroI18n.t('Research'), refactor: LoroI18n.t('Refactoring') };
  const CAPABILITY_NAMES = { run_commands: LoroI18n.t('Run commands'), build_and_test: LoroI18n.t('Build and test'),
    use_local_tools: LoroI18n.t('Use local tools'), use_browser: LoroI18n.t('Use the browser'), network_access: LoroI18n.t('Network access'),
    install_and_deploy: LoroI18n.t('Install and deploy'), publish_changes: LoroI18n.t('Publish changes') };

  async function configure() {
    const ui = LoroDialog.ui;
    let settings;
    try { settings = await json('/orchestrator'); keepQuotas(settings); } catch (err) { await LoroDialog.alert({ title: LoroI18n.t('Could not open the settings'), message: err.message }); return; }
    // Aptitude suggestions (§16): Loro proposes from real results, the user decides.
    let advice = { suggestions: [], performance: {}, capabilities: [] };
    const openRecent = new Set();
    const engines = settings.available_engines || [];
    if (!engines.length) { await LoroDialog.alert({ title: LoroI18n.t('No agents available'), message: LoroI18n.t('Set up at least one engine in Settings.') }); return; }
    const p = settings.profile || {};
    let activeProfileId = settings.active_profile_id || '';
    const DECISION_LABELS = [['quality', LoroI18n.t('Quality')], ['balanced', LoroI18n.t('Balance')], ['economy', LoroI18n.t('Savings')]];
    const contextControls = () => {
      const knowledge = [['all', LoroI18n.t('Memories and skills')], ['memories', LoroI18n.t('Only memories')], ['titles', LoroI18n.t('Only titles')], ['none', LoroI18n.t('Nothing')]];
      const tools = [['all', LoroI18n.t('All of them')], ['read', LoroI18n.t('Only the ones that read')], ['none', LoroI18n.t('None')]];
      const group = (role, title) => `<div class="flex flex-col gap-2"><span class="${ui.label}">${title}</span>
        <div class="${ui.segments} grid-cols-4">${knowledge.map(([value, label]) => `<button type="button" data-ctx="${role}:knowledge:${value}" class="${ui.segment((state[`${role}_context`].knowledge || 'all') === value)}">${label}</button>`).join('')}</div>
        <div class="${ui.segments} grid-cols-3">${tools.map(([value, label]) => `<button type="button" data-ctx="${role}:tools:${value}" class="${ui.segment((state[`${role}_context`].tools || 'all') === value)}">${label}</button>`).join('')}</div></div>`;
      return `<div class="flex flex-col gap-3"><span class="${ui.label}">${LoroI18n.t('What each agent receives')}</span>
        ${group('principal', LoroI18n.t('Principal'))}
        ${state.executors.length ? group('executor', LoroI18n.t('Executors')) : ''}
        ${state.executors.length ? `<div class="${ui.segments} grid-cols-2">${[[true, LoroI18n.t('Team detail on')], [false, LoroI18n.t('Team detail off')]].map(([value, label]) => `<button type="button" data-team-detail="${value}" class="${ui.segment(state.team_detail === value)}">${label}</button>`).join('')}</div>` : ''}
        <span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('First row: memory and skills; second row: Loro tools. Team detail is what the principal reads about each executor: skills and notes.')}</span></div>`;
    };
    const CEILING_LABELS = [['plan', LoroI18n.t('Read only')], ['principal', LoroI18n.t('Like the principal')], ['auto', LoroI18n.t('Each executor')]];
    // CAP-29: roles, reserve levels, deduced capabilities and templates come from the server (`simple`).
    const simple = () => settings.simple || {};
    /** The editable state of a saved profile. The default executor goes first: in this screen the first one is it. */
    const fromProfile = (sp) => {
      const team = (sp.executors?.length ? sp.executors : (sp.executor ? [{ ...sp.executor, id: `${sp.executor.engine}-1`, default: true }] : []))
        .map((worker) => ({ ...worker, role: worker.role || '', aptitudes: { ...worker.aptitudes },
          capabilities: { ...worker.capabilities }, tags: [...(worker.tags || [])],
          project_capabilities: JSON.parse(JSON.stringify(worker.project_capabilities || {})) }));
      const first = team.findIndex((worker) => worker.default);
      if (first > 0) team.unshift(team.splice(first, 1)[0]);
      team.forEach((worker, i) => { worker.default = i === 0; });
      const executorReserve = sp.min_executor_remaining_percent ?? 0;
      const principalReserve = sp.min_principal_remaining_percent ?? 0;
      return {
        name: sp.name || LoroI18n.t('Default'),
        max_executor_mode: sp.max_executor_mode || 'auto',
        decision_mode: sp.decision_mode || 'balanced',
        principal: { engine: sp.principal?.engine || engines[0], model: sp.principal?.model || '', effort: sp.principal?.effort || '', mode: sp.principal?.mode || 'auto' },
        executor: sp.executor ? { engine: sp.executor.engine, model: sp.executor.model || '', effort: sp.executor.effort || '', mode: sp.executor.mode || 'auto' } : null,
        max_rounds: sp.max_rounds || 3,
        max_parallel: sp.max_parallel || 1,
        background: Boolean(sp.background),
        final_review: Boolean(sp.final_review),
        plan_first: Boolean(sp.plan_first),
        route_by_skill: sp.route_by_skill !== false,
        check_capabilities: sp.check_capabilities !== false,
        compact_after_batch: Boolean(sp.compact_after_batch),
        principal_context: { ...(sp.principal_context || {}) },
        executor_context: { ...(sp.executor_context || {}) },
        team_detail: sp.team_detail !== false,
        min_executor_remaining_percent: executorReserve,
        min_principal_remaining_percent: principalReserve,
        max_task_quota_percent: sp.max_task_quota_percent ?? 0,
        max_orchestration_quota_percent: sp.max_orchestration_quota_percent ?? 0,
        // A profile from before CAP-29 with no reserve at all reads as «Nothing»; with numbers, as custom ('').
        quota_reserve: sp.quota_reserve || (!executorReserve && !principalReserve && !team.some((w) => w.min_remaining_percent != null) ? 'none' : ''),
        quota_policy: sp.quota_policy || 'offer',
        fallback_engines: [...(sp.fallback_engines || [])],
        fallback_auto: sp.fallback_auto ?? !(sp.fallback_engines || []).length,
        executors: team,
      };
    };
    const state = fromProfile(p);
    const models = {};
    let quotas = {};
    const view = LoroDialog.panel({ title: LoroI18n.t('Set up orchestrator'), icon: 'orchestrator', width: 860,
      subtitle: LoroI18n.t('The principal talks with you; the executor gets specific tasks. Applies to new conversations.') });

    const quotaText = (id) => {
      const items = quotas[id];
      if (items === undefined) return LoroI18n.t('Checking quota…');
      if (!items.length) return LoroI18n.t('No quota data');
      // Tightest window per group (agy) or per window (others), in short form.
      const short = (text) => String(text || '').replace(/\bmodels?\b/ig, '').replace(/limit|remaining/ig, '').replace(/\s+/g, ' ').trim();
      const byKey = new Map();
      for (const q of items) {
        // Windows of one model family (Claude's weekly Opus) are shown apart, never as the whole engine.
        const key = q.model_scope ? `${short(q.group)} ${short(q.window)}` : (short(q.group) || short(q.window));
        byKey.set(key, [...(byKey.get(key) || []), q]);
      }
      // The same rule as the server's `limiting_quota`: the shortest window says whether it can work now; a nearly empty one still counts.
      const rank = (w) => {
        const t = String(w || '').trim().toLowerCase();
        if (t === 'semanal' || t === 'weekly') return 168;
        if (t === 'diaria' || t === 'diario' || t === 'daily') return 24;
        const m = t.match(/^(\d+(?:\.\d+)?)\s*(m|min|mins|minutes?|h|hrs?|hours?|d|days?)$/);
        return m ? Number(m[1]) * (m[2][0] === 'm' ? 1 / 60 : m[2][0] === 'd' ? 24 : 1) : Infinity;
      };
      const counting = (list) => {
        const tight = list.reduce((a, b) => (Number(b.remaining_percent) < Number(a.remaining_percent) ? b : a));
        if (Number(tight.remaining_percent) <= 5) return Number(tight.remaining_percent);
        const ranked = list.filter((q) => rank(q.window) !== Infinity);
        if (!ranked.length) return Number(tight.remaining_percent);
        return Number(ranked.reduce((a, b) => (rank(b.window) < rank(a.window) ? b : a)).remaining_percent);
      };
      return [...byKey].map(([k, list]) => `${k} ${counting(list)}%`).join(' · ');
    };

    const applyModelPreset = (worker) => {
      const preset = (settings.model_presets || {})[`${worker.engine}:${worker.model || ''}`];
      if (preset) {
        Object.assign(worker, {
          cost: preset.cost || 'normal',
          aptitudes: { ...(preset.aptitudes || {}) },
          capabilities: JSON.parse(JSON.stringify(preset.capabilities || {})),
          notes: preset.notes || '',
          min_remaining_percent: preset.min_remaining_percent ?? null,
        });
      } else {
        Object.assign(worker, {
          cost: (settings.simple?.role_costs || {})[worker.role] || 'normal',
          // CAP-29: with no past results for this model, the role's starting skills.
          aptitudes: { ...((settings.simple?.role_aptitudes || {})[worker.role] || {}) },
          capabilities: {},
          notes: '',
          min_remaining_percent: null,
        });
      }
    };

    const engineCards = (role) => {
      const current = state[role]?.engine || '';
      const options = role === 'executor' ? ['', ...engines] : engines;
      return options.map((id) => `<button type="button" data-engine="${role}:${esc(id)}" aria-pressed="${current === id}" class="${ui.option(current === id)}">
        <span class="flex items-center gap-1.5 font-label text-[13px] font-medium text-on-surface">
          <span class="material-symbols-outlined text-[16px] ${current === id ? 'text-secondary' : 'text-on-surface-variant'}" aria-hidden="true">${id ? 'smart_toy' : 'person'}</span>${esc(id ? engineName(id) : LoroI18n.t('No executor'))}</span>
        <span class="font-body text-[11px] text-on-surface-variant">${esc(id ? quotaText(id) : LoroI18n.t('The principal does everything'))}</span></button>`).join('');
    };

    // Its engine's own list, by name; free text only while there is none to choose from.
    const workerModel = (worker, index) => {
      const list = models[worker.engine] || [];
      if (!list.length) return `<input data-worker="${index}:model" value="${esc(worker.model || '')}" placeholder="${esc(LoroI18n.t('Engine default'))}" class="${ui.input}">`;
      const chosen = LoroModels.pinned(list, worker.model || '');
      const options = [['', LoroI18n.t('Engine default')], ...list.map((m) => [m.id, m.name || m.id]),
        ...(chosen && !list.some((m) => m.id === chosen) ? [[chosen, LoroModels.current(chosen)]] : [])];
      return `<select data-worker="${index}:model" class="${ui.select}">${options.map(([id, name]) => `<option value="${esc(id)}" ${id === chosen ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select>`;
    };

    const participant = (role) => {
      const part = state[role];
      if (!part) return '';
      const list = models[part.engine];
      part.model = LoroModels.pinned(list, part.model);
      const modelOptions = list === undefined ? `<option>${LoroI18n.t('Loading models…')}</option>`
        : [['', LoroI18n.t('Engine default')], ...list.map((m) => [m.id, m.name || m.id])]
          .map(([id, name]) => `<option value="${esc(id)}" ${id === part.model ? 'selected' : ''}>${esc(name)}</option>`).join('');
      const custom = list && part.model && !list.some((m) => m.id === part.model) ? `<option value="${esc(part.model)}" selected>${esc(LoroModels.current(part.model))}</option>` : '';
      return `<div class="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Model')}</span>
          <select data-field="${role}:model" class="${ui.select}">${modelOptions}${custom}</select></label>
        <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Effort')}</span>
          <div class="${ui.segments} lo-segments-fit">${EFFORTS.map(([id, label]) => `<button type="button" data-effort="${role}:${id}" class="${ui.segment(part.effort === id)} px-1">${label}</button>`).join('')}</div></div>
      </div>`;
    };
    /** CAP-29: the principal's permission lives under «Advanced». */
    const participantMode = (role) => {
      const part = state[role];
      if (!part) return '';
      return `<div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Principal permissions')}</span>
          <div class="grid grid-cols-2 gap-2">
            <button type="button" data-mode="${role}:auto" class="${ui.option(part.mode !== 'plan')}"><span class="flex items-center gap-1 font-label text-[12px] font-medium text-on-surface"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">bolt</span>${LoroI18n.t('Can edit and run')}</span><span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('Works in the folder')}</span></button>
            <button type="button" data-mode="${role}:plan" class="${ui.option(part.mode === 'plan')}"><span class="flex items-center gap-1 font-label text-[12px] font-medium text-on-surface"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">visibility</span>${LoroI18n.t('Read only')}</span><span class="font-body text-[11px] text-on-surface-variant">${role === 'principal' ? LoroI18n.t('Reviews and delegates; touches no files') : LoroI18n.t('Only inspects')}</span></button>
          </div></div>`;
    };
    const ROLE_LABELS = [['simple', LoroI18n.t('For simple tasks')], ['all', LoroI18n.t('For everything')], ['complex', LoroI18n.t('For complex tasks')]];
    const RESERVE_LABELS = [['none', LoroI18n.t('Nothing')], ['some', LoroI18n.t('A little')], ['plenty', LoroI18n.t('Plenty')]];
    /** A switch row (CAP-29): label, help and the checkbox drawn as a switch, like the general settings. */
    const switchRow = (key, on, label, help) => `<label class="flex items-center justify-between gap-3 cursor-pointer">
      <span class="flex flex-col gap-0.5 min-w-0"><span class="font-label text-[13px] text-on-surface">${label}</span><span class="font-body text-[11px] text-on-surface-variant">${help}</span></span>
      <input type="checkbox" class="toggle toggle-primary toggle-sm shrink-0" data-switch="${key}" ${on ? 'checked' : ''}></label>`;
    /** What Loro deduces of a capability nobody set (server table per mode): «no» or «not known». */
    const deducedLabel = (worker, name) => (simple().deduced_capabilities?.[worker.mode === 'plan' ? 'plan' : 'auto']?.[name] === 'no'
      ? LoroI18n.t('No (read only)') : LoroI18n.t('Not known'));

    const section = (title, icon, inner) => `<section class="flex flex-col gap-3 ${ui.card}">
      <h2 class="flex items-center gap-2 font-title text-[14px] font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">${icon}</span>${title}</h2>${inner}</section>`;

    const aptitudeSummary = (worker) => {
      const top = Object.entries(worker.aptitudes || {}).filter(([, v]) => v >= 4).sort((a, b) => b[1] - a[1]);
      return top.length ? LoroI18n.t(`stands out in ${top.slice(0, 3).map(([k, v]) => `${AREA_NAMES[k] || k} ${v}`).join(', ')}`) : LoroI18n.t('all at 3 (neutral)');
    };
    const capabilitySummary = (worker) => {
      const yes = Object.entries(worker.capabilities || {}).filter(([, v]) => v?.status === 'yes').map(([k]) => CAPABILITY_NAMES[k] || k);
      return yes.length ? `${LoroI18n.t('yes')}: ${yes.slice(0, 3).join(', ')}${yes.length > 3 ? '…' : ''}` : LoroI18n.t('nothing confirmed');
    };

    const RATING_LABEL = { bien: 'bien', regular: 'regular', mal: 'mal' };
    const SOURCE_LABEL = { usuario: LoroI18n.t('you'), principal: LoroI18n.t('the principal'), fallo: LoroI18n.t('failed'), arreglo: LoroI18n.t('needed a fix') };
    const performanceLine = (worker) => {
      const perf = advice.performance?.[worker.id];
      // The server words it in the page's language: «8 good, 1 fair, 2 bad; last failures in ui» (task 70).
      return perf && perf.rated ? ` · ${esc(perf.summary || `${perf.good_percent} %`)}` : '';
    };
    const suggestionBlocks = (worker) => advice.suggestions.filter((sug) => sug.executor_id === worker.id && sug.model === (worker.model || '')).map((sug) => {
      const key = `${sug.executor_id}:${sug.area}`;
      const recent = openRecent.has(key) ? `<ul class="mt-2 flex flex-col gap-1">${sug.recent.map((o) => `<li class="font-body text-[11px] text-on-surface-variant">${esc(RATING_LABEL[o.rating] || o.rating)} (${esc(SOURCE_LABEL[o.source] || o.source)}, ${esc(LoroI18n.t('difficulty'))} ${esc(o.difficulty)})${o.reason ? ` — ${esc(o.reason)}` : ''}</li>`).join('')}</ul>` : '';
      const good = Math.round(sug.success * 100);
      return `<div class="${ui.note('warning')} flex flex-col gap-2">
        <p><span class="font-semibold">${esc(AREA_NAMES[sug.area] || sug.area)} ${sug.current} → ${sug.proposed} ${LoroI18n.t('suggested')}</span> — ${good} % ${LoroI18n.t('success over')} ${sug.rated} ${LoroI18n.t('rated tasks')}${sug.proposed > sug.current ? '' : `; ${LoroI18n.t('it is struggling')}`}.</p>
        <div class="flex flex-wrap gap-2"><button type="button" data-apply-aptitude="${esc(key)}:${sug.proposed}" class="${ui.primary}">${LoroI18n.t('Apply')}</button>
          <button type="button" data-dismiss-aptitude="${esc(key)}" class="${ui.secondary}">${LoroI18n.t('Ignore')}</button>
          <button type="button" data-recent-aptitude="${esc(key)}" class="${ui.secondary}">${openRecent.has(key) ? LoroI18n.t('Hide tasks') : LoroI18n.t('View tasks')}</button></div>${recent}</div>`;
    }).join('');

    // C-55: a capability nobody confirmed passed Loro's minimal test: the owner marks it «Yes» or not.
    const capabilityBlocks = (worker) => (advice.capabilities || []).map((sug, i) => [sug, i])
      .filter(([sug]) => sug.executor_id === worker.id && sug.model === (worker.model || '')).map(([sug, i]) => `<div class="${ui.note('warning')} flex flex-col gap-2">
        <p><span class="font-semibold">«${esc(sug.label)}»</span> — ${LoroI18n.t('passed Loro\'s test. Mark it «Yes»?')}${sug.capability === 'build_and_test' ? ` ${LoroI18n.t('Only in this project.')}` : ''}</p>
        <div class="flex flex-wrap gap-2"><button type="button" data-apply-capability="${i}" class="${ui.primary}">${LoroI18n.t('Mark «Yes»')}</button>
          <button type="button" data-dismiss-capability="${i}" class="${ui.secondary}">${LoroI18n.t('Ignore')}</button></div></div>`).join('');

    const workerCard = (worker, index) => {
      const projectPath = typeof activeWorkdir === 'string' && activeWorkdir.startsWith('/') ? activeWorkdir : '';
      const projectRules = worker.project_capabilities?.[projectPath] || {};
      const option = (value, label, current) => `<option value="${esc(value)}" ${current === value ? 'selected' : ''}>${esc(label)}</option>`;
      const select = (field, options, current) => `<select data-worker="${index}:${field}" class="${ui.select}">${options.map(([value, label]) => option(value, label, current)).join('')}</select>`;
      const fold = `${worker.id || index}`;
      const preflight = p.executors?.find((saved) => saved.id === worker.id)?.engine === worker.engine
        ? settings.preflight?.[worker.id] : null;
      const status = !preflight ? LoroI18n.t('Not checked') : !preflight.available ? LoroI18n.t('Engine unavailable')
        : preflight.recent_failure || LoroI18n.t('Engine available');  // the quota is the bar below, per model (CAP-28)
      // CAP-29: the first executor is the default one.
      return `<div class="flex flex-col gap-3 rounded-2xl border border-outline-variant bg-surface-container/50 p-3">
        <div class="flex items-center gap-2"><span class="font-label text-[13px] text-on-surface flex-1">${index === 0 ? LoroI18n.t('Default') : `${LoroI18n.t('Executor')} ${index + 1}`} · ${esc(engineName(worker.engine))}</span>
          <button type="button" data-remove-worker="${index}" class="${ui.secondary}">${LoroI18n.t('Remove')}</button></div>
        <p class="font-body text-[11px] ${preflight?.recent_failure || preflight?.available === false ? 'text-error' : 'text-on-surface-variant'}">${esc(status)}${performanceLine(worker)}</p>
        ${quotaLine(worker.id)}
        ${suggestionBlocks(worker)}${capabilityBlocks(worker)}
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <label class="flex flex-col gap-1"><span class="${ui.label}">${LoroI18n.t('Engine')}</span>${select('engine', [...(engines.includes(worker.engine) ? [] : [[worker.engine, LoroI18n.t(`${engineName(worker.engine)} · not available`)]]), ...engines.map((id) => [id, engineName(id)])], worker.engine)}</label>
          <label class="flex flex-col gap-1"><span class="${ui.label}">${LoroI18n.t('Model')}</span>${workerModel(worker, index)}</label>
          <label class="flex flex-col gap-1"><span class="${ui.label}">${LoroI18n.t('Effort')}</span>${select('effort', EFFORTS, worker.effort || '')}</label>
        </div>
        <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Role')}</span>
          <div class="${ui.segments} grid-cols-3">${ROLE_LABELS.map(([id, label]) => `<button type="button" data-role="${index}:${id}" class="${ui.segment(worker.role === id)}">${label}</button>`).join('')}</div>
          ${worker.role ? '' : `<span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('Skills set by hand. Choose a role to start from its table; the task ratings adjust it.')}</span>`}</div>
        <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Files')}</span>
          <div class="${ui.segments} grid-cols-2">${[['auto', LoroI18n.t('Changes files')], ['plan', LoroI18n.t('Only reads')]].map(([id, label]) => `<button type="button" data-worker-mode="${index}:${id}" class="${ui.segment((worker.mode || 'auto') === id)}">${label}</button>`).join('')}</div></div>
        <details data-fold="${esc(fold)}:adv" ${openFolds.has(`${fold}:adv`) ? 'open' : ''} class="collapse collapse-arrow border border-base-300 bg-base-100"><summary class="collapse-title min-h-0 ${ui.label}">${LoroI18n.t('Advanced')}</summary>
          <div class="collapse-content flex flex-col gap-3">
            <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Cost')}</span>
              <div class="${ui.segments} grid-cols-3">${[['low', LoroI18n.t('Cheap')], ['normal', LoroI18n.t('Normal')], ['high', LoroI18n.t('Expensive')]].map(([id, label]) => `<button type="button" data-worker-cost="${index}:${id}" class="${ui.segment((worker.cost || 'normal') === id)}">${label}</button>`).join('')}</div></div>
            <label class="flex flex-col gap-1"><span class="${ui.label}">${LoroI18n.t('Notes for the principal')}</span><textarea data-worker="${index}:notes" maxlength="300" rows="2" class="${ui.area}" placeholder="${esc(LoroI18n.t('For example: very good at Android interfaces'))}">${esc(worker.notes || '')}</textarea></label>
            <label class="flex flex-col gap-1"><span class="${ui.label}">${LoroI18n.t('Labels, separated by commas')}</span><input data-worker="${index}:tags" value="${esc((worker.tags || []).join(', '))}" class="${ui.input}" placeholder="android, ui"></label>
            <details data-fold="${esc(fold)}:apt" ${openFolds.has(`${fold}:apt`) ? 'open' : ''} class="collapse collapse-arrow border border-base-300 bg-base-100"><summary class="collapse-title min-h-0 ${ui.label}">${LoroI18n.t('Aptitudes')} · ${esc(aptitudeSummary(worker))}</summary><div class="collapse-content"><p class="font-body text-[11px] text-on-surface-variant my-2">${LoroI18n.t('Filled in from the role and adjusted with the task ratings. 1 little experience, 3 normal, 5 specialty.')}</p><div class="grid grid-cols-2 sm:grid-cols-3 gap-2">${(settings.areas || []).map((area) => `<label class="flex flex-col gap-1"><span class="font-body text-[11px] text-on-surface-variant">${esc(AREA_NAMES[area] || area)}</span>${select(`aptitude.${area}`, [1, 2, 3, 4, 5].map((n) => [String(n), String(n)]), String(worker.aptitudes?.[area] ?? 3))}</label>`).join('')}</div></div></details>
            <details data-fold="${esc(fold)}:cap" ${openFolds.has(`${fold}:cap`) ? 'open' : ''} class="collapse collapse-arrow border border-base-300 bg-base-100"><summary class="collapse-title min-h-0 ${ui.label}">${LoroI18n.t('Can do')} · ${esc(capabilitySummary(worker))}</summary><div class="collapse-content"><p class="font-body text-[11px] text-on-surface-variant my-2">${LoroI18n.t('Deduced from the engine and whether it only reads; what is not known is tested before the first task that needs it.')}</p><div class="grid grid-cols-1 sm:grid-cols-2 gap-2">${(settings.capabilities || []).map((name) => `<label class="flex flex-col gap-1"><span class="font-body text-[11px] text-on-surface-variant">${esc(CAPABILITY_NAMES[name] || name)}</span>${select(`capability.${name}`, [['unknown', deducedLabel(worker, name)], ['yes', LoroI18n.t('Yes')], ['no', 'No']], worker.capabilities?.[name]?.status || 'unknown')}</label>`).join('')}</div></div></details>
            ${projectPath ? `<details data-fold="${esc(fold)}:exc" ${openFolds.has(`${fold}:exc`) ? 'open' : ''} class="collapse collapse-arrow border border-base-300 bg-base-100"><summary class="collapse-title min-h-0 ${ui.label}">${esc(LoroI18n.t(`Exceptions in ${projectPath.split('/').pop() || projectPath}`))}</summary><div class="collapse-content"><p class="font-body text-[11px] text-on-surface-variant mb-2">${LoroI18n.t('They only affect this project. General uses the setting above.')}</p><div class="grid grid-cols-1 sm:grid-cols-2 gap-2">${(settings.capabilities || []).map((name) => `<label class="flex flex-col gap-1"><span class="font-body text-[11px] text-on-surface-variant">${esc(CAPABILITY_NAMES[name] || name)}</span>${select(`projectCapability.${name}`, [['inherit', LoroI18n.t('General')], ['unknown', deducedLabel(worker, name)], ['yes', LoroI18n.t('Yes')], ['no', 'No']], projectRules[name]?.status || 'inherit')}</label>`).join('')}</div></div></details>` : ''}
          </div></details>
      </div>`;
    };

    // 71: the budget by quota, two caps under the quota settings (0 = off).
    const budgetFields = () => (state.executors.length ? `<div class="grid grid-cols-1 md:grid-cols-2 gap-3">
            ${number('max_task_quota_percent', state.max_task_quota_percent, LoroI18n.t('Cap per task (% of quota)'), LoroI18n.t('A task that uses this much of its quota is stopped. 0 = no cap.'))}
            ${number('max_orchestration_quota_percent', state.max_orchestration_quota_percent, LoroI18n.t('Cap per orchestration (% of quota)'), LoroI18n.t('Once a conversation uses this much of an engine, no new task goes to it. 0 = no cap.'))}
          </div>` : '');
    const number = (field, value, label, help) => `<label class="flex flex-col gap-2"><span class="${ui.label}">${label}</span>
      <input type="number" min="0" max="100" data-number="${field}" value="${value}" class="${ui.input}" /><span class="font-body text-[11px] text-on-surface-variant">${help}</span></label>`;

    const openFolds = new Set();  // folded sections stay open across re-renders

    const loadStateFromSettings = () => {
      const sp = settings.profile || {};
      activeProfileId = settings.active_profile_id || '';
      Object.assign(state, fromProfile(sp));
      ensureModels(state.principal.engine);
      state.executors.forEach((w) => ensureModels(w.engine));
    };

    const reloadSettings = async () => {
      settings = await json('/orchestrator');
      keepQuotas(settings);
      profile = settings.profile || null;
      loadStateFromSettings();
      updateHeaderLabels();
      render();
    };

    /** What is saved: the first executor is the default one (CAP-29); `executor` is the old single-executor field. */
    const payload = () => {
      state.executors.forEach((worker, i) => { worker.default = i === 0; });
      const primary = state.executors[0];
      const executor = primary ? { engine: primary.engine, model: primary.model, effort: primary.effort, mode: primary.mode } : null;
      return { ...state, name: state.name.trim() || LoroI18n.t('Default'), executor };
    };

    /** CAP-29: a template replaces the edited profile (its name stays); nothing is saved until «Save». */
    const applyTemplate = (id) => {
      const template = (simple().templates || []).find((item) => item.id === id);
      if (!template) return;
      const name = state.name;
      Object.assign(state, fromProfile(template.profile), { name });
      state.executors.forEach((worker) => {
        if (!Object.keys(worker.aptitudes || {}).length) worker.aptitudes = { ...((simple().role_aptitudes || {})[worker.role] || {}) };
        ensureModels(worker.engine);
      });
      ensureModels(state.principal.engine);
    };

    function render() {
      const profilesList = settings.profiles || [];
      const proposals = settings.pending_proposals || [];
      const ext = settings.external_change;
      const versions = settings.versions || [];
      const templates = simple().templates || [];
      const reserves = simple().quota_reserves || {};
      const team = state.executors.length > 0;
      const advancedOpen = openFolds.has('advanced');
      view.body.innerHTML = `
        ${ext ? `<div class="${ui.note('warning')} flex flex-col gap-2">
          <div><strong>${LoroI18n.t('The profile was changed outside Loro')}</strong>${ext.previous_timestamp ? LoroI18n.t(` (last saved: ${esc(ext.previous_timestamp.slice(0, 16).replace('T', ' '))})`) : ''}.</div>
          ${ext.diff ? `<details class="text-[11px]"><summary class="cursor-pointer font-medium">${LoroI18n.t('View difference')}</summary><pre class="mt-1 max-h-40 overflow-auto rounded bg-surface-container-lowest p-2">${esc(ext.diff)}</pre></details>` : ''}
          <div class="flex gap-2 flex-wrap">
            <button type="button" data-ack-external class="${ui.secondary}">${LoroI18n.t('Keep the current file')}</button>
            ${versions.length ? `<button type="button" data-restore-version="${esc(versions[0].id)}" class="${ui.secondary}">${LoroI18n.t('Back to the previous copy')}</button>` : ''}
          </div></div>` : ''}
        ${proposals.length ? section(LoroI18n.t('Pending proposals'), 'auto_awesome', proposals.map((prop) => `<div class="rounded-xl border border-outline-variant p-3 flex flex-col gap-2">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <strong class="font-label text-[13px]">${esc(prop.name)}</strong>
            <span class="font-body text-[11px] text-on-surface-variant">${esc(prop.source)}</span>
          </div>
          ${prop.summary ? `<p class="font-body text-[12px] text-on-surface-variant">${esc(prop.summary)}</p>` : ''}
          <div class="flex gap-2 flex-wrap">
            <button type="button" data-accept-proposal="${esc(prop.id)}" class="${ui.secondary}">${LoroI18n.t('Save as new profile')}</button>
            <button type="button" data-dismiss-proposal="${esc(prop.id)}" class="${ui.secondary}">${LoroI18n.t('Discard')}</button>
          </div></div>`).join('')) : ''}
        ${section(LoroI18n.t('Profile'), 'tune', `<div class="flex flex-wrap items-center gap-2">
            ${profilesList.length ? `<select data-select-profile class="${ui.select} flex-1 min-w-[180px]">${profilesList.map((item) => `<option value="${esc(item.id)}" ${item.id === activeProfileId ? 'selected' : ''}>${esc(item.name)}</option>`).join('')}</select>` : ''}
            <button type="button" data-new-profile class="${ui.secondary}">${LoroI18n.t('New')}</button>
            ${profilesList.length ? `<button type="button" data-dup-profile class="${ui.secondary}">${LoroI18n.t('Duplicate')}</button>
              ${profilesList.length > 1 ? `<button type="button" data-del-profile class="${ui.secondary}">${LoroI18n.t('Delete')}</button>` : ''}` : ''}
          </div>
          <label class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Name')}</span>
            <input data-profile-name maxlength="60" value="${esc(state.name)}" class="${ui.input}"></label>
          ${templates.length ? `<div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Start from a template')}</span>
            <div class="lo-cards-fit">${templates.map((item) => `<button type="button" data-template="${esc(item.id)}" class="${ui.option(false)}">
              <span class="font-label text-[13px] font-medium text-on-surface">${esc(item.name)}</span>
              <span class="font-body text-[11px] text-on-surface-variant">${esc(item.summary)}</span></button>`).join('')}</div>
            <span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('A template replaces what is on screen; nothing is saved until you press Save. You can also ask an agent in the chat to propose a profile.')}</span></div>` : ''}`)}
        ${section(LoroI18n.t('Principal agent'), 'record_voice_over', `<div class="lo-cards-fit">${engineCards('principal')}</div>${participant('principal')}${quotaLine('principal')}`)}
        ${section(LoroI18n.t('Team'), 'engineering', `${advice.suggestions.length ? `<p class="${ui.note('warning')}">${advice.suggestions.length === 1 ? LoroI18n.t('There is one suggestion to adjust the team, based on how the tasks went.') : LoroI18n.t('There are {} suggestions to adjust the team, based on how the tasks went.').replace('{}', advice.suggestions.length)}</p>` : ''}${team ? state.executors.map(workerCard).join('') : `<p class="font-body text-[12px] text-on-surface-variant">${LoroI18n.t('No executors: the principal does all the work.')}</p>`}
          ${state.executors.length < 6 ? `<button type="button" data-add-worker class="${ui.secondary} self-start">${LoroI18n.t('Add executor')}</button>` : ''}`)}
        ${section(LoroI18n.t('How it works'), 'toggle_on', `<div class="flex flex-col gap-3" data-switches>
            ${team ? switchRow('parallel', state.max_parallel > 1, LoroI18n.t('Work in parallel'), LoroI18n.t('Independent tasks run at once, each in its own Git copy; Loro merges the changes at the end and never forces a conflict.')) : ''}
            ${state.max_parallel > 1 ? `<div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Tasks at once')}</span>
              <div class="${ui.segments}" style="grid-template-columns:repeat(${Math.max(1, (simple().max_parallel || 3) - 1)},minmax(0,1fr))">${Array.from({ length: Math.max(0, (simple().max_parallel || 3) - 1) }, (_, i) => i + 2).map((n) => `<button type="button" data-parallel="${n}" class="${ui.segment(state.max_parallel === n)}">${n}</button>`).join('')}</div></div>` : ''}
            ${team ? switchRow('review', state.final_review, LoroI18n.t('Review at the end'), LoroI18n.t('When a task changed files, a read-only reviewer (from another engine if the team has one) reads the change before the final answer. It costs one more round.')) : ''}
            ${team ? switchRow('background', state.background, LoroI18n.t('In the background'), LoroI18n.t('The principal hands the work over and answers you right away; it reports when the executors finish. Needs Git.')) : ''}
            ${team ? switchRow('plan_first', state.plan_first, LoroI18n.t('Show the plan before delegating'), LoroI18n.t('The principal first reads, without changing anything, and shows you the plan: the tasks, the engine of each, the order and the estimated rounds. Nothing is delegated until you say Go ahead. It costs one more turn.')) : ''}
            ${team ? switchRow('route_by_skill', state.route_by_skill, LoroI18n.t('Choose by skills'), LoroI18n.t('Loro scores each executor by skill, cost and quota and may give a task to another one than the principal asked for. Off: the principal picks the executor (else the default one) and Loro only checks that it is available and has quota.')) : ''}
            ${team ? switchRow('check_capabilities', state.check_capabilities, LoroI18n.t('Check permissions'), LoroI18n.t('Loro rules out the executors without the capabilities a task needs and tests the unconfirmed ones first. Off: the executor just tries; installing and publishing stay protected and the engine\'s own permission requests still reach you.')) : ''}
          </div>
          <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Priority')}</span>
            <div class="${ui.segments} grid-cols-3">${DECISION_LABELS.map(([id, label]) => `<button type="button" data-decision-mode="${id}" class="${ui.segment(state.decision_mode === id)}">${label}</button>`).join('')}</div>
            <span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('Quality ignores cost; Balance weighs skill, cost and quota; Savings prefers light models.')}</span></div>
          <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Keep quota for me')}</span>
            <div class="${ui.segments} grid-cols-3">${RESERVE_LABELS.map(([id, label]) => `<button type="button" data-reserve="${id}" class="${ui.segment(state.quota_reserve === id)}">${label}</button>`).join('')}</div>
            <span class="font-body text-[11px] text-on-surface-variant">${state.quota_reserve
              ? LoroI18n.t(`Nobody uses an engine below ${reserves[state.quota_reserve] ?? 0}% of its quota, so it is left for you. Without quota data it never blocks.`)
              : LoroI18n.t(`Custom: the principal keeps ${state.min_principal_remaining_percent}% and executors ${state.min_executor_remaining_percent}%. Choose one to replace it.`)}</span></div>`)}
        <details data-fold="advanced" ${advancedOpen ? 'open' : ''} class="flex flex-col gap-3 ${ui.card}">
          <summary class="cursor-pointer flex items-center gap-2 font-title text-[14px] font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">settings</span>${LoroI18n.t('Advanced')}</summary>
          <div class="flex flex-col gap-4 mt-3">
            ${participantMode('principal')}
            ${team ? `<div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Highest team permission')}</span>
              <div class="${ui.segments} grid-cols-3">${CEILING_LABELS.map(([id, label]) => `<button type="button" data-ceiling="${id}" class="${ui.segment(state.max_executor_mode === id)}">${label}</button>`).join('')}</div>
              ${state.max_executor_mode === 'auto' && state.principal.mode === 'plan'
                ? `<span class="font-body text-[11px] text-error">${LoroI18n.t('The principal is read only, but its executors can edit. Choose “Like the principal” to prevent it.')}</span>`
                : `<span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('Limits what executors can do.')}</span>`}</div>` : ''}
            ${team ? `<div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Maximum rounds per request')}</span>
              <div class="${ui.segments} grid-cols-6">${[1, 2, 3, 4, 5, 6].map((n) => `<button type="button" data-rounds="${n}" class="${ui.segment(state.max_rounds === n)}">${n}</button>`).join('')}</div></div>` : ''}
            <div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('If an agent runs out of quota')}</span>
              <div class="grid grid-cols-1 md:grid-cols-2 gap-2">
                <button type="button" data-policy="offer" class="${ui.option(state.quota_policy !== 'auto')}"><span class="font-label text-[12px] font-medium text-on-surface">${LoroI18n.t('Tell me')}</span><span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('I decide whether to continue with another agent')}</span></button>
                <button type="button" data-policy="auto" class="${ui.option(state.quota_policy === 'auto')}"><span class="font-label text-[12px] font-medium text-on-surface">${LoroI18n.t('Use backup engines')}</span><span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('The next one continues and checks the real state')}</span></button>
              </div></div>
            ${state.quota_policy === 'auto' ? `<div class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Backup engines')}</span>
              <div class="${ui.segments} grid-cols-2">${[[true, LoroI18n.t('Automatic')], [false, LoroI18n.t('Chosen by me')]].map(([value, label]) => `<button type="button" data-fallback-auto="${value}" class="${ui.segment(state.fallback_auto === value)}">${label}</button>`).join('')}</div>
              ${state.fallback_auto
                ? `<span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('The installed engines with quota, cheapest first.')}${(settings.auto_fallbacks || []).length ? ` ${esc(LoroI18n.t(`Now: ${settings.auto_fallbacks.map(engineName).join(', ')}`))}` : ''}</span>`
                : `<span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('In the order you mark them.')}</span><div class="flex flex-wrap gap-2">${engines.map((id) => {
                  const pos = state.fallback_engines.indexOf(id);
                  return `<button type="button" data-fallback="${esc(id)}" aria-pressed="${pos >= 0}" class="btn btn-sm ${pos >= 0 ? 'btn-primary' : ''}">${pos >= 0 ? `${pos + 1}. ` : ''}${esc(engineName(id))}</button>`;
                }).join('')}</div>`}</div>` : ''}
            ${budgetFields()}
            ${state.quota_reserve ? '' : `<div class="grid grid-cols-1 md:grid-cols-2 gap-3">
              ${number('min_principal_remaining_percent', state.min_principal_remaining_percent, LoroI18n.t('Keep for the principal below (%)'), LoroI18n.t('It does not start if its known quota is lower. 0 = no reserve.'))}
              ${team ? number('min_executor_remaining_percent', state.min_executor_remaining_percent, LoroI18n.t('Do not delegate below (%)'), LoroI18n.t('With no quota data it never blocks.')) : ''}</div>`}
            <label class="flex flex-col gap-2"><span class="${ui.label}">${LoroI18n.t('Compact only at the end of each batch')}</span>
              <div class="${ui.segments} grid-cols-2">${[[false, LoroI18n.t('Off')], [true, LoroI18n.t('On')]].map(([value, label]) => `<button type="button" data-auto-compact="${value}" class="${ui.segment(state.compact_after_batch === value)}">${label}</button>`).join('')}</div>
              <span class="font-body text-[11px] text-on-surface-variant">${LoroI18n.t('When the principal ends a turn with nothing working in the background and its conversation is long, its next turn starts a new conversation with a summary. Off: you are only told.')}</span></label>
            ${contextControls()}
            ${versions.length ? `<label class="flex flex-col gap-1"><span class="${ui.label}">${LoroI18n.t(`Previous copies (${versions.length})`)}</span>
              <div class="flex gap-2"><select data-version-select class="${ui.select} flex-1">${versions.map((v) => `<option value="${esc(v.id)}">${esc(v.timestamp.slice(0, 16).replace('T', ' '))} · ${esc(v.reason || LoroI18n.t('copy'))}</option>`).join('')}</select>
              <button type="button" data-restore-selected class="${ui.secondary}">${LoroI18n.t('Restore')}</button></div></label>` : ''}
          </div></details>
        <p data-error class="hidden ${ui.note('error')}"></p>`;
    }

    async function ensureModels(engine) {
      if (!engine || models[engine] !== undefined) return;
      try { models[engine] = LoroModels.remember((await json(`/orchestrator/models/${encodeURIComponent(engine)}`)).models || []); } catch (_) { models[engine] = []; }
      if (view.dialog.isConnected) render();
    }

    render();
    view.setFooter(`<button type="button" data-close class="${ui.secondary}">${LoroI18n.t('Cancel')}</button><button type="button" data-save class="${ui.primary}">${LoroI18n.t('Save')}</button>`);
    ensureModels(state.principal.engine);
    state.executors.forEach((worker) => ensureModels(worker.engine));
    json('/usage/all').then((data) => {
      quotas = Object.fromEntries(engines.map((id) => [id, []]));
      for (const e of data.engines || []) quotas[e.id] = e.quotas || [];
      if (view.dialog.isConnected) render();
    }).catch(() => { quotas = Object.fromEntries(engines.map((id) => [id, []])); if (view.dialog.isConnected) render(); });

    json('/orchestrator/suggestions').then((data) => { advice = data; if (view.dialog.isConnected) render(); }).catch(() => {});
    view.dialog.addEventListener('click', async (event) => {
      const target = event.target.closest('button');
      const capabilityAction = target?.dataset.applyCapability ?? target?.dataset.dismissCapability;
      if (capabilityAction !== undefined) {
        event.stopImmediatePropagation();
        const sug = (advice.capabilities || [])[Number(capabilityAction)];
        if (!sug) return;
        const body = JSON.stringify({ executor_id: sug.executor_id, project: sug.project, capability: sug.capability });
        try {
          if (target.dataset.applyCapability !== undefined) {
            await json('/orchestrator/suggestions/capability/apply', { method: 'POST', body });
            const worker = state.executors.find((w) => w.id === sug.executor_id);
            const setting = { status: 'yes', reason: LoroI18n.t('passed Loro\'s test') };
            if (worker && sug.capability === 'build_and_test' && sug.project) {
              worker.project_capabilities = { ...(worker.project_capabilities || {}) };
              worker.project_capabilities[sug.project] = { ...(worker.project_capabilities[sug.project] || {}), [sug.capability]: setting };
            } else if (worker) {
              worker.capabilities = { ...(worker.capabilities || {}), [sug.capability]: setting };
            }
          } else {
            await json('/orchestrator/suggestions/capability/dismiss', { method: 'POST', body });
          }
          advice.capabilities = advice.capabilities.filter((item) => item !== sug);
        } catch (err) {
          window.LoroReport?.('orquestador', `Capacidad: ${err.message}`);
          await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: err.message });
        }
        render();
        return;
      }
      const aptitudeAction = target?.dataset.applyAptitude || target?.dataset.dismissAptitude || target?.dataset.recentAptitude;
      if (aptitudeAction) {
        event.stopImmediatePropagation();
        const [executorId, area, value] = aptitudeAction.split(':');
        const key = `${executorId}:${area}`;
        try {
          if (target.dataset.recentAptitude) {
            if (openRecent.has(key)) openRecent.delete(key); else openRecent.add(key);
          } else if (target.dataset.applyAptitude) {
            await json('/orchestrator/suggestions/apply', { method: 'POST', body: JSON.stringify({ executor_id: executorId, area, value: Number(value) }) });
            const worker = state.executors.find((w) => w.id === executorId);
            if (worker) worker.aptitudes = { ...(worker.aptitudes || {}), [area]: Number(value) };
            advice.suggestions = advice.suggestions.filter((sug) => `${sug.executor_id}:${sug.area}` !== key);
          } else {
            await json('/orchestrator/suggestions/dismiss', { method: 'POST', body: JSON.stringify({ executor_id: executorId, area }) });
            advice.suggestions = advice.suggestions.filter((sug) => `${sug.executor_id}:${sug.area}` !== key);
          }
        } catch (err) {
          window.LoroReport?.('orquestador', `Sugerencia: ${err.message}`);
          await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: err.message });
        }
        render();
      }
    }, true);
    view.dialog.addEventListener('click', async (event) => {
      const el = event.target.closest('button');
      if (!el) return;
      const d = el.dataset;
      if (d.engine) {
        const [role, id] = d.engine.split(':');
        if (role === 'executor' && !id) state.executor = null;
        else if (state[role]?.engine !== id) state[role] = { engine: id, model: '', effort: '', mode: state[role]?.mode || 'auto' };
        ensureModels(id);
      } else if (d.effort) {
        const [role, id] = d.effort.split(':');
        state[role].effort = id;
      } else if (d.mode) {
        const [role, id] = d.mode.split(':');
        state[role].mode = id;
      } else if (d.planFirst) {
        state.plan_first = d.planFirst === 'true';
      } else if (d.template) {
        applyTemplate(d.template);
      } else if (d.role) {
        // CAP-29: a role starts from its fixed skills (the server's table); the task ratings adjust them later.
        const [index, role] = d.role.split(':');
        const worker = state.executors[Number(index)];
        if (!worker || worker.role === role) return;
        worker.role = role;
        worker.aptitudes = { ...((simple().role_aptitudes || {})[role] || {}) };
        worker.cost = (simple().role_costs || {})[role] || worker.cost || 'normal';
      } else if (d.workerCost) {
        const [index, cost] = d.workerCost.split(':');
        const worker = state.executors[Number(index)];
        if (worker) worker.cost = cost;
      } else if (d.workerMode) {
        const [index, mode] = d.workerMode.split(':');
        const worker = state.executors[Number(index)];
        if (!worker) return;
        worker.mode = mode;
      } else if (d.reserve) {
        state.quota_reserve = d.reserve;
      } else if (d.fallbackAuto) {
        state.fallback_auto = d.fallbackAuto === 'true';
      } else if (d.autoCompact) {
        state.compact_after_batch = d.autoCompact === 'true';
      } else if (d.ctx) {
        const [role, key, value] = d.ctx.split(':');
        const target = state[`${role}_context`];
        if (value === 'all') delete target[key]; else target[key] = value;
      } else if (d.teamDetail) {
        state.team_detail = d.teamDetail === 'true';
      } else if (d.parallel) {
        state.max_parallel = Number(d.parallel);
      } else if (d.rounds) {
        state.max_rounds = Number(d.rounds);
      } else if (d.policy) {
        state.quota_policy = d.policy;
      } else if (d.fallback) {
        const i = state.fallback_engines.indexOf(d.fallback);
        if (i >= 0) state.fallback_engines.splice(i, 1); else state.fallback_engines.push(d.fallback);
      } else if (d.addWorker !== undefined) {
        const engine = engines[0];
        let n = 1;
        while (state.executors.some((worker) => worker.id === `${engine}-${n}`)) n++;
        state.executors.push({ id: `${engine}-${n}`, engine, model: '', effort: '', mode: 'auto', role: 'all',
          cost: (simple().role_costs || {}).all || 'normal', aptitudes: { ...((simple().role_aptitudes || {}).all || {}) }, capabilities: {}, tags: [], notes: '',
          default: state.executors.length === 0, min_remaining_percent: null, project_capabilities: {} });
        ensureModels(engine);
      } else if (d.removeWorker !== undefined) {
        const index = Number(d.removeWorker);
        state.executors.splice(index, 1);
        state.executors.forEach((worker, i) => { worker.default = i === 0; });
      } else if (d.defaultWorker !== undefined) {
        const index = Number(d.defaultWorker);
        state.executors.forEach((worker, i) => { worker.default = i === index; });
      } else if (d.ceiling !== undefined) {
        state.max_executor_mode = d.ceiling;
      } else if (d.decisionMode !== undefined) {
        state.decision_mode = d.decisionMode;
      } else if (d.newProfile !== undefined) {
        const name = await LoroDialog.ask({ title: LoroI18n.t('New profile'), label: LoroI18n.t('Profile name'), value: LoroI18n.t('New profile'), ok: LoroI18n.t('Create') });
        if (!name || !name.trim()) return;
        await json('/orchestrator/profiles', { method: 'POST', body: JSON.stringify({ name: name.trim(), profile: { ...payload(), name: name.trim() }, activate: true }) });
        await reloadSettings();
        return;
      } else if (d.dupProfile !== undefined) {
        const name = await LoroDialog.ask({ title: LoroI18n.t('Duplicate profile'), label: LoroI18n.t('Name of the copy'), value: `${state.name} (copia)`, ok: LoroI18n.t('Duplicate') });
        if (!name || !name.trim()) return;
        await json('/orchestrator/profiles', { method: 'POST', body: JSON.stringify({ name: name.trim(), profile: { ...payload(), name: name.trim() }, activate: true }) });
        await reloadSettings();
        return;
      } else if (d.renameProfile !== undefined && activeProfileId) {
        const name = await LoroDialog.ask({ title: LoroI18n.t('Rename profile'), label: LoroI18n.t('New name'), value: state.name, ok: LoroI18n.t('Rename') });
        if (!name || !name.trim()) return;
        await json(`/orchestrator/profiles/${encodeURIComponent(activeProfileId)}`, { method: 'PUT', body: JSON.stringify({ name: name.trim() }) });
        await reloadSettings();
        return;
      } else if (d.delProfile !== undefined && activeProfileId) {
        if (!await LoroDialog.confirm({ title: LoroI18n.t('Delete profile'), message: LoroI18n.t(`“${state.name}” will be deleted. Conversations already started do not change.`), ok: LoroI18n.t('Delete'), danger: true })) return;
        await json(`/orchestrator/profiles/${encodeURIComponent(activeProfileId)}`, { method: 'DELETE' });
        await reloadSettings();
        return;
      } else if (d.ackExternal !== undefined) {
        await json('/orchestrator/external-change/ack', { method: 'POST' });
        await reloadSettings();
        return;
      } else if (d.restoreVersion !== undefined) {
        await json(`/orchestrator/versions/${encodeURIComponent(d.restoreVersion)}/restore`, { method: 'POST' });
        await reloadSettings();
        return;
      } else if (d.restoreSelected !== undefined) {
        const vid = view.dialog.querySelector('[data-version-select]')?.value;
        if (!vid) return;
        await json(`/orchestrator/versions/${encodeURIComponent(vid)}/restore`, { method: 'POST' });
        await reloadSettings();
        return;
      } else if (d.acceptProposal !== undefined) {
        await json(`/orchestrator/proposals/${encodeURIComponent(d.acceptProposal)}/accept`, { method: 'POST', body: JSON.stringify({ activate: false }) });
        await reloadSettings();
        return;
      } else if (d.dismissProposal !== undefined) {
        await json(`/orchestrator/proposals/${encodeURIComponent(d.dismissProposal)}/dismiss`, { method: 'POST' });
        await reloadSettings();
        return;
      } else if (d.save !== undefined) {
        try {
          const saved = await json('/orchestrator/profile', { method: 'PUT', body: JSON.stringify(payload()) });
          profile = saved.profile;
          view.dialog.close();
          updateHeaderLabels();
        } catch (err) {
          const box = view.dialog.querySelector('[data-error]');
          box.textContent = LoroDialog.readable(err.message);
          box.classList.remove('hidden');
          window.LoroReport?.('orquestador', `Perfil: ${err.message}`);
        }
        return;
      } else {
        return;
      }
      render();
    });
    view.dialog.addEventListener('toggle', (event) => {
      const key = event.target?.dataset?.fold;
      if (key) { if (event.target.open) openFolds.add(key); else openFolds.delete(key); }
    }, true);
    view.dialog.addEventListener('change', async (event) => {
      if (event.target.matches('[data-select-profile]')) {
        const pid = event.target.value;
        if (pid && pid !== activeProfileId) {
          await json(`/orchestrator/profiles/${encodeURIComponent(pid)}/activate`, { method: 'POST' });
          await reloadSettings();
        }
        return;
      }
      const toggle = event.target.dataset.switch;
      if (toggle) {
        const on = event.target.checked;
        if (toggle === 'parallel') state.max_parallel = on ? (simple().parallel_when_on || 2) : 1;
        else if (toggle === 'review') state.final_review = on;
        else if (toggle === 'background') state.background = on;
        else if (toggle === 'plan_first') state.plan_first = on;
        else if (toggle === 'route_by_skill') state.route_by_skill = on;
        else if (toggle === 'check_capabilities') state.check_capabilities = on;
        render();
        return;
      }
      const field = event.target.dataset.field;
      if (field) { const [role, key] = field.split(':'); state[role][key] = event.target.value; }
      const workerField = event.target.dataset.worker;
      if (workerField) {
        const [index, key] = workerField.split(':');
        const worker = state.executors[Number(index)];
        if (!worker) return;
        if (key.startsWith('aptitude.')) worker.aptitudes[key.slice(9)] = Number(event.target.value);
        else if (key.startsWith('capability.')) worker.capabilities[key.slice(11)] = { status: event.target.value, reason: '' };
        else if (key.startsWith('projectCapability.')) {
          const projectPath = typeof activeWorkdir === 'string' && activeWorkdir.startsWith('/') ? activeWorkdir : '';
          if (!projectPath) return;
          worker.project_capabilities ||= {};
          const rules = { ...(worker.project_capabilities[projectPath] || {}) };
          if (event.target.value === 'inherit') delete rules[key.slice(18)];
          else rules[key.slice(18)] = { status: event.target.value, reason: '' };
          if (Object.keys(rules).length) worker.project_capabilities[projectPath] = rules;
          else delete worker.project_capabilities[projectPath];
        }
        else if (key === 'min_remaining_percent') worker[key] = event.target.value === '' ? null : Number(event.target.value);
        else if (key === 'tags') worker.tags = event.target.value.split(',').map((item) => item.trim().toLowerCase()).filter(Boolean);
        else if (key === 'engine' && worker.engine !== event.target.value) {
          Object.assign(worker, { engine: event.target.value, model: '', effort: '', project_capabilities: {}, tags: [] });
          // A not yet saved executor takes the new engine's name (a saved one keeps its id: history).
          if (!(p.executors || []).some((saved) => saved.id === worker.id)) {
            let n = 1;
            while (state.executors.some((other) => other !== worker && other.id === `${worker.engine}-${n}`)) n += 1;
            worker.id = `${worker.engine}-${n}`;
          }
          applyModelPreset(worker);
        } else if (key === 'model') {
          worker.model = event.target.value;
          applyModelPreset(worker);
          render();
        } else worker[key] = event.target.value;
        if (key === 'engine') { ensureModels(worker.engine); render(); }
      }
    });
    view.dialog.addEventListener('input', (event) => {
      if (event.target.matches('[data-profile-name]')) { state.name = event.target.value; return; }
      const field = event.target.dataset.number;
      if (field) state[field] = Math.max(0, Math.min(100, Number(event.target.value) || 0));
      const workerField = event.target.dataset.worker;
      if (workerField) {
        const [index, key] = workerField.split(':');
        const worker = state.executors[Number(index)];
        if (!worker) return;
        if (key === 'model' || key === 'notes') worker[key] = event.target.value;
        if (key === 'tags') worker.tags = event.target.value.split(',').map((item) => item.trim().toLowerCase()).filter(Boolean);
        if (key === 'min_remaining_percent') worker[key] = event.target.value === '' ? null : Number(event.target.value);
      }
    });
  }

  let lastSuggestionKeys = null;

  /** After a finished orchestration turn: a discreet notice if a new adjustment suggestion appeared. */
  async function checkSuggestions() {
    let data;
    try { data = await json('/orchestrator/suggestions'); } catch (_) { return; }
    const keys = new Set((data.suggestions || []).map((s) => `${s.executor_id}:${s.area}:${s.proposed}`));
    const fresh = lastSuggestionKeys ? [...keys].filter((k) => !lastSuggestionKeys.has(k)) : [];
    lastSuggestionKeys = keys;
    if (!fresh.length) return;
    const [executorId] = fresh[0].split(':');
    if (window.LoroToast) {
      window.LoroToast.show({
        message: LoroI18n.t(`There is a suggestion to adjust ${executorId}`),
        icon: 'tune',
        action: { label: LoroI18n.t('Review'), run: () => (window.showOrchestrationSettings || configure)() },
        duration: 12000,
      });
    }
  }

  /** The orchestrator settings, docked in the side panel in orchestrator mode, or as a panel from any chat. */
  function openSettings() {
    if (isActive() && window.showOrchestrationSettings) window.showOrchestrationSettings();
    else configure();
  }

  // C-54: what an agent left for the owner in the orchestrator settings, said like a memory proposal.
  const OWNER_NOTICE_TEXT = {
    orchestrator_profile: (title) => LoroI18n.t(`The agent proposes an orchestrator profile: “${title}”`),
    capability: (title) => LoroI18n.t(`An executor passed a capability test; mark it «Yes»?: “${title}”`),
  };

  /** After a turn: `owner_notices` of its done (kind, title, id), with a «Review» that opens where they are decided. */
  function onOwnerNotices(notices) {
    const list = (notices || []).filter((notice) => notice && notice.kind);
    if (!list.length) return;
    if (window.updatePendingProposalsBadge) {
      const prev = window.voxPendingProposals || {};
      const orch = Number(prev.orchestrator || 0) + list.length;
      const mem = Number(prev.memories || 0);
      const skl = Number(prev.skills || 0);
      window.updatePendingProposalsBadge({ memories: mem, skills: skl, orchestrator: orch, total: mem + skl + orch });
    }
    const first = list[0];
    const said = OWNER_NOTICE_TEXT[first.kind];
    const message = list.length > 1 ? LoroI18n.t(`${list.length} new proposals for the orchestrator`)
      : (said ? said(first.title) : LoroI18n.t(`There is something to review: “${first.title}”`));
    window.LoroToast?.show({ message, icon: 'auto_awesome', action: { label: LoroI18n.t('Review'), run: openSettings }, duration: 12000 });
  }

  /** The user's thumbs on the final answer of the orchestration (counts double). */
  async function rate(positive, button) {
    if (!activeConversationId) return;
    try {
      await json(`/orchestrations/${encodeURIComponent(activeConversationId)}/rating`, { method: 'POST', body: JSON.stringify({ positive }) });
      const icon = button?.querySelector('.material-symbols-outlined');
      if (icon) icon.style.fontVariationSettings = "'FILL' 1";
      checkSuggestions();
    } catch (err) {
      await LoroDialog.alert({ title: LoroI18n.t('Could not save the rating'), message: err.message });
    }
  }

  return {
    rate, checkSuggestions, onOwnerNotices, openSettings,
    ID, isActive, remembered, enter, leave, lastConversation, loadProfile, summary, principalLabel, participants, quotasPanel, listConversations,
    openConversation, execute, follow, rewind, resumeOnReconnect, review, showDelegation, stopFollowing, cancel, deleteConversation, startFromRelay, configure,
    compactPrincipal, principalCanCompact, freshPrincipal, contextMenu, planCard, versionsCard, openVersions, approvePlan, changePlan, cancelPlan, pendingPlanMessage, batchesPanel, batchLine, teamUpdated, toggleTeam, stopTask, teamRow,
    answerPermission,
    teamRows: () => team,
  };
})();
