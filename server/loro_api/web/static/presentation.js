/* Appearance preferences are scoped to this browser and server origin. */
const LoroPresentation = (() => {
  const defaults = Object.freeze({
    theme: 'dark', palette: 'loro', font: 'loro', brand: 'loro', chat_size: 'normal', chat_density: 'normal', chat_width: 'medium',
    activity_display: 'summary', show_tokens: 'true', show_quota: 'true', review_images: 'true', compact_notice: 'true', suggested_replies: 'true', queue_start_folded: 'true', stats_days: '30', stats_day_chart: 'true', stats_by_model: 'true', hidden_engines: '[]',
  });
  const sizes = { small: '.9', normal: '1', large: '1.15' };
  const widths = { narrow: '48rem', medium: '60rem', wide: '75rem' };
  const systemDark = matchMedia('(prefers-color-scheme: dark)');

  function get(key) {
    try { return localStorage.getItem(`loro_${key}`) ?? defaults[key]; }
    catch (_) { return defaults[key]; }
  }

  function set(key, value) {
    try { localStorage.setItem(`loro_${key}`, String(value)); }
    catch (_) {}
  }

  function hiddenEngines() {
    try {
      const hidden = JSON.parse(get('hidden_engines'));
      return Array.isArray(hidden) ? hidden : [];
    } catch (_) { return []; }
  }

  function apply() {
    const theme = get('theme');
    const light = theme === 'light' || (theme === 'system' && !systemDark.matches);
    const root = document.documentElement;
    root.classList.toggle('light', light);
    root.classList.toggle('dark', !light);
    const palette = window.LoroThemes ? window.LoroThemes.apply(get('palette'), light) : null;
    root.dataset.palette = get('palette');
    root.dataset.chatDensity = get('chat_density');
    if (window.LoroStyle) {
      window.LoroStyle.applyFont(get('font'));
      window.LoroStyle.refreshIcons();
    }
    root.style.setProperty('--chat-max', widths[get('chat_width')] || widths.medium);
    root.style.setProperty('--chat-scale', sizes[get('chat_size')] || sizes.normal);
    const color = palette?.bg || (light ? '#F8FAFD' : '#0E0F14');
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', color);
    const icon = document.getElementById('theme-icon');
    if (icon) icon.textContent = light ? 'dark_mode' : 'light_mode';
    window.__mermaidInited = false;
  }

  systemDark.addEventListener('change', apply);
  apply();
  return { get, set, apply, hiddenEngines };
})();
