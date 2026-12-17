/* One tooltip for the whole page: replaces the slow native `title` bubble where there is a mouse.
   On a touch screen, holding a button for half a second tells its name. A `data-shortcut` attribute adds a key badge. */
(() => {
  const mouse = matchMedia('(hover: hover) and (pointer: fine)').matches;
  const SHOW_DELAY_MS = 350;
  const bubble = document.createElement('div');
  bubble.id = 'lo-tooltip';
  bubble.setAttribute('role', 'tooltip');
  document.body.appendChild(bubble);
  const TIP_SELECTOR = '[title], [data-tip], button[aria-label], [role="button"][aria-label], a[aria-label], summary[aria-label]';
  let target = null;
  let timer = 0;

  // A button that shows only an icon is named by its aria-label: that name is its tooltip too.
  function iconOnly(el) {
    if (!el.matches('button, [role="button"], a, summary') || !el.hasAttribute('aria-label')) return false;
    // Text that is hidden (a label shown only on the selected tab, a badge) does not name the button.
    const visibleText = (node) => Array.from(node.childNodes).some((child) => {
      if (child.nodeType === Node.TEXT_NODE) return child.textContent.trim() !== '';
      if (child.nodeType !== Node.ELEMENT_NODE || child.matches('.material-symbols-outlined, svg, kbd, [aria-hidden="true"]')) return false;
      if (child.getClientRects().length === 0) return false;
      return visibleText(child);
    });
    return !visibleText(el);
  }

  function adopt(el) {
    if (!el.dataset.tip && !el.hasAttribute('title') && iconOnly(el)) {
      const name = el.getAttribute('aria-label');
      el.dataset.tip = window.LoroI18n?.t ? LoroI18n.t(name) : name;
    }
    // Move the native title into data-tip (and keep the name for screen readers).
    const title = el.getAttribute('title');
    if (title) {
      el.dataset.tip = title;
      if (!el.hasAttribute('aria-label') && !el.textContent.trim()) el.setAttribute('aria-label', title);
      el.removeAttribute('title');
    }
  }

  function place() {
    const box = target.getBoundingClientRect();
    const tip = bubble.getBoundingClientRect();
    const gap = 8;
    let top = box.bottom + gap;
    if (top + tip.height > innerHeight - 4) top = Math.max(4, box.top - tip.height - gap);
    const left = Math.min(Math.max(4, box.left + box.width / 2 - tip.width / 2), innerWidth - tip.width - 4);
    bubble.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
  }

  function show() {
    if (!target || !target.isConnected) return;
    bubble.textContent = target.dataset.tip;
    const shortcut = target.dataset.shortcut || (target.dataset.action && window.LoroActions ? LoroActions.hint(target.dataset.action) : '');
    if (shortcut) {
      const key = document.createElement('kbd');
      key.textContent = shortcut;
      bubble.appendChild(key);
    }
    bubble.dataset.show = '1';
    place();
  }

  function hide() {
    clearTimeout(timer);
    target = null;
    delete bubble.dataset.show;
  }

  if (mouse) document.addEventListener('mouseover', (event) => {
    const el = event.target.closest?.(TIP_SELECTOR);
    if (el === target) return;
    hide();
    if (!el) return;
    adopt(el);
    if (!el.dataset.tip) return;
    target = el;
    timer = setTimeout(show, SHOW_DELAY_MS);
  });
  if (mouse) document.addEventListener('focusin', (event) => {
    const el = event.target.closest?.(TIP_SELECTOR);
    if (!el) return;
    adopt(el);
    if (!el.dataset.tip || !event.target.matches(':focus-visible')) return;
    hide();
    target = el;
    show();
  });
  document.addEventListener('focusout', hide);
  document.addEventListener('mousedown', hide);
  document.addEventListener('scroll', hide, true);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') hide(); });

  if (!mouse) {
    const HOLD_MS = 520;
    const SHOW_FOR_MS = 1800;
    let hold = 0;
    let startX = 0;
    let startY = 0;
    let heldTarget = null;
    document.addEventListener('touchstart', (event) => {
      clearTimeout(hold);
      heldTarget = null;
      const el = event.target.closest?.(TIP_SELECTOR);
      if (!el || event.touches.length !== 1) return;
      adopt(el);
      if (!el.dataset.tip) return;
      startX = event.touches[0].clientX;
      startY = event.touches[0].clientY;
      hold = setTimeout(() => {
        heldTarget = el;
        target = el;
        show();
        setTimeout(hide, SHOW_FOR_MS);
      }, HOLD_MS);
    }, { passive: true });
    const cancel = () => clearTimeout(hold);
    document.addEventListener('touchmove', (event) => {
      const touch = event.touches[0];
      if (touch && Math.hypot(touch.clientX - startX, touch.clientY - startY) > 10) cancel();
    }, { passive: true });
    document.addEventListener('touchend', cancel, { passive: true });
    document.addEventListener('touchcancel', cancel, { passive: true });
    // The press that showed the name must not also act.
    document.addEventListener('click', (event) => {
      if (heldTarget && heldTarget.contains(event.target)) {
        event.preventDefault();
        event.stopPropagation();
      }
      heldTarget = null;
    }, true);
    document.addEventListener('contextmenu', (event) => { if (heldTarget) event.preventDefault(); });
  }
})();
