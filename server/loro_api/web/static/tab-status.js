// The browser tab tells how the open conversation is going: working, asking you, finished, failed or out of quota.
// The title gets a word in front and the icon a coloured dot. It reads the same state the parrot draws
// (messageParrotState, chat/08-messages.js), so both always agree. «Finished», «Error» and «Out of quota» only show
// when the turn ended while the tab was in the background, and go away when you come back to it.
const LoroTabStatus = (() => {
  // pose of the parrot → what the tab says
  const KIND = { thinking: 'working', working: 'working', talking: 'working', waiting: 'asks', done: 'done', error: 'error', quota: 'quota' };
  const LOOK = {
    working: { word: 'Working now', dot: '#4f8cff' },
    asks: { word: 'Needs you', dot: '#f5a524' },
    done: { word: 'Finished', dot: '#22c55e' },
    error: { word: 'Error', dot: '#ef4444' },
    quota: { word: 'Out of quota', dot: '#ef4444' },
  };
  const ENDINGS = new Set(['done', 'error', 'quota']);

  let base = document.title;
  let shownTitle = '';
  let shown = '';      // the kind on the tab now ('' = plain)
  let ending = '';     // an ending kept until the owner looks at the tab
  let before = '';     // the live kind of the previous look, to see a turn end
  let endedShown = null; // the last answer already looked at, to see one that began and ended between two looks
  let icons = null;    // the page's own icons, to put back
  const drawn = {};    // dataURL per kind
  let head = null;     // the brand head, once loaded

  function hidden() { return document.visibilityState === 'hidden' || !document.hasFocus(); }

  function lastAnswer() {
    const last = typeof messages === 'undefined' ? null : messages[messages.length - 1];
    return last && last.role === 'assistant' ? last : null;
  }

  // The live kind of the open conversation, from the last assistant message.
  function liveKind() {
    if (typeof messages === 'undefined' || typeof messageParrotState !== 'function') return '';
    const answer = lastAnswer();
    if (!answer) return typeof isStreaming !== 'undefined' && isStreaming ? 'working' : '';
    try { return KIND[messageParrotState(answer, true)] || ''; } catch { return ''; }
  }

  function kindNow() {
    const live = liveKind();
    if (live === 'working' || live === 'asks') { ending = ''; before = live; return live; }
    // a turn that was alive and has just ended, with nobody looking: keep it until they come back
    const last = lastAnswer();
    const instant = last && last !== endedShown && Date.now() - (last.turnStartedMs || 0) < 5000;
    if (before === 'working' || before === 'asks' || instant) {
      if (ENDINGS.has(live) && hidden()) ending = live;
    }
    endedShown = last;
    before = live;
    return ending;
  }

  function iconFor(kind) {
    if (!kind || !head) return null;
    if (drawn[kind]) return drawn[kind];
    const size = 64;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(head, 0, 0, size, size);
    ctx.beginPath();
    ctx.arc(size - 15, size - 15, 14, 0, Math.PI * 2);
    ctx.fillStyle = LOOK[kind].dot;
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = '#ffffff';
    ctx.stroke();
    try { drawn[kind] = canvas.toDataURL('image/png'); } catch { return null; }
    return drawn[kind];
  }

  function setIcon(kind) {
    const links = [...document.querySelectorAll('link[rel~="icon"]')];
    if (!icons) icons = links.map(link => [link, link.getAttribute('href'), link.getAttribute('type')]);
    const url = iconFor(kind);
    for (const [link, href, type] of icons) {
      if (url) { link.setAttribute('href', url); link.setAttribute('type', 'image/png'); }
      else { link.setAttribute('href', href); if (type) link.setAttribute('type', type); }
    }
  }

  function show(kind) {
    // someone else changed the title (a page, the language): that is the new base
    if (document.title !== shownTitle) base = document.title;
    const title = kind ? `${LoroI18n.t(LOOK[kind].word)} · ${base}` : base;
    if (document.title !== title) document.title = title;
    shownTitle = title;
    if (kind !== shown) { setIcon(kind); shown = kind; }
  }

  function tick() { show(kindNow()); }

  function back() {
    if (hidden() || !ending) return;
    ending = '';
    tick();
  }

  function start() {
    const img = new Image();
    img.onload = () => { head = img; shown = null; tick(); };
    img.src = '/static/loro-cabeza.svg';
    document.addEventListener('visibilitychange', back);
    window.addEventListener('focus', back);
    setInterval(tick, 1000);
    tick();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();

  return { kindNow, LOOK };
})();
