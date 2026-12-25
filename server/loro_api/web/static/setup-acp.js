/* Settings page: the «Engines» section: more engines through ACP, from the list Loro carries (block 12). Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    async function loadAcp() {
      const list = $('acp-list');
      if (!list) return;
      let data;
      try { data = await api('/engines/acp'); }
      catch (_) { $('acp-engines').classList.add('hidden'); return; }  // an older server: no list
      const esc = LoroSafe.esc;
      list.innerHTML = data.agents.filter((a) => !a.taken).map((a) => `<li class="flex flex-wrap items-center gap-2 rounded-md border border-outline-variant/60 px-3 py-2" data-acp-agent="${esc(a.id)}">
          <span class="min-w-0 grow basis-56"><span class="font-semibold text-on-surface">${esc(a.name)}</span> <span class="text-[12px] text-on-surface-variant">· ${esc(a.vendor)}</span>
            <span class="block text-[12px] text-on-surface-variant"><code>${esc(a.command)}</code> · ${esc(LoroI18n.t(a.installed ? 'Program installed' : 'Program not installed'))}${a.added ? ` · ${esc(LoroI18n.t('Added'))}` : ''}</span></span>
          ${a.site ? `<a class="btn btn-ghost btn-sm" href="${esc(a.site)}" target="_blank" rel="noopener noreferrer">${esc(LoroI18n.t('How to install it'))}</a>` : ''}
          ${a.added ? `<button type="button" class="btn btn-sm" data-acp-remove="${esc(a.id)}">${esc(LoroI18n.t('Remove'))}</button>`
            : `<button type="button" class="btn btn-primary btn-sm" data-acp-add="${esc(a.id)}" ${a.installed ? '' : 'disabled'}>${esc(LoroI18n.t('Add'))}</button>`}
        </li>`).join('');
      $('acp-source').textContent = LoroI18n.t('List taken from the official ACP registry on {}.').replace('{}', data.snapshot);
    }

    $('acp-list')?.addEventListener('click', async (event) => {
      const button = event.target.closest('button[data-acp-add], button[data-acp-remove]');
      if (!button) return;
      const id = button.dataset.acpAdd || button.dataset.acpRemove;
      button.disabled = true;
      try {
        await api(`/engines/acp/${encodeURIComponent(id)}`, { method: button.dataset.acpAdd ? 'POST' : 'DELETE' });
        banner(LoroI18n.t(button.dataset.acpAdd ? 'Engine added: you will find it with the others in the chat.' : 'Engine removed.'));
        await LoroEngines.load().catch(() => []);
        LoroEngines.render($('engines'), 'setup');
        renderSummary();
      } catch (err) { banner(err.message, false); }
      await loadAcp();
    });
