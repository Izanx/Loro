/* Settings page: Constants and helpers of the settings page (sections, hosts, TLS, banner, api). Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    const SECTIONS = [
      ['resumen', 'dashboard', LoroI18n.t('Overview')],
      ['conexion', 'wifi', LoroI18n.t('Connection')],
      ['seguridad', 'shield_lock', LoroI18n.t('Security')],
      ['motores', 'smart_toy', LoroI18n.t('Engines')],
      ['proyectos', 'folder_open', LoroI18n.t('Projects and work')],
      ['chat', 'forum', LoroI18n.t('Chat')],
      ['voz', 'record_voice_over', LoroI18n.t('Voice')],
      ['apariencia', 'palette', LoroI18n.t('Appearance')],
      ['automatizacion', 'bolt', LoroI18n.t('Automation')],
      ['limites', 'data_usage', LoroI18n.t('Usage limits')],
      ['mcp', 'build', 'MCP'],
      ['diagnostico', 'monitor_heart', LoroI18n.t('Maintenance')],
    ];
    // Addresses of the old sections (bookmarks, links of the chat): where their content lives now.
    const SECTION_ALIASES = { permisos: 'seguridad', actualizaciones: 'diagnostico' };
    const HOSTS = [
      ['127.0.0.1', 'computer', LoroI18n.t('Only this computer'), LoroI18n.t('Nobody else can connect. Handy for trying it, but the phone will not work.')],
      ['0.0.0.0', 'devices', LoroI18n.t('This computer and my devices'), LoroI18n.t('Your phone and other computers on your network (or Tailscale) can connect with the access key.')],
    ];
    const TLS = [
      ['off', LoroI18n.t('No encryption of its own'), LoroI18n.t('Usual at home, or with Tailscale or Cloudflare (which already encrypt the connection).')],
      ['self_signed', LoroI18n.t('Automatic encryption'), LoroI18n.t('Loro creates its own certificate. The Android app accepts it with the QR.')],
      ['custom', LoroI18n.t('My own certificate'), LoroI18n.t('If you already have a certificate for your domain (from Let’s Encrypt, say).')],
    ];
    const esc = LoroSafe.esc;
    const $ = (id) => document.getElementById(id);
    let state = null;
    let projects = [];

    function banner(message, ok = true) {
      const el = $('banner');
      el.className = `mb-4 rounded-md px-4 py-3 text-[13.5px] font-medium ${ok ? 'bg-success-container text-on-success-container' : 'bg-error-container text-on-error-container'}`;
      el.textContent = message;
      clearTimeout(banner.timer);
      banner.timer = setTimeout(() => el.classList.add('hidden'), 5000);
    }

    async function api(path, options = {}) {
      const res = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
      return data;
    }
    // A load that fails without the user noticing goes to the server log (REV-073); `err` may be a failed Response.
    const reportFailure = (area) => (err) => LoroReport(area, err && (err.message || `HTTP ${err.status}`));
    const authed = (path) => fetch(path).then((r) => r.ok ? r.json() : Promise.reject(r));
