// Bots: posts (a name, a mandate, a report) and plain scheduled tasks; each run works in a copy of the project.
const LoroSchedules = (() => {
  const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  const STATUS = { reported: 'Reported', started: 'Started', failed: 'Failed', stopped: 'Stopped at its time limit', cancelled: 'Stopped', error: 'It could not start', not_started: 'It could not start', no_git: 'The project no longer has Git', unchanged: 'Skipped: the project has not changed', throttled: 'Skipped: it used its runs for now' };
  // What wakes a post besides its time (the server watches them with code, never a model).
  const EVENTS = [['day_start', 'When my day starts'], ['commit', 'A new commit'], ['branch', 'A change of branch'],
    ['check_failed', 'A check of the project fails'], ['disk_low', 'The disk is almost full'], ['quota_low', 'An engine is running out of quota']];
  let panel = null;
  let tasks = [];
  let templates = [];  // ready-made posts from the server, in the owner's language
  let comparisons = null;
  let refresh = 0;  // «Compare models» (block 11); null on a server without it

  async function request(path, options = {}) {
    const response = await apiFetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Error ${response.status}`);
    return data;
  }

  const when = (task) => task.kind === 'event' ? LoroI18n.t('Only when something happens')
    : task.kind === 'daily' ? `${LoroI18n.t('Every day')} ${task.time}`
    : task.kind === 'weekly' ? `${LoroI18n.t(DAYS[task.weekday])} ${task.time}`
      : task.kind === 'hours' ? `${LoroI18n.t('Hours between runs')}: ${task.every}`
        : `${LoroI18n.t('Once')} · ${task.at.replace('T', ' ')}`;

  const isPost = (task) => Boolean((task.name || '').trim());
  const eventsLine = (task) => `${LoroI18n.t(task.kind === 'event' ? 'Wakes on' : 'Also wakes on')}: ${EVENTS.filter(([id]) => (task.events || []).includes(id)).map(([, label]) => LoroI18n.t(label).toLowerCase()).join(', ')}`;

  // What a post may do, in one line: whether it changes files and its limits.
  function mandateLine(task) {
    const m = task.mandate || {};
    const write = m.write === 'copy' ? LoroI18n.t('Can change files in its copy') : LoroI18n.t('Reads only');
    const audit = m.audit ? ` · ${LoroI18n.t('Audited by another maker')}` : '';
    const free = m.free_network ? ` · ${LoroI18n.t('Free network')}` : '';
    return `${write} · ${LoroI18n.t('Up to {} runs a day').replace('{}', m.max_runs_day)} · ${LoroI18n.t('{} min each').replace('{}', m.max_minutes)}${audit}${free}`;
  }

  // Where it applies by itself (autonomy, given by hand); on hold when it was granted to another model.
  function autonomyLine(task) {
    const m = task.mandate || {};
    if (!(m.apply_zones || []).length) return '';
    const zones = m.apply_zones.join(', ');
    return (m.apply_model || '') === (task.model || '')
      ? LoroI18n.t('Applies its changes by itself in {}').replace('{}', zones)
      : LoroI18n.t('On hold: it applied by itself in {} with another model; save the post again to grant it to this one').replace('{}', zones);
  }

  // «More room?»: Loro proposes, the owner decides. Never raised without this answer.
  function proposalHtml(task) {
    const p = task.proposal;
    if (!p) return '';
    const esc = LoroSafe.esc;
    const ui = LoroDialog.ui;
    return `<div class="rounded-lg border border-primary/40 bg-surface-container-high p-2 flex flex-col gap-1.5" data-proposal>
      <p class="flex items-start gap-1.5 text-[13px] text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">trending_up</span>
        <span>${esc(LoroI18n.t('You applied its last {} changes in {} without discarding any. Let it apply there by itself?').replace('{}', p.runs).replace('{}', p.zone))}</span></p>
      <div class="flex flex-wrap gap-1">
        ${ui.button(ui.primary, 'check', LoroI18n.t('Let it apply in {}').replace('{}', p.zone), `data-accept="${task.id}"`)}
        ${ui.button(ui.secondary, 'close', LoroI18n.t('Not now'), `data-decline="${task.id}"`)}
      </div></div>`;
  }

  const OUTCOMES = { waiting: ['hourglass_top', 'Waiting for your decision'], applied: ['check_circle', 'You applied it'], applied_alone: ['task_alt', 'Applied by itself'],
    discarded: ['delete', 'You discarded it'], reported: ['description', 'Reported'], failed: ['error', 'Failed'], stopped: ['timer_off', 'Stopped at its time limit'], beyond: ['block', 'Went beyond its mandate'], cancelled: ['stop_circle', 'Stopped'] };
  // What the auditor of another maker said (block 14): text and icon, never colour alone.
  const AUDITS = { passed: ['verified', 'Audit: no problems'], notes: ['rate_review', 'Audit: notes'], unresolved: ['report', 'Audit: problems found'],
    not_reviewed: ['help', 'Audit: could not review'] };
  function auditHtml(audit) {
    if (!audit || !AUDITS[audit.state]) return '';
    const esc = LoroSafe.esc;
    const [icon, text] = AUDITS[audit.state];
    const who = audit.maker ? ` (${audit.maker}${audit.same_maker ? `, ${LoroI18n.t('same maker')}` : ''})` : '';
    return `<span class="flex items-center gap-1 text-[12px] text-on-surface" data-audit="${esc(audit.state)}"><span class="material-symbols-outlined text-[14px]" aria-hidden="true">${icon}</span>${esc(LoroI18n.t(text))}${esc(who)}</span>`;
  }
  const BY = { owner: 'You changed it', proposal: 'You accepted a proposal', model_gone: 'Its model is gone: on hold until you grant it again' };

  /** Draws only what changed (a bot at work redraws every few seconds) and leaves the keyboard focus where it was. */
  const drawnHtml = new WeakMap();
  function paint(element, html) {
    if (drawnHtml.get(element) === html && element.childElementCount) return;
    const held = document.activeElement;
    const inside = held && element.contains(held);
    const same = (node) => JSON.stringify({ ...node.dataset }) === JSON.stringify({ ...held.dataset });
    element.innerHTML = html;
    drawnHtml.set(element, html);
    if (inside) [...element.querySelectorAll(held.tagName)].find(same)?.focus({ preventScroll: true });
  }

  // The three histories of a post: what it did and what you did with it, how each model went, and its autonomy.
  async function showHistory(task) {
    const esc = LoroSafe.esc;
    const h = await request(`/team/posts/${encodeURIComponent(task.id)}/history`);
    const model = (id) => LoroModels.name(id) || LoroI18n.t('Default');
    const runs = h.experience.length ? h.experience.map(r => {
      const [icon, text] = OUTCOMES[r.outcome] || OUTCOMES.failed;
      return `<li class="flex items-start gap-2"><span class="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden="true">${icon}</span>
        <span class="min-w-0"><span class="text-on-surface">${esc(LoroI18n.t(text))}</span> <span class="text-on-surface-variant">· ${esc(r.at.replace('T', ' '))} · ${esc(model(r.model))}${r.files ? ` · ${esc(r.files === 1 ? LoroI18n.t('1 file') : LoroI18n.t('{} files').replace('{}', r.files))}` : ''}${(r.zones || []).length ? ` · ${esc(r.zones.join(', '))}` : ''}${r.verified ? ` · ${esc(LoroI18n.t('proven'))}` : ''}</span>
        ${r.summary ? `<span class="block text-[12px] text-on-surface-variant break-words">«${esc(r.summary)}»</span>` : ''}${auditHtml(r.audit)}${r.reason ? `<span class="block text-[12px] text-on-surface break-words">${esc(LoroI18n.t('Why'))}: ${esc(r.reason)}</span>` : ''}</span></li>`;
    }).join('') : `<li class="text-on-surface-variant">${esc(LoroI18n.t('Nothing yet.'))}</li>`;
    const models = Object.entries(h.models);
    const byModel = models.length ? models.map(([id, m]) => `<li><span class="text-on-surface">${esc(model(id))}</span>
      <span class="text-on-surface-variant">· ${esc(LoroI18n.t(m.runs === 1 ? '1 run' : '{} runs').replace('{}', m.runs))} · ${esc(LoroI18n.t('{} applied').replace('{}', m.applied))} · ${esc(LoroI18n.t('{} discarded').replace('{}', m.discarded))} · ${esc(LoroI18n.t(m.failed === 1 ? '1 failure' : '{} failures').replace('{}', m.failed))} · ${esc(LoroI18n.t('{} proven').replace('{}', m.verified))}${m.compared ? ` · ${esc(LoroI18n.t('compared: {} of {} passed').replace('{}', m.compared_passed).replace('{}', m.compared))}` : ''}</span></li>`).join('')
      : `<li class="text-on-surface-variant">${esc(LoroI18n.t('Nothing yet.'))}</li>`;
    const autonomy = h.autonomy.length ? h.autonomy.map(a => `<li><span class="text-on-surface">${esc(LoroI18n.t(BY[a.by] || BY.owner))}</span>
      <span class="text-on-surface-variant">· ${esc(a.at.replace('T', ' '))} · ${esc(model(a.model))} · ${esc(a.zones.length ? a.zones.join(', ') : LoroI18n.t('it always asks'))}</span></li>`).join('')
      : `<li class="text-on-surface-variant">${esc(LoroI18n.t('It always asks: you have not let it apply anything by itself.'))}</li>`;
    const section = (title, note, items, attr) => `<section class="flex flex-col gap-1" ${attr}><h3 class="font-semibold text-on-surface">${esc(LoroI18n.t(title))}</h3>
      <p class="text-[12px] text-on-surface-variant">${esc(LoroI18n.t(note))}</p><ul class="flex flex-col gap-1.5 text-[13px]">${items}</ul></section>`;
    const view = LoroDialog.panel({ title: `${LoroI18n.t('History')} · ${task.name}`, icon: 'history', width: 620 });
    view.body.innerHTML = `<div class="flex flex-col gap-4" data-history>
      ${section('Experience', 'What it did and what you did with it. A new model inherits it, and the post is reminded of it.', runs, 'data-experience')}
      ${section('By model', 'How each model did in this post.', byModel, 'data-by-model')}
      ${section('Autonomy', 'Where it may apply by itself, who decided it and for which model. Loro only proposes it.', autonomy, 'data-autonomy')}</div>`;
    if (!view.dialog.open) view.dialog.showModal();
  }


  // ----- The team as bots: a face per post, how it is now, its last runs and what they spent -----
  const DOT = { reported: '#22c55e', applied: '#60a5fa', applied_alone: '#60a5fa', discarded: '#9ca3af', cancelled: '#9ca3af', waiting: '#f59e0b',
    failed: '#ef4444', stopped: '#ef4444', beyond: '#ef4444' };
  const recentOf = (task) => task.recent_results || [];
  const lastOutcome = (task) => recentOf(task).at(-1)?.outcome || '';
  function botState(task) {
    if (task.working) return 'working';
    if (task.proposal || lastOutcome(task) === 'waiting') return 'needs';
    if (!task.enabled) return 'asleep';
    if (['failed', 'stopped', 'beyond'].includes(lastOutcome(task)) || task.last_status === 'failed') return 'failed';
    return 'idle';
  }
  function untilText(iso) {
    const minutes = Math.round((new Date(iso) - Date.now()) / 60000);
    if (!iso || Number.isNaN(minutes)) return '';
    if (minutes < 1) return LoroI18n.t('any moment now');
    if (minutes < 60) return LoroI18n.t('in {} min').replace('{}', minutes);
    if (minutes < 48 * 60) return LoroI18n.t('in {} h {} min').replace('{}', Math.floor(minutes / 60)).replace('{}', minutes % 60);
    return LoroI18n.t('in {} days').replace('{}', Math.round(minutes / 1440));
  }
  function botStateText(task) {
    const state = botState(task);
    if (state === 'working') return LoroI18n.t('Working now');
    if (state === 'needs') return LoroI18n.t('Needs you');
    if (state === 'asleep') return LoroI18n.t('Disabled');
    if (state === 'failed') return LoroI18n.t('Its last run failed');
    if (task.kind === 'event') return LoroI18n.t('Waiting for something to happen');
    return `${LoroI18n.t('Acts')} ${untilText(task.next_run)}`;
  }
  const tokensText = (n) => n >= 1e6 ? `${(n / 1e6).toFixed(1)} M` : n >= 1000 ? `${(n / 1000).toFixed(1)} k` : String(n || 0);
  const today = () => new Date().toLocaleDateString('sv');  // YYYY-MM-DD, local: the server writes local times
  function spentToday(task) {
    const runs = recentOf(task).filter(r => String(r.at || '').startsWith(today()));
    return { runs: runs.length, tokens: runs.reduce((sum, r) => sum + (r.tokens || 0), 0) };
  }
  function dotsHtml(runs, size = 9) {
    const esc = LoroSafe.esc;
    if (!runs.length) return `<span class="text-[11px] text-on-surface-variant">${esc(LoroI18n.t('No runs yet'))}</span>`;
    return `<span class="flex items-center gap-1" data-dots>${runs.map(r => {
      const text = `${LoroI18n.t((OUTCOMES[r.outcome] || OUTCOMES.failed)[1])} · ${String(r.at || '').replace('T', ' ')}${r.tokens ? ` · ${tokensText(r.tokens)} tokens` : ''}`;
      return `<span title="${esc(text)}" aria-label="${esc(text)}" role="img" style="width:${size}px;height:${size}px;border-radius:9999px;background:${DOT[r.outcome] || DOT.failed};display:inline-block"></span>`;
    }).join('')}</span>`;
  }

  // A short word for the state (the badge) and its colour; the longer text (botStateText) goes under it.
  const BADGE = { working: ['Working now', 'bg-primary/15 text-primary'], needs: ['Needs you', 'bg-warning/10 text-warning'],
    failed: ['Failed', 'bg-error/10 text-error'], asleep: ['Disabled', 'bg-surface-container-highest text-on-surface-variant'],
    idle: ['On standby', 'bg-success/15 text-success'] };
  function stateBadge(state) {
    const [text, tone] = BADGE[state] || BADGE.idle;
    return `<span class="badge badge-sm border-0 font-medium ${tone} shrink-0 gap-1 whitespace-nowrap" data-bot-badge="${state}">${state === 'working' ? '<span class="loading loading-dots loading-xs"></span>' : ''}${LoroSafe.esc(LoroI18n.t(text))}</span>`;
  }
  function roleOf(task) {
    const template = templates.find(t => t.id === task.template);
    return template?.description || String(task.prompt || '').split('\n')[0];
  }

  function botTile(task) {
    const esc = LoroSafe.esc;
    const state = botState(task);
    const spent = spentToday(task);
    const maxDay = Number(task.mandate?.max_runs_day || 0);
    const report = task.last_report?.text ? task.last_report.text.replace(/\s+/g, ' ').trim() : '';
    const detail = state === 'idle' || state === 'working' ? botStateText(task) : state === 'asleep' ? LoroI18n.t('Enable it to put it to work') : botStateText(task);
    return `<button type="button" data-bot="${task.id}" class="lo-bot-tile card card-compact text-left bg-surface-container border border-outline-variant/60 transition hover:border-primary/60 hover:bg-surface-container-high hover:-translate-y-0.5 hover:shadow-lg ${state === 'asleep' ? 'opacity-80' : ''}">
      <span class="card-body gap-3">
        <span class="flex items-start gap-3">
          ${LoroAvatars.avatar(LoroAvatars.of(task), state, 60, task.name)}
          <span class="min-w-0 flex-1 flex flex-col gap-1">
            <span class="flex items-start justify-between gap-2"><span class="card-title text-[15px] leading-snug text-on-surface break-words min-w-0">${esc(task.name)}</span>${stateBadge(state)}</span>
            <span class="text-[12px] text-on-surface-variant line-clamp-2">${esc(roleOf(task))}</span>
          </span>
        </span>
        <span class="rounded-xl bg-surface-container-high px-3 py-2 text-[12px] leading-snug ${report ? 'text-on-surface' : 'text-on-surface-variant italic'}" data-bot-last>
          <span class="line-clamp-2">${esc(report || LoroI18n.t(recentOf(task).length || task.last_run ? 'No report from its last run' : 'It has not acted yet'))}</span></span>
        <span class="text-[12px] ${state === 'needs' || state === 'failed' ? 'text-error' : 'text-on-surface-variant'}" data-bot-state="${state}">${esc(detail)}</span>
        <span class="flex flex-col gap-1.5">
          <span class="flex items-center justify-between gap-2">${recentOf(task).length ? dotsHtml(recentOf(task)) : '<span></span>'}
            <span class="text-[11px] text-on-surface-variant whitespace-nowrap">${esc(tokensText(spent.tokens))} tokens ${esc(LoroI18n.t('today'))}</span></span>
          ${maxDay ? `<span class="flex items-center gap-2"><progress class="progress ${spent.runs >= maxDay ? 'progress-error' : 'progress-primary'} h-1.5 flex-1" value="${Math.min(spent.runs, maxDay)}" max="${maxDay}"></progress>
            <span class="text-[11px] text-on-surface-variant whitespace-nowrap">${spent.runs}/${maxDay} ${esc(LoroI18n.t('today'))}</span></span>` : ''}
        </span>
      </span>
    </button>`;
  }

  function teamSummary(posts) {
    const esc = LoroSafe.esc;
    const count = (state) => posts.filter(p => botState(p) === state).length;
    const tokens = posts.reduce((sum, p) => sum + spentToday(p).tokens, 0);
    const week = Date.now() - 7 * 86400000;
    const runs = posts.reduce((sum, p) => sum + recentOf(p).filter(r => new Date(r.at) >= week).length, 0);
    const active = posts.filter(p => p.enabled).length;
    const stat = (icon, title, value, desc, tone = 'text-on-surface') => `<div class="stat min-w-0 overflow-hidden rounded-2xl bg-surface-container border border-outline-variant/60 px-4 py-3">
      <div class="stat-figure text-primary"><span class="material-symbols-outlined text-[26px]" aria-hidden="true">${icon}</span></div>
      <div class="stat-title whitespace-normal text-[12px] text-on-surface-variant">${esc(LoroI18n.t(title))}</div>
      <div class="stat-value text-[24px] ${tone}">${esc(String(value))}</div>
      <div class="stat-desc whitespace-normal text-[11px] text-on-surface-variant">${esc(desc)}</div></div>`;
    return `<div class="lo-team-summary text-on-surface" data-team-summary><div>
      ${stat('smart_toy', 'Bots', posts.length, (active === 1 ? LoroI18n.t('1 enabled') : LoroI18n.t('{} enabled').replace('{}', active)))}
      ${stat(count('needs') ? 'front_hand' : 'bolt', count('needs') ? 'Need you' : 'Working now', count('needs') || count('working'),
        count('needs') ? LoroI18n.t('Open them to decide') : LoroI18n.t('{} on standby').replace('{}', count('idle')), count('needs') ? 'text-warning' : 'text-on-surface')}
      ${stat('toll', 'Tokens today', tokensText(tokens), LoroI18n.t('Between all of them'))}
      ${stat('event_repeat', 'This week', runs, runs === 1 ? LoroI18n.t('1 run') : LoroI18n.t('{} runs').replace('{}', runs))}
    </div></div>`;
  }

  // The bot's own page: its last report, what it spent, its history and its contract, without opening the conversation.
  let ficha = null;  // { id, view } while it is open
  async function openBot(id) {
    const task = tasks.find(t => t.id === id);
    if (!task) { ficha?.view?.dialog?.close(); return; }  // deleted from its own page
    const view = ficha?.view?.dialog?.open ? ficha.view : LoroDialog.panel({ title: task.name, icon: 'smart_toy', width: 640 });
    if (!ficha || ficha.view !== view) {
      view.dialog.addEventListener('click', onClick);
      view.dialog.addEventListener('close', () => { if (ficha?.view === view) ficha = null; }, { once: true });
    }
    ficha = { id, view };
    let h = null;
    try { h = await request(`/team/posts/${encodeURIComponent(id)}/history`); } catch (_) { /* the page shows what the card knows */ }
    if (ficha?.view !== view || ficha.id !== id) return;  // closed, or another bot opened, while it loaded
    renderBot(task, h);
    if (!view.dialog.open) view.dialog.showModal();
  }

  function renderBot(task, h) {
    const esc = LoroSafe.esc;
    const ui = LoroDialog.ui;
    const state = botState(task);
    const experience = h?.experience || [];
    const last = experience[0];
    const spent = spentToday(task);
    const maxDay = Number(task.mandate?.max_runs_day || 0);
    // Tokens by day, the last 7 days, from what it remembers (its last 30 runs).
    const days = [...Array(7)].map((_, i) => new Date(Date.now() - (6 - i) * 86400000).toLocaleDateString('sv'));
    const byDay = days.map(day => experience.filter(r => String(r.at).startsWith(day)).reduce((sum, r) => sum + (r.tokens || 0), 0));
    const top = Math.max(1, ...byDay);
    const bars = days.map((day, i) => `<span class="flex flex-col items-center gap-1 flex-1" title="${esc(day)} · ${tokensText(byDay[i])} tokens">
      <span class="w-full rounded-t bg-primary/70" style="height:${Math.max(2, Math.round(48 * byDay[i] / top))}px"></span>
      <span class="text-[10px] text-on-surface-variant">${esc(new Date(day + 'T12:00').toLocaleDateString(undefined, { weekday: 'narrow' }))}</span></span>`).join('');
    const section = (icon, title, body, attr = '') => `<section class="flex flex-col gap-2 rounded-2xl bg-surface-container p-3" ${attr}>
      <h3 class="flex items-center gap-1.5 font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">${icon}</span>${esc(LoroI18n.t(title))}</h3>${body}</section>`;
    const model = (id) => LoroModels.name(id) || LoroI18n.t('Default');
    const timeline = experience.length ? `<ol class="flex flex-col gap-2 border-l-2 border-outline-variant pl-3">${experience.map(r => {
      const [icon, text] = OUTCOMES[r.outcome] || OUTCOMES.failed;
      const facts = [String(r.at).replace('T', ' '), model(r.model), r.minutes ? `${r.minutes} min` : '', r.tokens ? `${tokensText(r.tokens)} tokens` : '',
        r.files ? (r.files === 1 ? LoroI18n.t('1 file') : LoroI18n.t('{} files').replace('{}', r.files)) : ''].filter(Boolean).join(' · ');
      return `<li class="relative text-[13px]"><span class="absolute -left-[19px] top-1 h-2.5 w-2.5 rounded-full" style="background:${DOT[r.outcome] || DOT.failed}"></span>
        <span class="flex items-center gap-1 text-on-surface"><span class="material-symbols-outlined text-[15px]" aria-hidden="true">${icon}</span>${esc(LoroI18n.t(text))}</span>
        <span class="block text-[12px] text-on-surface-variant">${esc(facts)}</span>
        ${r.summary ? `<span class="block text-[12px] text-on-surface break-words">«${esc(r.summary)}»</span>` : ''}${auditHtml(r.audit)}${r.reason ? `<span class="block text-[12px] text-on-surface break-words">${esc(LoroI18n.t('Why'))}: ${esc(r.reason)}</span>` : ''}
        ${r.conversation ? `<button type="button" data-open-run="${esc(r.conversation)}" class="btn btn-ghost btn-xs mt-0.5 gap-1"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">forum</span>${esc(LoroI18n.t('Open the conversation'))}</button>` : ''}</li>`;
    }).join('')}</ol>` : `<p class="text-[13px] text-on-surface-variant">${esc(LoroI18n.t('Nothing yet.'))}</p>`;
    const models = Object.entries(h?.models || {}).map(([id, m]) => `<li><span class="text-on-surface">${esc(model(id))}</span>
      <span class="text-on-surface-variant">· ${esc(LoroI18n.t(m.runs === 1 ? '1 run' : '{} runs').replace('{}', m.runs))} · ${esc(LoroI18n.t('{} applied').replace('{}', m.applied))} · ${esc(LoroI18n.t(m.failed === 1 ? '1 failure' : '{} failures').replace('{}', m.failed))}${m.tokens ? ` · ${tokensText(m.tokens)} tokens` : ''}</span></li>`).join('');
    const page = `<div class="flex flex-col gap-3" data-bot-page="${task.id}">
      <div class="flex items-center gap-5 rounded-2xl bg-surface-container p-4">
        ${LoroAvatars.avatar(LoroAvatars.of(task), state, 96, task.name)}
        <div class="min-w-0 flex flex-col gap-1">
          <p class="flex flex-wrap items-center gap-2"><span class="font-title text-[22px] font-semibold text-on-surface break-words">${esc(task.name)}</span>${stateBadge(state)}</p>
          <p class="text-[13px] text-on-surface-variant">${esc(roleOf(task))}</p>
          <p class="text-[13px] ${state === 'needs' || state === 'failed' ? 'text-error' : 'text-on-surface'}">${esc(botStateText(task))}</p>
          <p class="text-[12px] text-on-surface-variant">${esc(when(task))} · ${esc(task.project.split('/').pop())} · ${esc(window.voxEngineNames?.[task.engine] || task.engine)}${task.model ? ` · ${esc(LoroModels.current(task.model))}` : ''}</p>
        </div>
      </div>
      <div class="flex flex-wrap gap-1">
        ${task.working ? ui.button(ui.primary, 'stop', LoroI18n.t('Stop'), `data-stop="${task.id}"`) : ui.button(ui.primary, 'play_arrow', LoroI18n.t('Act now'), `data-run="${task.id}"`)}
        ${ui.button(ui.secondary, task.enabled ? 'toggle_off' : 'toggle_on', LoroI18n.t(task.enabled ? 'Disable' : 'Enable'), `data-toggle="${task.id}"`)}
        ${ui.button(ui.secondary, 'edit', LoroI18n.t('View and edit'), `data-edit="${task.id}"`)}
        ${last?.conversation ? ui.button(ui.secondary, 'forum', LoroI18n.t('Open the conversation'), `data-open-run="${esc(last.conversation)}"`) : ''}
        ${ui.button(ui.secondary, 'history', LoroI18n.t('History'), `data-history="${task.id}"`)}
        ${ui.button(ui.danger, 'delete', LoroI18n.t('Delete'), `data-delete="${task.id}"`)}
      </div>
      ${proposalHtml(task)}
      ${section('description', 'Last report', task.last_report?.text ? `<p class="flex items-center justify-between gap-2 text-[12px] text-on-surface-variant"><span>${esc(task.last_report.at.replace('T', ' '))}</span>
          <button type="button" data-listen="${task.id}" class="btn btn-ghost btn-xs"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">volume_up</span>${esc(LoroI18n.t('Listen'))}</button></p>
        <div class="whitespace-pre-wrap break-words text-[14px] leading-relaxed text-on-surface" data-report>${esc(task.last_report.text)}</div>`
        : `<p class="text-[13px] text-on-surface-variant">${esc(LoroI18n.t('It has not reported anything yet.'))}</p>`, 'data-bot-report')}
      ${section('toll', 'Spending', `<div class="grid gap-2 text-[13px]" style="grid-template-columns:repeat(auto-fit,minmax(130px,1fr))">
          <div><p class="text-[11px] text-on-surface-variant">${esc(LoroI18n.t('Last run'))}</p><p class="text-on-surface font-semibold">${last ? `${esc(tokensText(last.tokens || 0))} tokens · ${esc(String(last.minutes || 0))} min` : '—'}</p></div>
          <div><p class="text-[11px] text-on-surface-variant">${esc(LoroI18n.t('Today'))}</p><p class="text-on-surface font-semibold">${esc(tokensText(spent.tokens))} tokens</p></div>
          <div><p class="text-[11px] text-on-surface-variant">${esc(LoroI18n.t('Runs today'))}</p><p class="text-on-surface font-semibold">${spent.runs}${maxDay ? ` / ${maxDay}` : ''}</p>
            ${maxDay ? `<span class="mt-1 block h-1.5 rounded-full bg-surface-container-highest"><span class="block h-1.5 rounded-full ${spent.runs >= maxDay ? 'bg-error' : 'bg-primary'}" style="width:${Math.min(100, Math.round(100 * spent.runs / maxDay))}%"></span></span>` : ''}</div>
        </div>
        <p class="text-[11px] text-on-surface-variant">${esc(LoroI18n.t('Tokens of the last 7 days'))}</p>
        <div class="flex items-end gap-1.5" style="height:66px" data-bot-week>${bars}</div>`, 'data-bot-spending')}
      ${section('timeline', 'History', `<p class="text-[12px] text-on-surface-variant">${esc(LoroI18n.t('What it did and what you did with it. A new model inherits it, and the post is reminded of it.'))}</p>${timeline}`, 'data-bot-history')}
      ${section('handshake', 'Its contract', `<p class="text-[13px] text-on-surface">${esc(mandateLine(task))}</p>
        ${(task.events || []).length ? `<p class="text-[12px] text-on-surface-variant">${esc(eventsLine(task))}</p>` : ''}
        ${autonomyLine(task) ? `<p class="text-[12px] text-on-surface-variant">${esc(autonomyLine(task))}</p>` : ''}
        <p class="whitespace-pre-wrap break-words text-[12px] text-on-surface-variant">${esc(task.prompt)}</p>
        ${models ? `<p class="text-[11px] text-on-surface-variant">${esc(LoroI18n.t('By model'))}</p><ul class="flex flex-col gap-1 text-[12px]">${models}</ul>` : ''}`, 'data-bot-contract')}
    </div>`;
    paint(ficha.view.body, page);
  }

  function card(task) {
    const ui = LoroDialog.ui;
    const esc = LoroSafe.esc;
    const post = isPost(task);
    return `<article class="${ui.card} flex flex-col gap-1.5 ${task.enabled ? '' : 'opacity-60'}" data-kind="${post ? 'post' : 'task'}">
        ${post ? `<p class="flex items-center gap-1.5 font-semibold text-on-surface"><span class="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">badge</span><span class="break-words">${esc(task.name)}</span></p>` : ''}
        <button type="button" data-edit="${task.id}" class="btn btn-ghost btn-sm h-auto min-h-8 w-full justify-start py-1 text-left font-normal"><span class="line-clamp-3 whitespace-pre-wrap break-words">${esc(task.prompt)}</span></button>
        <p class="text-[12px] text-on-surface-variant">${esc(when(task))} · ${esc(task.project.split('/').pop())} · ${esc(window.voxEngineNames?.[task.engine] || task.engine)}</p>
        ${post && (task.events || []).length ? `<p class="flex items-start gap-1 text-[12px] text-on-surface-variant" data-events><span class="material-symbols-outlined text-[16px]" aria-hidden="true">bolt</span><span>${esc(eventsLine(task))}</span></p>` : ''}
        ${post ? `<p class="text-[12px] text-on-surface-variant" data-mandate>${esc(mandateLine(task))}</p>` : ''}
        ${post && autonomyLine(task) ? `<p class="flex items-start gap-1 text-[12px] text-on-surface-variant" data-autonomy-line><span class="material-symbols-outlined text-[16px]" aria-hidden="true">verified_user</span><span>${esc(autonomyLine(task))}</span></p>` : ''}
        ${post ? proposalHtml(task) : ''}
        ${post && task.last_report?.text ? `<div class="rounded-lg bg-surface-container-high p-2" data-report>
          <p class="flex items-center justify-between gap-2 text-[12px] text-on-surface-variant"><span>${esc(LoroI18n.t('Last report'))} · ${esc(task.last_report.at.replace('T', ' '))}</span>
            <button type="button" data-listen="${task.id}" class="btn btn-ghost btn-xs" aria-label="${esc(LoroI18n.t('Listen'))}"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">volume_up</span>${esc(LoroI18n.t('Listen'))}</button></p>
          <p class="line-clamp-6 whitespace-pre-wrap break-words text-[13px] text-on-surface">${esc(task.last_report.text)}</p></div>` : ''}
        <p class="text-[12px] text-on-surface-variant">${!task.enabled ? LoroI18n.t('Disabled') : task.kind === 'event' ? LoroI18n.t('Waiting for something to happen') : `${LoroI18n.t('Next')}: ${esc(task.next_run.replace('T', ' '))}`}${task.last_run ? ` · ${LoroI18n.t('Last')}: ${esc(task.last_run.replace('T', ' '))} (${esc(LoroI18n.t(STATUS[task.last_status] || task.last_status))})` : ''}</p>
        <div class="flex flex-wrap gap-1">
          ${ui.button(ui.secondary, 'edit', LoroI18n.t('View and edit'), `data-edit="${task.id}"`)}
          ${task.working ? ui.button(ui.secondary, 'stop', LoroI18n.t('Stop'), `data-stop="${task.id}"`) : ui.button(ui.secondary, 'play_arrow', LoroI18n.t(post ? 'Act now' : 'Run now'), `data-run="${task.id}"`)}
          ${post ? ui.button(ui.secondary, 'history', LoroI18n.t('History'), `data-history="${task.id}"`) : ''}
          ${ui.button(ui.secondary, task.enabled ? 'toggle_off' : 'toggle_on', LoroI18n.t(task.enabled ? 'Disable' : 'Enable'), `data-toggle="${task.id}"`)}
          ${ui.button(ui.danger, 'delete', LoroI18n.t('Delete'), `data-delete="${task.id}"`)}
        </div></article>`;
  }

  function render() {
    if (!panel) return;
    const ui = LoroDialog.ui;
    const esc = LoroSafe.esc;
    const posts = tasks.filter(isPost);
    const plain = tasks.filter(task => !isPost(task));
    paint(panel.body, `<section class="flex flex-col gap-2" data-group="posts">
        ${ui.sectionHead(LoroI18n.t('Posts'), 'smart_toy', ui.button(ui.primary, 'add', LoroI18n.t('New post'), 'data-new-post'))}
        <p class="${ui.note()}">${esc(LoroI18n.t('A post looks after something on its own: you give it a name, what it takes care of and how far it may go. It works in a copy of the project and Loro closes Git\'s push to it. Engine makers may limit automatic use of subscriptions, so keep the limits small.'))}</p>
        ${posts.length ? `${teamSummary(posts)}<div class="grid gap-3" style="grid-template-columns:repeat(auto-fill,minmax(280px,1fr))" data-team>${posts.map(botTile).join('')}</div>` : `<p class="text-[13px] text-on-surface-variant">${esc(LoroI18n.t('No posts yet.'))}</p>`}
        ${templates.length ? `<p class="text-[12px] text-on-surface-variant">${esc(LoroI18n.t('Or start from a template (it is created disabled):'))}</p>
        <div class="flex flex-wrap gap-1" data-templates>
          ${templates.filter(t => t.id !== 'secretary' || !posts.some(task => task.template === 'secretary')).map(t => `<button type="button" data-template="${esc(t.id)}" ${t.id === 'secretary' ? 'data-new-secretary' : ''} title="${esc(t.description)}" class="lo-bot-tile btn btn-ghost h-auto min-h-0 gap-2 rounded-full border border-dashed border-outline-variant py-1 pl-1 pr-3 font-normal normal-case">${LoroAvatars.avatar(t.avatar || LoroAvatars.of(t), 'plain', 28, t.name)}<span class="text-on-surface">${esc(t.name)}</span><span class="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">add</span></button>`).join('')}
        </div>` : ''}
      </section>
      <section class="mt-3 flex flex-col gap-2" data-group="tasks">
        ${ui.sectionHead(LoroI18n.t('Scheduled tasks'), 'event_repeat', ui.button(ui.secondary, 'add', LoroI18n.t('New task'), 'data-new'))}
        <p class="${ui.note()}">${esc(LoroI18n.t('They run in a copy of the project: what they change waits for your approval. The computer must be on; a run missed while it slept happens once on waking.'))}</p>
        ${plain.map(card).join('')}
      </section>
      ${typeof LoroCompare === 'undefined' ? '' : LoroCompare.html(comparisons)}`);
  }

  async function load() {
    const [list, offered, compared] = await Promise.all([request('/schedules'), request('/team/templates').catch(() => null),
      typeof LoroCompare === 'undefined' ? null : LoroCompare.load()]);
    tasks = list.tasks;
    comparisons = compared;
    clearTimeout(refresh);
    if (compared?.running && panel) refresh = setTimeout(() => load().catch(() => {}), 4000);  // follows a comparison while it runs
    // A server without templates (older) still offers the daily report, as before.
    templates = offered ? offered.templates : [{ ...SECRETARY(), id: 'secretary', description: '' }];
    render();
    if (ficha?.view?.dialog?.open) openBot(ficha.id).catch(() => {});
    // While a bot works its face moves; the list is asked again until it finishes.
    if (!compared?.running && panel && tasks.some(t => t.working)) refresh = setTimeout(() => load().catch(() => {}), 5000);
  }

  // The same form creates a task and edits one: `task` holds what to start from.
  async function taskForm(save, task = null, asPost = Boolean(task && isPost(task)), preset = null) {
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 11) + '09:00';
    const start = task || preset || { name: '', mandate: null, report: null, prompt: '', engine: activeEngine, model: '', effort: '', mode: 'auto', kind: 'daily', time: '09:00', weekday: 0, at: tomorrow, every: 6, same_conversation: false, only_if_changed: false };
    const engines = enginesList.filter(e => e.available !== false).map(e => [e.id, e.name]);
    if (!engines.some(([id]) => id === start.engine)) engines.push([start.engine, window.voxEngineNames?.[start.engine] || start.engine]);
    // The models belong to the engine chosen in the form, so they are listed again when it changes.
    // WEB-FU-03: the model saved in the task is always an option, so a failed catalogue (or one that no longer lists it) does not blank it on Save.
    const modelOptions = (list, saved = '', current = LoroModels.pinned(list, saved)) => [['', LoroI18n.t('Default')], ...list.map(item => [item.id, item.name || item.id]),
      ...(current && !list.some(item => item.id === current) ? [[current, LoroModels.current(current)]] : [])];
    const loadModels = async (engine) => {
      try { return (await (await apiFetch(`/orchestrator/models/${encodeURIComponent(engine)}`)).json()).models || []; }
      catch (_) { return []; }
    };
    const firstModels = LoroModels.remember(await loadModels(start.engine));
    const efforts = [['', LoroI18n.t('Default')], ['low', LoroI18n.t('Low')], ['medium', LoroI18n.t('Medium')], ['high', LoroI18n.t('High')]];
    const mandate = start.mandate || { write: 'none', max_runs_hour: 2, max_runs_day: 6, max_minutes: 20, max_files: 30 };
    const report = start.report || { notify: true, voice: false };
    const secretary = start.template === 'secretary';  // it only reads: no choice of what it may do or files
    const paused = !task && preset?.enabled === false;  // a template: born paused, the owner resumes it
    const postFields = asPost ? [
      ...(paused ? [{ name: 'paused_note', type: 'note', label: `${preset.description ? `${preset.description}\n` : ''}${LoroI18n.t('It is created disabled: look it over and enable it from its card when it suits you.')}` }] : []),
      { name: 'name', label: LoroI18n.t('Name of the post'), value: start.name || '', placeholder: LoroI18n.t('Quality guardian') },
      { name: 'avatar', type: 'tiles', label: LoroI18n.t('Its face'), value: LoroAvatars.of(start),
        options: LoroAvatars.all().map(([id, label]) => [id, LoroAvatars.avatar(id, 'plain', 44, label), label]) },
      { name: 'prompt', type: 'textarea', label: LoroI18n.t(secretary ? 'What else the report should tell you' : 'What it takes care of'), value: start.prompt },
      ...(secretary ? [] : [{ name: 'write', type: 'select', label: LoroI18n.t('What it may do'), value: mandate.write, options: [['none', LoroI18n.t('Read and report only')], ['copy', LoroI18n.t('Change files in its copy (they wait for you)')]] }]),
      { name: 'max_runs_hour', inputType: 'number', label: LoroI18n.t('Runs per hour at most'), value: String(mandate.max_runs_hour) },
      { name: 'max_runs_day', inputType: 'number', label: LoroI18n.t('Runs per day at most'), value: String(mandate.max_runs_day) },
      { name: 'max_minutes', inputType: 'number', label: LoroI18n.t('Minutes per run at most'), value: String(mandate.max_minutes) },
      ...(secretary ? [] : [{ name: 'max_files', inputType: 'number', label: LoroI18n.t('Files changed per run at most'), value: String(mandate.max_files) },
        { name: 'apply_zones', label: LoroI18n.t('Folders where it applies its changes by itself (only if it may change files; empty: it always asks)'), value: (mandate.apply_zones || []).join(', '), placeholder: 'docs, app/src/main/res' },
        { name: 'audit', type: 'checkbox', label: LoroI18n.t('Auditor of another maker: before its changes reach you, an engine of another maker tries to break them (only if it may change files; spends more quota)'), checked: Boolean(mandate.audit) }]),
      { name: 'free_network', type: 'checkbox', label: LoroI18n.t('Free network: its turns skip the network filter'), checked: Boolean(mandate.free_network) },
      { name: 'free_network_note', type: 'note', showIf: (v) => v.free_network, label: LoroI18n.t('Loro can no longer stop it from publishing: write in «What it takes care of» what it may not do, for example «Do not publish anything».') },
      { name: 'notify', type: 'checkbox', label: LoroI18n.t('Tell me on the phone when it reports'), checked: Boolean(report.notify) },
      { name: 'voice', type: 'checkbox', label: LoroI18n.t('Read its report aloud'), checked: Boolean(report.voice) },
    ] : [{ name: 'prompt', type: 'textarea', label: LoroI18n.t('What to ask'), value: start.prompt }];
    // The form stays open until the server accepts it: a refusal is read there and what was written is not lost.
    return LoroDialog.form({
      save: (values) => save(bodyOf({ ...values })),
      title: LoroI18n.t(asPost ? (task ? 'Edit post' : 'New post') : (task ? 'Edit task' : 'New task')),
      ok: LoroI18n.t(task ? 'Save' : 'Create'),
      fields: [
        ...postFields,
        { name: 'engine', type: 'select', label: LoroI18n.t('Engine'), value: start.engine, options: engines,
          onChange: async (engine, root) => {
            const select = root.querySelector('[name="model"]');
            const models = await loadModels(engine);
            if (root.querySelector('[name="engine"]')?.value !== engine) return;  // a later change of engine is already loading its own list
            const keep = engine === start.engine ? LoroModels.pinned(models, start.model || '') : '';
            select.innerHTML = modelOptions(models, keep).map(([value, label]) => `<option value="${LoroSafe.esc(value)}">${LoroSafe.esc(label)}</option>`).join('');
            select.value = keep;
          } },
        { name: 'model', type: 'select', label: LoroI18n.t('Model'), value: LoroModels.pinned(firstModels, start.model || ''), options: modelOptions(firstModels, start.model || '') },
        { name: 'effort', type: 'select', label: LoroI18n.t('Effort'), value: start.effort || '', options: efforts },
        { name: 'mode', type: 'select', label: LoroI18n.t('Mode'), value: start.mode || 'auto', options: [['auto', 'Auto'], ['accept-edits', LoroI18n.t('Accept Edits')], ['plan', 'Plan']] },
        { name: 'kind', type: 'select', label: LoroI18n.t('When'), value: start.kind, options: [['once', LoroI18n.t('Once')], ['daily', LoroI18n.t('Every day')], ['weekly', LoroI18n.t('Every week')], ['hours', LoroI18n.t('Every few hours')],
          ...(asPost ? [['event', LoroI18n.t('Only when something happens')]] : [])] },
        { name: 'time', showIf: (v) => v.kind === 'daily' || v.kind === 'weekly', inputType: 'time', label: LoroI18n.t('Time (daily or weekly)'), value: start.time || '09:00' },
        { name: 'weekday', showIf: (v) => v.kind === 'weekly', type: 'select', label: LoroI18n.t('Day (weekly)'), value: String(start.weekday || 0), options: DAYS.map((day, index) => [String(index), LoroI18n.t(day)]) },
        { name: 'at', showIf: (v) => v.kind === 'once', inputType: 'datetime-local', label: LoroI18n.t('Date and time (once)'), value: start.at || tomorrow },
        { name: 'every', showIf: (v) => v.kind === 'hours', inputType: 'number', label: LoroI18n.t('Hours between runs'), value: String(start.every || 6) },
        ...(asPost ? [{ name: 'events_note', type: 'note', label: LoroI18n.t('It also acts when one of these happens (Loro watches them without spending quota; what comes within five minutes goes together):') },
          ...EVENTS.map(([id, label]) => ({ name: `event_${id}`, type: 'checkbox', label: LoroI18n.t(label), checked: (start.events || []).includes(id) }))] : []),
        { name: 'same_conversation', type: 'checkbox', label: LoroI18n.t('Always continue in the same conversation'), checked: Boolean(start.same_conversation) },
        { name: 'only_if_changed', showIf: (v) => v.kind !== 'once', type: 'checkbox', label: LoroI18n.t('Only if the project has changed since the last run'), checked: Boolean(start.only_if_changed) },
      ],
    });

    function bodyOf(values) {
    const limits = ['max_runs_hour', 'max_runs_day', 'max_minutes', 'max_files'];
    if (asPost && !values.name.trim()) throw new Error(LoroI18n.t('A post needs a name.'));
    const post = asPost ? {
      name: values.name.trim(),
      template: start.template || '',
      mandate: { write: secretary ? 'none' : values.write, max_files: mandate.max_files, ...Object.fromEntries(limits.filter(key => key in values).map(key => [key, Number(values[key])])),
        apply_zones: secretary || values.write !== 'copy' ? [] : String(values.apply_zones || '').split(',').map(z => z.trim()).filter(Boolean),
        audit: !secretary && values.write === 'copy' && Boolean(values.audit), free_network: Boolean(values.free_network) },
      report: { notify: Boolean(values.notify), voice: Boolean(values.voice) },
      events: EVENTS.map(([id]) => id).filter(id => values[`event_${id}`]),
      avatar: values.avatar || '',
    } : { name: '' };
    [...limits, 'write', 'apply_zones', 'audit', 'free_network', 'free_network_note', 'notify', 'voice', 'events_note', 'paused_note', ...EVENTS.map(([id]) => `event_${id}`)].forEach(key => delete values[key]);
    return { ...values, ...post, ...(paused ? { enabled: false } : {}), project: task ? task.project : activeWorkdir, weekday: Number(values.weekday), every: Number(values.every) || 1, same_conversation: Boolean(values.same_conversation), only_if_changed: Boolean(values.only_if_changed) };
    }
  }

  // The secretary: one post per installation that writes the daily report (it reads only).
  const SECRETARY = () => ({ name: LoroI18n.t('Secretary'), template: 'secretary', prompt: LoroI18n.t('Daily report'), engine: activeEngine, model: '', effort: '', mode: 'plan', kind: 'daily', time: '08:30', weekday: 0, every: 24, same_conversation: false, only_if_changed: false,
    mandate: { write: 'none', max_runs_hour: 1, max_runs_day: 2, max_minutes: 10, max_files: 1 }, report: { notify: true, voice: false } });

  async function create(asPost = false, preset = null) {
    await taskForm((body) => request('/schedules', { method: 'POST', body: JSON.stringify(body) }), null, asPost, preset);
  }

  async function edit(id) {
    const task = tasks.find(t => t.id === id);
    if (task) await taskForm((body) => request(`/schedules/${id}`, { method: 'PUT', body: JSON.stringify(body) }), task);
  }

  async function onClick(event) {
    const button = event.target.closest('button');
    if (!button) return;
    const { run, toggle, delete: remove, edit: editId } = button.dataset;
    try {
      if (typeof LoroCompare !== 'undefined' && await LoroCompare.onClick(button)) { await load(); return; }
      if (button.dataset.newPost !== undefined) await create(true);
      else if (button.dataset.template) {
        const template = templates.find(t => t.id === button.dataset.template);
        if (!template) return;
        await create(true, { ...template, engine: activeEngine, model: '', effort: '', at: '' });
      }
      else if (button.dataset.listen) {
        const task = tasks.find(t => t.id === button.dataset.listen);
        if (task?.last_report?.text && typeof speakText === 'function') speakText(`${task.name}. ${task.last_report.text}`);
        return;
      }
      else if (button.dataset.bot) { await openBot(button.dataset.bot); return; }
      else if (button.dataset.openRun) {
        const task = tasks.find(t => t.id === ficha?.id);
        ficha?.view?.dialog?.close();
        panel?.dialog?.close?.();
        if (typeof openSearchResult === 'function') await openSearchResult(button.dataset.openRun, task?.engine || '');
        return;
      }
      else if (button.dataset.history) {
        const task = tasks.find(t => t.id === button.dataset.history);
        if (task) await showHistory(task);
        return;
      }
      else if (button.dataset.accept || button.dataset.decline) {
        const id = button.dataset.accept || button.dataset.decline;
        await request(`/team/posts/${encodeURIComponent(id)}/proposal`, { method: 'POST', body: JSON.stringify({ accept: Boolean(button.dataset.accept) }) });
      }
      else if (button.dataset.new !== undefined) await create();
      else if (editId) await edit(editId);
      else if (run) { await request(`/schedules/${run}/run`, { method: 'POST' }); window.LoroToast?.show({ message: LoroI18n.t('Task started.'), icon: 'schedule' }); }
      else if (button.dataset.stop) await request(`/schedules/${button.dataset.stop}/stop`, { method: 'POST' });
      else if (toggle) await request(`/schedules/${toggle}`, { method: 'PATCH', body: JSON.stringify({ enabled: !tasks.find(t => t.id === toggle).enabled }) });
      else if (remove) {
        if (!await LoroDialog.confirm({ title: LoroI18n.t('Delete this task?'), ok: LoroI18n.t('Delete'), danger: true })) return;
        await request(`/schedules/${remove}`, { method: 'DELETE' });
      } else return;
      await load();
    } catch (error) { LoroDialog.alert({ title: error.message }); }
  }

  async function onChange(event) {
    if (typeof LoroCompare === 'undefined') return;
    try {
      if (await LoroCompare.onChange(event.target)) await load();
    } catch (error) { event.target.checked = !event.target.checked; LoroDialog.alert({ title: error.message }); }
  }

  async function open() {
    panel?.dialog.close();
    panel = LoroDialog.panel({ title: LoroI18n.t('Bots'), icon: 'diversity_3', width: 680 });
    const mine = panel;
    mine.dialog.addEventListener('close', () => { if (panel === mine) panel = null; }, { once: true });
    mine.dialog.addEventListener('click', onClick);
    mine.dialog.addEventListener('change', onChange);
    if (!mine.dialog.open) mine.dialog.showModal();
    await load().catch(error => LoroDialog.alert({ title: error.message }));
  }

  // The same list inside a page area (the tools panel) instead of a dialog.
  let mounted = null;
  async function mount(host) {
    panel = { body: host, dialog: { close() {} } };
    if (mounted !== host) {
      mounted = host;
      host.addEventListener('click', onClick);
      host.addEventListener('change', onChange);
    }
    await load().catch(error => { host.textContent = LoroDialog.readable(error.message); });
    return tasks;
  }

  // What is new, once after each update.
  async function news(always = false) {
    try {
      const latest = await request('/news');
      if (!always && localStorage.getItem('loro_news_seen') === latest.id) return;
      localStorage.setItem('loro_news_seen', latest.id);
      await LoroDialog.alert({ title: LoroI18n.t('What is new'), message: latest.items.map(item => `• ${item}`).join('\n') });
    } catch (_) { /* News can wait. */ }
  }

  return { open, news, mount, count: () => tasks.filter(task => task.enabled).length };
})();
