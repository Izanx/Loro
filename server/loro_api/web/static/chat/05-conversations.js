// chat.html, part 05: The conversation list (by project), the sidebar, opening a conversation and where it was left.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // MOV-07: the conversations of every project, one folding section per project.
    const groupByProject = () => getUiPreference('group_by_project', 'false') === 'true';
    const collapsedGroups = () => { try { return new Set(JSON.parse(getUiPreference('collapsed_groups', '[]'))); } catch (_) { return new Set(); } };
    function toggleConversationGroup(path) {
      const set = collapsedGroups();
      if (!set.delete(path)) set.add(path);
      setUiPreference('collapsed_groups', JSON.stringify([...set]));
      renderSidebarLists();
    }
    function openConversationSortMenu(anchor) {
      const on = groupByProject();
      LoroRecency.menu(anchor, 'conversations', renderSidebarLists, [{
        icon: on ? 'check_box' : 'check_box_outline_blank', label: LoroI18n.t('Group by project'), divider: true,
        run: () => { setUiPreference('group_by_project', !on); renderSidebarLists(); },
      }]);
    }

    // CAP-2: an orchestration's tasks (its executors' work) nested under it. The ones still working always show;
    // the finished ones unfold per parent, and tapping one opens its task, report and executor conversation.
    const openChildren = () => { try { return new Set(JSON.parse(getUiPreference('open_children', '[]'))); } catch (_) { return new Set(); } };
    function toggleConversationChildren(cid) {
      const set = openChildren();
      if (!set.delete(cid)) set.add(cid);
      setUiPreference('open_children', JSON.stringify([...set].slice(-50)));
      renderSidebarLists();
    }
    async function openConversationChild(cid, delegationId) {
      if (cid !== activeConversationId) await openConversation(cid);
      else dismissMenuOverlay();
      if (activeConversationId === cid) LoroOrch.showDelegation(delegationId);
    }

    // «Archivadas (N)»: open or closed, as the user left it (loro_archived_open).
    let showArchived = getUiPreference('archived_open', 'false') === 'true';
    function toggleArchivedList() {
      showArchived = !showArchived;
      setUiPreference('archived_open', showArchived);
      renderSidebarLists();
    }

    async function selectProject(path) {
      dismissMenuOverlay();
      const left = activeWorkdir;
      // The conversation on screen belongs to the project being left. One request does both, so a failure in between
      // cannot leave the server with the new folder and the old conversation (WEB-FU-07).
      const leaving = path !== left && Boolean(activeConversationId || isStreaming);
      if (!await updateSession(leaving ? { workdir: path, new_session: true } : { workdir: path })) return;
      if (leaving) {
        leaveRunningChat();
        activeConversationId = null;
        messages = [];
        renderMessages();
      }
      activeWorkdir = path;
      updateHeaderLabels();
      renderSidebarLists();
    }

    const sidebarDocked = window.matchMedia('(min-width: 768px)');
    function setSidebarCollapsed(collapsed, remember = true) {
      if (collapsed) document.documentElement.dataset.sidebar = 'collapsed';
      else delete document.documentElement.dataset.sidebar;
      if (remember) setUiPreference('sidebar_collapsed', collapsed);
      const sidebar = document.getElementById('sidebar');
      sidebar.inert = collapsed || document.querySelector('.chat-main').inert;
      document.getElementById('sidebar-toggle').setAttribute('aria-expanded', String(!collapsed));
    }

    // After going somewhere, the phone's menu closes; the tablet's and desktop's stays as the user left it.
    function dismissMenuOverlay() {
      if (!sidebarDocked.matches) toggleSidebar(false);
    }

    function toggleSidebar(open) {
      if (sidebarDocked.matches) {  // tablet and desktop: the menu folds away
        setSidebarCollapsed(!open);
        return;
      }
      const sidebar = document.getElementById('sidebar');
      sidebar.classList.toggle('open', open);
      sidebar.inert = !open || document.querySelector('.chat-main').inert;
      document.getElementById('sb-backdrop').classList.toggle('hidden', !open);
      document.getElementById('sidebar-toggle').setAttribute('aria-expanded', String(open));
      if (open) [...sidebar.querySelectorAll('button, a[href], input')].find((el) => !el.disabled && el.offsetParent !== null)?.focus();  // WEB84-08: the focus goes into the menu (the first visible control)
      setUiPreference('sidebar_open', open);
    }

    // WEB84-08: on the phone the open menu closes with Escape.
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && !sidebarDocked.matches && document.getElementById('sidebar').classList.contains('open') && !document.querySelector('dialog[open]')) {
        toggleSidebar(false);
        document.getElementById('sidebar-toggle')?.focus();
      }
    });

    // A search hit may belong to another engine: switch to it first, then open the conversation.
    /** The engine a conversation belongs to, from what the page knows (its tab, the activity board, the list), or ''. */
    function engineOf(cid) {
      if (!cid) return '';
      const listed = conversationsList.find(c => c.id === cid);
      return LoroTabs.list().find(tab => tab.id === cid)?.engine
        || activity.find(item => item.conversation_id === cid)?.engine
        || (listed ? listed.engine || activeEngine : '');
    }

    /** The one way to open a conversation: always with its own engine, switching to it first when needed.
     *  (Opening it with the engine on screen used to show it empty and tie it to the wrong engine.) */
    async function openSearchResult(cid, engine) {
      engine = engine || engineOf(cid);
      // From the orchestrator to an engine's chat too, and back: each opens in its own history (review 1.0).
      if (engine && engine !== activeEngine) {
        await selectEngine(engine, { conversationId: cid });
        return;
      }
      return openConversation(cid);
    }

    async function openConversation(cid, activate = true) {
      try {
        await loadConversationMessages(cid, activate);
      } finally {
        if (chatLoading) {
          chatLoading = false;
          if (!messages.length) renderMessages();
        }
      }
    }

    // MOV-11: each conversation remembers where it was left: the place in its text and the tools panel.
    const viewKey = (cid) => `${activeEngine}:${cid}`;
    function readConversationViews() {
      try { return JSON.parse(getUiPreference('conversation_views', '{}')) || {}; } catch (_) { return {}; }
    }
    let viewSaveTimer = null;
    function saveConversationView(now = false) {
      clearTimeout(viewSaveTimer);
      const write = () => {
        const cid = activeConversationId;
        const scroller = document.getElementById('chat-scroll');
        if (!cid || chatLoading || !messages.length || !scroller) return;
        const views = readConversationViews();
        const key = viewKey(cid);
        delete views[key]; // saved last, so the oldest ones are dropped first
        views[key] = {
          top: Math.round(scroller.scrollTop),
          bottom: scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 140,
          panel: rightPanelOpen, tab: rightPanelTab,
        };
        const keep = Object.fromEntries(Object.entries(views).slice(-80));
        setUiPreference('conversation_views', JSON.stringify(keep));
      };
      if (now === true) write();
      else viewSaveTimer = setTimeout(write, 500);
    }
    function resumeConversationView(cid) {
      const view = readConversationViews()[viewKey(cid)];
      if (!view) return;
      if (typeof view.panel === 'boolean' && view.panel !== rightPanelOpen) toggleRightPanel(view.panel, view.panel ? view.tab : null);
      if (view.bottom || !Number.isFinite(view.top)) return;
      const scroller = document.getElementById('chat-scroll');
      stickToEnd = false;
      requestAnimationFrame(() => { scroller.scrollTop = Math.min(view.top, scroller.scrollHeight); });
    }

    // The conversation that failed to load stays on screen with a way to try again, not as an empty chat.
    let chatLoadError = null;
    let openSeq = 0; // the latest conversation asked for wins when several are asked for quickly
    // Grows each time a turn starts on screen (sent here, or a queued message the server sends). A history that was
    // being loaded meanwhile must not wipe that turn's bubbles: it was read before the turn existed (21-dic).
    let liveTurnEpoch = 0;
    /** The bubbles of turns that began after `epoch`, to put back after a history read before them. */
    function liveTurnBubbles(epoch) {
      if (epoch === liveTurnEpoch) return [];
      const first = messages.findIndex((m) => (m.liveEpoch || 0) > epoch);
      return first < 0 ? [] : messages.slice(first);
    }
    let lastSessionStatus = 0;

    function retryLoadConversation() {
      const cid = chatLoadError?.cid || activeConversationId;
      if (cid) openConversation(cid, false).catch(() => {});
    }

    function keepLiveTurnError(remote) {
      const last = messages.at(-1);
      if (last?.turnOutcome !== 'error' && last?.turnOutcome !== 'quota') return false;
      const prompt = messages.slice(0, -1).reverse().find(m => m.role === 'user');
      const latest = remote.findLastIndex(m => m.role === 'user');
      if (latest < 0) return true;
      const started = Date.parse(remote[latest].created_at);
      if (started > last.createdMs) return false;
      // Some engines round timestamps to the minute. If they saved this prompt and then a different
      // one in that minute, history still establishes which turn came last.
      if (prompt && (remote[latest].text || '').trim() !== prompt.text.trim()) {
        const minute = Math.floor(prompt.createdMs / 60000) * 60000;
        if (started >= minute && remote.slice(0, latest).some(m =>
          m.role === 'user' && (m.text || '').trim() === prompt.text.trim() && Date.parse(m.created_at) >= minute)) return false;
      }
      return true;
    }

    async function loadConversationMessages(cid, activate) {
      if (isSwitchingEngine && activate) return;
      if (LoroOrch.isActive()) return openOrchestration(cid, activate);
      const requestEngineChange = engineChange;
      const seq = activate ? ++openSeq : openSeq;
      const epoch = liveTurnEpoch;
      if (activate) {
        dismissMenuOverlay();
        if (isStreaming && cid === activeConversationId) return; // already showing the working chat
        saveConversationView(true);
        saveDraftForConversation(activeConversationId);
        chatLoadError = null;
        if (!await updateSession({ conversation_id: cid })) {
          if (seq !== openSeq) return;
          if (lastSessionStatus === 404) {
            LoroTabs.forget(cid, activeEngine);
            window.LoroToast?.show({ icon: 'info', message: LoroI18n.t('That conversation no longer exists.') });
            loadConversations();
          } else {
            window.LoroToast?.show({ icon: 'error', message: LoroI18n.t('Could not open the conversation.') });
          }
          return;
        }
        if (seq !== openSeq) return; // another conversation was chosen while this one was being opened
        leaveRunningChat();
        activeConversationId = cid;
        restoreDraftForConversation(cid);
        messages = [];
        chatLoading = true;
        renderMessages();
      }
      let res;
      try {
        res = await apiFetch(`/conversations/${encodeURIComponent(cid)}/messages?limit=60${myEngine() ? `&engine=${encodeURIComponent(myEngine())}` : ''}`);
      } catch (error) {
        res = { ok: false };
      }
      if (requestEngineChange !== engineChange || activeConversationId !== cid) return;
      if (!res.ok) {
        const title = LoroI18n.t('Could not load the conversation history.');
        if (!activate) throw new Error(title);
        messages = [];
        chatLoading = false;
        chatLoadError = { cid };
        renderMessages();
        return;
      }
      chatLoadError = null;
      const data = await res.json();
      chatLoading = false;
      if (requestEngineChange !== engineChange || activeConversationId !== cid) return;
      // Loro opened this conversation by itself to review a change: say so, or a new chat would appear unexplained.
      conversationTags = { cid, engine: activeEngine, review: data.automatic_review === true, label: data.review_label || '', copy: data.in_copy === true };
      showConversationTags();
      if (!activate && (isStreaming || keepLiveTurnError(data.messages || []))) return;
      stickToEnd = true;
      const savedActivity = readActivityViews();
      const live = liveTurnBubbles(epoch);
      messages = (data.messages || []).map(m => {
        const mappedSteps = [];
        for (const st of (m.steps || [])) {
          if (st.kind === 'thought' && st.text) {
            mappedSteps.push({ kind: 'thought', icon: 'psychology', label: LoroI18n.t('Reasoning'), detail: st.text, rawDetail: st.text });
          } else if (st.kind === 'tool' && st.tool_name) {
            const formatted = formatStepEvent(st.tool_name, st.detail || '', st.label, st.icon);
            mappedSteps.push({
              kind: 'tool', ...formatted, key: `history-${mappedSteps.length}`,
              output: st.output || '', paths: st.paths || [], command: st.command || '',
              exitCode: st.exit_code, phase: st.step_state || '',
              startedMs: Date.parse(st.started_at) || 0, endedMs: Date.parse(st.ended_at) || 0,
            });
          }
        }
        let dur = m.duration_seconds ? Math.max(1, Math.round(m.duration_seconds)) : null;
        if (dur === null && m.started_at && m.created_at) {
          const ms = Date.parse(m.created_at) - Date.parse(m.started_at);
          if (ms > 0) dur = Math.max(1, Math.round(ms / 1000));
        }
        const view = savedActivity[activityViewId(m)];
        const openSteps = Array.isArray(view?.openSteps) ? view.openSteps : [];
        for (const index of openSteps) {
          if (mappedSteps[index]) mappedSteps[index].expanded = true;
        }
        return {
          role: m.role,
          createdMs: Date.parse(m.created_at) || 0,
          text: m.text,
          atts: m.attachments || [],
          steps: mappedSteps,
          checklist: m.checklist || [],
          compacted: Boolean(m.compacted),
          questions: m.questions || [],
          subagents: LoroSubagents.mergeAll([], m.subagents),
          teamOpen: typeof view?.team === 'boolean' ? view.team : undefined,
          openGroups: Array.isArray(view?.groups) ? view.groups : [],
          artifacts: m.artifacts || [],
          sandbox: m.sandbox ? { ...m.sandbox, state: null } : undefined,
          proof: m.proof || undefined,
          contract: m.contract || undefined,
          tokens: m.tokens || 0,
          processedTokens: m.processed_tokens || 0,
          durationSeconds: dur,
          streaming: false,
          stepsExpanded: view?.expanded ?? activityExpandedByDefault(),
        };
      });
      if (live.length) {
        // The history may already hold the new message and the answer so far (the engine writes both down as it
        // goes): the live bubbles replace that copy, or the turn shows twice.
        const lastUser = [...messages].reverse().find((m) => m.role === 'user');
        const at = lastUser ? messages.lastIndexOf(lastUser) : -1;
        const sameTurn = live[0].role === 'user' && lastUser && lastUser.text === live[0].text
          && messages.slice(at + 1).every((m) => m.role === 'assistant');
        if (sameTurn) messages.splice(at + 1);
        messages.push(...(sameTurn ? live.slice(1) : live));
      }
      renderMessages();
      resumeConversationView(cid);
      renderSidebarLists();
      LoroRelay.showTaskLinks();
      LoroRelay.showInterrupted();
      if (isSwitchingEngine) return;
      try {
        const stRes = await apiFetch(statusPath(cid));
        if (stRes.ok) {
          const st = await stRes.json();
          if (requestEngineChange === engineChange && activeConversationId === cid && st.active_run && st.active_run.running && st.active_run.conversation_id === cid) {
            attachToActiveRun(st.active_run);
          }
        }
      } catch (_) {}
    }

    // `stopConversation`: the turn only waits for background commands, so the toast can also end them.
    function offerToFollowRun(message, stopConversation = '') {
      if (!window.LoroToast) return;
      LoroToast.show({
        icon: 'sync',
        message,
        secondary: stopConversation ? {
          label: LoroI18n.t('Stop the commands'),
          run: () => apiFetch(`/chat/cancel?conversation_id=${encodeURIComponent(stopConversation)}`, { method: 'POST' }).catch(() => {}),
        } : null,
        action: {
          label: LoroI18n.t('Follow'),
          run: async () => {
            try {
              const run = (await (await apiFetch('/status', { cache: 'no-store' })).json()).active_run;
              if (!run || !run.running) LoroToast.show({ icon: 'check_circle', message: LoroI18n.t('The task has already finished.') });
              else if (run.conversation_id) await openSearchResult(run.conversation_id, run.engine || '');
              else attachToActiveRun(run);
            } catch (_) {
              LoroToast.show({ icon: 'error', message: LoroI18n.t('Could not open the task. Check the connection.') });
            }
          },
        },
      });
    }

    // «Automatic review» and «Separate copy» belong to one conversation of one engine: any other shows none.
    let conversationTags = null;
    function showConversationTags() {
      const mine = conversationTags && conversationTags.cid === activeConversationId && conversationTags.engine === activeEngine ? conversationTags : null;
      document.getElementById('automatic-review-tag')?.classList.toggle('hidden', !mine?.review);
      // «Automatic review» or «Cross review», already in the server's language.
      if (mine?.label) document.getElementById('automatic-review-text').textContent = mine.label;
      document.getElementById('in-copy-tag')?.classList.toggle('hidden', !mine?.copy);
    }

    async function openOrchestration(cid, activate) {
      const requestEngineChange = engineChange;
      if (activate) {
        saveDraftForConversation(activeConversationId);
        dismissMenuOverlay();
        LoroOrch.stopFollowing();
        leaveRunningChat();
        activeConversationId = cid;
        restoreDraftForConversation(cid);
      }
      let data;
      try {
        data = await LoroOrch.openConversation(cid);
      } catch (error) {
        if (!activate) throw error;
        messages = [];
        renderMessages();
        await LoroDialog.alert({ title: LoroI18n.t('Could not load the orchestrator conversation.'), message: error.message });
        return;
      }
      if (requestEngineChange !== engineChange || activeConversationId !== cid) return;
      messages = data.messages.map(m => ({ ...m, stepsExpanded: activityExpandedByDefault() }));
      if (data.orchestration?.workdir) {
        activeWorkdir = data.orchestration.workdir;
        openOrchestrationWorkdir = { id: cid, workdir: data.orchestration.workdir };
        updateHeaderLabels();
        window.LoroKnowledge?.refresh(); // C-79: Knowledge opened before the folder arrived
      }
      renderMessages();
      renderSidebarLists();
      LoroRelay.showTaskLinks();
      if (data.running) LoroOrch.follow(cid);
    }

    let activeRunPollTimer = null;

    let openInboxRefresh = null;
    function refreshInboxAfterResolution() {
      if (openInboxRefresh) openInboxRefresh();
      else refreshInboxBadge();
    }

    // «Actividad»: what waits for the user (UI-01 «Te esperan») and, below, what has happened, from the server.
    async function openInbox() {
      const panel = LoroDialog.panel({ title: LoroI18n.t('Activity'), subtitle: LoroI18n.t('What waits for you and what has happened'), icon: 'inbox', width: 620 });
      const ui = LoroDialog.ui;
      const heading = 'font-label text-[12px] font-semibold uppercase tracking-wide text-on-surface-variant';
      panel.body.innerHTML = LoroLoading.block(LoroI18n.t('Checking…'));
      let items = [];
      const history = [];
      let next = null;
      const loadHistory = async () => {
        const res = await apiFetch(`/activity${next ? `?before=${encodeURIComponent(next)}` : ''}`, { cache: 'no-store' });
        if (!res.ok) throw new Error(String(res.status));
        const page = await res.json();
        history.push(...(page.items || []));
        next = page.next || null;
      };
      let itemsRequest = 0;
      const loadItems = async () => {
        const request = ++itemsRequest;
        const res = await apiFetch('/inbox', { cache: 'no-store' });
        if (!res.ok) throw new Error(String(res.status));
        const page = await res.json();
        if (request !== itemsRequest || !panel.dialog.open) return;
        items = page.items || [];
        window.voxInboxCount = items.filter(item => item.kind !== 'proposals').length;
        updatePendingProposalsBadge();
        const waiting = panel.body.querySelector('[data-inbox-waiting]');
        if (waiting) waiting.innerHTML = waitingRows();
        // A post that reads its report aloud: the newest one not yet heard on this device, once.
        const spoken = JSON.parse(localStorage.getItem('loro_reports_heard') || '[]');
        const report = items.find(item => item.speech && !spoken.includes(item.run_id));
        if (report && typeof speakText === 'function') {
          localStorage.setItem('loro_reports_heard', JSON.stringify([...spoken, report.run_id].slice(-30)));
          speakText(report.speech);
        }
      };
      const refresh = () => loadItems().catch(() => {});
      /** Apply or ignore a proposed team adjustment from the activity list; it goes from both places. */
      const sameAdjustment = (a, b) => JSON.stringify(a.action) === JSON.stringify(b.action);
      async function decideAdjustment(item, apply, button) {
        if (item.deciding) return;  // Apply and Ignore of one row are never both in flight
        item.deciding = true;
        const row = button.closest('article');
        const rowButtons = row ? [...row.querySelectorAll('button')] : [button];
        rowButtons.forEach(b => { b.disabled = true; });
        const { type, ...fields } = item.action;
        const base = type === 'capability' ? '/orchestrator/suggestions/capability' : '/orchestrator/suggestions';
        button.disabled = true;
        try {
          const res = await apiFetch(`${base}/${apply ? 'apply' : 'dismiss'}`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(apply || type === 'capability' ? fields : { executor_id: fields.executor_id, area: fields.area }),
          });
          if (!res.ok) throw new Error(String(res.status));
        } catch (_) {
          item.deciding = false;
          rowButtons.forEach(b => { b.disabled = false; });
          LoroToast.show({ icon: 'error', message: LoroI18n.t('Could not complete') });
          refresh();  // it may be decided elsewhere or belong to another team: show what is waiting now
          return;
        }
        items = items.filter(other => !sameAdjustment(other, item));  // a refresh may have replaced the object meanwhile
        render();
        apiFetch('/inbox/count', { cache: 'no-store' }).then(res => res.ok ? res.json() : null)
          .then(count => updatePendingProposalsBadge(count?.pending_proposals)).catch(() => {});
      }
      openInboxRefresh = refresh;
      panel.dialog.addEventListener('close', () => {
        if (openInboxRefresh === refresh) openInboxRefresh = null;
      }, { once: true });
      try {
        await loadItems();
      } catch (_) {
        panel.body.innerHTML = `<p class="${ui.note('error')}">${LoroI18n.t('Could not check. Try again.')}</p>`;
        if (openInboxRefresh === refresh) openInboxRefresh = null;
        return;
      }
      let historyFailed = false;
      try { await loadHistory(); } catch (_) { historyFailed = true; }
      const labelFor = { permission: LoroI18n.t('Decide'), question: LoroI18n.t('Reply'), interrupted: LoroI18n.t('Open'), proposals: LoroI18n.t('Review'), changes: LoroI18n.t('Review'), background: LoroI18n.t('Open'), scheduled: LoroI18n.t('Open'), review: LoroI18n.t('Open'), undelivered: LoroI18n.t('Deliver now'), team_question: LoroI18n.t('Reply'), memories: LoroI18n.t('Review') };
      const engineName = (id) => enginesList.find(e => e.id === id)?.name || id;
      const historyRow = (entry, i) => {
        const when = Date.parse(entry.at) / 1000;
        return LoroActivityCards.historyCard(entry, i, {
          engineName, age: LoroRecency.age(when), fullDate: LoroRecency.fullDate(when), openable: Boolean(entry.open_conversation),
        });
      };
      function waitingRows() {
        return items.length ? items.map((item, i) => `
          <article class="${ui.card} flex items-center justify-between gap-3">
            <div class="min-w-0">
              <h3 class="font-title text-[14.5px] font-semibold text-on-surface">${item.kind === 'review' ? '<span class="material-symbols-outlined text-[17px] align-[-3px] mr-1" aria-hidden="true">search</span>' : ''}${LoroSafe.esc(item.title)}</h3>
              ${item.kind === 'background' && (item.team || []).length ? LoroActivityCards.teamRows(item, engineName)
                : item.detail ? `<p class="font-body text-[12.5px] text-on-surface-variant truncate">${LoroSafe.esc(item.detail)}</p>` : ''}
            </div>
            <span class="flex gap-2 shrink-0">
              ${item.action ? `<button type="button" data-adjust-ignore="${i}" class="${ui.secondary}">${LoroI18n.t('Ignore')}</button>` : ''}
              ${item.run_id ? `<button type="button" data-dismiss="${i}" class="${ui.secondary}">${item.kind === 'background' ? LoroI18n.t('Stop') : item.kind === 'team_question' ? LoroI18n.t('Leave for later') : LoroI18n.t('Discard')}</button>` : ''}
              <button type="button" data-inbox="${i}" class="${ui.primary}">${LoroSafe.esc(item.apply_label || labelFor[item.kind] || LoroI18n.t('Open'))}</button>
            </span>
          </article>`).join('') : `<p class="${ui.note('')}">${LoroI18n.t('Nothing is waiting for you.')}</p>`;
      }
      const render = () => {
        const past = historyFailed ? `<p class="${ui.note('error')}">${LoroI18n.t('Could not load what has happened.')}</p>`
          : history.length ? history.map(historyRow).join('') : `<p class="${ui.note('')}">${LoroI18n.t('Nothing has happened yet.')}</p>`;
        panel.body.innerHTML = `
          <section class="flex flex-col gap-2"><h2 class="${heading}">${LoroI18n.t('Waiting for you')}</h2><div class="flex flex-col gap-2" data-inbox-waiting>${waitingRows()}</div></section>
          <section class="flex flex-col gap-2"><h2 class="${heading}">${LoroI18n.t('What has happened')}</h2>${past}
            ${next ? `<button type="button" id="activity-more" class="${ui.secondary} self-center">${LoroI18n.t('Show older')}</button>` : ''}
          </section>`;
      };
      render();
      const openTarget = (engine, cid) => {
        panel.dialog.close();
        openSearchResult(cid, engine || '');
      };
      panel.body.addEventListener('click', async (event) => {
        if (event.target.closest('#activity-more')) {
          const scroll = panel.body.scrollTop;
          try { await loadHistory(); } catch (_) { historyFailed = true; }
          render();
          panel.body.scrollTop = scroll;
          return;
        }
        const foldButton = event.target.closest('[data-act-fold]');
        if (foldButton) {  // a fold of a card: it remembers the owner's choice and never opens the card
          const open = LoroActivityCards.toggle(foldButton.dataset.actFold);
          if (foldButton.classList.contains('act-more')) {
            panel.body.querySelector('[data-inbox-waiting]').innerHTML = waitingRows();
          } else {
            foldButton.setAttribute('aria-expanded', String(open));
            foldButton.nextElementSibling.hidden = !open;
          }
          return;
        }
        const ignore = event.target.closest('[data-adjust-ignore]');
        if (ignore) {
          const item = items[Number(ignore.dataset.adjustIgnore)];
          decideAdjustment(item, false, ignore);
          return;
        }
        const dismiss = event.target.closest('[data-dismiss]');
        if (dismiss) {
          const item = items[Number(dismiss.dataset.dismiss)];
          apiFetch('/inbox/dismiss', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ run_id: item.run_id }) })
            .then(res => {
              if (!res.ok) return;
              items = items.filter(other => other !== item);
              window.voxInboxCount = Math.max(0, Number(window.voxInboxCount || 0) - 1);
              updatePendingProposalsBadge();
              render();
            })
            .catch(() => {});  // WEB-19: offline or signed out: the item simply stays
          return;
        }
        const past = event.target.closest('[data-history]');
        if (past) {
          const entry = history[Number(past.dataset.history)];
          openTarget(entry.open_engine, entry.open_conversation);
          return;
        }
        const button = event.target.closest('[data-inbox]');
        if (!button) return;
        const item = items[Number(button.dataset.inbox)];
        if (item.action) {  // a team adjustment: decided here, the settings show it as done too
          decideAdjustment(item, true, button);
          return;
        }
        if (item.kind === 'proposals') {
          panel.dialog.close();
          if (item.target === 'orchestrator') LoroOrch.openSettings(); else openTool('memory');
          return;
        }
        if (item.kind === 'memories') {  // «N memories may be outdated»: the knowledge panel, on those
          panel.dialog.close();
          LoroKnowledge.showToReview();
          openTool('memory');
          return;
        }
        if (item.kind === 'team_question') {
          // CAP-13: a question of the team only the owner can answer; the row goes once it is answered.
          const sent = await LoroOrchLive.answerTeamQuestion(item.conversation_id, { id: item.question_id, question: item.question, options: item.options || [] });
          if (sent) {
            items = items.filter(other => other !== item);
            window.voxInboxCount = Math.max(0, Number(window.voxInboxCount || 0) - 1);
            updatePendingProposalsBadge();
            render();
          }
          return;
        }
        if (item.kind === 'undelivered') {
          // «Deliver now»: the server tries once and, if it fails, says why; the row stays until it is delivered.
          button.disabled = true;
          try {
            const res = await apiFetch(`/orchestrations/${encodeURIComponent(item.conversation_id)}/reports/${encodeURIComponent(item.report_id)}/deliver`, { method: 'POST' });
            if (!res.ok) {
              const why = (await res.json().catch(() => ({}))).detail;
              LoroToast.show({ icon: 'error', message: typeof why === 'string' && why ? why : LoroI18n.t('Could not deliver the report.') });
              return;
            }
          } catch (_) {
            LoroToast.show({ icon: 'error', message: LoroI18n.t('Could not deliver the report.') });
            return;
          } finally {
            button.disabled = false;
          }
          window.voxInboxCount = Math.max(0, Number(window.voxInboxCount || 0) - 1);
          updatePendingProposalsBadge();
          openTarget(item.engine, item.conversation_id);
          return;
        }
        if (item.target === 'automation') { location.href = '/setup#automatizacion'; return; }  // the engine check: its results are in Settings
        if (!item.conversation_id) { panel.dialog.close(); return; }
        openTarget(item.engine, item.conversation_id);
      });
    }

    /**
     * `/status` describing the turn of one conversation (the one on screen by default). A new chat, still without an id,
     * asks about its folder: then `active_run` is only the new conversation working there, never the shared session's
     * chat, which may be another client's (that showed this page's own turn as finished, or someone else's as its own).
     */
    function statusPath(cid = activeConversationId) {
      if (cid) return `/status?conversation_id=${encodeURIComponent(cid)}`;
      return activeWorkdir ? `/status?workdir=${encodeURIComponent(activeWorkdir)}&engine=${encodeURIComponent(activeEngine || '')}` : '/status';
    }

    function attachToActiveRun(run) {
      if (!run || !run.running) return;
      isStreaming = true;
      updateButtons();

      const lastUser = [...messages].reverse().find(m => m.role === 'user');
      const startedMs = Date.parse(run.started_at) || 0;
      // The prompt of this very turn: the same text, and not from long before it started (a «sigue» said twice).
      // An answer already finished before this run began belongs to an earlier turn with the same words (REV10-B11),
      // even when the prompt itself carries no date.
      const answeredBefore = (from) => startedMs > 0 && messages.slice(from + 1).some(
        m => m.role === 'assistant' && !m.streaming && m.createdMs && m.createdMs < startedMs - 2000);
      const ownPrompt = lastUser && run.prompt && lastUser.text === run.prompt
        && (!lastUser.createdMs || !startedMs || lastUser.createdMs >= startedMs - 30000)
        && !answeredBefore(messages.lastIndexOf(lastUser));
      if (run.prompt && !ownPrompt) {
        // A bubble still streaming belongs to the previous turn (its end was missed while offline): it closes.
        for (const m of messages) if (m.streaming) { m.streaming = false; m.status = null; }
        messages.push({ role: 'user', text: run.prompt, atts: [], steps: [], streaming: false, createdMs: startedMs || Date.now() });
      } else if (ownPrompt) {
        // The engine writes its answer down as it goes: the history holds this turn's text so far as a finished
        // message. The live bubble replaces it, or the same answer shows twice (one «worked», one running).
        const at = messages.lastIndexOf(lastUser);
        const after = messages.slice(at + 1);
        if (after.length && after.every(m => m.role === 'assistant' && !m.streaming)) messages.splice(at + 1);
      }

      if (run.task_state_resumed) LoroTaskState.mark(messages);

      const mappedSteps = (run.steps || []).map((st, position) => {
        if (st.kind === 'thought' && st.text) {
          return { kind: 'thought', icon: 'psychology', label: LoroI18n.t('Reasoning'), detail: st.text, rawDetail: st.text };
        }
        const f = formatStepEvent(st.tool_name || LoroI18n.t('Working'), st.detail || '', st.label, st.icon);
        return {
          kind: 'tool', ...f, key: `step-${st.step_index ?? position}`,
          output: st.output || '', paths: st.paths || [], command: st.command || '',
          exitCode: st.exit_code, phase: st.step_state || '',
          startedMs: Date.parse(st.started_at) || 0, endedMs: Date.parse(st.ended_at) || 0,
        };
      });

      let last = messages[messages.length - 1];
      if (!last || last.role !== 'assistant' || !last.streaming) {
        last = {
          role: 'assistant',
          text: run.text || '',
          steps: mappedSteps,
          checklist: run.checklist || [],
          questions: run.questions || [],
          subagents: LoroSubagents.mergeAll([], run.subagents),
          artifacts: run.artifacts || [],
          streaming: true,
          turnStartedMs: Date.parse(run.started_at) || Date.now(),
          status: run.status || LoroI18n.t('Running…'),
          pendingPermission: run.pending_permission_id,
          stepsExpanded: activityExpandedByDefault(),
        };
        LoroLoop.fromSnapshot(last, run);
        messages.push(last);
      } else {
        last.text = run.text || last.text;
        last.steps = mappedSteps.length ? mappedSteps : last.steps;
        if (run.checklist && run.checklist.length) last.checklist = run.checklist;
        if (run.questions && run.questions.length) last.questions = run.questions;
        if (run.subagents && run.subagents.length) last.subagents = LoroSubagents.mergeAll(last.subagents, run.subagents);
        if (run.artifacts && run.artifacts.length) last.artifacts = run.artifacts;
        last.status = run.status || last.status;
        last.pendingPermission = run.pending_permission_id;
        LoroLoop.fromSnapshot(last, run);
      }
      renderMessages();

      if (!activeRunPollTimer) {
        activeRunPollTimer = setInterval(pollActiveRun, 1500);
      }
    }

    // REV-069: while the socket or a replay stream feeds the reply, its events (and the `activity` event that ends
    // the turn, see refreshAfterActivity) say everything: the server is only asked now and then, in case it went quiet.
    const FED_RUN_CHECK_MS = 15000;
    let lastRunCheck = 0;
    async function pollActiveRun(force = false) {
      if (!sessionReady || !activeConversationId) {
        clearInterval(activeRunPollTimer);
        activeRunPollTimer = null;
        return;
      }
      const fed = (socketOwnsTurn && wsIsOpen()) || replayAbort;
      if (force !== true && fed && Date.now() - lastRunCheck < FED_RUN_CHECK_MS) return;
      lastRunCheck = Date.now();
      const askedFor = activeConversationId;
      const askedAtTurn = liveTurnEpoch;
      try {
        const res = await apiFetch(statusPath());
        if (!res.ok) return;
        const st = await res.json();
        // The owner may have moved to another conversation while this answer travelled: it says nothing about that one.
        // Nor does it about a turn of this same conversation that began meanwhile (REV10-B10).
        if (activeConversationId !== askedFor || liveTurnEpoch !== askedAtTurn) return;
        const run = st.active_run;
        if (run && run.running && run.conversation_id === activeConversationId) {
          // While the socket is open, its events are the truth; a status snapshot would only repeat them.
          if (!(socketOwnsTurn && wsIsOpen()) && !replayAbort) {
            attachToActiveRun(run);
            replayActiveRun();
          }
        } else {
          clearInterval(activeRunPollTimer);
          activeRunPollTimer = null;
          isStreaming = false;
          updateButtons();
          // Without taking the conversation again: a queued message may start in it right now (queue_started), and
          // the quiet load leaves alone a turn that began meanwhile.
          await openConversation(activeConversationId, false);
          loadConversations();
          loadUsageSummary();
        }
      } catch (_) {}
    }

    // REV-069: the server tells every open page over the socket when a turn starts, waits or ends, on any device
    // (`activity`); that is when the list, the open chat and «Waiting for you» are asked again. Coming back to the
    // tab or reconnecting the socket (events may have been missed) asks too, and a slow timer covers the rest
    // (a rename on another device).
    const FALLBACK_REFRESH_MS = 60000;
    let activityRefreshTimer = null;
    function refreshAfterActivity() {
      clearTimeout(activityRefreshTimer);  // one burst of events, one look
      activityRefreshTimer = setTimeout(() => {
        activityRefreshTimer = null;
        if (!sessionReady || document.hidden) return;  // on return, visibilitychange looks
        loadConversations().catch(() => {});
        syncActiveChat();
        refreshInboxBadge();
        if (activeRunPollTimer) pollActiveRun(true);
      }, 400);
    }
    setInterval(() => {
      if (sessionReady && !document.hidden) loadConversations().catch(() => {});
    }, FALLBACK_REFRESH_MS);

    // C-60: the open orchestration started or ended a turn this page does not stream (answered on another device,
    // a report taken by the principal): read it again, as `orchestration_update` does, so the card, «The principal
    // is working» and the answer follow. Only going from working to not working (or back) counts: opening it clears
    // its «Finished» mark and announces the board again, which must not open it once more (REV-069).
    let orchestrationTurnTimer = null;
    function orchestrationTurnMoved(before) {
      const cid = activeConversationId;
      if (!cid || !LoroOrch.isActive()) return;
      const working = (items) => ['running', 'waiting'].includes(items.find(item => item.conversation_id === cid)?.state);
      if (working(before) === working(activity)) return;
      clearTimeout(orchestrationTurnTimer);  // one burst of events (a report ending one turn and starting the next), one look
      orchestrationTurnTimer = setTimeout(() => {
        orchestrationTurnTimer = null;
        // A page that streams or follows the turn already sees it; `orchestration_update` may have opened it already.
        if (isStreaming || cid !== activeConversationId || !LoroOrch.isActive()) return;
        LoroOrch.rewind();
        runSeqShown = 0;
        openOrchestration(cid, false).catch(() => {});
      }, 400);
    }

    document.addEventListener('visibilitychange', () => {
      if (sessionReady && !document.hidden) loadConversations().catch(() => {});
    });

    // CAP-2: the tasks nested under each orchestration follow the `team` event (a task in the background starts,
    // ends or waits for a permission), and, while an orchestration works, the list is asked again now and then
    // (a task in the foreground and the time of the running ones).
    const teamKeys = new Map();
    let childrenRefreshTimer = null;
    function teamChanged(ev) {
      if (!LoroOrch.isActive()) return;
      const key = JSON.stringify((ev.team || []).map(row => [row.delegation_id, row.waiting, row.finished, row.failed]));
      if (teamKeys.get(ev.orchestration_id) === key) return;
      teamKeys.set(ev.orchestration_id, key);
      clearTimeout(childrenRefreshTimer);
      childrenRefreshTimer = setTimeout(() => loadConversations().catch(() => {}), 400);
    }
    setInterval(() => {
      if (sessionReady && !document.hidden && LoroOrch.isActive() && conversationsList.some(c => c.running)) {
        loadConversations().catch(() => {});
      }
    }, 15000);

    // Another device (the phone) may have added messages to the open chat while this one was idle or in the background.
    let syncingChat = false;
    let syncedChat = { cid: null, sig: '' };
    async function syncActiveChat() {
      if (syncingChat || !sessionReady || !activeConversationId || document.hidden) return;
      if (isStreaming || isSwitchingEngine || chatLoading || activeEngine === LoroOrch.ID) return;
      syncingChat = true;
      const cid = activeConversationId;
      try {
        const statusRes = await apiFetch(statusPath());
        if (statusRes.ok) {
          const run = (await statusRes.json()).active_run;
          if (run && run.running && run.conversation_id === cid) {
            if (!isStreaming && cid === activeConversationId) { attachToActiveRun(run); replayActiveRun(); }
            return;
          }
        }
        const res = await apiFetch(`/conversations/${encodeURIComponent(cid)}/messages?limit=4${myEngine() ? `&engine=${encodeURIComponent(myEngine())}` : ''}`);
        if (!res.ok || isStreaming || cid !== activeConversationId) return;
        const remote = (await res.json()).messages || [];
        const remoteLast = remote[remote.length - 1];
        const localLast = messages[messages.length - 1];
        const sig = remoteLast ? `${remote.length}|${remoteLast.role}|${(remoteLast.text || '').trim()}` : '';
        const known = syncedChat.cid === cid ? syncedChat.sig : null;
        syncedChat = { cid, sig };
        // Only what changed on the server since the last look; the first look just takes note.
        if (known === null || known === sig || !remoteLast) return;
        const same = localLast && remoteLast.role === localLast.role
          && (remoteLast.text || '').trim() === (localLast.text || '').trim();
        if (!same && !keepLiveTurnError(remote)) await openConversation(cid, false);
      } catch (_) {
      } finally {
        syncingChat = false;
      }
    }
    document.addEventListener('visibilitychange', () => { if (!document.hidden) syncActiveChat(); });
    window.addEventListener('focus', syncActiveChat);
    setInterval(syncActiveChat, FALLBACK_REFRESH_MS);

    async function newConversation() {
      if (isSwitchingEngine) return;
      saveDraftForConversation(activeConversationId);
      if (LoroOrch.isActive()) LoroOrch.stopFollowing();
      else if (!await updateSession({ new_session: true })) return;
      leaveRunningChat();
      activeConversationId = null;
      messages = [];
      restoreDraftForConversation(null);
      renderMessages();
      renderSidebarLists();
    }

    async function resolveSandbox(idx, sandboxId, action) {
      const m = messages[idx];
      if (!m || !m.sandbox) return;
      // «Why?» before discarding (only with the learning switch on); cancelling it keeps the changes.
      const reason = action === 'discard' ? await LoroCorrections.ask(LoroI18n.t('Discard these changes?'), LoroI18n.t('Discard')) : '';
      if (reason === null) return;
      try {
        const res = await apiFetch(`/sandbox/${encodeURIComponent(sandboxId)}/${action}`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(reason ? { reason } : {}),
        });
        if (!res.ok) {  // WEB-FU-06: a busy project (409), a conflict or a copy that is gone (404) did not apply or discard anything
          const body = await res.json().catch(() => ({}));
          throw new Error(typeof body.detail === 'string' ? body.detail : `Error ${res.status}`);
        }
        m.sandbox.state = action === 'apply' ? 'applied' : 'discarded';
        renderMessages();
      } catch (err) {
        await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: err.message });
      }
    }

    async function patchConversation(cid, patch) {
      await apiFetch(`/conversations/${encodeURIComponent(cid)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      await loadConversations();
    }

    async function renameConversation(cid) {
      const current = conversationsList.find(c => c.id === cid);
      const title = await LoroDialog.ask({
        title: LoroI18n.t('Rename conversation'), label: LoroI18n.t('Name'), value: current?.title || '',
        ok: LoroI18n.t('Save'), allowEmpty: true,
      });
      if (title !== null && title !== undefined) patchConversation(cid, { title });
    }

    // «Notas…», «Resumir» and «Regenerar título» (54): kept in the server beside the conversation.
    const notesPath = (cid, tail) => `/conversations/${encodeURIComponent(cid)}/${tail}${myEngine() && tail !== 'notes' ? `?engine=${encodeURIComponent(myEngine())}` : ''}`;
    const jsonPost = (body) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

    async function editConversationNotes(cid) {
      let data;
      try { data = await (await apiFetch(notesPath(cid, 'notes'))).json(); } catch (_) { data = null; }
      if (!data || data.ok !== true) {
        await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: LoroI18n.t('Could not check. Try again.') });
        return;
      }
      const ui = LoroDialog.ui;
      const panel = LoroDialog.panel({ title: LoroI18n.t('Notes of this conversation'), icon: 'sticky_note_2', width: 560 });
      panel.body.innerHTML = `
        <textarea id="conv-notes" rows="9" maxlength="4000" aria-label="${LoroSafe.esc(LoroI18n.t('Notes of this conversation'))}" class="${ui.area}"></textarea>
        <label class="flex items-start gap-2 ${ui.label}"><input type="checkbox" id="conv-notes-include" class="checkbox checkbox-sm mt-0.5"><span>${LoroI18n.t('Include the notes at the start of each turn')}</span></label>
        <p class="${ui.note('')}">${LoroI18n.t('Included notes go to the agent in every turn and take up part of its context. They are never written to the logs.')}</p>`;
      const box = panel.body.querySelector('#conv-notes');
      box.value = data.notes || '';
      panel.body.querySelector('#conv-notes-include').checked = Boolean(data.include_notes);
      panel.setFooter(`<button type="button" data-close class="${ui.secondary}">${LoroI18n.t('Close')}</button><button type="button" id="conv-notes-save" class="${ui.primary}">${LoroI18n.t('Save')}</button>`);
      panel.footer.querySelector('#conv-notes-save').addEventListener('click', async () => {
        const res = await apiFetch(notesPath(cid, 'notes'), { method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ notes: box.value, include_notes: panel.body.querySelector('#conv-notes-include').checked }) });
        if (!res.ok) { await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: LoroI18n.t('Could not save. Try again.') }); return; }
        LoroToast.show({ icon: 'check_circle', message: LoroI18n.t('Notes saved.') });
        panel.dialog.close();
        loadConversations();
      });
    }

    async function summariseConversation(cid) {
      const ui = LoroDialog.ui;
      const panel = LoroDialog.panel({ title: LoroI18n.t('Summary of this conversation'), icon: 'summarize', width: 560 });
      const sources = { model: LoroI18n.t('Written by the agent.'), local: LoroI18n.t('Built on this computer, without the agent.') };
      const show = (data) => {
        panel.body.innerHTML = `${data.summary
          ? `<p class="font-body text-[13.5px] text-on-surface whitespace-pre-wrap break-words">${LoroSafe.esc(data.summary)}</p><p class="font-label text-[11.5px] text-on-surface-variant">${LoroSafe.esc(sources[data.summary_source] || '')}</p>`
          : `<p class="${ui.note('')}">${LoroI18n.t('This conversation has no summary yet.')}</p>`}
          <p class="${ui.note('')}">${LoroI18n.t('Writing it with the agent uses one small turn of your quota. Nothing is summarised on its own.')}</p>`;
        panel.setFooter(`<button type="button" data-close class="${ui.secondary}">${LoroI18n.t('Close')}</button>
          <button type="button" data-run="local" class="${ui.secondary}">${LoroI18n.t('Summarise here (free)')}</button>
          <button type="button" data-run="model" class="${ui.primary}">${LoroI18n.t('Summarise with the agent')}</button>`);
      };
      panel.body.innerHTML = LoroLoading.block(LoroI18n.t('Checking…'));
      try { show(await (await apiFetch(notesPath(cid, 'notes'))).json()); } catch (_) { show({}); }
      panel.footer.addEventListener('click', async (event) => {
        const run = event.target.closest('[data-run]');
        if (!run) return;
        panel.footer.querySelectorAll('button').forEach(b => { b.disabled = true; });
        panel.body.innerHTML = LoroLoading.block(LoroI18n.t('Summarising…'));
        try {
          const res = await apiFetch(notesPath(cid, 'summary'), jsonPost({ use_model: run.dataset.run === 'model' }));
          if (!res.ok) throw new Error(String(res.status));
          show(await res.json());
          loadConversations();
        } catch (_) {
          show({});
          panel.body.insertAdjacentHTML('afterbegin', `<p class="${ui.note('error')}">${LoroI18n.t('Could not summarise. Try again.')}</p>`);
        }
      });
    }

    async function regenerateTitle(cid) {
      const res = await apiFetch(notesPath(cid, 'title/regenerate'), jsonPost({ use_model: false }));
      if (!res.ok) { await LoroDialog.alert({ title: LoroI18n.t('Could not complete'), message: LoroI18n.t('Could not rename. Try again.') }); return; }
      LoroToast.show({ icon: 'check_circle', message: LoroI18n.t('Title updated.') });
      loadConversations();
    }

    // The row actions live in one menu (LoroMenu): the three dots and the right click open the same one.
    function conversationItems(cid) {
      const conv = conversationsList.find(c => c.id === cid) || {};
      const own = !LoroOrch.isActive();
      return [
        { icon: 'open_in_new', label: LoroI18n.t('Open'), run: () => openSearchResult(cid, conv.engine || '') },
        own && cid !== activeConversationId && (!conv.engine || conv.engine === activeEngine) && window.LoroChatSplit?.available()
          && { icon: 'vertical_split', label: LoroI18n.t('Open in a second column'), run: () => LoroChatSplit.openIn({ id: cid, engine: activeEngine, title: conv.title || '' }) },
        own && { icon: 'edit', label: LoroI18n.t('Rename'), run: () => renameConversation(cid) },
        own && { icon: 'auto_fix_high', label: LoroI18n.t('Regenerate title'), run: () => regenerateTitle(cid) },
        own && { icon: 'sticky_note_2', label: LoroI18n.t('Notes…'), run: () => editConversationNotes(cid) },
        own && { icon: 'summarize', label: LoroI18n.t('Summarise'), run: () => summariseConversation(cid) },
        own && { icon: 'push_pin', label: conv.pinned ? LoroI18n.t('Unpin') : LoroI18n.t('Pin'), run: () => patchConversation(cid, { pinned: !conv.pinned }) },
        { icon: 'content_copy', label: LoroI18n.t('Copy title'), run: () => copyPlain(conv.title || cid) },
        own && { icon: conv.archived ? 'unarchive' : 'archive', label: conv.archived ? LoroI18n.t('Unarchive') : LoroI18n.t('Archive'), run: () => patchConversation(cid, { archived: !conv.archived }), divider: true },
        { icon: 'delete', label: LoroI18n.t('Delete'), run: () => deleteConversation(cid), danger: true },
      ];
    }

    // The header keeps what is used all the time; the rest is in «More» (ESC-08).
    /** The «Compact» entry of the menu: the open conversation, on an engine that can shorten it (Claude, Antigravity). */
    function compactMenuItem() {
      const can = LoroOrch.isActive() ? LoroOrch.principalCanCompact() : ['agy', 'claude'].includes(activeEngine);
      if (!can || !activeConversationId || !messages.length || isStreaming) return [];
      return [{ icon: 'compress', label: LoroI18n.t('Compact conversation'),
        run: () => (LoroOrch.isActive() ? LoroOrch.compactPrincipal() : runCompaction({ can_compact: true, engine: activeEngine }, activeConversationId)) }];
    }

    function headerMoreItems() {
      return [
        ...compactMenuItem(),
        { icon: 'swap_horiz', label: LoroI18n.t('Continue with another agent'), run: () => LoroRelay.open() },
        { icon: 'notifications', label: LoroI18n.t('Recent notices'), run: () => LoroToast.openHistory() },
        { icon: 'tune', label: LoroI18n.t('What is sent to the agent'), run: () => LoroContext.edit() },
        { icon: 'tune', label: LoroI18n.t('What is sent by default'), run: () => LoroContext.edit({ general: true }) },
        { icon: 'download', label: LoroI18n.t('Export conversation (.md)'), run: () => exportChatMarkdown(), divider: true },
      ];
    }
