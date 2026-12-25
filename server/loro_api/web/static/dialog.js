/* Accessible, theme-aware replacements for window.prompt / window.confirm / window.alert. */
window.LoroDialog = (() => {
  let nextId = 0;
  const escapeHtml = (s) => window.LoroSafe.esc(s); // WEB-17: safe.js loads on every page that has dialogs

  // daisyUI modal: <dialog class="modal"><div class="modal-box">…</div></dialog>. The width variants are
  // layout only; the box keeps daisyUI's shape. Literal classes so Tailwind does not purge them.
  const BOX_WIDTH = {
    wide: 'w-11/12 max-w-4xl',
    full: 'w-[96vw] max-w-[96vw]',
    preview: 'w-11/12 max-w-6xl h-[85dvh] flex flex-col',
  };

  /* Enter in a one-line field would press the first submit button, which is Cancel: it accepts instead. */
  function enterAccepts(dialog) {
    dialog.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' || event.isComposing || event.defaultPrevented) return;
      const field = event.target;
      if (field.tagName !== 'INPUT' || !field.form || field.form.method !== 'dialog') return;
      const accept = field.form.querySelector('button[value="ok"]');
      if (!accept) return;
      event.preventDefault();
      if (!accept.disabled) field.form.requestSubmit(accept);
    });
  }

  /* A click outside closes a dialog, but never one where something was already written. */
  function keepWhenEdited(dialog, form) {
    const edited = () => dialog.setAttribute('closedby', 'closerequest');
    form.addEventListener('input', edited, { once: true });
  }

  /** A modal dialog. Put the content in `box` (the modal-box); `dialog` is what opens and closes. */
  function create(title, variant = '') {
    const dialog = document.createElement('dialog');
    dialog.className = 'modal';
    dialog.setAttribute('closedby', 'any');
    enterAccepts(dialog);
    const box = document.createElement('div');
    box.className = `modal-box ${BOX_WIDTH[variant] || ''}`;
    dialog.append(box);
    const heading = document.createElement('h2');
    heading.className = 'text-lg font-bold break-words';
    heading.id = `lo-dialog-title-${++nextId}`;
    heading.textContent = title;
    dialog.setAttribute('aria-labelledby', heading.id);
    return { dialog, heading, box };
  }

  function open(title, build) {
    return new Promise((resolve) => {
      const { dialog, heading, box } = create(title);
      const form = document.createElement('form');
      form.method = 'dialog';
      form.append(heading);
      build(form);
      keepWhenEdited(dialog, form);
      box.append(form);
      document.body.append(dialog);
      dialog.addEventListener('close', () => { const value = dialog.returnValue; dialog.remove(); resolve(value); }, { once: true });
      dialog.showModal();
    });
  }

  const buttons = (ok, danger, focusCancel = false, cancel = LoroI18n.t('Cancel')) => `<div class="modal-action gap-2">
    <button value="" class="btn btn-sm" ${focusCancel ? 'autofocus' : ''}>${escapeHtml(cancel)}</button>
    <button value="ok" class="btn btn-sm ${danger ? 'btn-error' : 'btn-primary'}">${escapeHtml(ok)}</button></div>`;

  async function ask({ title, label = '', value = '', placeholder = '', ok = LoroI18n.t('OK'), allowEmpty = false }) {
    let field;
    const result = await open(title, (form) => {
      form.insertAdjacentHTML('beforeend', `<label class="form-control mt-4 w-full"><span class="label-text mb-1">${escapeHtml(label || title)}</span>
        <input name="v" value="${escapeHtml(value)}" placeholder="${escapeHtml(placeholder)}" autocomplete="off" autofocus
          class="input input-bordered input-sm w-full font-code"></label>${buttons(ok)}`);
      field = form.querySelector('input');
      setTimeout(() => field.select(), 0);  // typing replaces the proposed value instead of mixing with it
    });
    if (result !== 'ok') return null;
    return allowEmpty ? field.value : field.value.trim() || null;
  }

  /** Several fields at once (`text`, `textarea`, `checkbox` or `select`): an object with their values, or null.
   *  A field with `showIf(values)` appears only while it returns true, with what is chosen in the other fields.
   *  `save(values)` runs with the dialog still open: what it throws is shown there, and nothing written is lost. */
  async function form({ title, fields, ok = LoroI18n.t('Save'), save = null }) {
    let element;
    const input = 'input input-bordered input-sm w-full';
    const area = 'textarea textarea-bordered w-full resize-y';
    const pick = 'select select-bordered select-sm w-full';
    const valuesOf = (node) => Object.fromEntries(fields.filter((f) => f.type !== 'note').map((f) => {
      const control = node.querySelector(`[name="${f.name}"]`);
      if (f.type === 'tiles') return [f.name, node.querySelector(`[name="${f.name}"]:checked`)?.value || ''];
      return [f.name, control ? (f.type === 'checkbox' ? control.checked : control.value) : ''];
    }));
    const applyShowIf = (node) => {
      const now = valuesOf(node);
      fields.filter((f) => f.showIf).forEach((f) => {
        const holder = node.querySelector(`[data-field="${f.name}"]`);
        if (holder) holder.style.display = f.showIf(now) ? '' : 'none';
      });
    };
    const result = await open(title, (node) => {
      element = node;
      node.addEventListener('change', (event) => {
        const field = fields.find((f) => f.name === event.target.name);
        if (field && field.onChange) field.onChange(event.target.value, node);
        applyShowIf(node);
      });
      node.insertAdjacentHTML('beforeend', fields.map((f) => {
        const name = escapeHtml(f.name);
        if (f.type === 'note') return `<p data-field="${name}" class="lo-modal__help mt-2 text-sm text-on-surface-variant break-words whitespace-pre-line">${escapeHtml(f.label)}</p>`;
        if (f.type === 'tiles') {  // one choice among pictures: options are [value, html, label]
          return `<fieldset data-field="${name}" class="mt-4"><legend class="label-text mb-1">${escapeHtml(f.label)}</legend>
            <div class="flex flex-wrap gap-1.5">${f.options.map(([value, html, label]) => `<label title="${escapeHtml(label)}" class="lo-tile cursor-pointer rounded-xl p-1">
              <input type="radio" name="${name}" value="${escapeHtml(value)}" ${value === f.value ? 'checked' : ''} class="sr-only" aria-label="${escapeHtml(label)}">${html}</label>`).join('')}</div></fieldset>`;
        }
        if (f.type === 'checkbox') {
          return `<label data-field="${name}" class="label mt-4 cursor-pointer justify-start gap-2">
            <input type="checkbox" name="${name}" ${f.checked ? 'checked' : ''} class="checkbox checkbox-sm"><span class="label-text">${escapeHtml(f.label)}</span></label>`;
        }
        const control = f.type === 'textarea'
          ? `<textarea name="${name}" rows="6" placeholder="${escapeHtml(f.placeholder || '')}" class="${area}">${escapeHtml(f.value || '')}</textarea>`
          : f.type === 'select'
            ? `<select name="${name}" class="${pick}">${f.options.map(([value, label]) => `<option value="${escapeHtml(value)}" ${value === f.value ? 'selected' : ''}>${escapeHtml(label)}</option>`).join('')}</select>`
            : `<input name="${name}" type="${escapeHtml(f.inputType || 'text')}" value="${escapeHtml(f.value || '')}" placeholder="${escapeHtml(f.placeholder || '')}" autocomplete="off" class="${input}">`;
        return `<label data-field="${name}" class="form-control mt-4 w-full"><span class="label-text mb-1">${escapeHtml(f.label)}</span>${control}</label>`;
      }).join('') + `<p data-form-error role="alert" class="mt-3 hidden text-sm text-error break-words"></p>` + buttons(ok));
      applyShowIf(node);
      if (save) saveBeforeClosing(node, () => save(collect(node)));
    });
    if (result !== 'ok') return null;
    return collect(element);

    function collect(node) {
      return { ...Object.fromEntries(fields.filter((f) => f.type === 'note').map((f) => [f.name, null])), ...valuesOf(node) };
    }
  }

  function saveBeforeClosing(node, save) {
    let saved = false;
    node.addEventListener('submit', async (event) => {
      if (saved || event.submitter?.value !== 'ok') return;
      event.preventDefault();
      const accept = event.submitter;
      const problem = node.querySelector('[data-form-error]');
      accept.disabled = true;
      problem.classList.add('hidden');
      try {
        await save();
        saved = true;
      } catch (err) {
        problem.textContent = readable(err.message);
        problem.classList.remove('hidden');
        problem.scrollIntoView({ block: 'nearest' });
      }
      accept.disabled = false;
      if (saved && node.isConnected) node.requestSubmit(accept);
    });
  }

  async function confirm({ title, message = '', ok = LoroI18n.t('OK'), danger = false, cancel = LoroI18n.t('Cancel') }) {
    const result = await open(title, (form) => {
      form.insertAdjacentHTML('beforeend', `${message ? `<p class="lo-modal__help mt-2 text-sm text-on-surface-variant break-words whitespace-pre-line">${escapeHtml(message)}</p>` : ''}${buttons(ok, danger, true, cancel)}`);
    });
    return result === 'ok';
  }

  /** Several answers, none of them "cancel": closing the dialog returns null. */
  async function choose({ title, message = '', options }) {
    const result = await open(title, (form) => {
      form.insertAdjacentHTML('beforeend', `${message ? `<p class="lo-modal__help mt-2 text-sm text-on-surface-variant break-words whitespace-pre-line">${escapeHtml(message)}</p>` : ''}
        <div class="modal-action gap-2"><button value="" class="btn btn-sm" autofocus>${LoroI18n.t('Cancel')}</button>${options.map((o) =>
          `<button value="${escapeHtml(o.value)}" class="btn btn-sm${o.primary ? ' btn-primary' : ''}">${escapeHtml(o.label)}</button>`).join('')}</div>`);
    });
    return result || null;
  }

  /** The one place where a technical failure becomes what the user reads (N9). */
  function readable(text) {
    const raw = String(text || '');
    const unreachable = /(TypeError: )?(Failed to fetch|NetworkError when attempting to fetch resource\.?|Load failed)/i;
    if (unreachable.test(raw)) {
      return raw.replace(unreachable, LoroI18n.t('The server does not answer: check that Loro is open on the computer and that you share the network or Tailscale.'));
    }
    return raw.replace(/\bError 5\d\d\b/, LoroI18n.t('The server had a problem. Try again, and if it goes on look at its log.'));
  }

  async function alert({ title, message = '', ok = LoroI18n.t('Got it') }) {
    title = readable(title);
    message = readable(message);
    await open(title, (form) => {
      form.insertAdjacentHTML('beforeend', `${message ? `<p class="lo-modal__help mt-2 text-sm text-on-surface-variant break-words whitespace-pre-line">${escapeHtml(message)}</p>` : ''}
        <div class="modal-action"><button value="ok" class="btn btn-sm btn-primary">${escapeHtml(ok)}</button></div>`);
    });
  }

  /* House styles of chat.html panels (folder picker, diffs, artifacts). New UI must reuse these:
     the global `dialog:modal` rule makes a <dialog> itself transparent, so the visible card is
     always an inner <section>. */
  const ui = {
    section: 'modal-box p-0 flex flex-col overflow-hidden',
    header: 'px-5 py-3.5 border-b border-outline-variant flex items-center justify-between gap-3 shrink-0',
    title: 'font-title text-lg font-bold truncate',
    close: 'btn btn-sm btn-square btn-ghost shrink-0',
    body: 'p-5 overflow-y-auto scrollable flex-1 min-h-0 flex flex-col gap-4',
    footer: 'px-5 py-3 border-t border-outline-variant flex flex-wrap items-center justify-end gap-2 bg-surface-container/40 shrink-0',
    primary: 'btn btn-sm btn-primary',
    secondary: 'btn btn-sm',
    danger: 'btn btn-sm btn-error',
    label: 'label-text',
    input: 'input input-bordered input-sm w-full',
    select: 'select select-bordered select-sm w-full',
    area: 'textarea textarea-bordered w-full',
    areaCode: 'textarea textarea-bordered w-full font-code',
    code: 'input input-bordered input-sm w-full font-code',
    card: 'rounded-box bg-base-200 border border-base-300 p-3',
    segments: 'tabs tabs-boxed grid gap-1',
    segment: (on) => `tab h-auto min-h-8 min-w-0 whitespace-normal px-1 text-xs ${on ? 'tab-active' : ''}`,
    option: (on) => `btn h-auto min-h-0 flex-col flex-nowrap items-start gap-1 py-3 text-left font-normal normal-case ${on ? 'btn-secondary' : ''}`,
    note: (tone) => (tone === 'error' || tone === 'warning' ? `alert text-sm alert-${tone}` : 'lo-explain'),
    // Design rule of the tools panel: every action button carries an icon before its word, and a section opens with
    // its title on the left and its main action on the right, on one line; the explanation goes under them.
    icon: (name, size = 18) => `<span class="material-symbols-outlined text-[${size}px]" aria-hidden="true">${name}</span>`,
    button: (cls, icon, label, attrs = '') =>
      `<button type="button" ${attrs} class="${cls} gap-1.5">${ui.icon(icon)}<span>${escapeHtml(label)}</span></button>`,
    sectionHead: (title, icon, action = '') => `<div class="flex items-center justify-between gap-2">
      <h3 class="flex min-w-0 items-center gap-1.5 font-semibold text-on-surface">${icon ? `<span class="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">${icon}</span>` : ''}<span class="min-w-0 break-words">${escapeHtml(title)}</span></h3>
      ${action ? `<div class="flex shrink-0 items-center gap-1">${action}</div>` : ''}</div>`,
  };


  // A page area that stands in for the dialog: what a module draws with panel() goes there (tools panel tabs).
  let dockTarget = null;
  function dockView(host, onClose = null) {
    host.innerHTML = '';
    const view = document.createElement('div');
    view.className = 'flex min-h-0 flex-1 flex-col';
    view.open = true;
    view.showModal = () => {};
    view.close = () => { view.dispatchEvent(new Event('close')); if (onClose) onClose(); };
    host.append(view);
    return view;
  }
  /** The next panel() call draws into `host`; `onClose` runs when the module closes it (a save, for instance). */
  function dock(host, onClose = null) {
    dockTarget = { host, onClose };
    setTimeout(() => { dockTarget = null; }, 2000);
  }

  /** Panel in the house style; returns its parts. Closing removes it. */
  function panel({ title, icon = '', width = 640, subtitle = '' }) {
    if (dockTarget) {
      const { host, onClose } = dockTarget;
      dockTarget = null;
      const view = dockView(host, onClose);
      view.innerHTML = `<div data-subtitle class="px-3 pt-2 font-body text-[12px] text-on-surface-variant ${subtitle ? '' : 'hidden'}">${escapeHtml(subtitle)}</div>
        <div data-body class="flex-1 min-h-0 overflow-y-auto visible-scroll p-3 flex flex-col gap-3"></div>
        <footer data-footer class="${ui.footer} hidden"></footer>`;
      const footer = view.querySelector('[data-footer]');
      return {
        dialog: view,
        body: view.querySelector('[data-body]'),
        footer,
        setTitle: () => {},
        setSubtitle: (text) => {
          const el = view.querySelector('[data-subtitle]');
          el.textContent = text || '';
          el.classList.toggle('hidden', !text);
        },
        setFooter: (html) => { footer.innerHTML = html; footer.classList.toggle('hidden', !html); },
      };
    }
    const dialog = document.createElement('dialog');
    dialog.className = 'modal';
    const headingId = `lo-panel-${++nextId}`;
    dialog.setAttribute('aria-labelledby', headingId);
    dialog.setAttribute('closedby', 'any');
        dialog.innerHTML = `<section class="${ui.section} w-11/12" style="max-width:${Number(width)}px;max-height:min(85dvh,calc(var(--lo-viewport-height,100dvh) - 2rem))">
      <header class="${ui.header}">
        <div class="flex items-center gap-2 min-w-0">
          ${icon === 'orchestrator' ? '<span class="lo-orch-icon text-[20px] text-primary" aria-hidden="true"></span>' : icon ? `<span class="material-symbols-outlined text-[20px] text-primary shrink-0" aria-hidden="true">${escapeHtml(icon)}</span>` : ''}
          <div class="min-w-0"><h1 id="${headingId}" class="${ui.title}">${escapeHtml(title)}</h1>
            <p data-subtitle class="lo-dialog-subtitle font-body text-[12px] text-on-surface-variant ${subtitle ? '' : 'hidden'}">${escapeHtml(subtitle)}</p></div>
        </div>
        <button type="button" data-close aria-label="Close" class="${ui.close}"><span class="material-symbols-outlined text-[18px]" aria-hidden="true">close</span></button>
      </header>
      <div data-body class="${ui.body}"></div>
      <footer data-footer class="${ui.footer} hidden"></footer>
    </section>`;
    document.body.append(dialog);
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();  // light dismiss for browsers without closedby
      if (event.target.closest('[data-close]')) dialog.close();
    });
    dialog.showModal();
    const footer = dialog.querySelector('[data-footer]');
    return {
      dialog,
      body: dialog.querySelector('[data-body]'),
      footer,
      setTitle: (text) => { dialog.querySelector('h1').textContent = text; },
      setSubtitle: (text) => {
        const el = dialog.querySelector('[data-subtitle]');
        el.textContent = text || '';
        el.classList.toggle('hidden', !text);
      },
      setFooter: (html) => { footer.innerHTML = html; footer.classList.toggle('hidden', !html); },
    };
  }

  return { ask, form, confirm, choose, alert, create, panel, ui, readable, dock, dockView };
})();

window.LoroToast = (() => {
  const MAX_HISTORY = 30;
  const MAX_VISIBLE = 3;
  const history = [];
  let nextId = 1;
  let listener = null;

  function cleanText(raw) {
    return String(raw || '').replace(/`+/g, '').replace(/\*\*([^*]+)\*\*/g, '$1').replace(/\s+/g, ' ').trim();
  }

  function esc(s) {
    return window.LoroSafe.esc(s);
  }

  function notifyChange() {
    if (typeof listener === 'function') listener(unreadCount());
  }

  function record({ message, icon = 'notifications', action = null, read = false }) {
    const clean = cleanText(message);
    if (!clean) return null;
    const item = {
      id: nextId++,
      message: clean,
      icon: icon || 'notifications',
      action: action && typeof action.run === 'function' ? { label: String(action.label || LoroI18n.t('Open')), run: action.run } : null,
      time: new Date().toLocaleTimeString((window.LoroI18n?.locale() || 'es-ES'), { hour: '2-digit', minute: '2-digit' }),
      read: Boolean(read),
    };
    history.unshift(item);
    if (history.length > MAX_HISTORY) history.length = MAX_HISTORY;
    notifyChange();
    return item;
  }

  function stackEl() {
    let el = document.getElementById('lo-toast-stack');
    if (!el) {
      el = document.createElement('div');
      el.id = 'lo-toast-stack';
      el.className = 'toast toast-end toast-top top-14 z-50 w-[min(360px,calc(100vw-2rem))] p-0 pointer-events-none';
      document.body.append(el);
    }
    return el;
  }

  // `secondary`: a second, quieter action on screen only. Returns a handle to take the toast away (duration 0 stays).
  function show({ message, icon = 'notifications', action = null, secondary = null, duration = 9000 }) {
    if (window.LoroDialog) message = window.LoroDialog.readable(message);
    const item = record({ message, icon, action, read: false });
    if (!item) return { dismiss: () => {} };
    const stack = stackEl();
    while (stack.children.length >= MAX_VISIBLE) {
      stack.firstElementChild?.remove();
    }
    const toast = document.createElement('div');
    toast.setAttribute('role', 'status');
    toast.className = 'alert pointer-events-auto items-start gap-2.5 whitespace-normal text-sm shadow-lg';
    const actionBtn = item.action ? `<button type="button" class="btn btn-sm btn-ghost shrink-0 text-primary" data-act>${esc(item.action.label)}</button>` : '';
    const hasSecond = Boolean(secondary && typeof secondary.run === 'function');
    // With two actions, or one beside a long message, they go under the text: the whole message is read
    // (a quota notice beside its button was cut before its reset time).
    const below = hasSecond || (item.action && item.message.length > 40);
    const secondBtn = hasSecond ? `<button type="button" class="btn btn-sm btn-ghost shrink-0" data-act2>${esc(secondary.label)}</button>` : '';
    const body = below
      ? `<span class="min-w-0 flex-1 flex flex-col gap-1"><span class="leading-snug">${esc(item.message)}</span>
          <span class="flex flex-wrap items-center gap-x-4 gap-y-1">${actionBtn}${secondBtn}</span></span>`
      : `<span class="min-w-0 flex-1 line-clamp-2 leading-snug">${esc(item.message)}</span>${actionBtn}`;
    toast.innerHTML = `<span class="material-symbols-outlined text-[18px] text-primary shrink-0 mt-0.5" aria-hidden="true">${esc(item.icon)}</span>
      ${body}
      <button type="button" class="btn btn-sm btn-square btn-ghost shrink-0" aria-label="Close" data-dismiss><span class="material-symbols-outlined text-[17px]" aria-hidden="true">close</span></button>`;
    stack.append(toast);
    const remove = () => { toast.remove(); if (!stack.children.length) stack.remove(); };
    toast.querySelector('[data-dismiss]').onclick = () => { item.read = true; notifyChange(); remove(); };
    if (item.action) {
      toast.querySelector('[data-act]').onclick = () => { item.read = true; notifyChange(); remove(); item.action.run(); };
    }
    const second = toast.querySelector('[data-act2]');
    if (second) second.onclick = () => { item.read = true; notifyChange(); remove(); secondary.run(); };
    if (duration > 0) setTimeout(remove, duration);
    return { dismiss: () => { item.read = true; notifyChange(); remove(); } };
  }

  function unreadCount() {
    return history.filter((h) => !h.read).length;
  }

  function markAllRead() {
    let changed = false;
    history.forEach((h) => { if (!h.read) { h.read = true; changed = true; } });
    if (changed) notifyChange();
  }

  function clear() {
    history.length = 0;
    notifyChange();
  }

  // WEB84-06: the notices that went by, with their action while it still makes sense.
  function openHistory() {
    const view = window.LoroDialog.panel({ title: LoroI18n.t('Notices'), icon: 'notifications', width: 520 });
    const paint = () => {
      view.body.innerHTML = history.length
        ? history.map((item, index) => `<div class="flex items-start gap-2.5 p-2.5 rounded-xl bg-surface-container border border-outline-variant">
            <span class="material-symbols-outlined text-[18px] text-primary shrink-0 mt-0.5" aria-hidden="true">${esc(item.icon)}</span>
            <span class="min-w-0 flex-1 text-sm leading-snug">${esc(item.message)}<span class="block text-[11px] text-on-surface-variant mt-0.5">${esc(item.time)}</span></span>
            ${item.action ? `<button type="button" class="btn btn-sm btn-ghost shrink-0 text-primary" data-run="${index}">${esc(item.action.label)}</button>` : ''}
          </div>`).join('')
        : `<p class="text-sm text-on-surface-variant p-2">${esc(LoroI18n.t('No notices yet.'))}</p>`;
      view.setFooter(history.length ? `<button type="button" class="btn btn-sm btn-ghost" data-clear>${esc(LoroI18n.t('Clear'))}</button>` : '');
    };
    paint();
    markAllRead();
    view.body.addEventListener('click', (event) => {
      const run = event.target.closest('[data-run]');
      if (run) { view.dialog.close?.(); history[Number(run.dataset.run)]?.action?.run(); }
    });
    view.footer.addEventListener('click', (event) => {
      if (event.target.closest('[data-clear]')) { clear(); paint(); }
    });
  }

  function syncBell(count) {
    const badge = document.getElementById('bell-badge');
    if (!badge) return;
    badge.textContent = count > 9 ? '9+' : String(count);
    badge.classList.toggle('hidden', count === 0);
  }

  return {
    show,
    record,
    openHistory,
    syncBell,
    list: () => history.slice(),
    unreadCount,
    markAllRead,
    clear,
    onChange: (fn) => { listener = fn; },
  };
})();

// The bell's badge follows the unread notices (the page has the button; other pages do not).
(() => {
  const wire = () => window.LoroToast.onChange(window.LoroToast.syncBell);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire); else wire();
})();

/** SEG-02: changing settings takes the owner's session. The tray opens the page with a one-time ticket. */
window.LoroOwner = (() => {
  const exchange = (token) => fetch('/auth/session', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }),
  }).then((r) => r.ok).catch(() => false);
  const load = () => fetch('/api/setup/state', { cache: 'no-store' }).then((r) => r.json());

  let signedIn;
  const ready = new Promise((resolve) => { signedIn = resolve; });

  async function signIn() {
    try { await enter(); } finally { signedIn(); }
  }

  async function enter() {
    const ticket = new URLSearchParams(location.hash.slice(1)).get('ticket');
    if (ticket) {
      history.replaceState(null, '', location.pathname + location.search);
      await exchange(ticket);
    }
    let state = await load();
    if (state.api_token) return;
    const key = await window.LoroDialog.ask({
      title: LoroI18n.t('Enter your access key'),
      label: LoroI18n.t('To change settings, open this page from the Loro icon or paste your key here.'),
    });
    if (key && !await exchange(key.trim())) {
      await window.LoroDialog.alert({ title: LoroI18n.t('The key is not right. Reload the page to try again.') });
    }
  }

  return { signIn, exchange, ready };
})();
