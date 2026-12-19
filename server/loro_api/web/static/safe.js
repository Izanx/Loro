/* Escaping helpers shared by the web pages.
 *
 * esc(value)    text or a double/single-quoted HTML attribute value.
 * jsArg(value)  a JavaScript string literal for an inline handler: onclick="open(${jsArg(path)})".
 *               It is JSON-quoted (so quotes, backslashes and newlines cannot end the string) and then
 *               HTML-escaped, because the browser decodes the attribute before running the script.
 *               Escaping only the quote ("&#39;") is NOT enough for that: it is decoded back into a quote.
 */
window.LoroSafe = (() => {
  const MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '`': '&#96;' };
  const esc = (value) => String(value ?? '').replace(/[&<>"'`]/g, (c) => MAP[c]);
  const jsArg = (value) => esc(JSON.stringify(String(value ?? '')));
  /** An address that may go in an href: http(s) only, `''` for anything else (`javascript:`, `data:`...). WEB-10. */
  const safeHttpUrl = (value) => (/^https?:\/\//i.test(String(value ?? '').trim()) ? String(value).trim() : '');
  /** ADU-18: when a link's label reads like an address of another site, " (real.host)" to show after it; else ''. */
  const misleadingLinkNote = (label, url) => {
    const shown = String(label ?? '').trim().replace(/^https?:\/\//i, '').replace(/^www\./i, '');
    if (!/^[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(shown)) return '';
    let real = '';
    try { real = new URL(String(url)).hostname.replace(/^www\./, '').toLowerCase(); } catch (_) { return ''; }
    const claimed = shown.split('/')[0].toLowerCase();
    return real === claimed || real.endsWith(`.${claimed}`) ? '' : ` (${real})`;
  };
  /** Copies text and says whether it worked. `navigator.clipboard` only exists on https and localhost: on a plain-http
   *  address of the local network the old `execCommand('copy')` is the way (WEB84-03). Never claims success it did not get. */
  const copy = async (text) => {
    const value = String(text ?? '');
    try {
      if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(value); return true; }
    } catch (_) { /* fall back below */ }
    const area = document.createElement('textarea');
    area.value = value;
    area.setAttribute('readonly', '');
    area.style.cssText = 'position:fixed;top:0;left:0;opacity:0;pointer-events:none';
    document.body.appendChild(area);
    const focused = document.activeElement;
    area.select();
    let done = false;
    try { done = document.execCommand('copy'); } catch (_) { done = false; }
    area.remove();
    if (focused && focused.focus) focused.focus();
    return done;
  };
  return { esc, jsArg, safeHttpUrl, misleadingLinkNote, copy };
})();

/** Numbered help with copyable commands, as sent by the server (setup_help.py). */
window.voxHelp = (steps) => (steps || []).filter((s) => s.text || s.command).map((s) => `<div class="flex flex-col gap-1">
    ${s.text ? `<p class="font-body text-[12px] text-on-surface-variant">${window.LoroSafe.esc(s.text)}</p>` : ''}
    ${s.command ? `<div class="flex items-start gap-2"><code class="flex-1 min-w-0 break-all rounded-lg bg-surface-container-high px-2 py-1 font-code text-[12px] text-on-surface select-all">${window.LoroSafe.esc(s.command)}</code>
      <button type="button" data-copy="${window.LoroSafe.esc(s.command)}" class="btn btn-outline btn-sm shrink-0 text-on-surface">${window.LoroI18n ? LoroI18n.t('Copy') : 'Copy'}</button></div>` : ''}
  </div>`).join('');
document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-copy]');
  if (!button) return;
  window.LoroSafe.copy(button.dataset.copy).then((done) => {
    if (done) button.textContent = window.LoroI18n ? LoroI18n.t('Copied') : 'Copied';
    else button.textContent = window.LoroI18n ? LoroI18n.t('Could not copy') : 'Could not copy';
  });
});
