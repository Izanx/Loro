/* One loading animation for every web page: a thin bar at the top while any request takes a moment,
   and LoroLoading.block(text) for areas that are still empty. */
window.LoroLoading = (() => {
  // Background polling and streams would keep the bar on all the time: the conversation list every 5 s,
  // the editor's check of the file on disk every 3 s and the download progress of the speech models.
  const QUIET = /^\/(status|health|chat\/stream|orchestrations\/stream|terminal\/sessions\/[^/]+$|tts|auth\/session|conversations$|workspace\/revision|speech$)/;
  const SHOW_AFTER_MS = 250;
  let pending = 0;
  let timer = null;
  let bar = null;

  const style = document.createElement('style');
  style.textContent = `
    #lo-loading-bar { position: fixed; top: 0; left: 0; right: 0; height: 3px; z-index: 2147483647; overflow: hidden; pointer-events: none; }
    #lo-loading-bar::before { content: ''; position: absolute; top: 0; bottom: 0; width: 35%; border-radius: 3px;
      background: linear-gradient(90deg, transparent, rgb(var(--lo-primary, 138 180 248)), rgb(var(--lo-secondary, 197 138 249)), transparent);
      animation: lo-slide 1.1s ease-in-out infinite; }
    @keyframes lo-slide { from { left: -35%; } to { left: 100%; } }
    .lo-spinner { width: 1.1rem; height: 1.1rem; border-radius: 50%; border: 2px solid rgb(var(--lo-outline-variant, 68 71 70));
      border-top-color: rgb(var(--lo-primary, 138 180 248)); animation: lo-spin .8s linear infinite; flex: none; }
    @keyframes lo-spin { to { transform: rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { #lo-loading-bar::before, .lo-spinner { animation-duration: 3s; } }`;
  document.head.appendChild(style);

  function show() {
    if (bar || !document.body) return;
    bar = document.createElement('div');
    bar.id = 'lo-loading-bar';
    bar.setAttribute('role', 'progressbar');
    bar.setAttribute('aria-label', LoroI18n.t('Loading'));
    // Inside an open dialog the bar stays visible above its backdrop.
    (document.querySelector('dialog[open]') || document.body).appendChild(bar);
  }

  function begin() {
    pending += 1;
    if (pending === 1) timer = setTimeout(show, SHOW_AFTER_MS);
  }

  function end() {
    pending = Math.max(0, pending - 1);
    if (pending) return;
    clearTimeout(timer);
    bar?.remove();
    bar = null;
  }

  const pathOf = (input) => {
    try { return new URL(input?.url || input, location.origin).pathname; } catch (_) { return ''; }
  };

  const nativeFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (QUIET.test(pathOf(input))) return nativeFetch(input, init);
    begin();
    return nativeFetch(input, init).finally(end);
  };

  const block = (text = LoroI18n.t('Loading…')) =>
    `<div role="status" class="flex items-center justify-center gap-3 py-6 text-on-surface-variant font-body text-[13px]">
      <span class="lo-spinner" aria-hidden="true"></span><span>${String(text).replace(/[<>&]/g, '')}</span></div>`;

  return { block, begin, end };
})();
