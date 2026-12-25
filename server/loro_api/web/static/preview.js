// A small browser for the project: tabs, an address bar and screen sizes.
// «localhost» addresses (or a bare port) are pages served on the Mac: they go through the preview tickets, so any
// device sees them. Any other address (a deployed site, a LAN page) is opened by this device itself, never by the
// server, so Loro is not a proxy to the internet.
const LoroPreview = (() => {
  const SIZES = [['Mobile', 390, 'smartphone'], ['Tablet', 820, 'tablet'], ['Desktop', 0, 'desktop_windows']];
  const LOCAL_HOSTS = ['localhost', '127.0.0.1', '0.0.0.0', '[::1]'];
  const esc = LoroSafe.esc;

  async function request(url, body) {
    const response = await apiFetch(url, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || LoroI18n.t('Terminal error.'));
    return data;
  }

  const recent = (project) => request(`/preview-ports?${new URLSearchParams({ project })}`).then(data => data.ports).catch(() => []);

  /**
   * What the address bar means: {local, port, path} for the Mac, {local: false, url} for anything else, or null.
   * «5173», «:5173/docs», «localhost:5173», «http://127.0.0.1:5173/x», «loro.dev», «https://…».
   */
  function parse(input) {
    const text = String(input || '').trim();
    if (!text) return null;
    const port = text.match(/^:?(\d{1,5})(\/.*)?$/);
    if (port) return localTarget(Number(port[1]), port[2] || '');
    let url;
    try { url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `${LOCAL_HOSTS.some(h => text.startsWith(h)) ? 'http' : 'https'}://${text}`); }
    catch (_) { return null; }
    if (!['http:', 'https:'].includes(url.protocol)) return null;
    if (LOCAL_HOSTS.includes(url.hostname)) return localTarget(Number(url.port || 80), url.pathname + url.search + url.hash);
    return { local: false, url: url.href };
  }

  function localTarget(port, path) {
    if (!Number.isInteger(port) || port < 1 || port > 65535) return null;
    return { local: true, port, path: path.replace(/^\/+/, '') };
  }

  /** How a tab shows its address: «localhost:5173/docs» or the URL as typed. */
  const addressOf = (target) => !target ? '' : target.local ? `localhost:${target.port}${target.path ? `/${target.path}` : ''}` : target.url;
  const titleOf = (target) => {
    if (!target) return LoroI18n.t('New tab');
    if (target.local) return `:${target.port}${target.path ? `/${target.path}` : ''}`;
    try { return new URL(target.url).host; } catch (_) { return target.url; }
  };

  // The tabs of each project, kept on this device.
  const storeKey = (project) => `loro_preview_tabs@${project}`;
  function loadTabs(project) {
    try {
      const saved = JSON.parse(localStorage.getItem(storeKey(project)) || 'null');
      if (saved && Array.isArray(saved.tabs) && saved.tabs.length) {
        const tabs = saved.tabs.map(address => ({ address: String(address || '') }));
        return { tabs, active: Math.min(Math.max(0, Number(saved.active) || 0), tabs.length - 1) };
      }
    } catch (_) {}
    return { tabs: [{ address: '' }], active: 0 };
  }
  function saveTabs(project, model) {
    try { localStorage.setItem(storeKey(project), JSON.stringify({ tabs: model.tabs.map(tab => tab.address), active: model.active })); } catch (_) {}
  }

  /**
   * Opens the browser of a project. With a port, that page is shown in its tab (a new one if no tab has it);
   * without, the tabs left open last time come back. `rest` is the path inside the page.
   */
  async function open(project, port = null, rest = '', host = null) {
    const model = loadTabs(project);
    if (port) {
      const address = addressOf(localTarget(port, rest || ''));
      const found = model.tabs.findIndex(tab => tab.address === address);
      if (found >= 0) model.active = found;
      else if (!model.tabs[model.active].address) model.tabs[model.active].address = address;
      else { model.tabs.push({ address }); model.active = model.tabs.length - 1; }
    }
    let width = 0;
    let serial = 0;
    const created = host ? (() => { const view = LoroDialog.dockView(host); return { dialog: view, box: view, heading: document.createElement('h2') }; })() : LoroDialog.create(LoroI18n.t('Preview'), 'preview');
    const { dialog, heading, box } = created;
    box.innerHTML = `<div class="lo-browser flex flex-col gap-2 h-full">
      <header class="flex items-center gap-2" data-preview-heading>
        <div data-tabs class="lo-browser__tabs tabs tabs-boxed flex-nowrap" role="tablist" aria-label="${esc(LoroI18n.t('Browser tabs'))}"></div>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-new title="${esc(LoroI18n.t('New tab'))}" aria-label="${esc(LoroI18n.t('New tab'))}"><span class="material-symbols-outlined" aria-hidden="true">add</span></button>
        <form method="dialog" class="ml-auto"><button class="btn btn-sm">${esc(LoroI18n.t('Close'))}</button></form>
      </header>
      <div class="flex flex-wrap items-center gap-1">
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-reload title="${esc(LoroI18n.t('Reload'))}" aria-label="${esc(LoroI18n.t('Reload'))}"><span class="material-symbols-outlined" aria-hidden="true">refresh</span></button>
        <form data-address class="input input-bordered input-sm flex min-w-40 flex-1 basis-56 items-center gap-2">
          <span class="material-symbols-outlined" aria-hidden="true" data-address-icon>language</span>
          <input type="text" name="address" class="grow min-w-0 border-0 bg-transparent p-0 font-code focus:outline-none focus:ring-0" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false"
            aria-label="${esc(LoroI18n.t('Address'))}" placeholder="${esc(LoroI18n.t('Port, localhost:5173 or an address'))}">
        </form>
        <div class="flex items-center gap-1" role="group" aria-label="${esc(LoroI18n.t('Screen size'))}">
          ${SIZES.map(([label, size, icon]) => `<button type="button" class="btn btn-ghost btn-sm gap-1.5" data-width="${size}" aria-pressed="${!size}"><span class="material-symbols-outlined text-[16px]" aria-hidden="true">${icon}</span>${esc(LoroI18n.t(label))}</button>`).join('')}
        </div>
        <button type="button" class="btn btn-ghost btn-sm btn-square" data-external title="${esc(LoroI18n.t('Open in the browser'))}" aria-label="${esc(LoroI18n.t('Open in the browser'))}"><span class="material-symbols-outlined" aria-hidden="true">open_in_new</span></button>
      </div>
      <div data-ports class="flex flex-wrap items-center gap-1 empty:hidden"></div>
      <p data-preview-status role="status" class="text-sm text-error empty:hidden"></p>
      <p data-preview-note class="text-xs text-on-surface-variant empty:hidden"></p>
      <div class="flex-1 min-h-0 overflow-auto" data-frame-box></div>
    </div>`;
    if (host) dialog.querySelector('form[method="dialog"]')?.remove(); else dialog.querySelector('[data-preview-heading]').prepend(heading);
    const input = dialog.querySelector('[name="address"]');
    const status = dialog.querySelector('[data-preview-status]');
    const note = dialog.querySelector('[data-preview-note]');
    let opened = '';  // what «Open in the browser» opens

    function drawTabs() {
      dialog.querySelector('[data-tabs]').innerHTML = model.tabs.map((tab, index) => {
        const current = index === model.active;
        const title = titleOf(parse(tab.address));
        return `<div class="lo-browser__tab" data-current="${current}">
          <button type="button" role="tab" class="tab ${current ? 'tab-active' : ''}" aria-selected="${current}" data-tab="${index}" title="${esc(tab.address || title)}">${esc(title)}</button>
          ${model.tabs.length > 1 ? `<button type="button" class="btn btn-ghost btn-xs btn-square" data-close="${index}" aria-label="${esc(LoroI18n.t('Close {}').replace('{}', title))}">×</button>` : ''}
        </div>`;
      }).join('');
    }

    async function drawPorts() {
      const ports = await recent(project);
      const current = parse(model.tabs[model.active].address);
      dialog.querySelector('[data-ports]').innerHTML = ports.length
        ? `<span class="text-xs text-on-surface-variant">${esc(LoroI18n.t('Ports'))}</span>` + ports.map(item =>
          `<button type="button" class="btn btn-ghost btn-sm" data-port="${item}" aria-pressed="${Boolean(current?.local && current.port === item)}">:${item}</button>`).join('')
        : '';
    }

    // Each load of a Mac page takes a new ticket, so nothing of the last load is reused.
    async function load() {
      const request_ = ++serial;
      const tab = model.tabs[model.active];
      const target = parse(tab.address);
      status.textContent = '';
      note.textContent = '';
      opened = '';
      input.value = tab.address;
      drawTabs();
      saveTabs(project, model);
      const box = dialog.querySelector('[data-frame-box]');
      box.innerHTML = '';
      if (!target) {
        if (tab.address) status.textContent = LoroI18n.t('That address cannot be opened here.');
        else note.textContent = LoroI18n.t('Write a port of the Mac (5173), a localhost address or any web address.');
        drawPorts();
        return;
      }
      const frame = document.createElement('iframe');
      frame.className = 'block h-full w-full mx-auto border-0 bg-white rounded-xl';
      frame.title = LoroI18n.t('Project preview');
      frame.style.width = width ? `${width}px` : '';
      try {
        if (target.local) {
          // Same origin as Loro: never «allow-same-origin», the page must not reach the session.
          const path = (await request('/preview', { project, port: target.port })).path + target.path;
          if (request_ !== serial) return;
          frame.setAttribute('sandbox', 'allow-scripts');
          frame.src = path;
          opened = path;
        } else {
          // Another origin: its own storage and forms work, and it still cannot touch Loro. An address on
          // Loro's own origin (its web through Tailscale, say) never gets «allow-same-origin»: with scripts
          // it would read this page's storage and call the API with the session.
          let sameOrigin = true;
          try { sameOrigin = new URL(target.url).origin === location.origin; } catch (_) {}
          frame.setAttribute('sandbox', sameOrigin ? 'allow-scripts allow-forms allow-popups'
            : 'allow-scripts allow-same-origin allow-forms allow-popups');
          frame.referrerPolicy = 'no-referrer';
          frame.src = target.url;
          opened = target.url;
          note.textContent = LoroI18n.t('This device opens it, not the Mac. If it stays blank, the site does not let itself be shown inside another page: open it in the browser.');
        }
        box.append(frame);
      } catch (error) {
        if (request_ === serial) status.textContent = LoroDialog.readable(error.message);
      }
      drawPorts();
    }

    function go(address) {
      const text = String(address || '').trim();
      const target = parse(text);
      // Written the short way («5173/docs», «example.com»): the bar shows the whole address.
      model.tabs[model.active].address = target ? (target.local ? addressOf(target) : target.url) : text;
      load();
    }

    dialog.querySelector('[data-address]').addEventListener('submit', (event) => { event.preventDefault(); go(input.value); });
    dialog.addEventListener('click', (event) => {
      const target = event.target.closest('[data-tab], [data-close], [data-new], [data-port], [data-width], [data-reload], [data-external]');
      if (!target) return;
      if (target.dataset.tab !== undefined) { model.active = Number(target.dataset.tab); load(); }
      else if (target.dataset.close !== undefined) {
        const index = Number(target.dataset.close);
        model.tabs.splice(index, 1);
        if (model.active >= index && model.active > 0) model.active -= 1;
        load();
      } else if (target.hasAttribute('data-new')) {
        model.tabs.push({ address: '' });
        model.active = model.tabs.length - 1;
        load();
        input.focus();
      } else if (target.dataset.port) go(String(target.dataset.port));
      else if (target.dataset.width !== undefined) {
        width = Number(target.dataset.width);
        const frame = dialog.querySelector('iframe');
        if (frame) frame.style.width = width ? `${width}px` : '';
        dialog.querySelectorAll('[data-width]').forEach(button => button.setAttribute('aria-pressed', String(button === target)));
      } else if (target.hasAttribute('data-reload')) load();
      else if (opened) window.open(opened, '_blank', 'noopener');
    });
    if (!host) {
      document.body.append(dialog);
      dialog.addEventListener('close', () => dialog.remove(), { once: true });
      dialog.showModal();
    }
    await load();
    if (!model.tabs[model.active].address) input.focus();
  }

  /** From the terminal: the browser with no page chosen yet, ready to write a port or an address. */
  const ask = (project) => open(project);

  return { open, ask, parse };
})();
