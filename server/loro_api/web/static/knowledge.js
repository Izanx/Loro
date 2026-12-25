/* LoroI18n.t('Knowledge'): collective memory and skills shared by every engine (design doc §4).
   Panel with three tabs (memories, pending proposals from agents, skills), LoroI18n.t('Save as memory')
   on any message, and a notice when an agent proposes something at the end of a turn.
   Uses chat.html globals: apiFetch, activeWorkdir, activeEngine, activeConversationId, openOrchestrationWorkdir;
   and LoroDialog. */
window.LoroKnowledge = (() => {
  const CATEGORY_LABELS = { entorno: LoroI18n.t('Environment'), trampa: LoroI18n.t('Pitfall'), preferencia: LoroI18n.t('Preference'), decision: LoroI18n.t('Decision'), ubicacion: LoroI18n.t('Location'), descartado: LoroI18n.t('Dead end'), otro: LoroI18n.t('Other') };
  const ENGINE_LABELS = { agy: 'Antigravity', codex: 'Codex', claude: 'Claude', opencode: 'OpenCode' };
  const esc = LoroSafe.esc;  // the one shared escaping (safe.js loads first)
  const date = (iso) => { try { return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }); } catch (_) { return ''; } };
  const origin = (e) => e.origin === 'learned' ? LoroI18n.t('From your corrections') : (e.origin || '').startsWith('community:') ? `${LoroI18n.t('Community skill')} · ${e.origin.split(':')[1]}` : (e.origin || '').startsWith('agent:') ? `${LoroI18n.t('Proposed by {}').replace('{}', ENGINE_LABELS[e.origin.slice(6)] || window.voxEngineNames?.[e.origin.slice(6)] || e.origin.slice(6))}` : LoroI18n.t('Added by you');
  // `tone`: true = accent, 'warn' = a soft warning colour (a dead end, an outdated memory: not an error).
  const chip = (text, tone = false) => `<span class="rounded-btn px-2 py-0.5 font-label text-[11px] ${tone === 'warn' ? 'bg-warning/15 text-warning' : tone ? 'bg-primary-container text-on-primary-container' : 'bg-surface-container-high text-on-surface-variant'}">${esc(text)}</span>`;
  // A category this version does not know (a newer server) shows its own name instead of nothing.
  const categoryLabel = (id) => CATEGORY_LABELS[id] || String(id || '');
  // «a, b, c +2»: at most three files, then how many more.
  const changedFiles = (paths) => { const list = paths || []; return list.slice(0, 3).join(', ') + (list.length > 3 ? ` +${list.length - 3}` : ''); };
  const HELP_DEAD_END = 'What was tried · Why it failed · What to do instead';
  let dialog = null;
  let tab = 'memories';
  let data = null;
  let filter = '';
  let scope = '';
  let toReview = false;  // the filter «To review»: only the memories that may be outdated (kept like the others while the page lives)
  let wantReview = false;  // «Waiting for you» asked for it: the next opening starts with that filter
  // C-99: the «Discover» tab: search text, results, the card being read and the scope chosen to install.
  const found = { kind: 'skills', q: '', items: null, failed: [], busy: false, card: null, installScope: 'project', mcpInstalled: null, mcpWay: 0 };
  const picked = new Set();
  const REVIEW_PROMPT = 'Review all the memories of this project and the skills we already have. Move each memory into the skill where it fits (without repeating what is already there) and propose the updated skill with the memories it retires. Tell me which ones were duplicated and which do not fit any skill.';

  async function json(path, options = {}) {
    const res = await apiFetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `Error ${res.status}`);
    return body;
  }

  /* C-79: with the orchestrator, the folder of the orchestration on screen wins over activeWorkdir, which a
     late answer about the direct session may have moved to another folder (even one that no longer exists). */
  const projectFor = (engine, conversationId, workdir, open) => {
    const own = engine === 'orchestrator' && conversationId && open && open.id === conversationId && open.workdir;
    return (own ? open.workdir : workdir) || '';
  };
  const project = () => projectFor(
    typeof activeEngine === 'string' ? activeEngine : '',
    typeof activeConversationId === 'string' ? activeConversationId : null,
    typeof activeWorkdir === 'string' ? activeWorkdir : '',
    typeof openOrchestrationWorkdir === 'object' ? openOrchestrationWorkdir : null,
  );
  /* What to do with an answer that asked for `asked` when the window now wants `current` and the last load
     started asked for `inFlight`: an answer about another project is never shown (the orchestration's folder
     arrived meanwhile); it is dropped if a load for the current one is on its way, or asked again. */
  const answerFate = (asked, current, inFlight) => {
    if (asked === current) return 'show';
    return inFlight === current ? 'drop' : 'again';
  };
  /* The project the window's actions use: the one the server resolved for what is on screen (the default
     project when the asked folder is gone), so nothing is shown from one project and written to another. */
  /* C-79: the folder of a new orchestration as soon as its id arrives: the one the server says, else the one
     already known for that id, else the one the turn was sent with. Without any, `current` is kept. */
  const workdirOnStart = (id, fromServer, sent, current) => {
    const usable = (dir) => (typeof dir === 'string' && dir && dir !== '~' ? dir : '');
    const dir = usable(fromServer) || usable(current && current.id === id ? current.workdir : '') || usable(sent);
    return id && dir ? { id, workdir: dir } : current;
  };
  const writeProjectFor = (shown, fallback) => (shown && typeof shown.project === 'string' && shown.project) || fallback || '';
  let requested = null; // the project the last load asked for
  let shownFor = null; // the project the data on screen was asked for
  const writeProject = () => writeProjectFor(data, project());
  const query = (p) => (p ? `?project=${encodeURIComponent(p)}` : '');
  const load = async () => {
    const asked = project();
    requested = asked;
    const answer = await json(`/knowledge${query(asked)}`);
    const fate = answerFate(asked, project(), requested);
    if (fate === 'drop') return data;
    if (fate === 'again') return load();
    data = answer;
    shownFor = asked;
    if (window.updatePendingProposalsBadge && data) {
      const prev = window.voxPendingProposals || {};
      const mem = (data.proposals || []).length;
      const skl = (data.skill_proposals || []).length;
      const orch = Number(prev.orchestrator || 0);
      window.updatePendingProposalsBadge({ memories: mem, skills: skl, orchestrator: orch, total: mem + skl + orch });
    }
    return data;
  };

  const UI = () => LoroDialog.ui;
  let panel = null;

  function shell() {
    panel?.dialog.close();
    panel = LoroDialog.panel({ title: LoroI18n.t('Knowledge'), subtitle: LoroI18n.t('What every agent knows about you and your projects'), icon: 'psychology', width: 760 });
    dialog = panel.dialog;
    // The close event comes later: reopening must not make it forget the new panel.
    const mine = dialog;
    mine.addEventListener('close', () => { if (dialog === mine) { dialog = null; panel = null; } }, { once: true });
    dialog.addEventListener('click', onClick);
    dialog.addEventListener('submit', (event) => { if (event.target.matches('[data-search-form]')) { event.preventDefault(); runSearch(); } });
    dialog.addEventListener('input', (event) => {
      if (!event.target.matches('[data-filter]')) return;
      filter = event.target.value;
      render();
      const field = dialog.querySelector('[data-filter]');
      field.focus();
      field.setSelectionRange(filter.length, filter.length);
    });
  }

  function render() {
    if (!dialog) return;
    const ui = UI();
    const counts = { memories: data?.memories.length ?? 0, proposals: (data?.proposals.length ?? 0) + (data?.skill_proposals?.length ?? 0), skills: data?.skills.length ?? 0 };
    const tabButton = (id, label) => `<button type="button" role="tab" data-tab="${id}" aria-selected="${tab === id}" class="${ui.segment(tab === id)}" style="padding-inline: .25rem">${LoroI18n.t(label)}${counts[id] ? ` · ${counts[id]}` : ''}</button>`;
    panel.body.innerHTML = `<div role="tablist" class="${ui.segments} grid-cols-4">${tabButton('memories', 'Memories')}${tabButton('proposals', 'Proposals')}${tabButton('skills', 'Skills')}${tabButton('discover', LoroI18n.t('Discover'))}</div>
      ${data ? body() : LoroLoading.block(LoroI18n.t('Loading…'))}`;
  }

  function body() {
    if (tab === 'discover') return discoverBody();
    if (tab === 'proposals') {
      const skills = data.skill_proposals || [];
      if (!data.proposals.length && !skills.length) return empty(LoroI18n.t('No pending proposals. When an agent finds something useful it shows up here for you to decide.'));
      return `<div class="flex flex-col gap-3">${data.proposals.map(proposalCard).join('')}${skills.map(skillProposalCard).join('')}</div>`;
    }
    if (tab === 'skills') {
      const sources = (data.skill_sources || []).map((p) => `<li class="flex items-center gap-2"><span class="flex-1 truncate font-code text-[12px]">${esc(p)}</span>
        <button type="button" data-remove-source="${esc(p)}" class="btn btn-ghost btn-sm text-error">${LoroI18n.t('Remove')}</button></li>`).join('');
      return `<div class="flex flex-col gap-3">
        ${empty(LoroI18n.t('Skills: guides and long procedures. The agent only gets the name and reads them when a task needs them, without using memory space.'))}
        ${data.skills.length ? data.skills.map(skillCard).join('') : empty(LoroI18n.t('No skills. Project ones are read from .agents/skills and .claude/skills; you can add general folders below.'))}
        <div class="${UI().card}">
          <p class="font-label text-[12px] font-semibold">${LoroI18n.t('General skill folders')}</p>
          ${sources ? `<ul class="mt-2 flex flex-col gap-1.5">${sources}</ul>` : '<p class="mt-1 text-[12.5px] text-on-surface-variant">None besides the Loro folder.</p>'}
          <button type="button" data-add-source class="mt-3 ${UI().secondary}">${LoroI18n.t('Add folder')}</button>
        </div></div>`;
    }
    const outdated = data.memories.filter((e) => e.stale).length;
    const shown = data.memories.filter((e) => (!scope || e.scope === scope) && (!toReview || e.stale) && (!filter || `${e.title} ${e.text}`.toLowerCase().includes(filter.toLowerCase())));
    return `<div class="flex flex-col gap-3">
      ${empty(LoroI18n.t('You can also ask any agent: “update the memory about the build” or “turn the deployment memories into a skill”. What it proposes waits for your approval.'))}
      ${empty(LoroI18n.t('Memories: short notes (1500 characters in total) agents get when a conversation starts (and when they change). For long procedures use Skills; if a memory grows, tap “Turn into skill”.'))}
      ${budgetNotice(data.memory_budget)}
      <div class="flex flex-wrap items-center gap-1">
        <button type="button" data-new class="${UI().primary}">${LoroI18n.t('New memory')}</button>
        <button type="button" data-export class="${UI().secondary}">${LoroI18n.t('Export')}</button>
        <button type="button" data-import class="${UI().secondary}">${LoroI18n.t('Import')}</button>
        ${picked.size > 1 ? `<button type="button" data-group class="${UI().primary}"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">folder_special</span>${LoroI18n.t('Group into a skill')} · ${picked.size}</button>` : ''}
      </div>
      <input data-filter value="${esc(filter)}" placeholder="${esc(LoroI18n.t('Search…'))}" aria-label="${esc(LoroI18n.t('Search…'))}" class="input input-bordered input-sm w-full text-sm">
      <div class="${UI().segments} grid-flow-col auto-cols-fr" role="group">${[['', LoroI18n.t('All')], ['project', LoroI18n.t('Project')], ['general', 'General']].map(([value, label]) =>
        `<button type="button" data-scope="${value}" aria-pressed="${scope === value}" class="${UI().segment(scope === value)}">${label}</button>`).join('')}</div>
      <div><button type="button" data-review aria-pressed="${toReview}" class="${UI().segment(toReview)}">${LoroI18n.t('To review')}${outdated ? ` · ${outdated}` : ''}</button></div>
      ${shown.length ? shown.map(memoryCard).join('') : toReview && !outdated ? empty(LoroI18n.t('Nothing to review.')) : data.memories.length ? empty(LoroI18n.t('Nothing found.')) : empty(LoroI18n.t('No memories yet. Save how things are done here, traps that were hard to find or your preferences; every agent gets them.'))}
    </div>`;
  }


  /* ----- C-99: skills made by others. The card and the text analysis come before anything is installed, and
     installing only leaves a proposal in «Proposals» for the owner to approve. ----- */
  const SOURCE_LABELS = { claudeskills: 'claudeskills.info', github: 'GitHub' };
  const count = (value) => (typeof value === 'number' ? new Intl.NumberFormat(LoroI18n.lang?.() || undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(value) : String(value || ''));

  const KINDS = [['skills', 'Skills'], ['mcp', 'MCP servers']];
  function discoverBody() {
    if (found.card) return found.kind === 'mcp' ? mcpCardView(found.card) : cardView(found.card);
    const results = found.items === null ? '' : found.items.length
      ? found.items.map(found.kind === 'mcp' ? mcpResultCard : resultCard).join('')
      : empty(LoroI18n.t('Nothing found.'));
    const failed = found.failed.length
      ? `<p class="${UI().note('error')}">${esc(LoroI18n.t('These sources did not answer:'))} ${esc(found.failed.map((n) => SOURCE_LABELS[n] || n).join(', '))}</p>` : '';
    return `<div class="flex flex-col gap-3">
      <div class="${UI().segments} grid-flow-col auto-cols-fr" role="group" aria-label="${esc(LoroI18n.t('What to search'))}">${KINDS.map(([value, label]) =>
        `<button type="button" data-discover-kind="${value}" aria-pressed="${found.kind === value}" class="${UI().segment(found.kind === value)}">${esc(LoroI18n.t(label))}</button>`).join('')}</div>
      ${empty(found.kind === 'mcp'
        ? LoroI18n.t('Search MCP servers of the official registry. A server runs code on your computer: read its card first; nothing is installed without your confirmation.')
        : LoroI18n.t('Search skills made by others. You read their card first; nothing is installed without your approval.'))}
      <form data-search-form class="flex gap-1"><input data-discover-q value="${esc(found.q)}" placeholder="${esc(LoroI18n.t(found.kind === 'mcp' ? 'Search MCP servers…' : 'Search skills…'))}" aria-label="${esc(LoroI18n.t(found.kind === 'mcp' ? 'Search MCP servers…' : 'Search skills…'))}" class="input input-bordered input-sm min-w-0 flex-1 text-sm">
        <button type="submit" class="${UI().primary}" ${found.busy ? 'disabled' : ''}>${LoroI18n.t('Search')}</button></form>
      ${found.busy ? LoroLoading.block(LoroI18n.t('Loading…')) : failed + results}
      ${found.kind === 'mcp' ? installedView() : ''}
    </div>`;
  }

  const factChip = (text) => (text ? chip(text) : '');
  function resultCard(item, index) {
    const stars = item.stars ? `★ ${count(item.stars)}` : '';
    return `<article class="${UI().card}">
      <div class="flex flex-wrap items-center gap-1.5"><p class="font-label text-[14px] font-semibold">${esc(item.name)}</p>
        ${chip(SOURCE_LABELS[item.source] || item.source, true)}${item.verified ? chip(LoroI18n.t('Verified')) : ''}${factChip(stars)}</div>
      ${item.description ? `<p class="mt-1 text-[13px] text-on-surface-variant">${esc(item.description)}</p>` : ''}
      <p class="mt-1 text-[11.5px] text-on-surface-variant">${esc(item.author || LoroI18n.t('No data'))}</p>
      <div class="mt-2"><button type="button" data-open-card="${index}" class="${UI().secondary}">${LoroI18n.t('View card')}</button></div></article>`;
  }

  const WARNINGS = { archived: 'The repository is archived: nobody maintains it.', no_license: 'It has no licence: you may not be allowed to use it.', fork: 'It is a copy of another repository.', stale: 'Not updated for more than a year.' };
  function healthView(info, facts) {
    return info ? `<article class="${UI().card}"><p class="font-label text-[13px] font-semibold">${LoroI18n.t('Repository health')}</p>${!facts.warnings
      ? `<p class="mt-2 text-[13px] text-on-surface-variant">${LoroI18n.t('GitHub did not give the repository data. Read the analysis below.')}</p>`
      : facts.warnings.length
        ? `<ul class="mt-2 flex flex-col gap-1 text-[13px]">${facts.warnings.map((w) => `<li class="text-warning">⚠ ${esc(LoroI18n.t(WARNINGS[w] || w))}</li>`).join('')}</ul>`
        : `<p class="mt-2 text-[13px] text-success">${LoroI18n.t('No warnings in the repository data. This is not a guarantee.')}</p>`}</article>` : '';
  }

  const fact = (label, value) => `<li class="flex justify-between gap-3"><span class="text-on-surface-variant">${esc(label)}</span><span class="text-right break-words">${esc(value || LoroI18n.t('No data'))}</span></li>`;
  function cardView(card) {
    const { item, info } = card;
    const a = info?.analysis;
    const facts = info?.facts || {};
    const healthCard = healthView(info, facts);
    const warn = (on, text) => (on ? `<li class="text-warning">⚠ ${esc(text)}</li>` : '');
    const analysis = a ? `<ul class="mt-2 flex flex-col gap-1 text-[13px]">
        ${warn(a.injection.length, `${LoroI18n.t('Phrases that try to change the agent’s rules')}: ${a.injection.join(' · ')}`)}
        ${warn(a.shell, LoroI18n.t('Mentions shell commands or installers'))}
        ${warn(a.deletes, LoroI18n.t('Mentions deleting files or resetting changes'))}
        ${warn(a.reads_secrets, LoroI18n.t('Mentions environment variables, keys or secret folders'))}
        ${warn(a.scripts, LoroI18n.t('Mentions scripts; only the SKILL.md is installed, not other files'))}
        ${a.hosts.length ? `<li>${LoroI18n.t('Addresses it mentions')}: ${esc(a.hosts.join(', '))}</li>` : `<li class="text-on-surface-variant">${LoroI18n.t('No external addresses')}</li>`}
        ${a.allowed_tools ? `<li>${LoroI18n.t('Tools it asks for')}: ${esc(a.allowed_tools)}</li>` : ''}
        ${!(a.injection.length || a.shell || a.deletes || a.reads_secrets || a.scripts) ? `<li class="text-success">${LoroI18n.t('Nothing risky found in the text. This only reads the text; it is not a guarantee.')}</li>` : ''}
      </ul>` : `<p class="${UI().note('error')}">${esc(card.error || '')}</p>`;
    return `<div class="flex flex-col gap-3">
      <div><button type="button" data-card-back class="${UI().secondary}">‹ ${LoroI18n.t('Back to results')}</button></div>
      <article class="${UI().card}">
        <p class="font-label text-[15px] font-semibold">${esc(item.name)}</p>
        <p class="mt-1 text-[13px] text-on-surface-variant">${esc(item.description)}</p>
        <p class="mt-2 ${UI().note('warning')}">${LoroI18n.t('It is not yours: an agent will follow what it says. Read it before installing.')}</p>
        <ul class="mt-3 flex flex-col gap-1 text-[13px]">
          ${fact(LoroI18n.t('Source'), SOURCE_LABELS[item.source] || item.source)}${fact(LoroI18n.t('Author'), item.author)}
          ${fact(LoroI18n.t('Repository'), item.url)}${fact(LoroI18n.t('License'), facts.license || item.license)}
          ${fact(LoroI18n.t('Stars'), count(facts.stars ?? item.stars))}${fact(LoroI18n.t('Forks'), count(facts.forks))}${fact(LoroI18n.t('Open issues'), facts.open_issues == null ? '' : String(facts.open_issues))}${fact(LoroI18n.t('Created'), facts.created)}${fact(LoroI18n.t('Owner'), facts.owner_type ? LoroI18n.t(facts.owner_type) : '')}
          ${fact(LoroI18n.t('Last update'), facts.updated || (item.updated ? date(item.updated) : ''))}
          ${fact(LoroI18n.t('Size'), a ? `${a.lines} ${LoroI18n.t('lines')} · ${Math.round(a.bytes / 1024 * 10) / 10} KB` : '')}
        </ul></article>
      ${healthCard}
      <article class="${UI().card}"><p class="font-label text-[13px] font-semibold">${LoroI18n.t('Analysis of the text')}</p>${analysis}</article>
      ${info ? `<article class="${UI().card}"><p class="font-label text-[13px] font-semibold">SKILL.md</p>
        <pre class="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-surface-container-high px-3 py-2 font-code text-[12px]">${esc(info.content)}</pre></article>
      <div class="${UI().card}"><p class="font-label text-[13px] font-semibold">${LoroI18n.t('Where to install it')}</p>
        <div class="${UI().segments} mt-2 grid-flow-col auto-cols-fr" role="group">${[['project', LoroI18n.t('This project')], ['general', LoroI18n.t('All projects')]].map(([value, label]) =>
          `<button type="button" data-install-scope="${value}" aria-pressed="${found.installScope === value}" class="${UI().segment(found.installScope === value)}">${label}</button>`).join('')}</div>
        <p class="mt-2 text-[12.5px] text-on-surface-variant">${LoroI18n.t('It is saved as a proposal. You approve it in Proposals before any agent can use it.')}</p>
        <div class="mt-2"><button type="button" data-install class="${UI().primary}">${LoroI18n.t('Propose installation')}</button></div></div>` : ''}
    </div>`;
  }


  /* ----- C-100: MCP servers of the official registry. Read only: the card says what the server would run and which keys it
     asks for; Loro installs and runs nothing, the command is there to be copied. ----- */
  const KIND_NAMES = { npm: 'npm', pypi: 'PyPI', oci: 'Docker', nuget: 'NuGet', mcpb: 'MCPB', remote: 'Remote' };
  function mcpResultCard(item, index) {
    return `<article class="${UI().card}">
      <div class="flex flex-wrap items-center gap-1.5"><p class="min-w-0 break-words font-label text-[14px] font-semibold">${esc(item.title || item.name)}</p>
        ${item.kinds.map((k) => chip(KIND_NAMES[k] || k, true)).join('')}</div>
      ${item.title ? `<p class="mt-0.5 break-all text-[11.5px] text-on-surface-variant">${esc(item.name)}</p>` : ''}
      ${item.description ? `<p class="mt-1 text-[13px] text-on-surface-variant">${esc(item.description)}</p>` : ''}
      <div class="mt-2"><button type="button" data-open-card="${index}" class="${UI().secondary}">${LoroI18n.t('View card')}</button></div></article>`;
  }

  function mcpCardView(card) {
    const { item, info } = card;
    const a = info?.analysis;
    const facts = info?.facts || {};
    const warn = (on, text) => (on ? `<li class="text-warning">⚠ ${esc(text)}</li>` : '');
    const packages = a ? a.packages.map((p) => `<div class="mt-3"><p class="text-[13px] font-semibold">${esc(KIND_NAMES[p.type] || p.type)} · ${esc(p.identifier)} ${esc(p.version)}</p>
        ${p.command ? `<pre class="mt-1 overflow-auto whitespace-pre-wrap break-all rounded-xl bg-surface-container-high px-3 py-2 font-code text-[12px]">${esc(p.command)}</pre>` : ''}
        ${p.env.length ? `<ul class="mt-1 flex flex-col gap-0.5 text-[12.5px]">${p.env.map((v) => `<li><span class="font-code">${esc(v.name)}</span>${v.required ? ` · ${LoroI18n.t('required')}` : ''}${v.secret ? ` · <span class="text-warning">${LoroI18n.t('secret')}</span>` : ''}${v.description ? ` — <span class="text-on-surface-variant">${esc(v.description)}</span>` : ''}</li>`).join('')}</ul>` : ''}</div>`).join('') : '';
    const remotes = a ? a.remotes.map((r) => `<div class="mt-3"><p class="text-[13px] font-semibold">${LoroI18n.t('Remote service')} · ${esc(r.type)}</p>
        <p class="mt-1 break-all font-code text-[12px]">${esc(r.url)}</p>${r.headers.length ? `<p class="mt-1 text-[12.5px]">${LoroI18n.t('Headers it sends')}: ${esc(r.headers.join(', '))}</p>` : ''}</div>`).join('') : '';
    const reading = a ? `<ul class="mt-2 flex flex-col gap-1 text-[13px]">
        ${warn(a.runs_code, LoroI18n.t('It runs code on your computer with your permissions: it can read your files and use the network.'))}
        ${warn(a.remote, LoroI18n.t('It is a service on someone else’s computer: what the agent sends to it leaves your machine.'))}
        ${warn(a.asks_secrets, LoroI18n.t('It asks for keys or tokens: give it only the ones it needs.'))}
        ${warn(!a.repository, LoroI18n.t('It has no public repository to read the code.'))}</ul>${packages}${remotes}` : `<p class="${UI().note('error')}">${esc(card.error || '')}</p>`;
    return `<div class="flex flex-col gap-3">
      <div><button type="button" data-card-back class="${UI().secondary}">‹ ${LoroI18n.t('Back to results')}</button></div>
      <article class="${UI().card}">
        <p class="font-label text-[15px] font-semibold">${esc(item.title || item.name)}</p>
        <p class="mt-0.5 break-all text-[11.5px] text-on-surface-variant">${esc(item.name)}</p>
        <p class="mt-1 text-[13px] text-on-surface-variant">${esc(item.description)}</p>
        <ul class="mt-3 flex flex-col gap-1 text-[13px]">
          ${fact(LoroI18n.t('Source'), LoroI18n.t('Official MCP registry'))}${fact(LoroI18n.t('Version'), item.version)}
          ${fact(LoroI18n.t('Repository'), info?.repository_url || item.url)}${fact(LoroI18n.t('License'), facts.license)}
          ${fact(LoroI18n.t('Stars'), count(facts.stars))}${fact(LoroI18n.t('Forks'), count(facts.forks))}${fact(LoroI18n.t('Open issues'), facts.open_issues == null ? '' : String(facts.open_issues))}${fact(LoroI18n.t('Last update'), facts.updated)}
        </ul></article>
      ${healthView(info, facts)}
      <article class="${UI().card}"><p class="font-label text-[13px] font-semibold">${LoroI18n.t('What it would do on your computer')}</p>${reading}</article>
      ${info ? mcpInstallForm(a) : ''}
    </div>`;
  }

  /* The ways a registry entry can be run: its packages first, then its remote services. Only the owner's confirmation
     installs it, and it is installed switched OFF. */
  function mcpWays(a) {
    return [...a.packages.map((p, i) => ({ body: { package: i, remote: null }, label: `${KIND_NAMES[p.type] || p.type} · ${p.identifier}`, keys: p.env.map((v) => ({ name: v.name, required: v.required, secret: v.secret, description: v.description })), command: p.command })),
      ...a.remotes.map((r, i) => ({ body: { package: 0, remote: i }, label: `${LoroI18n.t('Remote service')} · ${r.type}`, keys: r.headers.map((h) => ({ name: h, required: false, secret: true, description: '' })), command: r.url }))];
  }

  function mcpInstallForm(a) {
    const ways = mcpWays(a);
    if (!ways.length) return '';
    const way = ways[Math.min(found.mcpWay, ways.length - 1)];
    const picker = ways.length > 1 ? `<div class="${UI().segments} grid-flow-col auto-cols-fr" role="group" aria-label="${esc(LoroI18n.t('Way to run it'))}">${ways.map((w, i) =>
      `<button type="button" data-mcp-way="${i}" aria-pressed="${found.mcpWay === i}" class="${UI().segment(found.mcpWay === i)}">${esc(w.label)}</button>`).join('')}</div>` : '';
    const keys = way.keys.map((k) => `<label class="form-control w-full"><span class="label-text mb-1 text-[12.5px]"><span class="font-code">${esc(k.name)}</span>${k.required ? ` · ${LoroI18n.t('required')}` : ''}${k.description ? ` — <span class="text-on-surface-variant">${esc(k.description)}</span>` : ''}</span>
        <input type="${k.secret ? 'password' : 'text'}" data-mcp-key="${esc(k.name)}" autocomplete="off" class="input input-bordered input-sm w-full text-sm"></label>`).join('');
    return `<article class="${UI().card}">
      <p class="font-label text-[13px] font-semibold">${LoroI18n.t('Install in Loro')}</p>
      <p class="mt-1 text-[13px] text-on-surface-variant">${LoroI18n.t('It is installed switched off. You turn it on for one project or for all of them, and only then do Claude, Codex and OpenCode get it. A turn that only reads never gets it. Antigravity cannot use it.')}</p>
      <div class="mt-3 flex flex-col gap-3">${picker}${keys}
        <label class="flex cursor-pointer items-start gap-2 text-[13px]"><input type="checkbox" data-mcp-ack class="checkbox checkbox-sm mt-0.5" ${found.mcpAck ? 'checked' : ''}><span>${LoroI18n.t('I understand that this server runs code on my computer with my permissions.')}</span></label>
        <div><button type="button" data-mcp-install class="${UI().primary}" ${found.mcpAck ? '' : 'disabled'}>${LoroI18n.t('Install (switched off)')}</button></div>
      </div></article>
      ${a.packages.some((p) => p.command) ? `<div><button type="button" data-copy-mcp class="${UI().secondary}">${LoroI18n.t('Copy command')}</button></div>` : ''}`;
  }

  function installedView() {
    const list = found.mcpInstalled;
    if (!list || !list.length) return '';
    const here = writeProject();
    const row = (s) => {
      const missing = s.keys.filter((k) => k.required && !k.set).map((k) => k.name);
      const onHere = !!here && s.projects.includes(here);
      return `<article class="${UI().card}">
        <div class="flex flex-wrap items-center gap-1.5"><p class="min-w-0 break-words font-label text-[14px] font-semibold">${esc(s.title || s.name)}</p>${chip(s.kind === 'remote' ? LoroI18n.t('Remote service') : LoroI18n.t('Local'), true)}${s.version ? chip(s.version) : ''}</div>
        <p class="mt-0.5 break-all text-[11.5px] text-on-surface-variant">${esc(s.name)}</p>
        ${missing.length ? `<p class="mt-1 text-[12.5px] text-warning">⚠ ${esc(LoroI18n.t('Missing keys, so it is not given to any turn:'))} ${esc(missing.join(', '))}</p>` : ''}
        <div class="mt-2 flex flex-wrap items-center gap-1.5">
          <button type="button" data-mcp-toggle="${esc(s.id)}" data-mode="project" aria-pressed="${onHere}" class="${UI().secondary}" ${here ? '' : 'disabled'}>${LoroI18n.t('This project')}</button>
          <button type="button" data-mcp-toggle="${esc(s.id)}" data-mode="all" aria-pressed="${s.all}" class="${UI().secondary}">${LoroI18n.t('All projects')}</button>
          <button type="button" data-mcp-remove="${esc(s.id)}" class="${UI().danger}">${LoroI18n.t('Remove')}</button></div></article>`;
    };
    return `<section class="flex flex-col gap-2"><p class="font-label text-[13px] font-semibold">${LoroI18n.t('Installed MCP servers')}</p>${list.map(row).join('')}</section>`;
  }

  async function loadInstalled() {
    try { found.mcpInstalled = (await json('/knowledge/mcp/installed')).items; } catch (_) { found.mcpInstalled = []; }
  }

  async function installMcp() {
    const info = found.card?.info;
    if (!info) return;
    const way = mcpWays(info.analysis)[Math.min(found.mcpWay, mcpWays(info.analysis).length - 1)];
    const values = {};
    dialog.querySelectorAll('[data-mcp-key]').forEach((input) => { if (input.value.trim()) values[input.dataset.mcpKey] = input.value.trim(); });
    const item = await json('/knowledge/mcp/install', { method: 'POST', body: JSON.stringify({ ref: found.card.item.ref, ...way.body, values, confirmed: true }) });
    found.mcpAck = false; found.card = null; await loadInstalled();
    toast(LoroI18n.t('Installed, switched off. Turn it on below.'), 'check_circle');
    render();
    return item;
  }

  async function runSearch() {
    const q = dialog.querySelector('[data-discover-q]')?.value.trim() || '';
    found.q = q;
    if (q.length < 2) return;
    found.busy = true; found.items = null; render();
    try {
      const res = await json(`${found.kind === 'mcp' ? '/knowledge/mcp/discover' : '/knowledge/discover'}?q=${encodeURIComponent(q)}`);
      found.items = res.items; found.failed = res.failed;
    } catch (err) { found.items = []; toast(err.message, 'error'); }
    found.busy = false; render();
  }

  async function openCard(index) {
    const item = found.items[index];
    found.card = { item, info: null, error: '' };
    render();
    try {
      const info = found.kind === 'mcp'
        ? await json('/knowledge/mcp/detail', { method: 'POST', body: JSON.stringify({ ref: item.ref }) })
        : await json('/knowledge/discover/detail', { method: 'POST', body: JSON.stringify({ source: item.source, ref: item.ref, name: item.name, description: item.description, raw_url: item.raw_url }) });
      found.card.info = info;
      const front = info.front || {};
      if (found.kind !== 'mcp' && !item.description && front.description) item.description = front.description;
    } catch (err) { found.card.error = err.message; }
    render();
  }

  async function installFound() {
    const { item } = found.card;
    const body = { source: item.source, ref: item.ref, name: item.name, description: item.description, raw_url: item.raw_url, scope: found.installScope, project: found.installScope === 'project' ? writeProject() : null };
    await act(async () => { await json('/knowledge/discover/install', { method: 'POST', body: JSON.stringify(body) }); });
    toast(LoroI18n.t('Saved as a proposal. Approve it in Proposals.'), 'check_circle');
    found.card = null; tab = 'proposals'; render();
  }

  const empty = (text) => `<p class="${UI().note()}">${esc(text)}</p>`;

  /** Over the shared memory budget (C-45): what it takes, what fits, which ones agents do not get and three ways out. */
  function budgetNotice(budget) {
    if (!budget?.left?.length) return '';
    const left = budget.left.map((e) => `<li class="flex items-center justify-between gap-2"><span class="truncate">${esc(e.title)}</span>
      <span class="shrink-0 text-[11.5px] text-on-surface-variant">${e.chars} ${LoroI18n.t('characters')}</span></li>`).join('');
    return `<section class="${UI().card} border-warning/50" role="note">
      <p class="font-label text-[14px] font-semibold">${LoroI18n.t('The memories are over the limit')}</p>
      <p class="mt-1 text-[13px] text-on-surface-variant">${LoroI18n.t('Memories take')} ${budget.total} ${LoroI18n.t('characters')}. ${LoroI18n.t('Only')} ${budget.budget} ${LoroI18n.t('characters fit at the start of each conversation.')}</p>
      <p class="mt-2 text-[13px] text-on-surface-variant">${LoroI18n.t('These are left out, so no agent receives them:')}</p>
      <ul class="mt-1 flex flex-col gap-1 text-[13px]">${left}</ul>
      <p class="mt-3 text-[13px] text-on-surface-variant">${LoroI18n.t('You have three ways out:')}</p>
      <ol class="mt-1 flex list-decimal flex-col gap-1 pl-5 text-[13px]">
        <li>${LoroI18n.t('Group several into a skill: select them below and tap “Group into a skill”.')}</li>
        <li>${LoroI18n.t('Edit the skill that fits by hand and delete the memories afterwards.')}</li>
        <li>${LoroI18n.t('Ask any agent. It can read memories and skills and propose a skill that retires the memories when you approve it:')}
          <pre class="mt-2 whitespace-pre-wrap break-words rounded-xl bg-surface-container-high px-3 py-2 font-code text-[12px]">${esc(LoroI18n.t(REVIEW_PROMPT))}</pre>
          <button type="button" data-copy-prompt class="mt-2 ${UI().secondary}">${LoroI18n.t('Copy prompt')}</button></li>
      </ol></section>`;
  }

  const meta = (e) => `<div class="mt-2 flex flex-wrap items-center gap-1.5">${chip(e.scope === 'project' ? LoroI18n.t('Project') : 'General', e.scope === 'project')}${chip(categoryLabel(e.category), e.category === 'descartado' ? 'warn' : false)}${e.stale ? chip(LoroI18n.t('May be outdated'), 'warn') : ''}
    <span class="text-[11.5px] text-on-surface-variant">${esc(origin(e))} · ${esc(date(e.updated_at))}${e.version > 1 ? ` · v${e.version}` : ''}</span></div>`;

  const memoryCard = (e) => `<article class="${UI().card}">
    <label class="flex items-start gap-2"><input type="checkbox" data-pick="${e.id}" ${picked.has(e.id) ? 'checked' : ''} aria-label="${esc(LoroI18n.t('Select'))}" class="checkbox checkbox-sm mt-1 h-4 w-4 shrink-0">
      <span class="whitespace-pre-wrap break-words text-[14px] leading-relaxed">${esc(e.text)}</span></label>${meta(e)}
    ${e.stale ? `<p class="mt-1 text-[12.5px] text-on-surface-variant">${esc(LoroI18n.t('Changed since: {}').replace('{}', changedFiles(e.stale_paths)))}</p>` : ''}
    <div class="mt-2 flex flex-wrap gap-1">${e.stale ? `<button type="button" data-confirm="${e.id}" class="${UI().primary}">${LoroI18n.t('Still valid')}</button>` : ''}
      <button type="button" data-edit="${e.id}" class="${UI().secondary}">${LoroI18n.t('Edit')}</button>
      <button type="button" data-to-skill="${e.id}" class="${UI().secondary}">${LoroI18n.t('Turn into skill')}</button>
      <button type="button" data-delete="${e.id}" class="${UI().danger}">${e.stale ? LoroI18n.t('Retire') : LoroI18n.t('Delete')}</button></div></article>`;

  /** A rule Loro proposed from the owner's corrections: where it comes from, and the reasons it was made from. */
  function learnedFrom(e) {
    if (e.origin !== 'learned') return '';
    const reasons = Array.isArray(e.learned_from) ? e.learned_from : [];
    const label = LoroI18n.t('From your corrections');
    if (!reasons.length) return `<p class="mt-2 text-[12.5px] text-on-surface-variant">${esc(label)}</p>`;
    return `<details class="mt-2 text-[12.5px] text-on-surface-variant"><summary class="cursor-pointer">${esc(LoroI18n.t('Proposed from {} of your corrections').replace('{}', String(reasons.length)))}</summary>
      <ul class="mt-1 flex list-disc flex-col gap-1 pl-5">${reasons.map((r) => `<li class="break-words">${esc(r.reason)} <span class="opacity-70">· ${esc(date(r.at))}</span></li>`).join('')}</ul></details>`;
  }

  function proposalCard(e) {
    const replaces = e.replaces_id && data.memories.find((m) => m.id === e.replaces_id);
    return `<article class="${UI().card} border-primary/50">
      <p class="whitespace-pre-wrap break-words text-[14px] leading-relaxed">${esc(e.text)}</p>${meta(e)}
      ${learnedFrom(e)}
      ${replaces ? `<div class="mt-2 rounded-xl bg-surface-container-high px-3 py-2 text-[12.5px] text-on-surface-variant">
        <p>${LoroI18n.t('It resembles or contradicts this memory')} (${esc(origin(replaces))} · ${esc(date(replaces.updated_at))}):</p>
        <p class="mt-1 text-on-surface">«${esc(replaces.text)}»</p><p class="mt-1">${LoroI18n.t('You decide: update the existing one, keep both or discard the proposal.')}</p></div>` : ''}
      <div class="mt-2 flex flex-wrap gap-1"><button type="button" data-approve="${e.id}" class="${UI().primary}">${replaces ? LoroI18n.t('Update the existing one') : LoroI18n.t('Save')}</button>
        ${replaces ? `<button type="button" data-keep-both="${e.id}" class="${UI().secondary}">${LoroI18n.t('Keep both')}</button>` : ''}
        <button type="button" data-edit="${e.id}" class="${UI().secondary}">${LoroI18n.t('Edit and save')}</button>
        <button type="button" data-delete="${e.id}" class="${UI().secondary}">${LoroI18n.t('Discard')}</button></div></article>`;
  }

  const skillProposalCard = (p) => `<article class="${UI().card} border-primary/50">
    <p class="font-label text-[11px] text-on-surface-variant">${LoroI18n.t('Skill proposal')} · ${esc(origin(p))} · ${esc(date(p.created_at))}</p>
    <p class="mt-1 font-label text-[14px] font-semibold">${esc(p.name)}</p><p class="text-[13px] text-on-surface-variant">${esc(p.description)}</p>
    <pre class="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-surface-container-high px-3 py-2 font-code text-[12px]">${esc(p.content)}</pre>
    ${p.overwrite ? `<p class="mt-2 text-[12.5px] text-warning">${LoroI18n.t('It replaces the skill with this name; a copy of the previous one is kept.')}</p>` : ''}
    ${p.retire_ids ? `<p class="mt-2 text-[12.5px] text-on-surface-variant">${LoroI18n.t('Creating it retires these memories')}: ${p.retire_ids.split(',').length}</p>` : ''}
    <div class="mt-2 flex flex-wrap gap-1"><button type="button" data-review-skill="${p.id}" class="${UI().primary}">${LoroI18n.t('Review and create')}</button>
      <button type="button" data-discard-skill="${p.id}" class="${UI().secondary}">${LoroI18n.t('Discard')}</button></div></article>`;

  /** Skill editor: name, description, content and scope are reviewed before anything is written. */
  function skillEditor({ title, name = '', description = '', content = '', scope = 'project', ok = LoroI18n.t('Create skill') }) {
    return new Promise((resolve) => {
      const { dialog: d, heading, box } = LoroDialog.create(title);
      box.classList.add('max-w-2xl');
      const form = document.createElement('form');
      form.method = 'dialog';
      form.append(heading);
      form.insertAdjacentHTML('beforeend', `
        <label class="mt-4 block text-sm text-on-surface-variant">${LoroI18n.t('Name (lowercase and hyphens)')}
          <input name="name" value="${esc(name)}" required pattern="[a-z0-9][a-z0-9-]{1,63}" class="input input-bordered input-sm mt-1 w-full font-code text-sm"></label>
        <label class="mt-3 block text-sm text-on-surface-variant">${LoroI18n.t('When to use it')}
          <input name="description" value="${esc(description)}" required maxlength="500" class="input input-bordered input-sm mt-1 w-full text-sm"></label>
        <label class="mt-3 block text-sm text-on-surface-variant">${LoroI18n.t('Procedure (Markdown)')}
          <textarea name="content" rows="10" required class="textarea textarea-bordered mt-1 w-full font-code text-[12.5px]">${esc(content)}</textarea></label>
        <label class="mt-3 block text-sm text-on-surface-variant">${LoroI18n.t('For')}
          <select name="scope" class="select select-bordered select-sm mt-1 w-full text-sm">
            <option value="project" ${scope === 'project' ? 'selected' : ''}>${LoroI18n.t('This project (.agents/skills in the repository)')}</option>
            <option value="general" ${scope === 'general' ? 'selected' : ''}>${LoroI18n.t('All projects (Loro folder)')}</option></select></label>
        <p class="mt-1 text-[12px] text-on-surface-variant">${esc(LoroI18n.t('Nothing is written until you accept. An existing skill is never overwritten.'))}</p>
        <div class="modal-action gap-2"><button value="" class="btn btn-sm">${LoroI18n.t('Cancel')}</button><button value="ok" class="btn btn-sm btn-primary">${esc(ok)}</button></div>`);
      box.append(form);
      document.body.append(d);
      d.addEventListener('close', () => {
        const value = d.returnValue === 'ok' ? { name: form.name.value.trim().toLowerCase(), description: form.description.value.trim(),
          content: form.content.value, scope: form.scope.value } : null;
        d.remove();
        resolve(value);
      }, { once: true });
      d.showModal();
    });
  }

  const slug = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48) || 'skill';

  const skillCard = (s) => `<article class="flex items-start gap-3 ${UI().card} ${s.enabled ? '' : 'opacity-60'}">
    <div class="min-w-0 flex-1"><p class="font-label text-[14px] font-semibold">${esc(s.name)}</p>
      <p class="mt-0.5 text-[13px] text-on-surface-variant">${esc(s.description || LoroI18n.t('No description'))}</p>
      <div class="mt-2 flex flex-wrap items-center gap-1.5">${chip(s.scope === 'project' ? LoroI18n.t('Project') : 'General', s.scope === 'project')}<span class="truncate font-code text-[11px] text-on-surface-variant">${esc(s.path)}</span></div>
      <button type="button" data-view-skill="${s.id}" class="btn btn-ghost btn-sm mt-2">${LoroI18n.t('View')}</button></div>
    <label class="flex shrink-0 items-center gap-2 text-[12.5px]"><input type="checkbox" data-toggle-skill="${s.id}" ${s.enabled ? 'checked' : ''} class="checkbox checkbox-sm h-4 w-4 accent-[var(--color-primary,#8ab4f8)]">${LoroI18n.t('Enabled')}</label></article>`;

  /** Memory editor; resolves with the saved fields or null. */
  function editor({ title, text = '', scope = 'project', category = 'otro', ok = LoroI18n.t('Save'), target = writeProject() }) {
    return new Promise((resolve) => {
      const { dialog: d, heading, box } = LoroDialog.create(title);
      const form = document.createElement('form');
      form.method = 'dialog';
      form.append(heading);
      // A memory with a category this version does not know keeps it: it is offered too, with its own name.
      const known = { ...CATEGORY_LABELS, ...(category && !CATEGORY_LABELS[category] ? { [category]: category } : {}) };
      const options = Object.entries(known).map(([id, label]) => `<option value="${esc(id)}" ${id === category ? 'selected' : ''}>${esc(label)}</option>`).join('');
      form.insertAdjacentHTML('beforeend', `
        <label class="mt-4 block text-sm text-on-surface-variant">${LoroI18n.t('What to remember')}
          <textarea name="text" rows="5" maxlength="2000" required class="textarea textarea-bordered mt-1 w-full text-sm">${esc(text)}</textarea></label>
        <p class="mt-1 text-[12px] text-on-surface-variant">${LoroI18n.t('Never save passwords or keys: only where they are.')}</p>
        <p data-category-help class="mt-1 text-[12px] text-on-surface-variant"></p>
        <div class="mt-3 flex flex-wrap gap-3">
          <label class="flex-1 text-sm text-on-surface-variant">${LoroI18n.t('For')}
            <select name="scope" class="select select-bordered select-sm mt-1 w-full text-sm">
              <option value="project" ${scope === 'project' ? 'selected' : ''}>${LoroI18n.t('This project')}</option><option value="general" ${scope === 'general' ? 'selected' : ''}>${LoroI18n.t('All projects')}</option></select></label>
          <label class="flex-1 text-sm text-on-surface-variant">${LoroI18n.t('Type')}
            <select name="category" class="select select-bordered select-sm mt-1 w-full text-sm">${options}</select></label></div>
        <p data-scope-help class="mt-1 text-[12px] text-on-surface-variant"></p>
        <div class="modal-action gap-2"><button value="" class="btn btn-sm">${LoroI18n.t('Cancel')}</button><button value="ok" class="btn btn-sm btn-primary">${esc(ok)}</button></div>`);
      const help = form.querySelector('[data-scope-help]');
      const updateHelp = () => { help.textContent = form.scope.value === 'project' ? `${LoroI18n.t('Project')}: ${target || LoroI18n.t('current folder')}` : ''; };
      form.scope.onchange = updateHelp;
      updateHelp();
      const categoryHelp = form.querySelector('[data-category-help]');
      const showCategoryHelp = () => { categoryHelp.textContent = form.category.value === 'descartado' ? LoroI18n.t(HELP_DEAD_END) : ''; };
      form.category.onchange = showCategoryHelp;
      showCategoryHelp();
      box.append(form);
      document.body.append(d);
      d.addEventListener('close', () => {
        const value = d.returnValue === 'ok' && form.text.value.trim()
          ? { text: form.text.value.trim(), scope: form.scope.value, category: form.category.value } : null;
        d.remove();
        resolve(value);
      }, { once: true });
      d.showModal();
    });
  }

  async function createMemory(fields, force = false, target = writeProject()) {
    const res = await json('/knowledge/memories', { method: 'POST', body: JSON.stringify({ ...fields, project: fields.scope === 'project' ? target : null, force }) });
    if (res.created) return true;
    const best = res.similar[0];
    const update = await LoroDialog.confirm({ title: LoroI18n.t('There is a similar memory'), message: LoroI18n.t(`“${best.text}”. Update that one instead of creating another?`), ok: LoroI18n.t('Update the existing one') });
    if (update) { await json(`/knowledge/memories/${best.id}`, { method: 'PATCH', body: JSON.stringify({ text: fields.text, category: fields.category }) }); return true; }
    const anyway = await LoroDialog.confirm({ title: LoroI18n.t('Keep both?'), message: LoroI18n.t('It will be saved as a new memory, separate from the similar one.'), ok: LoroI18n.t('Save as new') });
    return anyway ? createMemory(fields, true, target) : false;
  }

  async function act(fn) {
    try { await fn(); await load(); render(); } catch (err) {
      window.LoroReport?.('conocimiento', err.message);
      await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: err.message });
    }
  }

  async function onClick(event) {
    const el = event.target.closest('button, input[type=checkbox]');
    if (!el) return;
    const d = el.dataset;
    if (d.pick) { if (el.checked) picked.add(d.pick); else picked.delete(d.pick); render(); return; }
    if (d.scope !== undefined) { scope = d.scope; render(); return; }
    if (d.review !== undefined) { toReview = !toReview; render(); return; }
    if (d.confirm) { await act(() => json(`/knowledge/memories/${d.confirm}/confirm`, { method: 'POST' })); return; }
    if (d.group !== undefined) { await group(); return; }
    if (d.copyPrompt !== undefined) {
      try { await navigator.clipboard.writeText(LoroI18n.t(REVIEW_PROMPT)); toast(LoroI18n.t('Copied'), 'check_circle'); }
      catch (_) { toast(LoroI18n.t('Could not copy. Select the text and copy it.'), 'error'); }
      return;
    }
    if (d.export !== undefined) { await act(exportFile); return; }
    if (d.import !== undefined) { chooseImport(); return; }
    if (d.close !== undefined) { dialog.close(); return; }
    if (d.tab) { tab = d.tab; render(); return; }
    if (d.openCard !== undefined) { await openCard(Number(d.openCard)); return; }
    if (d.cardBack !== undefined) { found.card = null; render(); return; }
    if (d.discoverKind) {
      found.kind = d.discoverKind; found.items = null; found.failed = []; found.card = null;
      if (found.kind === 'mcp') await loadInstalled();
      render(); return;
    }
    if (d.mcpWay !== undefined) { found.mcpWay = Number(d.mcpWay); render(); return; }
    if (d.mcpAck !== undefined) { found.mcpAck = el.checked; const go = dialog.querySelector('[data-mcp-install]'); if (go) go.disabled = !found.mcpAck; return; }
    if (d.mcpInstall !== undefined) { try { await installMcp(); } catch (err) { toast(err.message, 'error'); } return; }
    if (d.mcpToggle) {
      const everywhere = d.mode === 'all';
      const entry = (found.mcpInstalled || []).find((x) => x.id === d.mcpToggle);
      const on = everywhere ? !entry?.all : !entry?.projects.includes(writeProject());
      try {
        found.mcpInstalled = (await json(`/knowledge/mcp/${encodeURIComponent(d.mcpToggle)}/enable`, { method: 'POST', body: JSON.stringify({ on, everywhere, project: everywhere ? null : writeProject() }) })).items;
      } catch (err) { toast(err.message, 'error'); }
      render(); return;
    }
    if (d.mcpRemove) {
      if (!(await LoroDialog.confirm({ title: LoroI18n.t('Remove this MCP server?'), message: LoroI18n.t('Its keys are deleted too.'), ok: LoroI18n.t('Remove') }))) return;
      try { found.mcpInstalled = (await json(`/knowledge/mcp/${encodeURIComponent(d.mcpRemove)}`, { method: 'DELETE' })).items; } catch (err) { toast(err.message, 'error'); }
      render(); return;
    }
    if (d.copyMcp !== undefined) {
      const command = found.card?.info?.analysis?.packages?.find((p) => p.command)?.command || '';
      try { await navigator.clipboard.writeText(command); toast(LoroI18n.t('Copied'), 'check_circle'); }
      catch (_) { toast(LoroI18n.t('Could not copy. Select the text and copy it.'), 'error'); }
      return;
    }
    if (d.installScope) { found.installScope = d.installScope; render(); return; }
    if (d.install !== undefined) { await installFound(); return; }
    const entry = (id) => [...data.memories, ...data.proposals].find((e) => e.id === id);
    if (d.new !== undefined) {
      const fields = await editor({ title: LoroI18n.t('New memory'), scope: writeProject() ? 'project' : 'general' });
      if (fields) await act(() => createMemory(fields));
    } else if (d.edit) {
      const e = entry(d.edit);
      const pending = e.status === 'pending';
      const fields = await editor({ title: pending ? LoroI18n.t('Review proposal') : LoroI18n.t('Edit memory'), text: e.text, scope: e.scope, category: e.category, ok: LoroI18n.t('Save') });
      if (!fields) return;
      const body = JSON.stringify({ ...fields, project: fields.scope === 'project' ? (e.project || writeProject()) : null });
      await act(() => json(`/knowledge/memories/${e.id}${pending ? '/approve' : ''}`, { method: pending ? 'POST' : 'PATCH', body }));
    } else if (d.approve) {
      await act(() => json(`/knowledge/memories/${d.approve}/approve`, { method: 'POST' }));
    } else if (d.keepBoth) {
      await act(() => json(`/knowledge/memories/${d.keepBoth}/approve`, { method: 'POST', body: JSON.stringify({ keep_both: true }) }));
    } else if (d.toSkill) {
      const e = entry(d.toSkill);
      const fields = await skillEditor({ title: LoroI18n.t('Turn into skill'), name: slug(e.title), description: e.title, content: e.text, scope: e.scope });
      if (!fields) return;
      await act(async () => {
        const proposal = await json('/knowledge/skill-proposals', { method: 'POST', body: JSON.stringify({ ...fields, project: fields.scope === 'project' ? (e.project || writeProject()) : null, source_memory_id: e.id }) });
        const done = await json(`/knowledge/skill-proposals/${proposal.id}/approve`, { method: 'POST', body: '{}' });
        toast(LoroI18n.t('Skill created in {}').replace('{}', done.path), 'check_circle');
      });
    } else if (d.reviewSkill) {
      const p = (data.skill_proposals || []).find((x) => x.id === d.reviewSkill);
      const fields = await skillEditor({ title: LoroI18n.t('Review skill proposal'), name: p.name, description: p.description, content: p.content, scope: p.scope });
      if (!fields) return;
      await act(async () => {
        const done = await json(`/knowledge/skill-proposals/${p.id}/approve`, { method: 'POST', body: JSON.stringify({ ...fields, project: fields.scope === 'project' ? (p.project || writeProject()) : null }) });
        toast(LoroI18n.t('Skill created in {}').replace('{}', done.path), 'check_circle');
      });
    } else if (d.discardSkill) {
      await act(() => json(`/knowledge/skill-proposals/${d.discardSkill}`, { method: 'DELETE' }));
    } else if (d.delete) {
      const e = entry(d.delete);
      if (e.status === 'active' && !await LoroDialog.confirm({ title: LoroI18n.t('Delete memory'), message: LoroI18n.t('Agents will stop receiving it.'), ok: LoroI18n.t('Delete'), danger: true })) return;
      await act(() => json(`/knowledge/memories/${d.delete}`, { method: 'DELETE' }));
    } else if (d.toggleSkill) {
      await act(() => json(`/knowledge/skills/${d.toggleSkill}`, { method: 'PUT', body: JSON.stringify({ enabled: el.checked }) }));
    } else if (d.viewSkill) {
      try {
        const skill = await json(`/knowledge/skills/${d.viewSkill}${query(writeProject())}`);
        const { dialog: v, heading, box } = LoroDialog.create(skill.name);
        box.classList.add('max-w-3xl');
        box.append(heading);
        box.insertAdjacentHTML('beforeend', `<pre class="mt-3 max-h-[65vh] overflow-auto whitespace-pre-wrap break-words rounded-xl bg-surface-container px-3 py-2 font-code text-[12px]">${esc(skill.content)}</pre>
          <form method="dialog" class="modal-action gap-2"><button value="ok" class="btn btn-sm btn-primary">${LoroI18n.t('Close')}</button></form>`);
        document.body.append(v);
        v.addEventListener('close', () => v.remove(), { once: true });
        v.showModal();
      } catch (err) { await LoroDialog.alert({ title: LoroI18n.t('Could not open the skill'), message: err.message }); }
    } else if (d.addSource !== undefined) {
      const path = await LoroDialog.ask({ title: LoroI18n.t('Add skills folder'), label: LoroI18n.t('Path on the computer (holds folders with SKILL.md)'), placeholder: '~/skills', ok: LoroI18n.t('Add') });
      if (path) await act(() => json('/knowledge/skill-sources', { method: 'POST', body: JSON.stringify({ path }) }));
    } else if (d.removeSource) {
      await act(() => json(`/knowledge/skill-sources?path=${encodeURIComponent(d.removeSource)}`, { method: 'DELETE' }));
    }
  }

  // Several memories become one skill; they are retired once it exists.
  async function group() {
    const chosen = data.memories.filter((e) => picked.has(e.id));
    if (!chosen.length) { picked.clear(); render(); return; }  // WEB-FU-05: the selection was made in another project
    const common = chosen.every((e) => e.scope === 'general') ? 'general' : 'project';
    const fields = await skillEditor({
      title: LoroI18n.t('Group into a skill'), name: slug(chosen[0].title), description: chosen[0].title,
      content: chosen.map((e) => `- ${e.text}`).join('\n'), scope: common,
    });
    if (!fields) return;
    const keep = !await LoroDialog.confirm({ title: LoroI18n.t('Retire these memories?'), message: LoroI18n.t('Their content is now in the skill.'), ok: LoroI18n.t('Retire') });
    await act(async () => {
      const proposal = await json('/knowledge/skill-proposals', { method: 'POST', body: JSON.stringify({ ...fields, project: fields.scope === 'project' ? writeProject() : null, source_memory_ids: chosen.map((e) => e.id) }) });
      const done = await json(`/knowledge/skill-proposals/${proposal.id}/approve`, { method: 'POST', body: JSON.stringify({ keep_memories: keep }) });
      picked.clear();
      toast(`${LoroI18n.t('Skill created in')} ${done.path}`, 'check_circle');
    });
  }

  async function exportFile() {
    const file = await json(`/knowledge/export${query(writeProject())}`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], { type: 'application/json' }));
    Object.assign(document.createElement('a'), { href: url, download: 'loro-conocimiento.json' }).click();
    setTimeout(() => URL.revokeObjectURL(url), 30_000);
  }

  function chooseImport() {
    const input = Object.assign(document.createElement('input'), { type: 'file', accept: '.json,application/json' });
    input.onchange = () => act(async () => {
      const file = JSON.parse(await input.files[0].text());
      if (!file.loro_knowledge) throw new Error(LoroI18n.t('That is not a Loro knowledge file.'));
      const memories = file.memories || [];
      const skills = file.skills || [];
      if (!await LoroDialog.confirm({
        title: LoroI18n.t('Import'), message: `${LoroI18n.t('Memories')}: ${memories.length} · Skills: ${skills.length}. ${LoroI18n.t('Agents read all of this: import only files you trust.')}`, ok: LoroI18n.t('Import'),
      })) return;
      const result = await json('/knowledge/import', { method: 'POST', body: JSON.stringify({ project: writeProject(), memories, skills }) });
      toast(`${LoroI18n.t('Memories')}: ${result.memories} · ${LoroI18n.t('Skills to review')}: ${result.skills} · ${LoroI18n.t('Left out')}: ${result.skipped}`, 'check_circle');
    });
    input.click();
  }

  /** Open the panel (optionally on a tab; defaults to proposals when any are pending). */
  async function open(startTab = null) {
    const pending = window.voxPendingProposals || {};
    const hasPending = ((pending.memories || 0) + (pending.skills || 0)) > 0;
    if (wantReview) { wantReview = false; toReview = true; startTab = startTab || 'memories'; }
    tab = startTab || (hasPending ? 'proposals' : 'memories');
    data = null;
    shell();
    render();
    try { await load(); } catch (err) { data = { memories: [], proposals: [], skills: [], skill_sources: [] }; await LoroDialog.alert({ title: LoroI18n.t('Could not load'), message: err.message }); }
    if (!startTab && ((data?.proposals?.length || 0) + (data?.skill_proposals?.length || 0)) > 0) tab = 'proposals';
    render();
  }

  /** With the window open, reloads it if the project it should list changed (the orchestration's folder arrived). */
  async function refresh() {
    if (!dialog || requested === project()) return;
    try { await load(); } catch (_) { return; }
    if (dialog) render();
  }

  /** LoroI18n.t('Save as memory') from a chat message. */
  async function saveText(text) {
    // Outside the window, its data only counts if it was loaded for the current project.
    const target = shownFor === project() ? writeProject() : project();
    const fields = await editor({ title: LoroI18n.t('Save as memory'), text: String(text || '').slice(0, 2000), scope: target ? 'project' : 'general', target });
    if (!fields) return;
    try {
      if (await createMemory(fields, false, target)) toast(LoroI18n.t('Saved. Every agent will get it.'), 'check_circle');
    } catch (err) { await LoroDialog.alert({ title: LoroI18n.t('Could not save'), message: err.message }); }
  }

  function toast(message, icon, action) {
    if (window.LoroToast) window.LoroToast.show({ message, icon, action });
  }

  /** After a turn: the agent proposed memories (already stored as pending). */
  function onProposals(proposals, skillProposals = []) {
    if (window.updatePendingProposalsBadge) {
      const prev = window.voxPendingProposals || {};
      const mem = Number(prev.memories || 0) + (proposals || []).length;
      const skl = Number(prev.skills || 0) + (skillProposals || []).length;
      const orch = Number(prev.orchestrator || 0);
      window.updatePendingProposalsBadge({ memories: mem, skills: skl, orchestrator: orch, total: mem + skl + orch });
    }
    if (skillProposals.length && !(proposals || []).length) {
      toast(LoroI18n.t(`The agent suggests a skill: “${skillProposals[0].name}”`), 'lightbulb', { label: LoroI18n.t('Review'), run: () => open('proposals') });
      return;
    }
    if (!proposals || !proposals.length) return;
    const first = proposals[0].text.replace(/\s+/g, ' ');
    const message = proposals.length === 1 ? LoroI18n.t(`Memory proposal: “${first}”`) : LoroI18n.t(`${proposals.length} new memory proposals`);
    toast(message, 'lightbulb', { label: LoroI18n.t('Review'), run: () => open('proposals') });
  }

  /** «N memories may be outdated» in «Waiting for you»: the next time the panel opens it shows only those. */
  const showToReview = () => { wantReview = true; };

  return { open, refresh, saveText, onProposals, showToReview, projectFor, answerFate, writeProjectFor, workdirOnStart };
})();
