/** Loro Web API client & HttpOnly cookie session bootstrap */
window.LoroApi = (() => {
  async function exchangeSessionCookie(token) {
    if (!token) return false;
    try {
      const res = await fetch('/auth/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: String(token).trim() }),
      });
      return res.ok;
    } catch (_) {
      return false;
    }
  }

  function consumeHashToken() {
    const hash = window.location.hash || '';
    const match = hash.match(/token=([^&]+)/);
    if (!match) return '';
    let tok = '';
    try { tok = decodeURIComponent(match[1] || '').trim(); } catch (_) { /* WEB-05: a badly copied link; the hash is dropped below all the same */ }
    history.replaceState(null, '', window.location.pathname + window.location.search);  // also for a hash that did not decode
    return tok;
  }

  async function hasActiveSession() {
    try {
      const res = await fetch('/engines', { credentials: 'same-origin' });
      return res.ok;
    } catch (_) {
      return false;
    }
  }

  async function apiFetch(path, apiToken, opts = {}, onUnauthorized = null) {
    const headers = Object.assign({}, opts.headers || {});
    if (apiToken) {
      headers.Authorization = `Bearer ${apiToken}`;
    }
    const res = await fetch(path, Object.assign({ credentials: 'same-origin' }, opts, { headers }));
    if (res.status === 401) {
      if (typeof onUnauthorized === 'function') onUnauthorized();
      throw new Error(LoroI18n.t('Invalid token (401)'));
    }
    return res;
  }

  return {
    exchangeSessionCookie,
    hasActiveSession,
    consumeHashToken,
    apiFetch,
  };
})();
