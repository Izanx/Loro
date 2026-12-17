/* Alert for a newly paired device: loud banner with «It is mine» and «Revoke» until the owner decides. */
(() => {
  const POLL_MS = 15000;
  let banner = null;
  let shownKey = '';
  let busy = false;

  const t = (text, ...args) => {
    const out = (window.LoroI18n && LoroI18n.t) ? LoroI18n.t(text) : text;
    return args.reduce((acc, value) => acc.replace('{}', value), out);
  };

  function remove() {
    if (banner) banner.remove();
    banner = null;
    shownKey = '';
  }

  async function ack(id) {
    busy = true;
    try { await fetch(`/notices/new-device/${encodeURIComponent(id)}/ack`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: '{}' }); }
    finally { busy = false; }
    remove();
    check();
  }

  async function revoke(device) {
    const ok = window.LoroDialog && LoroDialog.confirm
      ? await LoroDialog.confirm({ title: t('Revoke this device?'), message: t('«{}» will lose its access right away.', device.name), ok: t('Revoke'), danger: true })
      : true;
    if (!ok) return;
    busy = true;
    try {
      const res = await fetch(`/devices/${encodeURIComponent(device.id)}`, { method: 'DELETE', credentials: 'same-origin' });
      if (res.status === 403) {
        const message = t('Only the owner can revoke devices: do it from Loro on the computer.');
        if (window.LoroDialog && LoroDialog.alert) await LoroDialog.alert({ title: t('Revoke this device?'), message });
        return;
      }
    } finally { busy = false; }
    remove();
    check();
  }

  function show(device, more) {
    const key = `${device.id}:${more}`;
    if (banner && shownKey === key) return;
    remove();
    shownKey = key;
    banner = document.createElement('div');
    banner.className = 'new-device-alert';
    banner.setAttribute('role', 'alert');
    const text = document.createElement('div');
    text.className = 'new-device-alert__text';
    const level = device.scope === 'readonly' ? t('read-only access') : t('full access');
    text.textContent = t('A new device was paired: «{}» ({}).', device.name, level);
    const small = document.createElement('small');
    small.textContent = (device.ip ? `${device.ip} · ` : '') + t('If it was not you, revoke it now.') + (more ? ` · ${t('{} more waiting', more)}` : '');
    text.appendChild(small);
    const mine = document.createElement('button');
    mine.type = 'button';
    mine.textContent = t('It is mine');
    mine.addEventListener('click', () => ack(device.id));
    const bad = document.createElement('button');
    bad.type = 'button';
    bad.className = 'danger';
    bad.textContent = t('Revoke');
    bad.addEventListener('click', () => revoke(device));
    banner.append(text, mine, bad);
    document.body.appendChild(banner);
  }

  async function check() {
    if (busy) return;
    try {
      const res = await fetch('/status', { credentials: 'same-origin' });
      if (!res.ok) return;
      const list = (await res.json()).new_devices || [];
      if (!list.length) return remove();
      show(list[0], list.length - 1);
    } catch (_) { /* no connection: try again at the next round */ }
  }

  check();
  setInterval(check, POLL_MS);
})();
