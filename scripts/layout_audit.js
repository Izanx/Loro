// Layout audit: finds text that touches or crosses the edge of the capsule, card or button that holds it,
// and text that is cut without an ellipsis. Runs in the page; returns a list of findings.
//   {kind, text, detail, where}
(() => {
  const MIN_GAP = 4;          // px between the text and the inside of its box
  const findings = [];
  const seen = new Set();
  const visible = (element) => {
    const rect = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return rect.width > 0 && rect.height > 0 && style.visibility !== 'hidden' && style.display !== 'none' && Number(style.opacity) > 0.05;
  };
  const hasBox = (element) => {
    const style = getComputedStyle(element);
    const border = parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth);
    const background = style.backgroundColor;
    const filled = background !== 'rgba(0, 0, 0, 0)' && background !== 'transparent';
    return border > 0 || filled;
  };
  const describe = (element) => {
    const name = element.id ? `#${element.id}` : '';
    const classes = typeof element.className === 'string' ? element.className.split(/\s+/).filter(Boolean).slice(0, 3).map((c) => `.${c}`).join('') : '';
    return `${element.tagName.toLowerCase()}${name}${classes}`;
  };
  const report = (kind, text, detail, element) => {
    const key = `${kind}|${text}|${describe(element)}`;
    if (seen.has(key)) return;
    seen.add(key);
    findings.push({ kind, text: text.slice(0, 40), detail, where: describe(element) });
  };

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent.replace(/\s+/g, ' ').trim();
    if (text.length < 2 || !/[\p{L}\p{N}]/u.test(text)) continue;
    const parent = node.parentElement;
    if (!parent || parent.closest('script,style,svg,.material-symbols-outlined,[aria-hidden="true"],canvas,pre,code,.xterm,.lo-terminal')) continue;
    if (!visible(parent)) continue;
    let ellipsis = false; // text that ends in «…» on purpose
    for (let up = parent; up && up !== document.body; up = up.parentElement) {
      const look = getComputedStyle(up);
      if (look.textOverflow === 'ellipsis' || look.webkitLineClamp !== 'none' && look.webkitLineClamp) { ellipsis = true; break; }
    }
    if (ellipsis) continue;
    let scrolls = false; // a row that scrolls sideways shows part of its text by design
    for (let up = parent; up && up !== document.body; up = up.parentElement) {
      if (['auto', 'scroll'].includes(getComputedStyle(up).overflowX) && up.scrollWidth > up.clientWidth + 1) { scrolls = true; break; }
    }
    if (scrolls) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
    if (!rects.length) continue;
    const text_ = {
      left: Math.min(...rects.map((r) => r.left)), right: Math.max(...rects.map((r) => r.right)),
      top: Math.min(...rects.map((r) => r.top)), bottom: Math.max(...rects.map((r) => r.bottom)),
    };
    if (text_.right < 0 || text_.left > innerWidth || text_.bottom < 0 || text_.top > innerHeight) continue; // not on screen

    let box = parent;
    while (box && box !== document.body && !hasBox(box)) box = box.parentElement;
    if (!box || box === document.body || box === document.documentElement) continue;
    const boxRect = box.getBoundingClientRect();
    if (boxRect.width > innerWidth * 0.9 && boxRect.height > innerHeight * 0.5) continue; // the page itself or a big panel
    const style = getComputedStyle(box);
    const inner = {
      left: boxRect.left + parseFloat(style.borderLeftWidth), right: boxRect.right - parseFloat(style.borderRightWidth),
      top: boxRect.top + parseFloat(style.borderTopWidth), bottom: boxRect.bottom - parseFloat(style.borderBottomWidth),
    };
    // A scroll area shows only part of its text: that is not a defect.
    const scroller = parent.closest('[class*="overflow"], .scrollable, .visible-scroll');
    const clipped = (edge, limit) => scroller && scroller !== box && !scroller.contains(box) ? false : edge === limit;
    void clipped;
    const gaps = { left: text_.left - inner.left, right: inner.right - text_.right, top: text_.top - inner.top, bottom: inner.bottom - text_.bottom };
    const outside = gaps.left < -1 || gaps.right < -1;
    const tight = !outside && (gaps.left < MIN_GAP || gaps.right < MIN_GAP) && boxRect.width < 480;
    if (outside) report('text-outside', text, `crosses the box by ${Math.round(-Math.min(gaps.left, gaps.right))}px`, box);
    else if (tight) report('text-on-edge', text, `${Math.round(Math.min(gaps.left, gaps.right))}px from the edge`, box);
  }

  // Text cut by its own box with nothing to say it continues.
  for (const element of document.querySelectorAll('body *')) {
    if (!visible(element) || element.closest('svg,script,style,pre,code,.xterm,.lo-terminal,.sr-only,[aria-hidden="true"]')) continue;
    const style = getComputedStyle(element);
    if (!['hidden', 'clip'].includes(style.overflowX)) continue;
    if (style.textOverflow === 'ellipsis' || style.display === 'inline') continue;
    if (element.scrollWidth > element.clientWidth + 2 && element.textContent.trim().length > 1 && !element.querySelector('img,canvas,iframe')) {
      const rect = element.getBoundingClientRect();
      if (rect.right > 0 && rect.left < innerWidth) report('text-cut', element.textContent.replace(/\s+/g, ' ').trim(), `${element.scrollWidth - element.clientWidth}px hidden`, element);
    }
  }

  const overflow = document.documentElement.scrollWidth - innerWidth;
  if (overflow > 1) findings.push({ kind: 'page-overflow', text: '', detail: `${overflow}px wider than the screen`, where: 'document' });
  return findings;
})()
