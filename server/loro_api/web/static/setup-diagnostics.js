/* Settings page: Diagnostics and server logs. Classic script: shares globals with the other setup-*.js, loaded in order from setup.html. */
    // ---------- diagnostics ----------
    async function loadDiagnostics() {
      loadPerformance();
      try {
        const st = await authed('/status');
        $('ram').textContent = `${Math.round(st.ram.used_percent)}%`;
        $('ram-detail').textContent = LoroI18n.t(`${((st.ram.total_mb - st.ram.available_mb) / 1024).toFixed(1)} of ${(st.ram.total_mb / 1024).toFixed(0)} GB`);
        $('cpu').textContent = `${Math.round(st.cpu.percent)}%`;
        $('cpu-detail').textContent = LoroI18n.t('Average load {}').replace('{}', st.cpu.load_1m);
        const containers = st.docker || [];
        $('docker').innerHTML = containers.length ? containers.map((c) => {
          const up = String(c.status || '').toLowerCase().startsWith('up');
          return `<div class="flex items-center justify-between gap-2 rounded-DEFAULT bg-surface-container px-3 py-2"><code class="truncate font-code text-on-surface">${esc(c.name)}</code>
            <span class="shrink-0 rounded-btn px-2 py-0.5 font-label text-[11px] ${up ? 'bg-success-container text-on-success-container' : 'bg-surface-container-highest'}">${LoroI18n.t(up ? 'Running' : 'Stopped')}</span></div>`;
        }).join('') : LoroI18n.t('No containers running (or Docker is not installed).');
      } catch (err) { reportFailure('setup-diagnostics')(err); }
      loadLogs();
    }
    let cachedLogLines = [];
    function formatBytesShort(n) {
      if (!n || n < 1024) return `${n || 0} B`;
      if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
      return `${(n / (1024 * 1024)).toFixed(2)} MB`;
    }
    function renderFilteredLogs() {
      const q = ($('logs-filter')?.value || '').trim().toLowerCase();
      const box = $('logs');
      const lines = q ? cachedLogLines.filter((l) => l.toLowerCase().includes(q)) : cachedLogLines;
      box.textContent = lines.join('\n') || (q ? LoroI18n.t('No line matches the filter.') : LoroI18n.t('No entries yet.'));
      box.scrollTop = box.scrollHeight;
    }
    function applyLogsUiData(data) {
      if (data.settings) {
        const s = data.settings;
        const cats = s.categories || {};
        $('log-level').value = s.level || 'INFO';
        $('log-max-mb').value = String(s.max_file_mb ?? 2);
        $('log-backups').value = String(s.backup_count ?? 3);
        $('log-retention').value = String(s.retention_days ?? 14);
        $('log-cat-http').checked = cats.http !== false;
        $('log-cat-agents').checked = cats.agents !== false;
        $('log-cat-orchestrator').checked = cats.orchestrator !== false;
        $('log-cat-client').checked = cats.client !== false;
        $('log-privacy').checked = s.privacy_mask !== false;
      }
      if (data.stats) {
        $('logs-stats').textContent = LoroI18n.t(`${formatBytesShort(data.stats.total_bytes)} in ${data.stats.file_count || 0} file(s) · ${data.stats.ring_count || 0} recent lines`);
      }
      if (Array.isArray(data.lines)) {
        cachedLogLines = data.lines;
        renderFilteredLogs();
      }
    }
    async function loadLogs() {
      const data = await api('/api/setup/logs').catch(() => ({ lines: [] }));
      applyLogsUiData(data);
    }
    async function saveLogConfig() {
      const body = {
        level: $('log-level').value,
        max_file_mb: Number($('log-max-mb').value),
        backup_count: Number($('log-backups').value),
        retention_days: Number($('log-retention').value),
        privacy_mask: $('log-privacy').checked,
        categories: {
          http: $('log-cat-http').checked,
          agents: $('log-cat-agents').checked,
          orchestrator: $('log-cat-orchestrator').checked,
          client: $('log-cat-client').checked,
        },
      };
      const res = await api('/api/setup/logs/config', { method: 'PUT', body: JSON.stringify(body) }).catch(() => null);
      if (res) applyLogsUiData(res);
    }

    let performanceBusy = false;
    const performanceNumber = (value) => new Intl.NumberFormat(LoroI18n.locale(), { maximumFractionDigits: 1 }).format(value);
    function performanceMemory(bytes) {
      return bytes >= 1024 ** 3 ? `${performanceNumber(bytes / 1024 ** 3)} GiB` : `${performanceNumber(bytes / 1024 ** 2)} MiB`;
    }
    function performanceUptime(seconds) {
      if (seconds < 60) return `${seconds} s`;
      if (seconds < 3600) return `${Math.floor(seconds / 60)} min`;
      return `${Math.floor(seconds / 3600)} h ${Math.floor(seconds / 60) % 60} min`;
    }
    function performanceMetrics(process) {
      return `${performanceMemory(process.rss_bytes)} · CPU ${performanceNumber(process.cpu_percent)} %`;
    }
    function setPerformanceBusy(busy) {
      performanceBusy = busy;
      $('performance-refresh').disabled = busy;
      $('performance-engines').querySelectorAll('button').forEach((button) => { button.disabled = busy; });
    }
    function renderPerformance(data) {
      const t = LoroI18n.t;
      const summary = $('performance-summary');
      summary.textContent = performanceMetrics(data.server);
      if (data.server.rss_bytes > data.memory_warning_bytes) {
        const warning = document.createElement('p');
        warning.className = 'text-error';
        warning.textContent = t('Server memory is above {}.').replace('{}', performanceMemory(data.memory_warning_bytes));
        summary.appendChild(warning);
      }
      const list = $('performance-engines');
      list.replaceChildren();
      if (!data.engines.length) list.textContent = t('No engine processes detected.');
      for (const engine of data.engines) {
        const article = document.createElement('div');
        article.className = 'flex flex-wrap items-center justify-between gap-2 rounded-DEFAULT bg-surface-container px-3 py-2';
        const details = document.createElement('div');
        details.className = 'min-w-0 text-[13px]';
        const title = document.createElement('p');
        title.textContent = `${engine.engine} · PID ${engine.pid}`;
        const stats = document.createElement('p');
        stats.className = 'text-on-surface-variant';
        const status = engine.in_turn === null ? t('Turn status unknown') : engine.in_turn ? t('In progress') : t('Idle');
        stats.textContent = `${performanceMetrics(engine)} · ${performanceUptime(engine.uptime_seconds)} · ${status}`;
        details.append(title, stats);
        if (engine.conversation_id) {
          const conversation = document.createElement('p');
          conversation.className = 'break-all text-on-surface-variant';
          conversation.textContent = t('Conversation {}').replace('{}', () => engine.conversation_id);
          details.appendChild(conversation);
        }
        article.appendChild(details);
        if (engine.can_restart && engine.in_turn === false) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'btn btn-sm btn-outline btn-error';
          button.textContent = t('Restart');
          button.addEventListener('click', () => restartPerformanceEngine(engine));
          article.appendChild(button);
        }
        list.appendChild(article);
      }
    }
    async function loadPerformance() {
      if (performanceBusy) return;
      setPerformanceBusy(true);
      try {
        renderPerformance(await api('/performance'));
      } catch {
        $('performance-summary').textContent = LoroI18n.t('Could not load performance data.');
        $('performance-engines').replaceChildren();
      } finally {
        setPerformanceBusy(false);
      }
    }
    async function restartPerformanceEngine(engine) {
      if (performanceBusy) return;
      const t = LoroI18n.t;
      setPerformanceBusy(true);
      try {
        if (!await LoroDialog.confirm({
          title: t('Restart this engine?'),
          message: t('The idle process will stop. Loro starts the engine again when needed.'),
          ok: t('Restart'),
          danger: true,
        })) return;
        try {
          await api(`/performance/restart-engine/${engine.pid}?started_at=${engine.started_at}`, { method: 'POST' });
        } catch (error) {
          LoroToast.show({ icon: "error", message: error.message });
        }
      } finally {
        setPerformanceBusy(false);
      }
      await loadPerformance();
    }
    $('performance-refresh').addEventListener('click', loadPerformance);
