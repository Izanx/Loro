/* Sends client-side errors to the server log (POST /client/log) so manual tests can be reviewed
   on the computer. Best effort: never throws, at most 40 reports per page load. */
window.LoroReport = (() => {
  let sent = 0;
  function report(area, message) {
    if (!message || sent >= 40) return;
    sent += 1;
    try {
      fetch('/client/log', {
        method: 'POST', credentials: 'same-origin', keepalive: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: 'web', area: String(area || ''), message: String(message).slice(0, 600) }),
      }).catch(() => {});
    } catch (_) { /* reporting must never break the page */ }
  }
  window.addEventListener('error', (ev) => report('js', `${ev.message} (${(ev.filename || '').split('/').pop()}:${ev.lineno})`));
  window.addEventListener('unhandledrejection', (ev) => report('promesa', ev.reason && (ev.reason.stack || ev.reason.message) || String(ev.reason)));
  return report;
})();
