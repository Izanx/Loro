/* Executable task contract (block 10): before a task, the criteria that must hold (a sentence and a command each),
   proposed by the conversation's engine or taken from the project's checks, edited and approved by the owner. After
   each turn Loro runs the commands; the card under the answer says what passed, what failed and why. The server
   builds the card's texts (task_contract.py); each state has its own icon and wording. Classic script. */
window.LoroContract = (() => {
  const esc = LoroSafe.esc;
  let pending = null;  // approved and waiting to go out with the next message: { id, workdir, conversation }
  const STATUS = { met: ['task_alt', 'text-success'], failed: ['cancel', 'text-error'], active: ['autorenew', 'text-warning'],
    cancelled: ['block', 'text-on-surface-variant'] };

  function html(m) {
    const contract = m && m.role === 'assistant' && !m.streaming ? m.contract : null;
    if (!contract || !Array.isArray(contract.results) || !contract.results.length) return '';
    const [icon, tone] = STATUS[contract.status] || STATUS.active;
    const rows = contract.results.map(r => `<li class="flex items-start gap-2">
        <span class="material-symbols-outlined text-[16px] ${r.ok ? 'text-success' : 'text-error'} mt-px" aria-hidden="true">${r.ok ? 'check_circle' : 'cancel'}</span>
        <span class="min-w-0 flex flex-col"><span class="text-on-surface break-words">${esc(r.text)}</span>
          <span class="font-code text-[11px] text-on-surface-variant break-all">${esc(r.command)}${r.ok ? '' : ` · ${esc(LoroI18n.t('code {}').replace('{}', r.code))}`}</span>
          ${r.output ? `<pre class="mt-1 max-h-28 overflow-auto scrollable rounded bg-surface-container-high px-2 py-1 text-[11px] whitespace-pre-wrap break-words">${esc(r.output.slice(-600))}</pre>` : ''}
        </span></li>`).join('');
    return `<section data-contract class="rounded-xl bg-surface-container border border-outline-variant px-3 py-2 w-fit max-w-full text-[12px] flex flex-col gap-1.5">
      <div class="flex items-center gap-1.5 font-label font-semibold text-on-surface">
        <span class="material-symbols-outlined text-[16px] ${tone}" aria-hidden="true">${icon}</span><span>${esc(contract.heading)}</span></div>
      <span data-contract-line class="text-on-surface-variant">${esc(contract.line)}</span>
      <ul class="flex flex-col gap-1.5">${rows}</ul></section>`;
  }

  function row(item) {
    return `<li data-criterion class="flex flex-col gap-1 rounded-xl border border-outline-variant p-2">
      <div class="flex items-center gap-2">
        <input data-text maxlength="200" value="${esc(item.text || '')}" placeholder="${esc(LoroI18n.t('What has to be true'))}" aria-label="${esc(LoroI18n.t('What has to be true'))}" class="input input-bordered input-sm w-full">
        <button type="button" data-remove aria-label="${esc(LoroI18n.t('Remove criterion'))}" class="btn btn-ghost btn-sm btn-square"><span class="material-symbols-outlined text-[18px]" aria-hidden="true">close</span></button>
      </div>
      <input data-command maxlength="500" value="${esc(item.command || '')}" placeholder="${esc(LoroI18n.t('Command that proves it (exits 0)'))}" aria-label="${esc(LoroI18n.t('Command that proves it (exits 0)'))}" class="input input-bordered input-sm w-full font-code">
    </li>`;
  }

  async function readJson(res) {
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === 'string' ? LoroI18n.t(body.detail) : LoroI18n.t('Could not prepare the contract.'));
    return body;
  }

  /** The editor: the request it is for, the criteria (editable), and «Start with this contract». */
  async function edit(request, draft) {
    const { dialog, heading, box } = LoroDialog.create(LoroI18n.t('Task contract'), 'wide');
    box.dataset.contractDialog = '';
    const note = draft.source === 'model'
      ? LoroI18n.t('Proposed by the engine of this conversation. Change whatever you need: you approve what has to be true, not how.')
      : LoroI18n.t('No engine proposed criteria: these are the project’s own checks. Add the ones this task needs.');
    box.append(heading);
    box.insertAdjacentHTML('beforeend', `
      <p class="mt-2 text-[13px] text-on-surface-variant break-words">«${esc(request.length > 240 ? `${request.slice(0, 240)}…` : request)}»</p>
      <p data-contract-source class="mt-2 text-[13px] text-on-surface-variant">${esc(note)}</p>
      <ul data-criteria class="mt-3 flex flex-col gap-2">${(draft.criteria.length ? draft.criteria : [{}]).map(row).join('')}</ul>
      <button type="button" data-add class="btn btn-sm mt-2">${esc(LoroI18n.t('Add criterion'))}</button>
      <p class="mt-3 text-[12px] text-on-surface-variant">${esc(LoroI18n.t('After each answer Loro runs these commands in the project (or its copy). If one fails it asks for a fix, up to 3 rounds. Approving them lets Loro run them.'))}</p>
      <p data-contract-error class="mt-2 text-[13px] text-error hidden"></p>
      <div class="modal-action gap-2"><button type="button" data-cancel class="btn btn-sm">${esc(LoroI18n.t('Cancel'))}</button>
        <button type="button" data-start class="btn btn-sm btn-primary">${esc(LoroI18n.t('Start with this contract'))}</button></div>`);
    const list = box.querySelector('[data-criteria]');
    document.body.append(dialog);
    return new Promise((resolve) => {
      const done = (value) => { resolve(value); dialog.close(); };
      dialog.addEventListener('close', () => { dialog.remove(); resolve(null); }, { once: true });
      box.addEventListener('click', (event) => {
        const target = event.target.closest('button');
        if (!target) return;
        if (target.matches('[data-add]') && list.children.length < 6) list.insertAdjacentHTML('beforeend', row({}));
        if (target.matches('[data-remove]')) target.closest('[data-criterion]').remove();
        if (target.matches('[data-cancel]')) done(null);
        if (target.matches('[data-start]')) {
          const criteria = [...list.querySelectorAll('[data-criterion]')].map(li => ({
            text: li.querySelector('[data-text]').value.trim(), command: li.querySelector('[data-command]').value.trim() }))
            .filter(c => c.text || c.command);
          const error = box.querySelector('[data-contract-error]');
          const incomplete = !criteria.length || criteria.some(c => !c.text || !c.command);
          error.textContent = incomplete ? LoroI18n.t('Each criterion needs what has to be true and the command that proves it.') : '';
          error.classList.toggle('hidden', !incomplete);
          if (!incomplete) done(criteria);
        }
        box.querySelector('[data-add]').disabled = list.children.length >= 6;
      });
      dialog.showModal();
    });
  }

  /** From the «+» menu: the text in the composer is the request; the approved contract goes out with it. */
  async function open() {
    const input = document.getElementById('prompt-input');
    const request = input.value.trim();
    const say = (message) => window.LoroToast?.show({ icon: 'task_alt', message: LoroI18n.t(message) });
    if (!request) return say('Write first what you want done.');
    if (LoroOrch.isActive()) return say('The contract is for a conversation with one engine.');
    if (!activeWorkdir) return say('Open a project first.');
    if (isStreaming) return say('Wait for the answer to finish.');
    // Preparing takes a while and the user may go to another conversation: all of it belongs to the one it was asked in.
    const asked = { workdir: activeWorkdir, engine: activeEngine, conversation: activeConversationId };
    const stillHere = () => activeWorkdir === asked.workdir && activeEngine === asked.engine && activeConversationId === asked.conversation;
    const left = () => say('You changed conversation: the contract was not used. Your text is still in the other one.');
    say('Preparing the criteria…');
    let draft;
    try {
      draft = await readJson(await apiFetch('/contracts/draft', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request, workdir: asked.workdir, engine: asked.engine }) }));
    } catch (err) {
      return LoroDialog.alert({ title: err.message });
    }
    if (!stillHere()) return left();
    const criteria = await edit(request, draft);
    if (!criteria) return;
    if (!stillHere()) return left();
    try {
      const body = await readJson(await apiFetch('/contracts', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ criteria, workdir: asked.workdir, engine: asked.engine, conversation_id: asked.conversation || '' }) }));
      if (!stillHere()) return left();
      remember(body.contract.id, asked.workdir, asked.conversation);
    } catch (err) {
      return LoroDialog.alert({ title: err.message });
    }
    if (!input.value.trim()) input.value = request;  // it was cleared meanwhile: the contract is for this request
    sendOrQueue();
  }

  function remember(id, workdir, conversation) {
    pending = { id, workdir: workdir || '', conversation: conversation || '' };
  }

  /** The approved contract, once: it goes with the message that is being sent now, and only if that message is for
   * the project and conversation it was approved in (a contract left over never follows another message). */
  function take(workdir, conversation) {
    const found = pending;
    pending = null;
    if (!found || found.workdir !== (workdir || '')) return '';
    if (found.conversation && found.conversation !== (conversation || '')) return '';
    return found.id;
  }

  /** The message did not go out now (queued, orchestrator): the contract stays with its conversation. */
  function drop() { pending = null; }

  return { html, open, take, drop, remember };
})();
