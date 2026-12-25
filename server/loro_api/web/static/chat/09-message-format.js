// chat.html, part 09: Times, step labels, copying, Markdown formatting and the model picker.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // The server sends `label` and `icon` (one list for web and app); the table below is only a fallback.
    // Live stopwatch of the running turn: every element marked with its start time.
    setInterval(() => {
      document.querySelectorAll('[data-elapsed-from]').forEach(el => {
        const from = Number(el.dataset.elapsedFrom);
        el.textContent = from ? formatDuration((Date.now() - from) / 1000) : '';
      });
    }, 1000);

    function formatDuration(seconds) {
      const total = Math.max(0, Math.round(seconds));
      if (total < 60) return `${total}s`;
      const minutes = Math.floor(total / 60);
      return minutes < 60 ? `${minutes}m ${total % 60}s` : `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
    }

    // Clock time of a step and, when it took a moment, how long: "14:32:05 · 3s".
    function stepClock(step) {
      if (!step.startedMs) return '';
      const clock = new Date(step.startedMs).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      const seconds = step.endedMs ? (step.endedMs - step.startedMs) / 1000 : 0;
      return seconds >= 1 ? `${clock} · ${formatDuration(seconds)}` : clock;
    }

    // Short time of a message; the full date and time is its tooltip.
    function messageTime(m) {
      if (!m.createdMs) return '';
      const d = new Date(m.createdMs);
      const short = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      const full = d.toLocaleString([], { dateStyle: 'full', timeStyle: 'medium' });
      // CAP-17: how long the turn worked, at the foot of its answer.
      const worked = m.role === 'assistant' && m.durationSeconds >= 5 ? ` · ${LoroI18n.t('Worked')} ${formatDuration(m.durationSeconds)}` : '';
      return `<span class="msg-time" title="${esc(full)}">${esc(short + worked)}</span>`;
    }

    function withStepTime(step, rowHtml) {
      const clock = stepClock(step);
      if (!clock || !rowHtml) return rowHtml;
      return `<div class="step-has-time relative">${rowHtml}<span class="step-time" title="${esc(LoroI18n.t('Time of this step'))}">${esc(clock)}</span></div>`;
    }

    function formatStepEvent(rawTitle, rawDetail, label, icon) {
      const toolMap = {
        read_file: { label: LoroI18n.t('Reading'), icon: 'description' },
        view_file: { label: LoroI18n.t('Reading'), icon: 'description' },
        edit_file: { label: LoroI18n.t('Editing'), icon: 'edit' },
        write_file: { label: LoroI18n.t('Writing'), icon: 'note_add' },
        run_command: { label: LoroI18n.t('Running'), icon: 'terminal' },
        manage_task: { label: LoroI18n.t('Managing task'), icon: 'tune' },
        call_mcp_tool: { label: 'MCP', icon: 'extension' },
        search_web: { label: LoroI18n.t('Searching the web'), icon: 'travel_explore' },
        grep_search: { label: LoroI18n.t('Searching the code'), icon: 'search' },
        find_by_name: { label: LoroI18n.t('Finding files'), icon: 'folder_open' },
        list_dir: { label: LoroI18n.t('Listing folder'), icon: 'folder' },
        invoke_subagent: { label: LoroI18n.t('Subagent'), icon: 'hub' },
        send_message: { label: LoroI18n.t('Internal message'), icon: 'mail' },
        update_steps: { label: LoroI18n.t('Updating plan'), icon: 'checklist' },
        ask_question: { label: LoroI18n.t('Asking'), icon: 'help' },
        schedule: { label: LoroI18n.t('Scheduling task'), icon: 'schedule' },
        thinking: { label: LoroI18n.t('Thinking…'), icon: 'psychology' },
        system_message: { label: LoroI18n.t('Preparing context…'), icon: 'memory' },
        ephemeral_message: { label: LoroI18n.t('Preparing context…'), icon: 'memory' },
        agent_response: { label: LoroI18n.t('Writing the answer…'), icon: 'auto_awesome' },
      };
      const meta = label ? { label, icon: icon || 'bolt' } : toolMap[rawTitle] || { label: rawTitle, icon: 'bolt' };
      let shortDetail = String(rawDetail || '').trim();
      if (shortDetail.startsWith('/')) {
        const parts = shortDetail.split('/').filter(Boolean);
        shortDetail = parts.length > 2 ? `…/${parts.slice(-2).join('/')}` : shortDetail;
      } else if (shortDetail.length > 90) {
        shortDetail = shortDetail.slice(0, 87) + '…';
      }
      const shortStatus = shortDetail && rawTitle !== 'system_message' && rawTitle !== 'ephemeral_message' && rawTitle !== 'agent_response'
        ? `${meta.label} ${shortDetail}`
        : meta.label;
      return {
        toolName: rawTitle,
        label: meta.label,
        icon: meta.icon,
        detail: shortDetail,
        rawDetail: String(rawDetail || ''),
        shortStatus,
      };
    }

    function speakMsg(idx) {
      const m = messages[idx];
      if (!m || !m.text) return;
      if (speaking && speakingMsg === idx) { stopLiveAudio(); return; } // the same button stops it
      stopLiveAudio();
      speakingMsg = idx;
      speakText(m.text);
      speakingMsg = idx; // speakText starts by stopping what was being read, which clears it
      syncAutoTtsIcon();
    }

    function copyMsg(idx, btn) {
      const m = messages[idx];
      if (!m || !m.text) return;
      LoroSafe.copy(m.text).then((done) => {
        const ic = btn.querySelector('.material-symbols-outlined');
        if (ic) {
          ic.textContent = done ? 'check' : 'error';
          setTimeout(() => { ic.textContent = 'content_copy'; }, 1500);
        }
        if (!done) window.LoroToast?.show({ icon: 'error', message: LoroI18n.t('Could not copy') });
      });
    }

    function copyCodeBlock(btn) {
      const pre = btn.closest('.code-card')?.querySelector('code');
      if (!pre) return;
      LoroSafe.copy(pre.textContent).then((done) => {
        const lbl = btn.querySelector('.copy-lbl');
        if (lbl) {
          lbl.textContent = LoroI18n.t(done ? 'Copied' : 'Could not copy');
          setTimeout(() => { lbl.textContent = LoroI18n.t('Copy'); }, 1500);
        }
      });
    }

    /** Loro's own blocks at the end of an answer (name, memory, skill), also while it is still being written. */
    function withoutInternalBlocks(text) {
      if (!/\[\[(?:LORO|VOXNODE):/.test(text)) return text; // compat: VOXNODE = marks saved before the rename
      return text.replace(/^[ \t]*\[\[(?:LORO|VOXNODE):[^\n]*\]\][\s\S]*?(?:^[ \t]*\[\[\/(?:LORO|VOXNODE)\]\][ \t]*$\n?|(?![\s\S]))/gm, '').trimEnd(); // compat
    }

    function formatSimpleMd(str) {
      // `src/app.py` or `chat.html:120`: a path with a common extension and, optionally, a line number.
      const FILE_REFERENCE = /^[\w.@\-]+(?:\/[\w.@\-]+)*\.(?:py|js|mjs|ts|tsx|jsx|kt|java|html|css|json|ya?ml|toml|md|txt|sh|sql|xml|gradle|kts|swift|go|rs|rb|php|c|h|cpp|hpp|cs|lua|ini|cfg|conf|lock|properties|svg)(?::\d+)?$/;
      const blocks = [];
      let s = String(str || '').replace(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g, (_, lang, code) => {
        const idx = blocks.length;
        let rich = null;
        if ((lang || '').toLowerCase() === 'mermaid') {
          blocks.push(`<div class="my-2 rounded-xl bg-surface-container-high border border-outline-variant p-3 overflow-x-auto"><div class="mermaid">${esc(code.trim())}</div></div>`);
        } else if (window.LoroRich && LoroRich.isRich(lang) && (rich = LoroRich.render(lang, code, LoroI18n.t))) {
          blocks.push(rich); // CAP-22: a chart or buttons drawn by Loro; the block's text stays in the message
        } else {
          const richNote = window.LoroRich && LoroRich.isRich(lang)
            ? `<p class="px-4 py-1 font-label text-[11px] text-on-surface-variant border-t border-outline-variant">${LoroI18n.t('Loro could not draw this block, so it is shown as code.')}</p>` : '';
          blocks.push(`
          <div class="code-card rounded-md bg-surface-container-low border border-outline-variant overflow-hidden my-2">
            <div class="flex items-center justify-between px-4 py-1.5 bg-surface-container border-b border-outline-variant">
              <span class="font-code text-[11px] text-on-surface-variant">${esc(lang || LoroI18n.t('code'))}</span>
              <button type="button" onclick="copyCodeBlock(this)" class="btn btn-ghost btn-sm inline-flex items-center gap-1 text-on-surface-variant">
                <span class="material-symbols-outlined text-[14px]" aria-hidden="true">content_copy</span>
                <span class="copy-lbl">${LoroI18n.t('Copy')}</span>
              </button>
            </div>
            <pre class="p-4 font-code text-[13px] text-on-surface leading-relaxed ${(lang || '').trim() && !/^(text|txt|plain|plaintext|markdown|md)$/i.test(lang) ? 'overflow-x-auto' : 'whitespace-pre-wrap break-words'}"><code data-lang="${esc((lang || '').toLowerCase())}">${esc(code.replace(/\n$/, ''))}</code></pre>${richNote}
          </div>`);
        }
        return `\u0000BLOCK${idx}\u0000`;
      });

      const unescapeHtml = (v) => v.replace(/&(amp|lt|gt|quot|#39|#96);/g, (_, e) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'", '#96': '`' })[e]);
      const inlineFmt = (raw) => {
        // Link addresses are set aside while the rest is formatted, so ** or ` inside them stay as they are.
        const tags = [];
        const keep = (html) => `\u0001${tags.push(html) - 1}\u0001`;
        let t = esc(raw);
        t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+|file:\/\/[^)\s]+)\)/g, (_, label, href) => {
          if (href.startsWith('file://')) {
            let cleanPath = unescapeHtml(href.replace(/^file:\/\//, '').split('#')[0]);
            try { cleanPath = decodeURIComponent(cleanPath); } catch (_) {} // a literal "%" in the name
            return `${keep(`<button type="button" onclick="toggleRightPanel(true, 'diff', ${jsArg(cleanPath)})" class="btn btn-ghost btn-sm inline-flex items-center gap-1 text-primary">`)}${label}${keep('</button>')}`;
          }
          return `${keep(`<a href="${href}" target="_blank" rel="noopener noreferrer" class="text-primary underline hover:opacity-80">`)}${label}${esc(LoroSafe.misleadingLinkNote(unescapeHtml(label), unescapeHtml(href)))}${keep('</a>')}`;
        });
        t = t.replace(/&#96;((?:(?!&#96;).)+)&#96;/g, (_, code) => {
          // A project file named in code opens in the editor panel when clicked.
          const file = FILE_REFERENCE.test(code) && !/^https?:/.test(code);
          return keep(file
            ? `<code data-chat-file="${code}" title="${esc(LoroI18n.t('Open'))}" class="font-code text-[13px] text-primary bg-surface-container px-1.5 py-0.5 rounded cursor-pointer hover:underline">${code}</code>`
            : `<code class="font-code text-[13px] text-primary bg-surface-container px-1.5 py-0.5 rounded">${code}</code>`);
        });
        t = t.replace(/\*\*([^*]+)\*\*/g, '<strong class="font-semibold text-on-surface">$1</strong>');
        t = t.replace(/(^|[^*])\*([^*]+)\*/g, '$1<em class="italic">$2</em>');
        return t.replace(/\u0001(\d+)\u0001/g, (_, n) => tags[Number(n)] ?? '');
      };

      const lines = s.split('\n');
      const out = [];
      let inUl = false;
      let inOl = false;
      let tableRows = [];

      const flushLists = () => {
        if (inUl) { out.push('</ul>'); inUl = false; }
        if (inOl) { out.push('</ol>'); inOl = false; }
      };
      const flushTable = () => {
        if (!tableRows.length) return;
        const rowsHtml = tableRows.map((row, rIdx) => {
          const cells = row.split('|').slice(1, -1).map(c => c.trim());
          if (rIdx === 1 && cells.every(c => /^:?-{2,}:?$/.test(c))) return '';
          const tag = rIdx === 0 ? 'th' : 'td';
          const cls = rIdx === 0
            ? 'px-3 py-2 text-left font-label text-[12px] font-semibold text-on-surface bg-surface-container border-b border-outline-variant'
            : 'px-3 py-2 text-[13px] text-on-surface-variant border-b border-outline-variant/60';
          return `<tr>${cells.map(c => `<${tag} class="${cls}">${inlineFmt(c)}</${tag}>`).join('')}</tr>`;
        }).filter(Boolean).join('');
        out.push(`<div class="overflow-x-auto rounded-lg border border-outline-variant my-2"><table class="w-full border-collapse">${rowsHtml}</table></div>`);
        tableRows = [];
      };

      for (const line of lines) {
        const trimmed = line.trim();
        if (/^\u0000BLOCK\d+\u0000$/.test(trimmed)) {
          flushLists(); flushTable();
          out.push(trimmed);
          continue;
        }
        if (/^\|.*\|$/.test(trimmed)) {
          flushLists();
          tableRows.push(trimmed);
          continue;
        } else {
          flushTable();
        }
        if (/^###\s+/.test(trimmed)) {
          flushLists();
          out.push(`<h3 class="font-title text-[16px] font-semibold text-on-surface pt-2">${inlineFmt(trimmed.slice(4))}</h3>`);
        } else if (/^##\s+/.test(trimmed)) {
          flushLists();
          out.push(`<h2 class="font-title text-[18px] font-semibold text-on-surface pt-2">${inlineFmt(trimmed.slice(3))}</h2>`);
        } else if (/^#\s+/.test(trimmed)) {
          flushLists();
          out.push(`<h1 class="font-title text-[20px] font-semibold text-on-surface pt-2">${inlineFmt(trimmed.slice(2))}</h1>`);
        } else if (/^>\s?/.test(trimmed)) {
          flushLists();
          out.push(`<blockquote class="border-l-2 border-primary/60 pl-3 text-on-surface-variant italic">${inlineFmt(trimmed.replace(/^>\s?/, ''))}</blockquote>`);
        } else if (/^[-*]\s+/.test(trimmed)) {
          if (inOl) { out.push('</ol>'); inOl = false; }
          if (!inUl) { out.push('<ul class="list-disc pl-5 space-y-1">'); inUl = true; }
          out.push(`<li>${inlineFmt(trimmed.replace(/^[-*]\s+/, ''))}</li>`);
        } else if (/^\d+\.\s+/.test(trimmed)) {
          if (inUl) { out.push('</ul>'); inUl = false; }
          if (!inOl) { out.push('<ol class="list-decimal pl-5 space-y-1">'); inOl = true; }
          out.push(`<li>${inlineFmt(trimmed.replace(/^\d+\.\s+/, ''))}</li>`);
        } else if (!trimmed) {
          flushLists();
          out.push('<div class="h-1.5"></div>');
        } else {
          flushLists();
          out.push(`<p>${inlineFmt(line)}</p>`);
        }
      }
      flushLists();
      flushTable();

      return out.join('').replace(/\u0000BLOCK(\d+)\u0000/g, (_, i) => blocks[Number(i)]);
    }

    // Model, Effort, Mode Modal
    function openModelModal() {
      if (LoroOrch.isActive()) { LoroOrch.quotasPanel(); return; }
      const groups = groupBaseModels(modelsList);
      const activeGroup = getActiveModelGroup(groups);
      const activeVar = activeGroup
        ? (activeGroup.variants.find(v => v.item.id === activeModel) || activeGroup.variants[0])
        : null;

      const mList = document.getElementById('modal-models-list');
      mList.innerHTML = groups.map(g => {
        const active = activeGroup && g.baseName === activeGroup.baseName;
        const levelsSummary = g.variants.map(v => v.level).filter(l => l !== 'Default').join(' · ');
        return `<button type="button" data-model="${esc(g.baseName)}" aria-pressed="${Boolean(active)}" onclick="selectBaseModel(this.dataset.model)" class="btn h-auto min-h-0 flex-nowrap justify-between py-3 text-left font-normal ${active ? 'btn-secondary' : ''}">
          <div class="flex items-center gap-3 min-w-0">
            <span class="material-symbols-outlined text-[20px] ${active ? 'text-primary' : 'text-on-surface-variant'}" style="${active ? "font-variation-settings: 'FILL' 1;" : ''}" aria-hidden="true">auto_awesome</span>
            <div class="flex flex-col min-w-0">
              <span class="font-title text-[14px] font-semibold text-on-surface truncate">${esc(g.baseName)}${g.variants.some(v => v.item.local) ? ` <span class="rounded-full bg-success-container px-2 font-body text-[11px] font-normal text-on-success-container" title="${esc(LoroI18n.t('Runs on this computer: no quota.'))}" data-local-model>${esc(LoroI18n.t('Local'))}</span>` : ''}</span>
              ${levelsSummary ? `<span class="font-code text-[11px] text-on-surface-variant truncate">${esc(levelsSummary)}</span>` : ''}
            </div>
          </div>
          ${active ? '<span class="material-symbols-outlined text-[20px] text-primary shrink-0" aria-hidden="true">check_circle</span>' : ''}
        </button>`;
      }).join('') || `<div class="text-[13px] text-on-surface-variant">${esc(LoroI18n.t('No models loaded'))}</div>`;

      const effGroup = document.getElementById('modal-effort-group');
      const variants = activeGroup ? activeGroup.variants : [];
      document.getElementById('modal-effort-section').classList.toggle(
        'hidden', activeEngine === 'opencode' && variants.length < 2
      );
      if (variants.length > 1 || (variants.length === 1 && variants[0].level !== 'Default')) {
        effGroup.style.gridTemplateColumns = `repeat(${variants.length}, minmax(0, 1fr))`;
        effGroup.innerHTML = variants.map(v => {
          const active = activeVar && v.item.id === activeVar.item.id;
          const label = activeEngine === 'opencode' && v.level === 'Default' ? LoroI18n.t('Default') : v.level;
          return `<button type="button" data-model="${esc(v.item.id)}" data-effort="${esc(v.levelLower)}" onclick="selectEffortVariant(this.dataset.model, this.dataset.effort)" class="tab ${active ? 'tab-active' : ''}">${esc(label)}</button>`;
        }).join('');
      } else if (activeEngine === 'opencode') {
        effGroup.replaceChildren();
      } else {
        const efforts = [
          { id: 'low', label: 'Low' },
          { id: 'medium', label: 'Medium' },
          { id: 'high', label: 'High' },
          { id: 'max', label: 'Max' },
        ];
        effGroup.style.gridTemplateColumns = 'repeat(4, minmax(0, 1fr))';
        effGroup.innerHTML = efforts.map(e => {
          const active = e.id === activeEffort;
          return `<button type="button" onclick="selectEffort(${jsArg(e.id)})" class="tab ${active ? 'tab-active' : ''}">${e.label}</button>`;
        }).join('');
      }

      const modes = [
        { id: 'auto', label: 'Auto', desc: LoroI18n.t('Runs directly'), icon: 'bolt' },
        { id: 'plan', label: 'Plan', desc: LoroI18n.t('Plans only'), icon: 'checklist' },
        { id: 'accept-edits', label: LoroI18n.t('Accept Edits'), desc: LoroI18n.t('Asks OK per file'), icon: 'verified' },
      ].filter(md => activeEngine !== 'opencode' || md.id !== 'accept-edits');
      const modeGroup = document.getElementById('modal-mode-group');
      modeGroup.style.gridTemplateColumns = `repeat(${modes.length}, minmax(0, 1fr))`;
      modeGroup.innerHTML = modes.map(md => {
        const active = md.id === activeMode;
        return `<button type="button" onclick="selectMode(${jsArg(md.id)})" class="btn h-auto min-h-0 flex-col flex-nowrap items-start gap-1 py-3 text-left font-normal ${active ? 'btn-secondary' : ''} justify-start">
          <div class="flex items-center gap-1 ${active ? 'text-secondary' : 'text-on-surface-variant'}">
            <span class="material-symbols-outlined text-[16px]" aria-hidden="true">${md.icon}</span>
            <span class="font-label text-[12px] font-medium text-on-surface">${md.label}</span>
          </div>
          <span class="font-body text-[11px] text-on-surface-variant">${md.desc}</span>
        </button>`;
      }).join('');

      const proj = projectsList.find(p => p.path === activeWorkdir);
      document.getElementById('modal-project-name').textContent = proj ? proj.label : (activeWorkdir.split('/').pop() || '—');
      document.getElementById('modal-project-path').textContent = activeWorkdir || '—';

      const dlg = document.getElementById('model-dialog');
      if (!dlg.open) {
        dlg.showModal();
        loadUsageSummary();
      }
      const selectedModel = mList.querySelector('[aria-pressed="true"]');
      if (selectedModel) mList.scrollTop = selectedModel.offsetTop - mList.offsetTop;
    }

    async function selectBaseModel(baseName) {
      const groups = groupBaseModels(modelsList);
      const grp = groups.find(g => g.baseName === baseName);
      if (!grp || !grp.variants.length) return;
      const preferredLevel = activeEngine === 'opencode' ? 'default' : activeEffort;
      const matched = grp.variants.find(v => v.levelLower === preferredLevel)
        || grp.variants.find(v => v.levelLower === 'medium')
        || grp.variants[0];
      activeModel = matched.item.id;
      await selectEffortVariant(matched.item.id, matched.levelLower);
    }

    async function selectEffortVariant(modelId, effLower) {
      activeModel = modelId;
      const patch = { model: activeModel };
      if (activeEngine !== 'opencode') {
        if (effLower && effLower !== 'default') activeEffort = effLower;
        patch.effort = activeEffort;
      }
      updateHeaderLabels();
      await updateSession(patch);
      openModelModal();
    }

    async function selectEffort(eff) {
      activeEffort = eff;
      updateHeaderLabels();
      await updateSession({ effort: eff });
      openModelModal();
    }

    async function selectMode(mode) {
      activeMode = mode;
      updateHeaderLabels();
      await updateSession({ mode });
      openModelModal();
    }

    /** «¿Qué me espera?»: the server says it in a sentence, without spending a turn. */
    async function sayWhatIsWaiting() {
      const res = await apiFetch('/inbox').catch(() => null);
      const data = res?.ok ? await res.json() : null;
      const text = data?.spoken || LoroI18n.t('Could not check “Waiting for you”.');
      if (isLiveOpen) LoroLive.say(text);
      else { window.LoroToast?.show({ icon: 'assignment', message: text }); speakText(text); }
    }

    // Dictation & Loro Live
    function handleVoiceCommand(text) {
      const phrase = text.trim().toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replace(/[.!?]+$/, '');
      if (/^[¿¡]?(que me esperan?|que tengo pendiente|que me he perdido|what is waiting for me|what's waiting for me|what did i miss)$/.test(phrase)) {
        sayWhatIsWaiting();
        return true;
      }
      const project = phrase.match(/^cambia (?:al|a) proyecto (.+)$/)?.[1];
      if (project) {
        const matches = projectsList.filter(item =>
          item.label.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '') === project);
        if (matches.length === 1) selectProject(matches[0].path);
        else LoroDialog.alert({ title: LoroI18n.t('Pick the project in the side menu.') });
        return true;
      }
      const commands = {
        'abre la consola': 'console', 'abre la terminal': 'console',
        'muestra los cambios': 'diff', 'abre git': 'diff', 'abre los cambios': 'diff',
        'abre los archivos': 'workspace', 'abre el explorador': 'workspace',
        'haz commit': 'commit', 'prepara un commit': 'commit',
      };
      const target = commands[phrase];
      if (!target) return false;
      if (isLiveOpen) closeLiveModal();
      if (target === 'commit') {
        setDiffSource('git');
        toggleRightPanel(true, 'diff');
        document.getElementById('rp-commit-box').classList.remove('hidden');
      } else {
        toggleRightPanel(true, target);
      }
      return true;
    }

    function initSpeechRecognition() {
      if (LoroVoiceInput.useMac()) return LoroVoiceInput.create();
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) return null;
      const rec = new SR();
      rec.lang = window.LoroI18n?.locale() || 'es-ES';
      rec.interimResults = true;
      rec.continuous = false;
      return rec;
    }

    function toggleDictation() {
      if (isDictating && recognition) {
        recognition.stop();
        return;
      }
      const rec = initSpeechRecognition();
      if (!rec) {
        LoroDialog.alert({ title: LoroI18n.t('Your browser does not support voice dictation (SpeechRecognition).') });
        return;
      }
      recognition = rec;
      isDictating = true;
      sendAfterDictation = false;  // a new dictation never inherits a «send» left from one that wrote nothing
      const btn = document.getElementById('dictate-btn');
      btn.classList.add('bg-error-container', 'text-on-error-container');
      const input = document.getElementById('prompt-input');
      const base = input.value ? input.value + ' ' : '';
      let dictated = '';
      const icon = btn.firstElementChild;
      const placeholder = input.placeholder;
      const idle = () => {
        icon.textContent = 'mic';
        icon.classList.remove('animate-spin');
        input.placeholder = placeholder;
      };
      // After the recording ends the Mac still takes a moment to write it: say so instead of looking stuck.
      rec.ontranscribing = () => {
        icon.textContent = 'progress_activity';
        icon.classList.add('animate-spin');
        input.placeholder = LoroI18n.t('Writing what you said…');
      };

      rec.onresult = (e) => {
        let transcript = '';
        for (let i = 0; i < e.results.length; i++) transcript += e.results[i][0].transcript;
        dictated = transcript;
        input.value = base + transcript;
      };
      rec.onend = () => {
        isDictating = false;
        idle();
        btn.classList.remove('bg-error-container', 'text-on-error-container');
        if (!base && handleVoiceCommand(dictated)) input.value = '';
        else if (sendAfterDictation) { sendAfterDictation = false; sendOrQueue(); }
      };
      rec.onerror = () => {
        sendAfterDictation = false;
        isDictating = false;
        idle();
        btn.classList.remove('bg-error-container', 'text-on-error-container');
      };
      rec.start();
    }

    // Right Panel (Diffs & Console)
    let rightPanelOpen = false;
    const toolsDesktop = matchMedia('(min-width: 1280px)');
    let toolsExpanded = getUiPreference('rp_expanded', 'false') === 'true';

    function syncToolsLayout() {
      const panel = document.getElementById('right-panel');
      const expanded = toolsDesktop.matches && toolsExpanded;
      const overlay = rightPanelOpen && (expanded || !toolsDesktop.matches);
      panel.toggleAttribute('data-expanded', expanded);
      panel.setAttribute('role', overlay ? 'dialog' : 'complementary');
      if (overlay) panel.setAttribute('aria-modal', 'true');
      else panel.removeAttribute('aria-modal');
      document.querySelector('.chat-main').inert = overlay;
      const sidebar = document.getElementById('sidebar');
      sidebar.inert = overlay || (!sidebarDocked.matches && !sidebar.classList.contains('open')) || document.documentElement.dataset.sidebar === 'collapsed';
      const button = document.getElementById('rp-expand-btn');
      const label = expanded ? LoroI18n.t('Back to the side panel') : LoroI18n.t('Expand tools');
      button.setAttribute('aria-pressed', String(expanded));
      button.setAttribute('aria-label', label);
      button.title = label;
      button.firstElementChild.textContent = expanded ? 'fullscreen_exit' : 'fullscreen';
    }

    function toggleToolsExpanded() {
      toolsExpanded = !toolsExpanded;
      setUiPreference('rp_expanded', toolsExpanded);
      syncToolsLayout();
    }

    toolsDesktop.addEventListener('change', () => {
      syncToolsLayout();
      if (rightPanelOpen && document.activeElement?.closest('.chat-main, #sidebar')) {
        document.getElementById('rp-close-btn').focus();
      }
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && rightPanelOpen && event.target.closest('#right-panel') && !document.querySelector('dialog[open]')) {
        event.preventDefault();
        toggleRightPanel(false);
      }
    });
    const pinnedToolTabs = ['diff', 'repo', 'console', 'workspace', 'context', 'tasks', 'artifacts', 'usage', 'memory', 'preview', 'live', 'team', 'orchestration'];
    const savedToolTab = getUiPreference('rp_tab', 'diff'); // the first project's own tab is read when the panel opens
    let rightPanelTab = pinnedToolTabs.includes(savedToolTab) ? savedToolTab : 'diff';
    const consoleHistory = [];
    let consoleHistIdx = -1;
