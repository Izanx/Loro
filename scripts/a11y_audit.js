(() => {
  /* Accessibility and touch checks that need no one to look at the screen (the web-design-reviewer round, 2026-12-13).
     Same shape as layout_audit.js: [{kind, text, detail, where}], run by auditoria_maquetacion.py. */
  const out = [];
  const phone = innerWidth < 768;
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0; };
  const inView = (e) => { const r = e.getBoundingClientRect(); return r.right > 0 && r.left < innerWidth && r.bottom > 0 && r.top < innerHeight; };
  const live = (e) => vis(e) && inView(e) && !e.closest('[inert],[hidden],dialog:not([open])');
  const name = (e) => (e.id ? '#' + e.id : '') + (e.getAttribute('aria-label') || e.title || e.textContent.replace(/\s+/g, ' ').trim().slice(0, 24) || e.tagName);
  const where = (e) => (e.closest('dialog[open]') ? 'dialog' : e.closest('aside,nav') ? 'side' : 'page');
  const add = (kind, e, detail) => out.push({ kind, text: name(e), detail, where: where(e) });
  const px = (v) => parseFloat(v) || 0;

  // Controls a screen reader cannot name.
  for (const e of document.querySelectorAll('button,a[href],input:not([type=hidden]),select,textarea,[role=button],[role=tab]')) {
    if (!live(e) || e.closest('[aria-hidden="true"]')) continue;  // lo oculto a los lectores (el interruptor dibujado dentro de un botón) no necesita nombre
    const named = e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.title || e.textContent.trim() || e.closest('label')
      || (e.id && document.querySelector('label[for="' + e.id + '"]')) || e.placeholder;
    if (!named) add('sin nombre', e, e.tagName.toLowerCase() + (e.type ? ' ' + e.type : ''));
  }
  for (const e of document.querySelectorAll('img')) if (live(e) && !e.hasAttribute('alt')) add('imagen sin alt', e, e.getAttribute('src') || '');

  // Touch area on phones (flags only what is under the AA minimum, so the tool can gate; aim for 44): the box, or the invisible ring a ::after draws around it (presentation.css).
  if (phone) {
    for (const e of document.querySelectorAll('button,a[href],[role=button],[role=tab],summary')) {
      if (!live(e)) continue;
      const r = e.getBoundingClientRect();
      let w = r.width, h = r.height;
      const after = getComputedStyle(e, '::after');
      if (after.content !== 'none' && after.position === 'absolute') { w = Math.max(w, px(after.width)); h = Math.max(h, px(after.height)); }
      if (Math.min(w, h) < 24) add('zona táctil pequeña', e, Math.round(w) + 'x' + Math.round(h) + ' px (mínimo 24, WCAG 2.2 AA; lo ideal en móvil son 44)');
    }
  }

  // CSS order bugs (the same failure three times on 2026-12-13): a Tailwind class that the computed style does not obey.
  for (const e of document.querySelectorAll('.hidden')) {
    if ([...e.classList].some((c) => /^(sm|md|lg|xl|2xl|max-[a-z]+|min-[a-z]+|group-|peer-|\[)/.test(c) || c.includes(':'))) continue;
    const s = getComputedStyle(e);
    if (s.display !== 'none' && !e.closest('[hidden]')) add('clase hidden sin efecto', e, 'display: ' + s.display + ' (otra regla gana a Tailwind: revisa el orden del CSS)');
  }
  for (const e of document.querySelectorAll('[hidden]')) {
    if (getComputedStyle(e).display !== 'none' && !e.closest('dialog:not([open])')) add('atributo hidden sin efecto', e, 'display: ' + getComputedStyle(e).display + ' (una clase de display le gana)');
  }
  for (const e of document.querySelectorAll('[class*="text-["]')) {
    const m = e.className.toString && e.className.toString().match(/(?:^|\s)text-\[(\d+(?:\.\d+)?)px\](?:\s|$)/);
    if (m && vis(e) && !/:text-/.test(e.className.toString()) && Math.abs(px(getComputedStyle(e).fontSize) - +m[1]) > 1.5) add('tamaño de texto ignorado', e, 'pide ' + m[1] + ' px y mide ' + getComputedStyle(e).fontSize);
  }

  // Text contrast (WCAG AA 4.5, 3 for large text); skipped over gradients and images, where it cannot be told from here.
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const lightPage = document.documentElement.classList.contains('light');
  const backdrop = (e) => {
    const layers = [];
    for (let x = e; x; x = x.parentElement) {
      const s = getComputedStyle(x);
      if (s.backgroundImage !== 'none') return null;
      const c = parse(s.backgroundColor);
      if (c && c.a > 0) { layers.push(c); if (c.a >= 0.99) break; }
    }
    let base = lightPage ? { r: 255, g: 255, b: 255 } : { r: 14, g: 15, b: 20 };
    if (layers.length && layers[layers.length - 1].a >= 0.99) base = layers.pop();
    for (let i = layers.length - 1; i >= 0; i--) { const l = layers[i]; base = { r: l.r * l.a + base.r * (1 - l.a), g: l.g * l.a + base.g * (1 - l.a), b: l.b * l.a + base.b * (1 - l.a) }; }
    return base;
  };
  const seen = new Set();
  for (const e of document.querySelectorAll('body *')) {
    if (!live(e) || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 1)) continue;
    const s = getComputedStyle(e);
    const fg = parse(s.color), bg = backdrop(e);
    if (!fg || !bg) continue;
    const mix = { r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a) };
    const a = lum(mix), b = lum(bg);
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const size = px(s.fontSize);
    const large = size >= 24 || (size >= 18.66 && +s.fontWeight >= 700);
    const key = e.textContent.trim().slice(0, 20) + ratio.toFixed(1);
    if (ratio < (large ? 3 : 4.5) && !seen.has(key)) { seen.add(key); add('contraste bajo', e, ratio.toFixed(2) + ':1 a ' + size + ' px'); }
  }
  return out.slice(0, 60);
})()
