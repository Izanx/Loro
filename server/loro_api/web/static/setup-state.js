/* Settings page: Page state and the events of the connection and options cards. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    // ---------- state ----------
    let webhookHidden = false;
    // SEC-04: TLS is on and there is no certificate, so the server listens on this computer only.
    function showTlsFallback(active) {
      let bar = document.getElementById('tls-fallback-alert');
      if (!active) { if (bar) bar.remove(); return; }
      if (bar) return;
      bar = document.createElement('div');
      bar.id = 'tls-fallback-alert';
      bar.className = 'tls-fallback-alert';
      bar.setAttribute('role', 'alert');
      bar.textContent = LoroI18n.t('Secure connection is on but there is no certificate: the server only answers on this computer, so no phone can connect.');
      const small = document.createElement('small');
      small.textContent = LoroI18n.t('Fix the certificate in Connection, or choose a self-signed one, and restart.');
      bar.appendChild(small);
      document.body.prepend(bar);
    }
    function fillState() {
      const c = state.config;
      $('host-line').textContent = `${state.hostname} · ${state.local_url}`;
      projects = [...(c.projects_dirs || [])];
      renderProjects();
      $('cfg-workdir').value = c.default_workdir || '';
      $('cfg-port').value = c.port;
      $('cfg-public-url').value = c.public_url || '';
      showTlsFallback(!!state.tls_fallback);
      webhookHidden = !!c.notify_webhook_hidden;  // the address is kept on the server for whoever has no key
      $('cfg-notify-webhook').value = c.notify_webhook_url || '';
      $('cfg-notify-webhook').placeholder = webhookHidden ? '••••••••' : '';
      $('cfg-tls-cert').value = c.tls_cert_path || '';
      $('cfg-tls-key').value = c.tls_key_path || '';
      $('token').value = state.api_token || '';
      $('cfg-terminal').checked = !!c.allow_remote_terminal;
      $('cfg-cloud-voice').checked = !!c.allow_cloud_voice;
      $('cfg-behind-proxy').checked = !!c.behind_proxy;
      $('proxy-hint').classList.toggle('hidden', !state.proxy_hint || !!c.behind_proxy);
      $('cfg-keep-awake').checked = !!c.keep_awake;
      $('cfg-keep-awake').disabled = state.keep_awake_available === false;
      $('keep-awake-note').classList.toggle('hidden', state.keep_awake_available !== false);
      $('cfg-sandbox').checked = !!c.sandbox_turns;
      $('cfg-copy-changes').value = c.copy_changes || 'approve';
      const kinds = c.artifact_kinds || ['md', 'html', 'txt'];
      document.querySelectorAll('[data-artifact-kind]').forEach((box) => { box.checked = kinds.includes(box.dataset.artifactKind); });
      api('/projects/sharing').then(showSharing).catch(reportFailure('setup-sharing'));
      $('cfg-backup').value = String(c.backup_every_hours ?? 24);
      $('cfg-language').value = c.language || 'es';
      $('mac-permissions').hidden = state.os !== 'Darwin';
      $('app-permissions-unavailable').classList.toggle('hidden', state.os === 'Darwin');
      $('autostart').checked = !!state.autostart_enabled;
      renderConnection();
      renderSummary();
    }

    async function init() {
      $('engines').innerHTML = LoroLoading.block(LoroI18n.t('Checking the engines…'));
      await LoroOwner.signIn();
      state = await api('/api/setup/state');
      // The page is usable now; asking each engine about its sign-in takes longer and fills in afterwards.
      fillState();
      showSection();
      loadQuotas();
      loadVoice();
      await LoroEngines.load().catch(() => []);
      LoroEngines.render($('engines'), 'setup');
      LoroEngines.bind($('engines'), 'setup', renderSummary);
      renderSummary();
      loadAutomation();
      loadAcp();
      loadLimits();
    }

    // ---------- events ----------
    window.addEventListener('hashchange', () => { $('settings-search').value = ''; filterSettings(); });
    $('theme-btn').addEventListener('click', () => {
      LoroPresentation.set('theme', document.documentElement.classList.contains('light') ? 'dark' : 'light');
      LoroPresentation.apply();
    });
    LoroPresentation.apply();
    $('quotas-refresh').addEventListener('click', loadQuotas);
    $('mac-permissions-refresh').addEventListener('click', loadMacPermissions);
    $('project-add').addEventListener('click', () => {
      const value = $('project-new').value.trim();
      if (value && !projects.includes(value)) { projects.push(value); renderProjects(); }
      $('project-new').value = '';
    });
    $('projects-list').addEventListener('click', (event) => {
      const button = event.target.closest('[data-remove-project]');
      if (button) { projects.splice(Number(button.dataset.removeProject), 1); renderProjects(); }
    });
    document.addEventListener('change', (event) => {
      if (event.target.name === 'tls') syncTls();
      if (event.target.name === 'host' || event.target.name === 'tls') {
        const container = event.target.closest('#host-choices, #tls-choices');
        const options = container.id === 'host-choices' ? HOSTS : TLS;
        choiceCards(container, event.target.name, options, event.target.value);
        syncTls();
      }
    });
    document.querySelector('[data-save="proyectos"]').addEventListener('click', () =>
      saveConfig({ projects_dirs: projects, default_workdir: $('cfg-workdir').value.trim() }, LoroI18n.t('Projects saved.')));
    document.querySelector('[data-save="conexion"]').addEventListener('click', () =>
      saveConfig({
        host: picked('host'), port: parseInt($('cfg-port').value, 10), public_url: $('cfg-public-url').value.trim(),
        ...(webhookHidden && !$('cfg-notify-webhook').value.trim() ? {} : { notify_webhook_url: $('cfg-notify-webhook').value.trim() }),
        tls_mode: picked('tls'), tls_cert_path: $('cfg-tls-cert').value.trim(), tls_key_path: $('cfg-tls-key').value.trim(),
      }, LoroI18n.t('Connection saved.')));
    $('cfg-terminal').addEventListener('change', async (event) => {
      if (event.target.checked && !(await LoroDialog.confirm({
        title: LoroI18n.t('Turn on the remote terminal?'),
        message: LoroI18n.t('The app and the web will be able to run commands on this computer. Do not share your access key.'),
        ok: LoroI18n.t('Turn on'),
      }))) { event.target.checked = false; return; }
      saveConfig({ allow_remote_terminal: event.target.checked }, event.target.checked ? LoroI18n.t('Remote terminal on.') : LoroI18n.t('Remote terminal off.'));
    });
    $('cfg-behind-proxy').addEventListener('change', async (event) => {
      if (event.target.checked) $('proxy-hint').classList.add('hidden');
      saveConfig({ behind_proxy: event.target.checked }, event.target.checked ? LoroI18n.t('Behind a proxy on.') : LoroI18n.t('Behind a proxy off.'));
    });
    $('cfg-keep-awake').addEventListener('change', (event) => {
      saveConfig({ keep_awake: event.target.checked }, event.target.checked ? LoroI18n.t('Keep awake on.') : LoroI18n.t('Keep awake off.'));
    });
    $('cfg-cloud-voice').addEventListener('change', async (event) => {
      if (event.target.checked && !(await LoroDialog.confirm({
        title: LoroI18n.t('Turn on the online voices?'),
        message: LoroI18n.t('The text of the answers will be sent to Microsoft to be read aloud.'),
        ok: LoroI18n.t('Turn on'),
      }))) { event.target.checked = false; return; }
      saveConfig({ allow_cloud_voice: event.target.checked }, event.target.checked ? LoroI18n.t('Online voices on.') : LoroI18n.t('Online voices off.'));
    });
    $('cfg-language').addEventListener('change', (event) => {
      LoroI18n.set(event.target.value);
      saveConfig({ language: event.target.value }, LoroI18n.t('Language saved.'));
    });
    $('cfg-backup').addEventListener('change', (event) => {
      saveConfig({ backup_every_hours: Number(event.target.value) }, LoroI18n.t('Backup settings updated.'));
    });
    $('cfg-sandbox').addEventListener('change', (event) => {
      $('cfg-share').disabled = event.target.checked;
      saveConfig({ sandbox_turns: event.target.checked }, event.target.checked ? LoroI18n.t('Sandbox per turn on.') : LoroI18n.t('Sandbox per turn off.'));
    });
    $('cfg-artifact-kinds').addEventListener('change', () => {
      const chosen = [...document.querySelectorAll('[data-artifact-kind]')].filter((box) => box.checked).map((box) => box.dataset.artifactKind);
      saveConfig({ artifact_kinds: chosen }, LoroI18n.t('Saved.'));
    });
    $('cfg-copy-changes').addEventListener('change', (event) => {
      saveConfig({ copy_changes: event.target.value }, LoroI18n.t('Saved.'));
    });
