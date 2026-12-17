(function () {
  'use strict';

  const LATCH_MS = 400;
  const LINE_PIXELS = 16;
  const FREE_TARGETS = '.cm-editor, .xterm, textarea, input, [data-wheel-free]';
  const LAYERS = 'dialog, [role="dialog"]';
  let latched = null;
  let lastWheelAt = -Infinity;

  function canScroll(element, horizontal, delta) {
    const position = horizontal ? element.scrollLeft : element.scrollTop;
    const range = horizontal
      ? element.scrollWidth - element.clientWidth
      : element.scrollHeight - element.clientHeight;
    const minimum = horizontal && getComputedStyle(element).direction === 'rtl' ? -range : 0;
    const maximum = minimum + range;
    // Scroll extents are rounded to integers, but the offset can be fractional.
    return delta < 0 ? position - minimum > 0.5 : maximum - position > 0.5;
  }

  function pick(target, horizontal, delta) {
    const root = document.scrollingElement;
    for (let element = target; element && element !== root; element = element.parentElement) {
      const style = getComputedStyle(element);
      const overflow = horizontal ? style.overflowX : style.overflowY;
      if ((overflow === 'auto' || overflow === 'scroll') && canScroll(element, horizontal, delta)) {
        return element;
      }
    }
    return root;
  }

  window.addEventListener('wheel', (event) => {
    const target = event.target instanceof Element ? event.target : event.target?.parentElement;
    if (event.ctrlKey || event.metaKey || target?.closest(FREE_TARGETS)) return;

    // Read the mode before the deltas. Shift turns a vertical wheel into a horizontal one.
    const mode = event.deltaMode;
    let { deltaX, deltaY } = event;
    if (event.shiftKey && !deltaX) {
      deltaX = deltaY;
      deltaY = 0;
    }
    const horizontal = event.shiftKey || Math.abs(deltaX) > Math.abs(deltaY);
    const delta = horizontal ? deltaX : deltaY;
    if (!delta) return;

    // A dialog opened over the latched panel takes the wheel at once: the panel behind it must not move.
    const layer = target?.closest(LAYERS);
    if (latched && layer && !layer.contains(latched)) latched = null;

    const now = performance.now();
    const active = latched?.isConnected && now - lastWheelAt < LATCH_MS;
    lastWheelAt = now;
    if (active && !canScroll(latched, horizontal, delta)) {
      latched = null;
      return;
    }

    const next = pick(target, horizontal, delta);
    if (!active || next === latched) {
      latched = next;
      return;
    }
    if (!event.cancelable) return;

    event.preventDefault();
    const scale = mode === 2 ? latched.clientHeight : mode === 1 ? LINE_PIXELS : 1;
    latched.scrollBy({ left: deltaX * scale, top: deltaY * scale, behavior: 'instant' });
  }, { capture: true, passive: false });
})();
