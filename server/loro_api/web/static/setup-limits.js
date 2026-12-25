/* Settings page: Security › «System limits» (block 13): who the system holds, the network and the allowed sites. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    function showLimits(data) {
      const esc = LoroSafe.esc;
      const t = (text) => LoroI18n.t(text);
      const where = { macos: 'macOS', linux: 'Linux', windows: 'Windows' }[data.platform] || data.platform;
      $('limits-status').textContent = data.available
        ? t('Available on this computer ({}).').replace('{}', where)
        : `${t('Not available on this computer')}: ${data.reason}`;
      $('limits-mode').value = data.mode;
      $('limits-mode').disabled = !data.available;
      $('limits-network').checked = !!data.network;
      $('limits-network').disabled = !data.network_available;
      // Only the proxy is certain, and it exists only where the system can hold the network.
      $('limits-posts').textContent = t(data.network_available && data.mode !== 'off'
        ? 'The posts of Bots always go through it, even with this off: it is how Loro makes sure they cannot publish. Only a post you give a free network skips it.'
        : 'Here nothing limits the network of a post: Loro closes Git\'s push to it, but an agent could get around that. Write in its instructions what it may not do.');
      $('limits-hosts-box').classList.toggle('hidden', !data.network_available);
      const defaults = data.default_hosts.map((h) => `<li class="badge badge-ghost text-[12px]" title="${esc(t('Always allowed'))}">${esc(h)}</li>`);
      const mine = data.allowed_hosts.map((h) => `<li class="badge badge-outline gap-1 text-[12px]">${esc(h)}<button type="button" class="btn btn-ghost btn-xs btn-circle min-h-0 h-4 w-4 leading-none" data-limits-remove="${esc(h)}" aria-label="${esc(t('Remove'))}">×</button></li>`);
      $('limits-hosts').innerHTML = [...mine, ...defaults].join('');
      $('limits-blocked-box').classList.toggle('hidden', !data.blocked.length);
      $('limits-blocked').innerHTML = data.blocked.map((b) => `<li class="flex items-center justify-between gap-2 text-[13px]">
          <span class="min-w-0 truncate"><code>${esc(b.host)}</code> · ${esc(b.count === 1 ? t('1 time') : t('{} times').replace('{}', b.count))}${b.who ? ` · ${esc(t('asked by {}').replace('{}', b.who))}` : ''}</span>
          <button type="button" class="btn btn-ghost btn-xs" data-limits-allow="${esc(b.host)}">${esc(t('Allow'))}</button>
        </li>`).join('');
    }

    async function loadLimits() {
      if (!$('system-limits')) return;
      try { showLimits(await api('/security/limits')); }
      catch (_) { $('system-limits').classList.add('hidden'); }  // an older server
    }

    async function changeLimits(body) {
      try { showLimits(await api('/security/limits', { method: 'PUT', body: JSON.stringify(body) })); }
      catch (err) { banner(err.message, false); await loadLimits(); }
    }

    $('limits-mode')?.addEventListener('change', (event) => changeLimits({ mode: event.target.value }));
    $('limits-network')?.addEventListener('change', (event) => changeLimits({ network: event.target.checked }));
    $('limits-host-form')?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const host = $('limits-host').value.trim();
      if (!host) return;
      await changeLimits({ allow_host: host });
      $('limits-host').value = '';
    });
    $('system-limits')?.addEventListener('click', (event) => {
      const button = event.target.closest('button[data-limits-allow], button[data-limits-remove]');
      if (!button) return;
      changeLimits(button.dataset.limitsAllow ? { allow_host: button.dataset.limitsAllow } : { remove_host: button.dataset.limitsRemove });
    });
