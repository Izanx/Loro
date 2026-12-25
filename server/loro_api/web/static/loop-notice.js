/* «Looks like it is repeating itself»: the card inside the answer at work when the agent fails the same way again and again
   while it edits files. It only asks: Loro never stops the turn by itself. The state of the card lives in the message
   (`loopNotice`, `loopState`, `loopDraft`, `loopResult`); the turn ending takes the card away with `streaming`.
   Uses chat.html globals: messages, activeConversationId, apiFetch, renderMessages; and LoroDialog, LoroToast. */
window.LoroLoop = (() => {
  const esc = LoroSafe.esc;
  const show = (m) => Boolean(m && m.role === 'assistant' && m.streaming && m.loopNotice);

  /** The sentence with the command in `code` and the number of failures; its two {} are filled in order, once. */
  function sentence(notice) {
    const template = LoroI18n.t('The command `{}` has failed {} times the same way.');
    const [before, after] = template.split('`{}`');
    const count = (text) => esc(text).replace('{}', esc(String(notice.count)));
    return after === undefined ? esc(template.replace('{}', notice.command).replace('{}', String(notice.count)))
      : `${esc(before)}<code class="font-code text-[12px]">${esc(notice.command)}</code>${count(after)}`;
  }

  function cardHtml(m, idx) {
    if (!show(m)) return '';
    const ui = LoroDialog.ui;
    const head = `<p class="font-label text-[13px] font-semibold text-on-surface">${esc(LoroI18n.t('Looks like it is repeating itself'))}</p>
      <p class="mt-1 break-words text-[13px] text-on-surface-variant">${sentence(m.loopNotice)}</p>`;
    let body;
    if (m.loopState === 'sent') {
      body = `<p role="status" class="mt-2 text-[12.5px] text-on-surface-variant">${esc(m.loopResult || '')}</p>`;
    } else if (m.loopState === 'editing' || m.loopState === 'sending') {
      const busy = m.loopState === 'sending' ? 'disabled' : '';
      body = `<div class="mt-2 flex flex-col gap-2">
        <textarea data-loop-text="${idx}" rows="2" ${busy} maxlength="2000" placeholder="${esc(LoroI18n.t('Tell it what to try instead'))}" aria-label="${esc(LoroI18n.t('Tell it what to try instead'))}"
          oninput="LoroLoop.type(${idx}, this.value)" class="textarea textarea-bordered w-full text-sm">${esc(m.loopDraft || '')}</textarea>
        <div class="flex flex-wrap gap-1"><button type="button" onclick="LoroLoop.send(${idx})" class="${ui.primary}" ${busy || (String(m.loopDraft || '').trim() ? '' : 'disabled')}>${esc(LoroI18n.t('Send'))}</button>
          <button type="button" onclick="LoroLoop.cancelEdit(${idx})" class="${ui.secondary}" ${busy}>${esc(LoroI18n.t('Cancel'))}</button></div></div>`;
    } else {
      body = `<div class="mt-2 flex flex-wrap gap-1">
        <button type="button" onclick="LoroLoop.answer(${idx}, 'continue')" class="${ui.secondary}">${esc(LoroI18n.t('Keep going'))}</button>
        <button type="button" onclick="LoroLoop.edit(${idx})" class="${ui.primary}">${esc(LoroI18n.t('Change approach'))}</button>
        <button type="button" onclick="LoroLoop.answer(${idx}, 'stop')" class="${ui.danger}">${esc(LoroI18n.t('Stop'))}</button></div>`;
    }
    return `<div role="group" data-loop-card aria-label="${esc(LoroI18n.t('Looks like it is repeating itself'))}" class="rounded-xl border border-warning/50 bg-surface-container-low px-3 py-2.5">${head}${body}</div>`;
  }

  /** The event `loop_suspected` (the card is painted under the steps of the answer at work). */
  function onEvent(message, ev) {
    if (!message || message.role !== 'assistant' || !ev.command) return;
    message.loopNotice = { command: String(ev.command), count: Number(ev.count) || 0 };
    message.loopState = 'asking';
  }

  /** `active_run.loop_notice` of the status of the turn, when the chat is opened halfway; null clears the card, unless the
      owner already answered it (the confirmation stays until the turn ends). */
  function fromSnapshot(message, run) {
    const notice = run && run.loop_notice;
    if (notice && notice.command) {
      if (!message.loopNotice) { message.loopNotice = { command: String(notice.command), count: Number(notice.count) || 0 }; message.loopState = 'asking'; }
    } else if (message.loopState !== 'sent') {
      message.loopNotice = null;
      message.loopState = null;
    }
  }

  const edit = (idx) => { const m = messages[idx]; if (m) { m.loopState = 'editing'; renderMessages(false); focusText(idx); } };
  const cancelEdit = (idx) => { const m = messages[idx]; if (m) { m.loopState = 'asking'; renderMessages(false); } };
  const type = (idx, value) => {  // no re-render: the field is being typed in; only the button needs to follow
    const m = messages[idx];
    if (!m) return;
    m.loopDraft = value;
    const send = document.querySelector(`[data-loop-text="${idx}"]`)?.parentElement.querySelector('button');
    if (send) send.disabled = !value.trim();
  };
  const send = (idx) => { const m = messages[idx]; if (m && String(m.loopDraft || '').trim()) answer(idx, 'redirect', m.loopDraft.trim()); };

  function focusText(idx) {
    const field = document.querySelector(`[data-loop-text="${idx}"]`);
    if (field) { field.focus(); field.setSelectionRange(field.value.length, field.value.length); }
  }

  /** Before the messages are drawn again (new words arrive all the time): remembers the field being typed in. */
  function keepTyping() {
    const field = document.activeElement;
    if (!field || !field.matches || !field.matches('[data-loop-text]')) return () => {};
    const idx = field.dataset.loopText;
    return () => focusText(idx);
  }

  async function answer(idx, action, text = '') {
    const m = messages[idx];
    if (!m || !m.loopNotice) return;
    const before = m.loopState;
    m.loopState = action === 'redirect' ? 'sending' : before;
    renderMessages(false);
    try {
      const res = await apiFetch('/runs/current/loop', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: activeConversationId, action, text }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `Error ${res.status}`);
      if (action === 'redirect') {
        m.loopState = 'sent';
        m.loopResult = body.delivered === 'live' ? LoroI18n.t('Sent to the agent') : LoroI18n.t('The turn was restarted with your note');
        if (body.delivered !== 'live') LoroToast.show({ icon: 'sync', message: m.loopResult });
      } else {
        m.loopNotice = null;  // answered: the card goes
        m.loopState = null;
      }
    } catch (err) {
      m.loopState = before;
      LoroToast.show({ icon: 'error', message: String(err.message || err) });
    }
    renderMessages(false);
  }

  return { cardHtml, onEvent, fromSnapshot, edit, cancelEdit, type, send, answer, keepTyping };
})();
