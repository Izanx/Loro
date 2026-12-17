/**
 * SUB-WEB: the subagents (and the tools that ran in parallel) of an ordinary conversation, in the chat.
 *  - Layer 1: the «Subagents · N» chip over the composer, with a short list that updates by itself.
 *  - Layer 3: the folding card «N subagents · 1m 5s» of an answer, with each report. It also stays in the history.
 *  - Tools that overlapped in time (no subagents) are drawn as one group «N in parallel» with a mini timeline.
 * Layer 2, the «Team» tab, is `LoroOrchLive` in «conversation» mode (orchestrator-live.js).
 * The pure parts (merge, times, grouping) have no DOM: the web test runs them on their own.
 * Uses chat.html globals when it draws: messages, renderMessages, saveActivityView, rightPanelTab, setTabBadge.
 */
window.LoroSubagents = (() => {
  const t = (text) => LoroI18n.t(text);
  const esc = LoroSafe.esc;
  const jsArg = LoroSafe.jsArg;
  const icon = (name, cls = '') => `<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;

  // ---------- pure ----------

  /** «12s», «3m 5s», «1h 2m»: the same words as the chat's own stopwatch. */
  function duration(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    if (total < 60) return `${total}s`;
    const minutes = Math.floor(total / 60);
    return minutes < 60 ? `${minutes}m ${total % 60}s` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
  }

  /** «running» | «done» | «failed», from the new `state` or, in an old message, from `done` alone. */
  function stateOf(sa) {
    if (sa?.state === 'running' || sa?.state === 'done' || sa?.state === 'failed') return sa.state;
    return sa?.done ? 'done' : 'running';
  }

  const num = (value) => Number(value) || 0;
  // What an event may carry. `report` only comes when the subagent ends: it is kept when a later event has none.
  const COPIED = ['role', 'type_name', 'started_at', 'ended_at', 'last_action', 'report', 'report_truncated', 'detail'];

  /** Folds the full state of one subagent (a `subagent` event, or an entry of the history) into `list`, by `id`. */
  function merge(list, ev) {
    const id = ev.id || '';
    let sa = list.find((s) => (id && s.id === id) || (!id && !s.id && s.role === ev.role));
    if (!sa) {
      sa = { id, role: ev.role || '', type_name: '', done: false, state: 'running', detail: '', step_count: 0, tool_count: 0, tokens: 0 };
      list.push(sa);
    }
    for (const key of COPIED) if (ev[key] !== undefined) sa[key] = ev[key];
    if (ev.step_count !== undefined) sa.step_count = num(ev.step_count);
    if (ev.tool_count !== undefined) sa.tool_count = num(ev.tool_count);
    if (ev.tokens !== undefined) sa.tokens = num(ev.tokens);
    if (ev.state === 'running' || ev.state === 'done' || ev.state === 'failed') {
      sa.state = ev.state;
      sa.done = ev.state !== 'running';
    } else if (ev.done !== undefined) {  // an engine that only says «done»
      sa.done = Boolean(ev.done);
      sa.state = sa.done ? (sa.state === 'failed' ? 'failed' : 'done') : 'running';
    }
    return sa;
  }

  /** The list of a message with the incoming ones merged in (client-only fields such as an open report survive). */
  function mergeAll(list, incoming) {
    const out = Array.isArray(list) ? list : [];
    for (const sa of incoming || []) merge(out, sa);
    return out;
  }

  /** Seconds a subagent has worked: to its end, or to `now` while it runs. 0 if it has no start time. */
  function seconds(sa, now = Date.now()) {
    const start = Date.parse(sa?.started_at || '');
    if (Number.isNaN(start)) return 0;
    const end = Date.parse(sa?.ended_at || '');
    return Math.max(0, ((Number.isNaN(end) ? (stateOf(sa) === 'running' ? now : start) : end) - start) / 1000);
  }

  /** Count, how many run or failed, the tokens, and the span from the first start to the last end (or now). */
  function summary(list, now = Date.now()) {
    const items = list || [];
    const starts = items.map((s) => Date.parse(s.started_at || '')).filter((n) => !Number.isNaN(n));
    const running = items.filter((s) => stateOf(s) === 'running');
    const ends = items.map((s) => Date.parse(s.ended_at || '')).filter((n) => !Number.isNaN(n));
    const first = starts.length ? Math.min(...starts) : 0;
    const last = running.length ? now : (ends.length ? Math.max(...ends) : first);
    return {
      count: items.length, running: running.length,
      failed: items.filter((s) => stateOf(s) === 'failed').length,
      tokens: items.reduce((sum, s) => sum + num(s.tokens), 0),
      startedMs: first, seconds: first ? Math.max(0, (last - first) / 1000) : 0,
    };
  }

  /**
   * The tools of a turn that overlapped in time: `[{key, first, indexes, start, end, bars}]`, from the steps' real
   * `startedMs`/`endedMs`. A step without an end time is still running (or unknown) and is never grouped. Pure.
   */
  function parallelGroups(steps) {
    const items = [];
    (steps || []).forEach((step, index) => {
      if (!step || step.kind !== 'tool') return;
      const a = num(step.startedMs);
      const b = num(step.endedMs);
      if (a > 0 && b >= a) items.push({ index, a, b });
    });
    items.sort((x, y) => x.a - y.a || x.index - y.index);
    const groups = [];
    let cur = null;
    const close = () => {
      if (cur && cur.bars.length > 1) {
        const indexes = cur.bars.map((bar) => bar.index).sort((x, y) => x - y);
        groups.push({ key: `parallel-${indexes[0]}`, first: indexes[0], indexes, start: cur.start, end: cur.end,
          bars: cur.bars.slice().sort((x, y) => x.index - y.index) });
      }
    };
    for (const item of items) {
      if (cur && item.a < cur.end) {
        cur.bars.push(item);
        cur.end = Math.max(cur.end, item.b);
      } else {
        close();
        cur = { start: item.a, end: item.b, bars: [item] };
      }
    }
    close();
    return groups;
  }

  // ---------- parallel tools in the list of steps ----------

  function ganttHtml(m, group) {
    const span = Math.max(1, group.end - group.start);
    return `<ol class="sa-gantt" aria-label="${esc(t('Timeline of the steps in parallel'))}">${group.bars.map((bar) => {
      const step = m.steps[bar.index] || {};
      const failed = String(step.phase || '').toUpperCase() === 'FAILED' || (step.exitCode != null && step.exitCode !== 0);
      const left = ((bar.a - group.start) / span) * 100;
      const width = Math.max(1.5, ((bar.b - bar.a) / span) * 100);
      return `<li class="sa-gantt__row"><span class="sa-gantt__name" title="${esc(step.label || '')}">${esc(step.label || '')}</span>
        <span class="sa-gantt__track" aria-hidden="true"><span class="sa-gantt__bar${failed ? ' is-failed' : ''}" style="left:${left.toFixed(1)}%;width:${Math.min(width, 100 - left).toFixed(1)}%"></span></span>
        <span class="sa-gantt__time">${esc(duration((bar.b - bar.a) / 1000))}</span></li>`;
    }).join('')}</ol>`;
  }

  /**
   * The rows of a message's list of steps; the ones that overlapped come together in a box «N in parallel» whose
   * timeline folds. `row(step, index)` draws one step with its own index, so every index and key stays the same.
   */
  function stepRows(m, idx, row) {
    const steps = m.steps || [];
    const groups = parallelGroups(steps);
    const starts = new Map(groups.map((g) => [g.first, g]));
    const inside = new Set(groups.flatMap((g) => g.indexes));
    return steps.map((step, index) => {
      if (inside.has(index) && !starts.has(index)) return '';
      const group = starts.get(index);
      if (!group) return row(step, index);
      const open = (m.openGroups || []).includes(group.key);
      const id = `sa-par-${idx}-${group.first}`;
      return `<div class="sa-par" role="group" aria-label="${esc(t('{} in parallel').replace('{}', group.indexes.length))}">
        <div class="sa-par__head">${icon('call_split', 'text-[15px]')}
          <span class="sa-par__title">${esc(t('{} in parallel').replace('{}', group.indexes.length))} · ${esc(duration((group.end - group.start) / 1000))}</span>
          <button type="button" class="btn btn-ghost btn-sm sa-par__toggle" onclick="LoroSubagents.toggleGroup(${idx}, ${jsArg(group.key)})" aria-expanded="${open}" aria-controls="${id}">
            ${esc(t('Timeline'))}${icon(open ? 'expand_more' : 'chevron_right', 'text-[15px]')}</button></div>
        <div id="${id}"${open ? '' : ' hidden'}>${open ? ganttHtml(m, group) : ''}</div>
        <div class="sa-par__rows">${group.indexes.map((i) => row(steps[i], i)).join('')}</div></div>`;
    }).join('');
  }

  function toggleGroup(idx, key) {
    const m = messages[idx];
    if (!m) return;
    const open = new Set(m.openGroups || []);
    if (!open.delete(key)) open.add(key);
    m.openGroups = [...open];
    saveActivityView(m);
    renderMessages(false);
  }

  // ---------- the card of an answer (layer 3) ----------

  const REPORT_SHOWN = 700;
  const TONES = { running: 'text-primary', done: 'text-success', failed: 'text-error' };

  /** The state mark of a subagent: spinner, check or error, with its word for a screen reader. */
  function mark(sa) {
    const state = stateOf(sa);
    const [glyph, words] = state === 'running' ? ['progress_activity', 'Working'] : state === 'failed' ? ['error', 'Failed'] : ['check_circle', 'Finished'];
    return `<span class="material-symbols-outlined text-[15px] ${TONES[state]} shrink-0${state === 'running' ? ' animate-spin' : ''}" role="img" aria-label="${esc(t(words))}">${glyph}</span>`;
  }

  /** How long it ran: counting live while it works (the chat's own ticker), fixed once it ended. */
  function timeHtml(sa, now = Date.now()) {
    if (!Date.parse(sa.started_at || '')) return '';
    if (stateOf(sa) === 'running') {
      return `<span class="tabular-nums" data-elapsed-from="${Date.parse(sa.started_at)}">${esc(duration(seconds(sa, now)))}</span>`;
    }
    return `<span class="tabular-nums">${esc(duration(seconds(sa, now)))}</span>`;
  }

  const compact = new Intl.NumberFormat((window.LoroI18n?.locale() || 'es-ES'), { notation: 'compact', maximumFractionDigits: 1 });
  const actionText = (sa) => {
    const last = sa.last_action;
    if (last && (last.label || last.detail)) return [last.label, last.detail].filter(Boolean).join(' · ');
    return sa.detail || '';
  };
  const render = (text) => (typeof formatSimpleMd === 'function' ? formatSimpleMd(String(text ?? '')) : `<p>${esc(text)}</p>`);

  function reportHtml(idx, sa) {
    if (!sa.report) return '';
    const text = String(sa.report);
    const open = Boolean(sa.reportOpen);
    const long = text.length > REPORT_SHOWN;
    const shown = long && !sa.reportAll ? `${text.slice(0, REPORT_SHOWN).trimEnd()}…` : text;
    const id = jsArg(sa.id);
    return `<div class="sa-report">
      <button type="button" class="sa-link btn btn-ghost btn-sm" onclick="LoroSubagents.toggleField(${idx}, ${id}, 'reportOpen')" aria-expanded="${open}">
        ${icon(open ? 'expand_more' : 'chevron_right', 'text-[15px]')}${esc(t(open ? 'Hide report' : 'Report'))}</button>
      ${open ? `<div class="sa-report__text lo-response-text font-body space-y-1.5" data-no-i18n>${render(shown)}</div>
        ${long ? `<button type="button" class="sa-link btn btn-ghost btn-sm" onclick="LoroSubagents.toggleField(${idx}, ${id}, 'reportAll')">${esc(t(sa.reportAll ? 'Show less' : 'Show all'))}</button>` : ''}
        ${sa.report_truncated ? `<p class="sa-muted">${esc(t('The report was cut short.'))}</p>` : ''}` : ''}</div>`;
  }

  function rowHtml(idx, sa, now) {
    const action = actionText(sa);
    const meta = [timeHtml(sa, now), num(sa.tokens) ? esc(t('{} tokens').replace('{}', compact.format(sa.tokens))) : '',
      num(sa.tool_count) ? esc(t('{} tools').replace('{}', sa.tool_count)) : ''].filter(Boolean).join(' · ');
    return `<div class="sa-row" data-subagent="${esc(sa.id)}">
      <div class="sa-row__head">${mark(sa)}
        <span class="sa-row__name" title="${esc(sa.role)}" data-no-i18n>${esc(sa.role)}</span>
        ${sa.type_name ? `<span class="sa-row__type" data-no-i18n>${esc(sa.type_name)}</span>` : ''}
        <span class="sa-row__meta">${meta}</span></div>
      ${action && stateOf(sa) === 'running' ? `<p class="sa-row__action" data-no-i18n>${esc(action)}</p>` : ''}
      ${action && stateOf(sa) !== 'running' && !sa.report ? `<p class="sa-row__action" data-no-i18n>${esc(action)}</p>` : ''}
      <div class="sa-row__tools">${reportHtml(idx, sa)}
        ${sa.id ? `<button type="button" class="sa-link btn btn-ghost btn-sm" onclick="LoroSubagents.openActivity(${jsArg(sa.id)})">${icon('timeline', 'text-[15px]')}${esc(t('View activity'))}</button>` : ''}</div>
    </div>`;
  }

  /** «3 subagents · 1m 5s» as a folding card: open while any works, folded once all ended, and it remembers the choice. */
  function cardHtml(m, idx, now = Date.now()) {
    const list = m.subagents || [];
    if (!list.length) return '';
    const sum = summary(list, now);
    const open = m.teamOpen ?? sum.running > 0;
    const title = sum.count === 1 ? t('1 subagent') : t('{} subagents').replace('{}', sum.count);
    const time = sum.running && sum.startedMs
      ? `<span class="tabular-nums" data-elapsed-from="${sum.startedMs}">${esc(duration(sum.seconds))}</span>` : `<span class="tabular-nums">${esc(duration(sum.seconds))}</span>`;
    const id = `sa-card-${idx}`;
    return `<div data-avatar-align="steps" class="sa-card">
      <button type="button" class="btn btn-ghost btn-sm sa-card__head" onclick="LoroSubagents.toggleCard(${idx})" aria-expanded="${open}" aria-controls="${id}">
        ${icon('groups', 'text-[18px] text-primary shrink-0')}
        <span class="min-w-0 flex-1"><span class="block font-label text-[13px] font-medium text-on-surface">${esc(title)} · ${time}</span>
          <span class="block truncate font-label text-[11px] text-on-surface-variant">${esc([
            sum.running ? t('{} working').replace('{}', sum.running) : '', sum.failed ? t('{} failed').replace('{}', sum.failed) : '',
            sum.tokens ? t('{} tokens').replace('{}', compact.format(sum.tokens)) : ''].filter(Boolean).join(' · '))}</span></span>
        ${sum.running ? '<span class="orch-live-state-dot orch-live-pulse shrink-0" style="--orch-live-tone:var(--lo-primary)" aria-hidden="true"></span>' : ''}
        ${icon('chevron_right', `text-[18px] text-on-surface-variant shrink-0 transition-transform ${open ? 'rotate-90' : ''}`)}</button>
      <div id="${id}" class="sa-card__body"${open ? '' : ' hidden'}>${open ? list.map((sa) => rowHtml(idx, sa, now)).join('') : ''}</div></div>`;
  }

  function toggleCard(idx) {
    const m = messages[idx];
    if (!m) return;
    m.teamOpen = !(m.teamOpen ?? summary(m.subagents || []).running > 0);
    saveActivityView(m);
    renderMessages(false);
  }

  function toggleField(idx, id, field) {
    const sa = (messages[idx]?.subagents || []).find((s) => s.id === id);
    if (!sa) return;
    sa[field] = !sa[field];
    renderMessages(false);
  }

  /** «View activity»: the Team tab, on that subagent's card. */
  function openActivity(id) {
    window.LoroOrchLive?.openSubagent(id);
  }

  // ---------- the chip over the composer (layer 1) ----------

  const OPEN_KEY = 'subagents_chip_open';
  const chip = { box: null, open: false, html: '' };
  try { chip.open = localStorage.getItem(`loro_${OPEN_KEY}`) === 'true'; } catch (_) { /* private mode */ }
  function setOpen(open) {
    chip.open = open;
    try { localStorage.setItem(`loro_${OPEN_KEY}`, String(open)); } catch (_) { /* it lasts this page */ }
  }

  /** The answer the chip speaks for: the last one, when it ran subagents. Pure. */
  function lastTeam(list) {
    const last = [...(list || [])].reverse().find((m) => m.role === 'assistant');
    return last && last.subagents?.length ? last : null;
  }

  function chipHtml(m, now = Date.now()) {
    const sum = summary(m.subagents, now);
    const button = `<button type="button" class="btn btn-ghost btn-sm sa-chip" data-sa-toggle aria-expanded="${chip.open}" aria-haspopup="dialog">
      ${icon('groups', 'text-[16px]')}<span>${esc(t('Subagents · {}').replace('{}', sum.count))}</span>
      ${sum.running ? '<span class="orch-live-state-dot orch-live-pulse" style="--orch-live-tone:var(--lo-primary)" aria-hidden="true"></span>' : ''}
      ${icon(chip.open ? 'expand_more' : 'chevron_right', 'text-[16px]')}</button>`;
    const card = chip.open ? `<div class="sa-pop" role="dialog" aria-label="${esc(t('Subagents'))}">
      ${m.subagents.map((sa) => {
        const action = actionText(sa);
        return `<div class="sa-pop__row">${mark(sa)}
          <span class="sa-pop__body"><span class="sa-pop__line"><span class="sa-row__name" title="${esc(sa.role)}" data-no-i18n>${esc(sa.role)}</span>
            <span class="sa-row__meta">${esc(t(stateOf(sa) === 'running' ? 'Working' : stateOf(sa) === 'failed' ? 'Failed' : 'Finished'))} · ${timeHtml(sa, now)}</span></span>
            ${action ? `<span class="sa-row__action" data-no-i18n>${esc(action)}</span>` : ''}</span>
          ${sa.id ? `<button type="button" class="sa-link btn btn-ghost btn-sm" data-sa-detail="${esc(sa.id)}">${esc(t('View detail'))}</button>` : ''}</div>`;
      }).join('')}
      <button type="button" class="${LoroDialog.ui.secondary} gap-1.5" data-sa-detail="">${icon('groups', 'text-[16px] mr-1')}${esc(t('Open the team'))}</button>
    </div>` : '';
    return button + card;
  }

  /** Every render of the messages: the chip, the Team tab's visibility and badge. */
  function sync(list) {
    chip.box ||= document.getElementById('subagents-chip');
    const team = typeof LoroOrch !== 'undefined' && LoroOrch.isActive() ? null : lastTeam(list);
    const box = chip.box;
    if (box) {
      box.classList.toggle('hidden', !team);
      const html = team ? chipHtml(team) : '';
      if (html !== chip.html) { chip.html = html; box.innerHTML = html; }
    }
    const tab = document.getElementById('rp-tab-team');
    if (tab) {
      const any = !(typeof LoroOrch !== 'undefined' && LoroOrch.isActive()) && (list || []).some((m) => m.subagents?.length);
      tab.classList.toggle('hidden', !any && rightPanelTab !== 'team');
      if (typeof setTabBadge === 'function') setTabBadge('team', team ? summary(team.subagents).running : 0);
    }
    window.LoroOrchLive?.conversationMoved();
  }

  document.addEventListener('click', (event) => {
    const box = chip.box;
    if (!box) return;
    if (!box.contains(event.target)) {
      if (chip.open) { setOpen(false); chip.html = ''; sync(messages); }
      return;
    }
    if (event.target.closest('[data-sa-toggle]')) {
      setOpen(!chip.open);
      chip.html = '';
      sync(messages);
      if (chip.open) box.querySelector('.sa-pop button')?.focus();
    } else if (event.target.closest('[data-sa-detail]')) {
      const id = event.target.closest('[data-sa-detail]').dataset.saDetail;
      setOpen(false);
      chip.html = '';
      sync(messages);
      if (id) openActivity(id);
      else toggleRightPanel(true, 'team');
    }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !chip.open || !chip.box) return;
    setOpen(false);
    chip.html = '';
    sync(messages);
    chip.box.querySelector('[data-sa-toggle]')?.focus();
  });

  return { duration, stateOf, merge, mergeAll, seconds, summary, parallelGroups, lastTeam, stepRows, toggleGroup, cardHtml,
    toggleCard, toggleField, openActivity, sync };
})();
