/* Proof book: under an answer, each check the agent claimed («the tests pass», «it builds», «lint is clean») with the
   command of the same turn that proves it, or why it is not proven; plus the warning when only tests were changed to
   make them pass. Built by the server (proof_book.py) with its texts translated; each state has its own icon and
   wording (colour is never the only sign). */
window.LoroProofBook = (() => {
  const esc = LoroSafe.esc;
  const STATES = {
    verified: ['verified', 'text-success'],
    failed: ['cancel', 'text-error'],
    masked: ['help', 'text-warning'],
    partial: ['rule', 'text-warning'],
    stale: ['history', 'text-warning'],
    unverified: ['help', 'text-on-surface-variant'],
  };

  function line(icon, tone, label, quote) {
    return `<li class="flex items-start gap-2">
      <span class="material-symbols-outlined text-[16px] ${tone} mt-px" aria-hidden="true">${icon}</span>
      <span class="min-w-0 flex flex-col"><span class="text-on-surface break-words">${esc(label)}</span>
        ${quote ? `<span class="text-[11px] text-on-surface-variant break-words">«${esc(quote)}»</span>` : ''}</span></li>`;
  }

  function html(m) {
    const book = m && m.role === 'assistant' && !m.streaming ? m.proof : null;
    if (!book || !(book.claims?.length || book.warnings?.length)) return '';
    const claims = (book.claims || []).filter(c => STATES[c.state]);
    const unproven = claims.filter(c => c.state !== 'verified').length;
    const proven = claims.length - unproven;
    const head = claims.length
      ? LoroI18n.t('Proof book · proven: {} · not proven: {}').replace('{}', proven).replace('{}', unproven)
      : LoroI18n.t('Proof book');
    const allGood = claims.length && !unproven && !book.warnings?.length;
    return `<section data-proof-book class="rounded-xl bg-surface-container border border-outline-variant px-3 py-2 w-fit max-w-full text-[12px] flex flex-col gap-1.5">
      <div class="flex items-center gap-1.5 font-label font-semibold text-on-surface">
        <span class="material-symbols-outlined text-[16px] ${allGood ? 'text-success' : 'text-warning'}" aria-hidden="true">${allGood ? 'fact_check' : 'plagiarism'}</span>
        <span>${esc(head)}</span></div>
      <ul class="flex flex-col gap-1.5">
        ${claims.map(c => line(STATES[c.state][0], STATES[c.state][1], c.label, c.text)).join('')}
        ${(book.warnings || []).map(w => line('warning', 'text-warning', w.label, '')).join('')}
      </ul></section>`;
  }

  return { html };
})();
