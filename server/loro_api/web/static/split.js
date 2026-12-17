// A draggable (and keyboard-operable) divider in a grid. By default it sizes the first column; with edge 'end' it
// sizes the column given by `target` from the right edge. The width is remembered.
window.LoroSplit = (() => {
  const keyOf = (name) => `loro_split_${name}`;

  function attach(container, { name, label, min = 180, minRest = 280, edge = 'start', target = null }) {
    if (!container || container.querySelector(`:scope > .lo-splitter[data-split="${name}"]`)) return;
    const handle = document.createElement('div');
    handle.className = 'lo-splitter';
    handle.dataset.split = name;
    handle.dataset.edge = edge;
    handle.setAttribute('role', 'separator');
    handle.setAttribute('aria-orientation', 'vertical');
    handle.setAttribute('aria-label', label);
    handle.tabIndex = 0;
    container.append(handle);

    const first = () => (target ? container.querySelector(`:scope > ${target}`) : null) || container.firstElementChild;
    const grow = edge === 'end' ? -1 : 1;
    const limit = (width) => Math.round(Math.max(min, Math.min(container.clientWidth - (typeof minRest === 'function' ? minRest() : minRest), width)));
    const set = (width, save) => {
      const value = limit(width);
      container.style.setProperty(`--split-${name}`, `${value}px`);
      handle.setAttribute('aria-valuenow', value);
      if (save) { try { localStorage.setItem(keyOf(name), String(value)); } catch (_) {} }
    };
    let saved = NaN;
    try { saved = parseInt(localStorage.getItem(keyOf(name)), 10); } catch (_) {}
    if (saved >= min) container.style.setProperty(`--split-${name}`, `${saved}px`);

    handle.addEventListener('pointerdown', (event) => {
      event.preventDefault();
      handle.setPointerCapture(event.pointerId);
      handle.dataset.dragging = 'true';
      const box = container.getBoundingClientRect();
      const move = (e) => set(edge === 'end' ? box.right - e.clientX : e.clientX - box.left, false);
      const stop = () => {
        handle.removeEventListener('pointermove', move);
        handle.removeEventListener('pointerup', stop);
        handle.removeEventListener('pointercancel', stop);
        delete handle.dataset.dragging;
        set(first().offsetWidth, true);
      };
      handle.addEventListener('pointermove', move);
      handle.addEventListener('pointerup', stop);
      handle.addEventListener('pointercancel', stop);
    });
    handle.addEventListener('keydown', (event) => {
      const step = event.shiftKey ? 64 : 16;
      if (event.key === 'ArrowLeft') set(first().offsetWidth - step * grow, true);
      else if (event.key === 'ArrowRight') set(first().offsetWidth + step * grow, true);
      else if (event.key === 'Home') set(min, true);
      else return;
      event.preventDefault();
    });
    handle.addEventListener('dblclick', () => {
      container.style.removeProperty(`--split-${name}`);
      try { localStorage.removeItem(keyOf(name)); } catch (_) {}
    });
  }

  return { attach };
})();
