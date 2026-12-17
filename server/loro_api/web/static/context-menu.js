// One floating menu for the whole page (ESC-18). The three-dot buttons and the right click open the same
// menu, so nothing lives only behind the mouse. Items: { icon, label, run, danger?, divider?, hint? }.
window.LoroMenu = (() => {
  let current = null;
  // On touch screens the menu is a bottom sheet (MOV-03): thumb reach, big targets, nothing under the finger.
  const touchScreen = () => matchMedia('(hover: none) and (pointer: coarse)').matches;
  let lastContextMenu = 0;
  const escapeHtml = (text) => window.LoroSafe.esc(text); // WEB-17: one escaper for every page

  function close() {
    if (!current) return;
    current.menu.remove();
    current.backdrop?.remove();
    document.removeEventListener('pointerdown', current.outside, true);
    document.removeEventListener('keydown', current.onKey, true);
    window.removeEventListener('resize', close);
    const { onClose } = current;
    current = null;
    if (onClose) onClose();
  }

  /** `anchor` (an element) or `point` ({x, y}); `key` closes the menu on a second open from the same place. */
  function open({ anchor = null, point = null, items = [], key = '', label = '' }) {
    const reopened = current && key && current.id === key;
    close();
    const shown = items.filter(Boolean);
    if (reopened || !shown.length) return null;
    const menu = document.createElement('ul');
    menu.setAttribute('role', 'menu');
    if (label) menu.setAttribute('aria-label', label);
    const sheet = touchScreen();
    menu.className = sheet
      ? 'menu fixed inset-x-0 bottom-0 z-[70] max-h-[75dvh] flex-nowrap overflow-y-auto rounded-t-box border border-base-300 bg-base-200 pb-[calc(.6rem+env(safe-area-inset-bottom))] shadow-xl'
      : 'menu fixed left-0 top-0 z-[70] min-w-[11.5rem] flex-nowrap rounded-box border border-base-300 bg-base-200 p-1 shadow-xl';
    let backdrop = null;
    if (sheet) {
      backdrop = document.createElement('div');
      backdrop.className = 'fixed inset-0 z-[69] bg-black/45';
      document.body.appendChild(backdrop);
    }
    menu.innerHTML = shown.map((item, index) => `${item.divider ? '<li role="separator"><div class="divider my-0 h-2"></div></li>' : ''}
      <li role="none"><button type="button" role="menuitem" data-index="${index}" class="${item.danger ? 'text-error' : ''}">
        <span class="material-symbols-outlined text-[18px]" aria-hidden="true">${escapeHtml(item.icon || '')}</span><span>${escapeHtml(item.label)}</span>${item.hint ? `<kbd class="kbd kbd-sm ml-auto">${escapeHtml(item.hint)}</kbd>` : ''}
      </button></li>`).join('');
    document.body.appendChild(menu);
    const width = menu.offsetWidth;
    const height = menu.offsetHeight;
    let left;
    let top;
    if (sheet) {
      left = 0;
      top = 0;
    } else if (anchor) {
      const box = anchor.getBoundingClientRect();
      left = Math.min(Math.max(8, box.left), innerWidth - width - 8);
      top = box.bottom + height + 8 > innerHeight ? Math.max(8, box.top - height - 4) : box.bottom + 4;
    } else {
      left = Math.min(Math.max(8, point?.x || 0), innerWidth - width - 8);
      top = Math.min(Math.max(8, point?.y || 0), innerHeight - height - 8);
    }
    if (!sheet) menu.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
    menu.addEventListener('click', (event) => {
      const button = event.target.closest('[data-index]');
      if (!button) return;
      const item = shown[Number(button.dataset.index)];
      close();
      item.run?.();
    });
    menu.addEventListener('keydown', (event) => {
      const buttons = [...menu.querySelectorAll('button')];
      const at = buttons.indexOf(document.activeElement);
      if (event.key === 'ArrowDown') { event.preventDefault(); buttons[(at + 1) % buttons.length].focus(); }
      else if (event.key === 'ArrowUp') { event.preventDefault(); buttons[(at - 1 + buttons.length) % buttons.length].focus(); }
    });
    const onKey = (event) => { if (event.key === 'Escape') close(); };
    current = {
      menu, backdrop, id: key, onKey,
      outside: (event) => { if (!menu.contains(event.target)) { close(); if (sheet) event.stopPropagation(); } },
      onClose: anchor?.focus ? () => { if (anchor.isConnected) anchor.focus({ preventScroll: true }); } : null,
    };
    document.addEventListener('pointerdown', current.outside, true);
    document.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', close);
    menu.querySelector('button')?.focus();
    return menu;
  }

  /** Right click, the menu key and a long press on `selector` inside `root`: `build(element, event)` returns the items. */
  function bindContext(root, selector, build) {
    const skip = (event) => event.target.closest('input, textarea, a[href], [contenteditable="true"], .cm-editor');
    root.addEventListener('contextmenu', (event) => {
      lastContextMenu = Date.now();
      if (skip(event)) return;
      const element = event.target.closest(selector);
      if (!element) return;
      const items = build(element, event);
      if (!items || !items.some(Boolean)) return;
      event.preventDefault();
      open({ point: { x: event.clientX, y: event.clientY }, items });
    });
    // Android Chrome sends «contextmenu» on a long press by itself; iOS Safari does not, so it is made here.
    let press = null;
    const cancel = () => { if (press) { clearTimeout(press.timer); press = null; } };
    root.addEventListener('pointerdown', (event) => {
      cancel();
      if (event.pointerType !== 'touch' || skip(event)) return;
      const element = event.target.closest(selector);
      if (!element) return;
      press = {
        x: event.clientX, y: event.clientY,
        timer: setTimeout(() => {
          press = null;
          if (Date.now() - lastContextMenu < 1500) return;
          const items = build(element, event);
          if (!items || !items.some(Boolean)) return;
          if (navigator.vibrate) navigator.vibrate(12);
          open({ point: { x: event.clientX, y: event.clientY }, items });
        }, 600),
      };
    }, { passive: true });
    root.addEventListener('pointermove', (event) => {
      if (press && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) cancel();
    }, { passive: true });
    for (const name of ['pointerup', 'pointercancel', 'scroll']) root.addEventListener(name, cancel, { passive: true, capture: true });
  }

  return { open, close, bindContext, isOpen: () => Boolean(current) };
})();
