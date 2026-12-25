/* Settings page: macOS permissions. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    function permCard(ok, label, detailHtml, actionAttr, actionLabel) {
      const icon = ok === true ? 'check_circle' : ok === false ? 'warning' : 'help';
      const tone = ok === true ? 'text-success' : ok === false ? 'text-warning' : 'text-on-surface-variant';
      const badge = LoroI18n.t(ok === true ? 'Allowed' : ok === false ? 'Permission missing' : 'Not confirmed');
      return `<article class="card card-bordered bg-base-100 p-4 flex items-start gap-3">
        <span class="material-symbols-outlined text-[22px] ${tone} shrink-0 mt-0.5" aria-hidden="true">${icon}</span>
        <div class="flex-1 min-w-0">
          <div class="flex items-center justify-between gap-2">
            <span class="font-title text-[15px] font-semibold text-on-surface">${esc(label)}</span>
            <span class="font-label text-[11px] font-semibold ${tone}">${badge}</span>
          </div>
          <p class="mt-1 text-[13px] leading-relaxed text-on-surface-variant">${detailHtml}</p>
          <button type="button" ${actionAttr} class="btn btn-sm mt-3 gap-1.5">
            <span class="material-symbols-outlined text-[16px] shrink-0" aria-hidden="true">open_in_new</span>
            <span>${esc(actionLabel)}</span>
          </button>
        </div>
      </article>`;
    }

    async function loadMacPermissions() {
      const button = $('mac-permissions-refresh');
      if (button.disabled) return;
      button.disabled = true;
      $('mac-permissions-status').textContent = LoroI18n.t('Checking permissions…');
      try {
        const data = await api('/api/setup/permissions');
        const extList = data?.external_volumes?.length ? ` (${LoroI18n.t('I can see')} ${data.external_volumes.map(esc).join(', ')})` : '';
        $('mac-permissions-cards').innerHTML =
          permCard(
            data.disk_access_ok,
            LoroI18n.t('Full disk access'),
            `${LoroI18n.t('Needed if your projects are in Documents, Desktop, iCloud or an external disk')}${extList}.<br><span class="text-on-surface">${LoroI18n.t('How:')}</span> ${LoroI18n.t('press the button, look for')} <strong>Loro</strong> in the list and turn it on. If it is not there, press <strong>+</strong> and choose it in Applications.`,
            'data-privacy="all_files"',
            LoroI18n.t('Open disk settings'),
          ) +
          permCard(
            data.local_network_ok,
            LoroI18n.t('Local network'),
            LoroI18n.t('Lets your phone find this Mac on your Wi-Fi.') + '<br><span class="text-on-surface">How:</span> press the button and turn on <strong>Loro</strong> in the Local Network list.',
            'data-privacy="local_network"',
            LoroI18n.t('Open network settings'),
          );
        $('mac-permissions-status').textContent = '';
      } catch (err) {
        reportFailure('setup-permissions')(err);
        $('mac-permissions-status').textContent = LoroI18n.t('Could not check the permissions.');
      } finally {
        button.disabled = false;
      }
    }

    $('mac-permissions-cards').addEventListener('click', (event) => {
      const btn = event.target.closest('[data-privacy]');
      if (btn) api(`/api/setup/open-privacy?area=${encodeURIComponent(btn.dataset.privacy)}`, { method: 'POST' }).catch(() => {});
    });
