/* Adversarial cross review: the badge of an orchestrator answer whose change another engine tried to break, and the
   «Ask another engine to try to break it» action of a plain chat. Each state has its own text and icon (colour is never
   the only sign). Uses chat.html globals: messages, activeConversationId, activeEngine, apiFetch; and LoroToast. */
window.LoroCrossReview = (() => {
  const esc = LoroSafe.esc;
  const STATES = {
    passed: ['verified', 'Reviewed: no problems', 'text-success'],
    notes: ['rate_review', 'Reviewed: notes', 'text-info'],
    fixed: ['build_circle', 'Fixed after review', 'text-success'],
    unresolved: ['report', 'Review found unresolved problems', 'text-error'],
    not_reviewed: ['help', 'Could not be reviewed', 'text-on-surface-variant'],
  };

  /** [icon, text] of a review state, or null for none (the classic final review, or a plain chat). */
  function badge(state) {
    const found = STATES[state];
    return found ? [found[0], LoroI18n.t(found[1]), found[2]] : null;
  }

  function badgeHtml(m) {
    const found = m && m.role === 'assistant' && !m.streaming ? badge(m.reviewState) : null;
    if (!found) return '';
    const [icon, text, tone] = found;
    return `<div role="status" class="badge badge-outline h-auto gap-1.5 px-2.5 py-1 w-fit text-[12px]">
      <span class="material-symbols-outlined text-[15px] ${tone}" aria-hidden="true">${icon}</span><span>${esc(text)}</span></div>`;
  }

  /** The owner asks another engine to try to break the last change of this chat (read only, in a copy). */
  async function ask() {
    if (!activeConversationId) return;
    try {
      const res = await apiFetch(`/conversations/${encodeURIComponent(activeConversationId)}/cross-review`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ engine: activeEngine || '', model: (typeof activeModel === 'string' && activeModel) || '' }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || LoroI18n.t('Could not start the cross review.'));
      LoroToast.show({
        icon: 'bug_report',
        message: (data.same_maker ?? data.same_engine)
          ? LoroI18n.t('Only one maker available: the same one will review with a fresh conversation. You will find the result in Activity.')
          : data.maker
            ? LoroI18n.t('An engine of another maker ({}) is trying to break it. You will find the result in Activity.').replace('{}', data.maker)
            : LoroI18n.t('Another engine is trying to break it. You will find the result in Activity.'),
      });
    } catch (err) {
      LoroToast.show({ icon: 'error', message: String(err.message || err) });
    }
  }

  return { badge, badgeHtml, ask };
})();
