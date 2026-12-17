/* Colours the code blocks of the conversation. The colouring library (about 1 MB) is only loaded
   when the first block with a known language appears. A block that cannot be coloured stays as plain text. */
(() => {
  const cache = new Map();
  let loading = null;
  let queued = false;

  function library() {
    if (window.LoroHighlight) return Promise.resolve(window.LoroHighlight);
    loading ||= new Promise((resolve) => {
      const script = document.createElement('script');
      script.src = '/static/vendor/highlight.js';
      script.onload = () => resolve(window.LoroHighlight);
      script.onerror = () => resolve(null);
      document.head.appendChild(script);
    });
    return loading;
  }

  async function run() {
    queued = false;
    const blocks = [...document.querySelectorAll('code[data-lang]:not([data-colored])')];
    if (!blocks.length) return;
    const lib = await library();
    for (const block of blocks) {
      block.dataset.colored = '1';
      if (!lib) continue;
      const code = block.textContent;
      const key = `${block.dataset.lang}\u0000${code}`;
      if (!cache.has(key)) cache.set(key, lib.highlight(code, block.dataset.lang));
      const html = cache.get(key);
      if (html !== null) block.innerHTML = html;
    }
    if (cache.size > 200) cache.clear();
  }

  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(run);
  }).observe(document.body, { childList: true, subtree: true });
  run();
})();
