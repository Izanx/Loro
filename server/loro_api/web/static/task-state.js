/* «Resumed from the saved state»: the chip under the message of the owner when the turn began with the saved state of the task,
   and the sheet that shows it (read only) with «Forget this state». The agent is the only one who writes the state: here it is
   only read, shown and forgotten. The chip lives while the turn does (the server marks the first event and the status of the
   turn, not the stored messages). Uses chat.html globals: messages, activeConversationId, activeEngine, apiFetch, renderMessages;
   and LoroDialog, LoroToast. */
window.LoroTaskState = (() => {
  const esc = LoroSafe.esc;

  /** The parts of a saved state the sheet shows, in order, each with its lines: [{ title, lines }]. Nothing empty is listed. */
  function sections(state) {
    const t = (text) => LoroI18n.t(text);
    const list = (items) => (Array.isArray(items) ? items.map((item) => String(item).trim()).filter(Boolean) : []);
    const one = (text) => (String(text || '').trim() ? [String(text).trim()] : []);
    return [
      { title: t('Goal'), lines: one(state && state.goal) },
      { title: t('Done so far'), lines: list(state && state.done) },
      { title: t('Failed'), lines: list(state && state.failed) },
      { title: t('Next'), lines: one(state && state.next) },
    ].filter((section) => section.lines.length);
  }

  /** «It saved where it was: …» for the card of an interrupted turn; '' when the server said nothing. */
  function savedLine(run) {
    const next = String((run && run.saved_next) || '').trim();
    return next ? `${LoroI18n.t('It saved where it was:')} ${next}` : '';
  }

  /** The turn started with the saved state: the last message of the owner shows the chip. */
  function mark(list) {
    for (let i = list.length - 1; i >= 0; i--) {
      if (list[i] && list[i].role === 'user') { list[i].resumedState = true; return true; }
    }
    return false;
  }

  function chipHtml(m, idx) {
    if (!m || m.role !== 'user' || !m.resumedState) return '';
    return `<button type="button" onclick="LoroTaskState.open(${idx})" class="btn btn-xs btn-ghost gap-1 text-on-surface-variant">
      <span class="material-symbols-outlined text-[14px]" aria-hidden="true">history</span>${esc(LoroI18n.t('Resumed from the saved state'))}</button>`;
  }

  function sheetHtml(state) {
    return sections(state).map((section) => `<section class="mb-3"><h3 class="font-label text-[12px] font-semibold uppercase tracking-wide text-on-surface-variant">${esc(section.title)}</h3>
      <ul class="mt-1 flex list-disc flex-col gap-1 pl-5 text-[13.5px] text-on-surface">${section.lines.map((line) => `<li class="break-words">${esc(line)}</li>`).join('')}</ul></section>`).join('');
  }

  async function open(idx) {
    const conversation = activeConversationId;
    if (!conversation) return;
    const url = `/conversations/${encodeURIComponent(conversation)}/task-state?engine=${encodeURIComponent(activeEngine)}`;
    const view = LoroDialog.panel({ title: LoroI18n.t('Saved state of the task'), icon: 'history', width: 520 });
    view.body.innerHTML = LoroLoading.block(LoroI18n.t('Loading…'));
    let state = null;
    try {
      const res = await apiFetch(url, { cache: 'no-store' });
      if (res.status !== 404) {
        if (!res.ok) throw new Error(`Error ${res.status}`);
        state = await res.json();
      }
    } catch (err) {
      view.body.innerHTML = `<p class="${LoroDialog.ui.note('error')}">${esc(String(err.message || err))}</p>`;
      return;
    }
    if (!state) {  // forgotten, or older than 30 days
      view.body.innerHTML = `<p class="${LoroDialog.ui.note('info')}">${esc(LoroI18n.t('There is no saved state any more.'))}</p>`;
      if (messages[idx]) { messages[idx].resumedState = false; renderMessages(false); }
      return;
    }
    view.body.innerHTML = `${sheetHtml(state)}<div class="mt-2 flex justify-end"><button type="button" data-forget class="${LoroDialog.ui.danger}">${esc(LoroI18n.t('Forget this state'))}</button></div>`;
    view.body.querySelector('[data-forget]').onclick = async () => {
      try {
        const res = await apiFetch(url, { method: 'DELETE' });
        if (!res.ok && res.status !== 404) throw new Error(`Error ${res.status}`);
        if (messages[idx]) messages[idx].resumedState = false;
        view.dialog.close?.();
        renderMessages(false);
        LoroToast.show({ icon: 'check_circle', message: LoroI18n.t('State forgotten.') });
      } catch (err) {
        LoroToast.show({ icon: 'error', message: String(err.message || err) });
      }
    };
  }

  return { sections, savedLine, mark, chipHtml, open };
})();
