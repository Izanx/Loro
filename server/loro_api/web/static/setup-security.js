/* Settings page: Sharing, paired devices, pairing codes, secrets, token and autostart. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    function showSharing(sharing) {
      $('cfg-share').checked = sharing.shared;
      $('cfg-share').disabled = sharing.sandbox;
      $('cfg-share').dataset.path = sharing.path;
      $('cfg-share-project').textContent = sharing.name;
    }
    $('cfg-share').addEventListener('change', async (event) => {
      try {
        showSharing(await api('/projects/sharing', { method: 'PUT', body: JSON.stringify({ path: event.target.dataset.path, shared: event.target.checked }) }));
      } catch (error) {
        event.target.checked = !event.target.checked;
        banner(error.message);
      }
    });

    async function loadDevices() {
      try {
        const res = await fetch('/api/setup/devices');
        if (!res.ok) return;
        const data = await res.json();
        const box = $('devices-list');
        const list = data.devices || [];
        if (!list.length) {
          box.innerHTML = '<p class="text-xs text-on-surface-variant">No paired devices with their own token yet.</p>';
          return;
        }
        box.innerHTML = list.map((d) => `
          <div class="flex items-center justify-between gap-2 rounded-xl bg-surface-container px-3 py-2">
            <div class="min-w-0">
              <div class="font-medium text-on-surface truncate">${esc(d.name)} <span class="text-[11px] text-on-surface-variant">(${d.scope === 'readonly' ? LoroI18n.t('Read only') : LoroI18n.t('Full access')})</span></div>
              <div class="text-[11px] text-on-surface-variant truncate">${esc(d.last_ip || LoroI18n.t('no IP'))} · ${esc(String(d.last_used_at || '').slice(0, 16).replace('T', ' '))}</div>
            </div>
            <button type="button" data-revoke-device="${esc(d.id)}" class="btn btn-outline btn-sm text-error shrink-0">${LoroI18n.t('Revoke')}</button>
          </div>
        `).join('');
        box.querySelectorAll('[data-revoke-device]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            // WEB-FU-04: one accidental tap must not cut a paired device off, and a refusal must be said.
            const device = list.find((d) => d.id === btn.dataset.revokeDevice);
            const sure = await LoroDialog.confirm({ title: LoroI18n.t('Revoke this device?'), message: `${device ? device.name : ''}. ${LoroI18n.t('It loses its access at once and has to be paired again.')}`, ok: LoroI18n.t('Revoke'), danger: true });
            if (!sure) return;
            const res = await fetch('/api/setup/devices/' + encodeURIComponent(btn.dataset.revokeDevice), { method: 'DELETE' });
            if (!res.ok) await LoroDialog.alert({ title: LoroI18n.t('Could not revoke the device'), message: `Error ${res.status}` });
            loadDevices();
          });
        });
      } catch (err) { reportFailure('setup-devices')(err); }
    }

    async function generatePairingCode(scope, via) {
      if (scope === 'full' && !(await LoroDialog.confirm({
        title: LoroI18n.t('Give full access to a new device?'),
        message: LoroI18n.t('Whoever pairs with this code will be able to run agents and commands on this computer, and read its files. Share it only with your own device. For a device that should only look, use the read-only code.'),
        ok: LoroI18n.t('Create full-access code'),
      }))) return;
      const res = await fetch('/api/setup/pair-code', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scope, via }),
      });
      const data = await res.json();
      if (!res.ok) { await LoroDialog.alert({ title: data.detail || LoroI18n.t('Could not create the code.') }); return; }
      const box = $('pair-code-box');
      box.classList.remove('hidden');
      box.innerHTML = `<div>${LoroI18n.t('One-time code ({}, expires in 2 min):').replace('{}', (data.scope || scope) === 'readonly' ? LoroI18n.t('Read only') : LoroI18n.t('Full'))} <strong class="font-code text-primary">${esc(data.code)}</strong></div>`;
      if (data.qr_data_uri) {
        box.innerHTML += `<img src="${data.qr_data_uri}" alt="${LoroI18n.t('Pairing QR code')}" class="mt-2 w-36 h-36 rounded-lg" />`;
      }
    }

    fetch('/api/setup/tailscale').then((r) => r.json()).then((ts) => {
      if (!ts.available) return;
      $('tailscale-name').textContent = ts.name;
      $('tailscale-box').classList.replace('hidden', 'flex');
    }).catch(() => {});
    $('btn-pair-tailscale').addEventListener('click', () => generatePairingCode('full', 'tailscale'));
    $('btn-tailscale-cert').addEventListener('click', async () => {
      const ok = await LoroDialog.confirm({
        title: LoroI18n.t('Switch to the Tailscale certificate?'),
        message: LoroI18n.t('Paired phones will stop connecting and you will have to scan the QR again. It applies when the server restarts.'),
        ok: LoroI18n.t('Change certificate'), danger: true,
      });
      if (!ok) return;
      try {
        state = await api('/api/setup/tailscale/certificate', { method: 'POST' });
        fillState();
        banner(LoroI18n.t('Certificate created. Restart the server and pair the phone again.'));
      } catch (err) { await LoroDialog.alert({ title: err.message }); }
    });
    $('btn-pair-full').addEventListener('click', () => generatePairingCode('full'));
    $('btn-pair-readonly').addEventListener('click', () => generatePairingCode('readonly'));
    $('btn-logout-all').addEventListener('click', async () => {
      await fetch('/api/setup/devices/logout-all', { method: 'POST' });
      banner(LoroI18n.t('All web sessions closed.'));  // `setStatus` does not exist here (REV10-B10)
    });
    loadDevices();

    const AUDIT_LABELS = {
      web_login: LoroI18n.t('Web sign-in'), access_failed: LoroI18n.t('Access failed'), too_many_failures: LoroI18n.t('Many failed accesses'),
      device_paired: LoroI18n.t('Device paired'), device_revoked: LoroI18n.t('Device revoked'), token_regenerated: LoroI18n.t('Key changed'),
      settings_changed: LoroI18n.t('Settings changed'), remote_terminal_enabled: LoroI18n.t('Remote terminal on'),
      free_network: LoroI18n.t('Free network given to a post'),
      secret_changed: LoroI18n.t('Secret changed'), sensitive_output: LoroI18n.t('Sensitive paths in an answer'),
      web_logout: LoroI18n.t('Web sign-out'), sessions_closed: LoroI18n.t('All sessions closed'),
    };
    async function loadSecurity() {
      await LoroOwner.ready;
      try {
        const { events } = await authed('/audit');
        $('audit-list').innerHTML = events.length ? events.map((e) => `<div class="${e.alert ? 'text-error' : 'text-on-surface-variant'}">${esc(new Date(e.at).toLocaleString((window.LoroI18n?.locale() || 'es-ES')))} · ${esc(AUDIT_LABELS[e.kind] || e.kind)}${e.detail ? ` · ${esc(e.detail)}` : ''}</div>`).join('') : LoroI18n.t('No events yet.');
      } catch (err) { reportFailure('setup-audit')(err); $('audit-list').textContent = LoroI18n.t('Sign in with your key to see the log.'); }
      try {
        const projects = (await authed('/projects')).projects || [];
        $('secret-project').innerHTML = projects.map((p) => `<option value="${esc(p.path)}">${esc(p.name || p.path)}</option>`).join('');
        renderSecrets((await authed('/api/setup/secrets')).projects);
      } catch (err) { reportFailure('setup-secrets')(err); }
    }
    function renderSecrets(projects) {
      const rows = Object.entries(projects).flatMap(([root, names]) => names.map((name) => ({ root, name })));
      $('secret-list').innerHTML = rows.map((r, i) => `<div class="flex items-center justify-between gap-2 text-[12.5px] text-on-surface"><span class="min-w-0 truncate"><code class="font-code">${esc(r.name)}</code> · ${esc(r.root)}</span><button type="button" data-drop="${i}" class="btn btn-ghost btn-sm shrink-0 text-error">${LoroI18n.t('Delete')}</button></div>`).join('');
      $('secret-list').querySelectorAll('[data-drop]').forEach((btn) => btn.addEventListener('click', async () => {
        const row = rows[Number(btn.dataset.drop)];
        if (await LoroDialog.confirm({ title: LoroI18n.t(`Delete ${row.name}?`), message: LoroI18n.t('The agent will stop receiving it.'), ok: LoroI18n.t('Delete'), danger: true })) saveSecret(row.root, row.name, '');
      }));
    }
    async function saveSecret(project, name, value) {
      try {
        const data = await api('/api/setup/secrets', { method: 'POST', body: JSON.stringify({ project, name, value }) });
        renderSecrets(data.projects);
        $('secret-value').value = '';
      } catch (err) { await LoroDialog.alert({ title: err.message }); }
    }
    $('secret-save').addEventListener('click', () => {
      if ($('secret-value').value) saveSecret($('secret-project').value, $('secret-name').value.trim(), $('secret-value').value);
    });
    loadSecurity();
    $('token-eye').addEventListener('click', () => {
      const input = $('token');
      input.type = input.type === 'password' ? 'text' : 'password';
      $('token-eye').firstElementChild.textContent = input.type === 'password' ? 'visibility' : 'visibility_off';
    });
    $('token-copy').addEventListener('click', async () => { if (await LoroSafe.copy($('token').value)) banner(LoroI18n.t('Key copied.')); else { $('token').select(); banner(LoroI18n.t('Could not copy: select the key and copy it by hand.')); } });
    $('token-new').addEventListener('click', async () => {
      const answer = await LoroDialog.form({
        title: LoroI18n.t('Generate a new key?'),
        ok: LoroI18n.t('Generate'),
        fields: [
          { name: 'message', type: 'note', label: LoroI18n.t('The web page you have open will stop working until you scan the QR code again.') },
          { name: 'expel', type: 'checkbox', checked: true, label: LoroI18n.t('Also remove paired phones and computers (closes their open connections)') },
        ],
      });
      if (!answer) return;
      state = await api('/api/setup/token/regenerate', { method: 'POST', body: JSON.stringify({ expel_devices: answer.expel }) });
      await LoroOwner.exchange(state.api_token);  // the old sessions ended with the old key
      fillState();
      banner(answer.expel ? LoroI18n.t('New key generated. Paired devices have to scan the QR again.') : LoroI18n.t('New key generated. Paired devices stay connected.'));
    });
    $('autostart').addEventListener('change', async (event) => {
      try {
        const data = await api('/api/setup/autostart', { method: 'POST', body: JSON.stringify({ enabled: event.target.checked }) });
        banner(data.message);
      } catch (err) { event.target.checked = !event.target.checked; banner(err.message, false); }
    });
