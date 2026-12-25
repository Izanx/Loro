// chat.html, part 03: Events of a running turn: replaying after a drop, applying each event, and the session context.
// Classic script: it shares the page's globals with the other parts, loaded in order (tarea 19).
    // CONV-05: after a drop, the streaming reply is rebuilt from the run's own events, from the first one,
    // so no piece of it is shown twice and no piece is missing.
    // Who is feeding the streaming reply: the socket that sent the turn, or a replay stream. If neither, the poll acts.
    let socketOwnsTurn = false;
    let replayAbort = null;

    async function replayActiveRun() {
      const last = messages[messages.length - 1];
      if (!isStreaming || !last || last.role !== 'assistant' || !last.streaming) return;
      if (replayAbort) replayAbort.abort();
      const abort = replayAbort = new AbortController();
      const done = () => { if (replayAbort === abort) replayAbort = null; };
      let res;
      try {
        const run = (await (await apiFetch(statusPath(), { cache: 'no-store' })).json()).active_run;
        // Only the run of the conversation on screen may rewrite its reply.
        if (!run || !run.running || (activeConversationId && run.conversation_id && run.conversation_id !== activeConversationId)) return done();
        res = await apiFetch(`/runs/current/events?after_seq=0&conversation_id=${encodeURIComponent(activeConversationId || '')}`, { cache: 'no-store', signal: abort.signal });
      } catch (_) { return done(); }
      if (!res.ok || !res.body || abort !== replayAbort) return done();
      last.text = '';
      last.steps = [];
      runSeqShown = 0;
      renderMessages();
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      try {
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let cut;
          while ((cut = buffer.indexOf('\n\n')) >= 0) {
            const block = buffer.slice(0, cut);
            buffer = buffer.slice(cut + 2);
            const data = block.split('\n').filter(l => l.startsWith('data:')).map(l => l.slice(5).trim()).join('');
            if (data && abort === replayAbort) { try { handleWsEvent(JSON.parse(data)); } catch (_) {} }
          }
        }
      } catch (_) {}
      done();
    }

    // UX-5: «Request limit · retrying (attempt 2 of 10)», with as much as the engine said.
    function retryStatus(ev) {
      const limited = ev.reason === 'rate_limit' || ev.reason === 'overloaded' || ev.error_status === 429 || ev.error_status === 529;
      const label = limited ? LoroI18n.t('Request limit · retrying') : LoroI18n.t('The API is not answering · retrying');
      if (!(ev.attempt > 0)) return label;
      const attempt = ev.max_retries > 0
        ? LoroI18n.t('(attempt {} of {})').replace('{}', ev.attempt).replace('{}', ev.max_retries)
        : LoroI18n.t('(attempt {})').replace('{}', ev.attempt);
      return `${label} ${attempt}`;
    }

    // CONV-05: a run's events carry a number. One already shown is never shown again (a replay after a drop).
    let runSeqShown = 0;
    function handleWsEvent(ev) {
      if (ev.type === 'accepted') {
        if (ev.client_message_id !== shownStream) return;
        unackedSend = null;
        if (ev.duplicate) { socketOwnsTurn = false; replayActiveRun(); }  // it is already running: follow it
        return;
      }
      if (ev.type === 'queue') {
        serverQueue = { items: ev.items || [], paused: ev.paused || '' };
        renderQueue();
        return;
      }
      if (ev.type === 'queue_started') { showQueuedTurn(ev.item); return; }
      if (ev.type === 'inbox_update') { refreshInboxAfterResolution(); return; }
      if (ev.type === 'error' && ev.error_kind === 'busy' && ev.stream_id && !LoroOrch.isActive() && refusedSend(ev.stream_id)) return;
      if (ev.type === 'activity') {
        const items = ev.items || [];
        // Reading a chat announces the board again even when nothing moved: only a real change asks the server,
        // or two open pages would keep waking each other (REV-069).
        const changed = JSON.stringify(items) !== JSON.stringify(activity);
        const before = activity;
        activity = items;
        renderEngineSwitcher();
        renderSidebarLists();
        if (changed) { refreshAfterActivity(); orchestrationTurnMoved(before); }
        return;
      }
      if (ev.type === 'orchestration_update') { orchestrationUpdated(ev); return; }
      if (ev.type === 'orchestration_live') { LoroOrchLive.onSocket(ev); return; }  // ORQ-VISTA: a task moved
      if (ev.type === 'team') { LoroOrch.teamUpdated(ev); teamChanged(ev); return; }  // 64: background executors, live
      if (ev.type === 'owner_notice') {  // C-59: an engine out of quota, whatever chat is open
        if (ev.notice && ev.notice.kind === 'quota') LoroRelay.onQuotaNotice(ev.notice);
        return;
      }
      if (ev.stream_id && ev.stream_id !== shownStream) {  // it belongs to a chat not on screen
        if (ev.type === 'done' && ev.sandbox && !ev.sandbox.branch) offerChangesReview(ev.conversation_id, ev.engine || '');
        return;
      }
      if (ev.type === 'done' || ev.type === 'error' || ev.type === 'cancelled') unackedSend = null;
      if (typeof ev.seq === 'number') {
        if (ev.seq <= runSeqShown) return;
        runSeqShown = ev.seq;
      }
      const last = messages[messages.length - 1];
      if (ev.type === 'init') {
        if (ev.task_state_resumed) LoroTaskState.mark(messages);  // the turn began with the saved state of the task
        if (ev.conversation_id) {
          if (!activeConversationId) {
            for (const prompt of queuedPrompts) {
              if (belongsToActiveChat(prompt)) prompt.conversation = ev.conversation_id;
            }
            if (queuedPrompts.some(prompt => prompt.orch && prompt.conversation)) flushOutbox();  // C-105
          }
          activeConversationId = ev.conversation_id;
        }
        if (last && last.role === 'assistant') {
          last.status = LoroI18n.t('Thinking…');
          renderMessages();
        }
        if (isLiveOpen) {
          document.getElementById('live-state-label').textContent = LoroI18n.t('Thinking…');
        }
      } else if (ev.type === 'status') {
        // C-32: the project was busy, so this answer only reads and may see files halfway through a change.
        if (ev.tool_name === 'read_only_turn' && ev.detail) window.LoroToast?.show({ icon: 'visibility', message: ev.detail });
        if (last && last.role === 'assistant') {
          const rawTitle = (ev.tool_name || ev.state || LoroI18n.t('Working')).trim();
          const ignored = rawTitle === 'system_message' || rawTitle === 'agent_response';
          if (ev.state === 'thinking' && !ev.tool_name) {
            const rawThought = ev.detail || '';
            last.status = LoroI18n.t('Thinking…');
            if (rawThought.trim()) {
              const prev = last.steps[last.steps.length - 1];
              if (prev && prev.kind === 'thought') {
                prev.detail = (prev.detail + rawThought).slice(0, 600);
              } else {
                last.steps.push({ kind: 'thought', icon: 'psychology', label: LoroI18n.t('Reasoning'), detail: rawThought.trimStart().slice(0, 600), key: `thought-${last.steps.length}` });
              }
            }
          } else {
            const formatted = formatStepEvent(rawTitle, ev.detail || '', ev.label, ev.icon);
            last.status = formatted.shortStatus;
            if (!ignored) {
              const key = ev.step_index != null ? `step-${ev.step_index}` : `step-${last.steps.length}`;
              const previous = last.steps.find(step => step.key === key);
              const nowMs = Date.now();
              // The server's own times tell which tools overlapped; a running one has no end yet (it is not grouped).
              const startedMs = Date.parse(ev.started_at || '') || previous?.startedMs || nowMs;
              const endedMs = Date.parse(ev.ended_at || '') || (ev.step_state === 'RUNNING' ? 0 : previous?.endedMs || nowMs);
              const detail = {
                kind: 'tool', ...formatted, key,
                startedMs, endedMs, output: ev.output || previous?.output || '',
                paths: ev.paths?.length ? ev.paths : previous?.paths || [],
                command: ev.command || previous?.command || '',
                exitCode: ev.exit_code ?? previous?.exitCode,
                phase: ev.step_state || previous?.phase || '',
              };
              if (previous) Object.assign(previous, detail);
              else last.steps.push(detail);
              // A finished step may have written files: the changes of the turn at work follow it.
              if (['DONE', 'FAILED'].includes(ev.step_state)) refreshDiffSoon(ev.paths || []);
            }
          }
          renderMessages();
        }
      } else if (ev.type === 'retrying') {
        // UX-5: the engine waits to retry a request (rate limit, overloaded); cleared when the answer comes.
        if (last && last.role === 'assistant') {
          last.status = ev.active === false ? LoroI18n.t('Thinking…') : retryStatus(ev);
          renderMessages();
        }
      } else if (ev.type === 'loop_suspected') {
        // The agent repeats the same failure while it edits: a card under its steps (the turn goes on, nothing was stopped).
        if (last && last.role === 'assistant') {
          LoroLoop.onEvent(last, ev);
          renderMessages();
        }
      } else if (ev.type === 'checklist') {
        if (last && last.role === 'assistant') {
          last.checklist = ev.steps || [];
          renderMessages();
        }
      } else if (ev.type === 'question') {
        if (last && last.role === 'assistant') {
          last.questions = ev.questions || [];
          renderMessages();
        }
      } else if (ev.type === 'progress_voice') {
        if (last && last.role === 'assistant') {
          last.statusHint = ev.text || '';
          renderMessages();
          if (speechDetail() === 'all' && (autoTts || isLiveOpen)) {
            speakText(ev.text || '', { queue: true });
          }
        }
      } else if (ev.type === 'subagent') {
        // The full state of one subagent each time (not a change): merged by id, keeping what the page added.
        if (last && last.role === 'assistant') {
          last.subagents = last.subagents || [];
          LoroSubagents.merge(last.subagents, ev);
          renderMessages();
          LoroOrchLive.onSubagent(ev);  // the Team tab, if it is on screen
        }
      } else if (ev.type === 'permission_resolved') {
        // Answered here or on another device: the card stops asking.
        let clearedPendingPermission = false;
        for (const m of messages) {  // 72: one still waiting behind another is no longer pending
          if (m.pendingPermission && m.pendingPermission === ev.request_id) {
            m.pendingPermission = null;
            clearedPendingPermission = true;
          }
          if (m.permissionQueue) m.permissionQueue = m.permissionQueue.filter(p => p.request_id !== ev.request_id);
        }
        const asked = messages.find(x => x.permissionRequest && x.permissionRequest.request_id === ev.request_id);
        if (asked) {
          asked.permissionRequest.resolved = Boolean(ev.approved);
          asked.permissionRequest.sending = false;
          asked.permissionRequest.unanswered = ev.code === 'unanswered';
          // 72: several executors may ask at once; the next one, in the order of their tasks, takes the card.
          if (asked.permissionQueue?.length) asked.permissionRequest = asked.permissionQueue.shift();
          renderMessages();
        } else if (clearedPendingPermission) renderMessages();
      } else if (ev.type === 'permission_request') {
        if (last && last.role === 'assistant') {
          const asked = {
            request_id: ev.request_id || '',
            tool_name: ev.tool_name || 'tool',
            detail: ev.detail || '',
            // UX-1: the whole command, why it asks and the paths, for the user to see before approving.
            full: ev.full || '',
            reason: ev.reason || '',
            paths: ev.paths || [],
            canExplain: Boolean(ev.can_explain),
            title: ev.title || LoroI18n.t('Confirm action'),
            resolved: null,
            // 72: a delegated executor asks the owner; the card says which engine.
            asker: ev.agent_role === 'executor' ? (ev.executor_engine || '') : '',
            order: Number(ev.ask_order) || 0,
          };
          const shown = last.permissionRequest;
          const open = shown && (shown.resolved === null || shown.resolved === undefined);
          if (shown && shown.request_id === asked.request_id) return;  // a replay brings it back
          if (open) {
            last.permissionQueue = (last.permissionQueue || []).filter(p => p.request_id !== asked.request_id);
            last.permissionQueue.push(asked);
            last.permissionQueue.sort((a, b) => a.order - b.order);
            renderMessages();
            return;
          }
          last.permissionRequest = asked;
          last.status = LoroI18n.t('Waiting for approval…');
          renderMessages();
          if (autoTts || isLiveOpen) speakText(LoroI18n.t('Loro needs your approval.'));
        }
      } else if (ev.type === 'artifact') {
        if (last && last.role === 'assistant') {
          last.artifacts = last.artifacts || [];
          if (ev.path && !last.artifacts.some(a => a.path === ev.path)) {
            last.artifacts.push({ path: ev.path, name: ev.name || ev.path.split('/').pop() });
            renderMessages();
          }
        }
        LoroArtifacts.changed();
      } else if (ev.type === 'delta') {
        if (last && last.role === 'assistant') {
          last.text += (ev.text || '');
          last.status = null;
          renderMessages();
        }
        if (isLiveOpen && last) LoroLive.delta(last.text);
      } else if (ev.type === 'done') {
        isStreaming = false;
        const asked = lastSent || (() => {
          const user = [...messages].reverse().find(m => m.role === 'user');
          return user ? { prompt: user.text, atts: user.atts || [] } : null;
        })();
        if (ev.conversation_id) activeConversationId = ev.conversation_id;
        if (last && last.role === 'assistant') {
          last.text = ev.response || last.text;
          last.atts = ev.attachments || [];
          last.streaming = false;
          last.turnOutcome = 'done';
          last.status = null;
          last.createdMs = Date.now();
          if (ev.duration_seconds) last.durationSeconds = Math.round(ev.duration_seconds);
          LoroToolsTabs.noteGauge(ev.conversation_id || activeConversationId, ev.context_usage);
          if (rightPanelOpen && rightPanelTab === 'context') LoroToolsTabs.context(document.getElementById('rp-context-pane'));
          if (ev.usage && (ev.usage.new_tokens || ev.usage.total_tokens)) {
            last.tokens = ev.usage.new_tokens || ev.usage.total_tokens;
            last.processedTokens = ev.usage.processed_tokens || last.tokens;
          }
          if (last.stepsExpanded || last.steps?.some(step => step.expanded) || last.teamOpen !== undefined || last.openGroups?.length) saveActivityView(last);
          if (last.subagents?.length) LoroOrchLive.onSubagent({});  // the turn ended: the Team tab reads it again
        }
        maybeNotifyDone(last ? last.text : '', Boolean(ev.sandbox && !ev.sandbox.branch), last?.durationSeconds || 0);
        updateButtons();
        if (ev.sandbox && ev.sandbox.id && last && last.role === 'assistant') {
          last.sandbox = { ...ev.sandbox, state: null };
        }
        if (ev.proof && last && last.role === 'assistant') last.proof = ev.proof;
        if (ev.contract && last && last.role === 'assistant') last.contract = ev.contract;
        renderMessages();
        if (ev.compact_hint && LoroPresentation.get('compact_notice') === 'true') offerCompaction(ev.compact_hint, ev.conversation_id || activeConversationId);
        if (ev.task_suggestion) LoroRelay.suggestTask(ev.task_suggestion, ev.conversation_id || activeConversationId);
        if (ev.memory_proposals || ev.skill_proposals) LoroKnowledge.onProposals(ev.memory_proposals || [], ev.skill_proposals || []);
        if (ev.owner_notices) LoroOrch.onOwnerNotices(ev.owner_notices);
        if (activeConversationId && !LoroOrch.isActive()) {
          apiFetch(`/conversations/${encodeURIComponent(activeConversationId)}/seen`, { method: 'POST' }).catch(() => {});
        }
        loadConversations();
        loadUsageSummary();
        if (rightPanelOpen && rightPanelTab === 'diff') loadRightDiff(currentDiffPath);
        if (isLiveOpen) LoroLive.turnEnded(last?.text || '', last?.atts || [], { question: last?.questions?.[0]?.question, approve: Boolean(ev.sandbox && !ev.sandbox.branch), checks: ev.spoken_checks, took: ev.spoken_took });
        else if (last && last.text && autoTts && speechDetail() !== 'alerts') speakText(last.text);
        flushQueue();
        if (ev.needs_write && asked && !LoroOrch.isActive()) offerAfterReadOnly(ev, asked);
      } else if (ev.type === 'error' && ev.can_copy && lastSent && !LoroOrch.isActive()) {
        offerCopy(ev);
      } else if (ev.type === 'error' && ev.error_kind === 'busy' && lastSent && !LoroOrch.isActive()) {
        queueWhatWasRefused();
      } else if (ev.type === 'cancelled' || ev.type === 'error') {
        isStreaming = false;
        if (last && last.role === 'assistant') {
          last.turnOutcome = ev.type === 'cancelled' ? 'cancelled' : ev.error_kind === 'quota' ? 'quota' : 'error';
          last.errorKind = ev.type === 'error' ? (ev.error_kind || '') : '';
          if (ev.type === 'error') {
            last.createdMs = Date.now();
            last.text = [last.text, `⚠️ ${ev.message || LoroI18n.t('Error')}`].filter(Boolean).join('\n\n');
          } else {
            last.text = last.text || LoroI18n.t('(Cancelled)');
          }
          last.streaming = false;
          last.status = null;
          if (last.turnStartedMs) last.durationSeconds = Math.max(1, Math.round((Date.now() - last.turnStartedMs) / 1000));
        }
        updateButtons();
        renderMessages();
        if (isLiveOpen) LoroLive.turnEnded(ev.type === 'error' ? LoroI18n.t('The task ended with an error.') : '', [], { alert: true });
        // Seen as it happened: no mark left on the conversation on screen.
        if (activeConversationId && !LoroOrch.isActive() && !document.hidden) {
          apiFetch(`/conversations/${encodeURIComponent(activeConversationId)}/seen`, { method: 'POST' }).catch(() => {});
        }
        if (ev.type === 'error' && ev.error_kind === 'quota') LoroRelay.offerAfterQuota(ev);
        if (pendingAfterCancel) {
          const item = pendingAfterCancel;
          pendingAfterCancel = null;
          setTimeout(() => sendQueuedNow(item), 150);
        } else if (queuedPrompts.some(item => item.orch)) {
          queuePaused = true;
        }
        renderQueue();
      }
    }

    // Each browser remembers its own open chat, so another device switching chats does not move this one.
    const MY_CHAT_KEY = 'loro_my_chat';
    let myChatSaved = '';
    function rememberMyChat() {
      if (!sessionReady || isSwitchingEngine || !activeConversationId || activeEngine === LoroOrch.ID) return;
      const mine = JSON.stringify({ engine: activeEngine, conversation_id: activeConversationId });
      if (mine === myChatSaved) return;
      myChatSaved = mine;
      try { localStorage.setItem(MY_CHAT_KEY, mine); } catch (_) {}
    }
    setInterval(rememberMyChat, 1500);
    window.addEventListener('pagehide', rememberMyChat);
    document.addEventListener('visibilitychange', () => { if (document.hidden) rememberMyChat(); });
    async function resumeMyChat() {
      if (window.voxResumedChat) return;
      window.voxResumedChat = true;
      let mine = null;
      try { mine = JSON.parse(localStorage.getItem(MY_CHAT_KEY) || 'null'); } catch (_) {}
      if (!mine || !mine.conversation_id || LoroOrch.remembered()) return;
      try {
        const st = await (await apiFetch('/status')).json();
        if (st.session.conversation_id === mine.conversation_id && st.session.engine === mine.engine) return;
        await apiFetch('/session', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ engine: mine.engine, conversation_id: mine.conversation_id }),
        });  // a conversation that no longer exists answers 404 and the server's own session stays
      } catch (_) {}
    }

    async function loadContext(options = {}) {
      try {
        await loadServerContext(options);
      } finally {
        if (chatLoading && !isSwitchingEngine) {  // an engine switch ends it itself, when its conversation is known
          chatLoading = false;
          if (!messages.length) renderMessages();
        }
        if (conversationsLoading && !isSwitchingEngine) {  // the first load is over, whatever came of it
          conversationsLoading = false;
          renderSidebarLists();
        }
      }
    }

    // The server keeps one session (engine, model, conversation) for everybody. Another device, or another tab
    // of this page, choosing something else moves it; what this page shows must not follow: it puts back
    // the engine and conversation it has open before it reads or changes anything.
    let modelsListOf = '';
    let contextEverLoaded = false;
    /** The engine this page is looking at, for the requests that would otherwise follow the server's shared session. */
    const myEngine = () => (contextEverLoaded && activeEngine && activeEngine !== LoroOrch.ID ? activeEngine : '');
    /**
     * Puts the shared session back on this page's chat. Returns that chat ({engine, conversationId}) when the page has
     * one to claim, so the context loaded right after can tell the page's own chat from a session another client moved.
     */
    async function keepMyChat() {
      if (!contextEverLoaded || !sessionReady || isSwitchingEngine || !activeEngine || LoroOrch.isActive() || LoroOrch.remembered()) return null;
      const mine = { engine: activeEngine, conversationId: activeConversationId || null };
      try {
        const res = await apiFetch('/status');
        if (!res.ok) return null;
        const session = (await res.json()).session || {};
        if (session.engine === activeEngine && (!activeConversationId || session.conversation_id === activeConversationId)) return mine;
        if (session.engine !== activeEngine && !activeConversationId) {
          await apiFetch('/session', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ engine: activeEngine }) });
          return mine;
        }
        const set = await apiFetch('/session', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ engine: activeEngine, conversation_id: activeConversationId }),
        });
        return set.ok ? mine : null;  // a conversation that no longer exists answers 404: the server's own session stays
      } catch (_) { return null; }
    }

    /**
     * The shared session as this page should read it. Another client (the phone on another engine) may move it between
     * `keepMyChat` and `/status`: then its engine, conversation, model and folder are that client's, and adopting them
     * switched this page to another engine's conversation. Only the page's own engine and conversation are kept then;
     * empty fields leave what the page already shows.
     */
    function sessionForThisPage(session, mine) {
      if (!mine || !session) return session;
      if (session.engine === mine.engine && (!mine.conversationId || session.conversation_id === mine.conversationId)) return session;
      return { ...session, engine: mine.engine, conversation_id: mine.conversationId, model: '', mode: '', effort: '', workdir: '' };
    }
    window.sessionForThisPage = sessionForThisPage;

    async function loadServerContext({ restoreChat = true } = {}) {
      if (!sessionReady || (isSwitchingEngine && restoreChat)) return;
      const requestEngineChange = engineChange;
      const firstLoad = !contextEverLoaded;
      try {
        await resumeMyChat();
        const mine = restoreChat ? await keepMyChat() : null;
        const askedByFolder = !activeConversationId && Boolean(activeWorkdir);  // what `statusPath()` asks below
        // The engine may take long to list its models: the page is drawn without them and they are filled in later.
        const askedModelsOf = myEngine();
        const modelsAnswer = apiFetch(askedModelsOf ? `/models?engine=${encodeURIComponent(askedModelsOf)}` : '/models')
          .then((res) => res.json()).catch((err) => { window.LoroReport?.('modelos', err.message); return null; });
        const [stRes, prRes, enRes] = await Promise.all([
          // The turn of the conversation on screen: the shared session may point at another client's conversation,
          // and then `active_run` would be that one's and this page would show its own running turn as finished.
          apiFetch(statusPath()),
          apiFetch('/projects'),
          apiFetch('/engines').catch(() => null),
        ]);
        const st = await stRes.json();
        st.session = sessionForThisPage(st.session, mine);
        const pr = await prRes.json();
        const en = enRes && enRes.ok ? await enRes.json() : null;
        if (requestEngineChange !== engineChange) return;

        const orchestrating = LoroOrch.remembered();
        // C-79: the session's folder belongs to the direct engines; the orchestrator keeps its orchestration's.
        if (!(orchestrating && activeEngine === LoroOrch.ID && activeWorkdir)) {
          activeWorkdir = st.session.workdir || activeWorkdir || pr.active_workdir || '';
        }
        activeModel = st.session.model || (st.session.engine === activeEngine && activeModel) || '';
        activeMode = st.session.mode || activeMode || 'auto';
        activeEffort = st.session.effort || activeEffort || 'medium';
        const engine = orchestrating ? LoroOrch.ID : (st.session.engine || (en && en.active_engine) || 'agy');
        if (orchestrating) await LoroOrch.loadProfile();
        if (engine !== activeEngine) {
          saveDraftForConversation(activeConversationId);
          setActiveEngine(engine); // before the conversation changes: a tab must never be saved under the old engine
          activeConversationId = orchestrating ? LoroOrch.lastConversation() : (st.session.conversation_id || null);
          messages = [];
          conversationsList = [];
          remoteSearchResults = null;
          renderMessages();
        }
        setActiveEngine(engine);
        if (LoroI18n.follow(st.language)) { location.reload(); return; }
        window.activeSafeMode = Boolean(st.session.safe_mode);
        updateSafeModeBtn();
        if (st.session.conversation_id && !activeConversationId && !orchestrating) {
          activeConversationId = st.session.conversation_id;
        }
        if (firstLoad) adoptTypedDraft(activeConversationId);
        restoreDraftForConversation(activeConversationId);

        projectsList = pr.projects || [];
        if (engine !== modelsListOf) { modelsListOf = engine; modelsList = []; }  // never the list of another engine
        modelsAnswer.then((md) => {
          if (!md || requestEngineChange !== engineChange || (askedModelsOf && askedModelsOf !== activeEngine)) return;
          modelsList = LoroModels.remember(md.models || []);
          activeModel = LoroModels.pinned(modelsList, activeModel || md.active_model || '');
          updateHeaderLabels();
        });
        if (!window.loroModelNamesAsked) { window.loroModelNamesAsked = true; LoroModels.load().then(updateHeaderLabels); }
        enginesList = (en?.engines || []).map((e) => ({ ...e, name: ENGINE_SHORT_NAMES[e.id] || e.name }));
        window.voxEngineNames = Object.fromEntries(enginesList.map((e) => [e.id, e.name]));
        if (!window.voxNewsChecked) { window.voxNewsChecked = true; LoroSchedules.news(); }

        updateHeaderLabels();
        updateServerCard(st);
        renderEngineSwitcher();
        renderSidebarLists();
        loadUsageSummary();
        contextEverLoaded = true;
        if (!restoreChat) return;
        await loadConversations();
        if (requestEngineChange !== engineChange) return;
        if (activeConversationId && !messages.length) {
          await openConversation(activeConversationId, false);
        } else if (orchestrating && activeConversationId) {
          // C-81: with messages on screen too, a running orchestration nothing follows is re-attached.
          await LoroOrch.resumeOnReconnect(activeConversationId);
        } else if (st.active_run && st.active_run.running) {
          // A new chat only takes over a turn that has no conversation yet; one with an id belongs elsewhere.
          // Without a conversation, `/status` was asked about this chat's folder: its run is this new chat's.
          if (st.active_run.conversation_id === activeConversationId
              || (!activeConversationId && !messages.length && (!st.active_run.engine || st.active_run.engine === activeEngine) && (askedByFolder || (!st.active_run.conversation_id && st.busy)))) {
            attachToActiveRun(st.active_run);
          } else if (st.active_run.conversation_id) {
            const waiting = Number(st.active_run.waiting_background) > 0;  // it already answered: only commands are left
            offerToFollowRun(waiting ? LoroI18n.t('Waiting for background commands in another conversation')
              : LoroI18n.t('A task is running in another conversation.'), waiting ? st.active_run.conversation_id : '');
          }
        }
        sendHeldPrompt();
      } catch (e) {
        setConnectionStatus(e.message || LoroI18n.t('Error'), 'error');
      }
    }

    const SERVER_ICONS = [
      { id: 'mac', label: 'Mac', svg: '<svg viewBox="0 0 24 24" class="w-4 h-4 fill-current"><path d="M18.71 19.5c-.83 1.24-1.71 2.45-3.05 2.47-1.34.03-1.77-.79-3.29-.79-1.53 0-2 .77-3.27.82-1.31.05-2.3-1.32-3.14-2.53C4.25 17 2.94 12.45 4.7 9.39c.87-1.52 2.43-2.48 4.12-2.51 1.28-.02 2.5.87 3.29.87.78 0 2.26-1.07 3.81-.91.65.03 2.47.26 3.64 1.98-.09.06-2.17 1.28-2.15 3.81.03 3.02 2.65 4.03 2.68 4.04-.03.07-.42 1.44-1.38 2.83M13 3.5c.73-.83 1.94-1.46 2.94-1.5.13 1.17-.34 2.35-1.04 3.19-.69.85-1.83 1.51-2.95 1.42-.15-1.15.41-2.35 1.05-3.11z"/></svg>' },
      { id: 'linux', label: 'Linux', svg: '<svg viewBox="0 0 24 24" class="w-4 h-4 fill-current"><path d="M12 2c-2.2 0-3.6 1.7-3.6 4.1 0 1.4.4 2.6-.5 3.9-1.2 1.8-2.4 3.7-2.4 6 0 1.8.8 3.1 2 3.8-.3.5-.5 1.2.4 1.5 1 .3 2.2-.2 2.6-.8.5.2 1 .3 1.5.3s1-.1 1.5-.3c.4.6 1.6 1.1 2.6.8.9-.3.7-1 .4-1.5 1.2-.7 2-2 2-3.8 0-2.3-1.2-4.2-2.4-6-.9-1.3-.5-2.5-.5-3.9C15.6 3.7 14.2 2 12 2zm-1.4 3.6c.4 0 .7.4.7.9s-.3.9-.7.9-.7-.4-.7-.9.3-.9.7-.9zm2.8 0c.4 0 .7.4.7.9s-.3.9-.7.9-.7-.4-.7-.9.3-.9.7-.9zm-1.4 2c.9 0 1.7.5 1.7 1 0 .4-.8.9-1.7.9s-1.7-.5-1.7-.9c0-.5.8-1 1.7-1z"/></svg>' },
      { id: 'windows', label: 'Windows', svg: '<svg viewBox="0 0 24 24" class="w-4 h-4 fill-current"><path d="M3 5.5L10.5 4.4V11.4H3V5.5ZM11.5 4.25L21 2.9V11.4H11.5V4.25ZM3 12.6H10.5V19.6L3 18.5V12.6ZM11.5 12.6H21V21.1L11.5 19.75V12.6Z"/></svg>' },
      { id: 'server', label: LoroI18n.t('Server'), material: 'dns' },
      { id: 'laptop', label: LoroI18n.t('Laptop'), material: 'laptop_mac' },
      { id: 'cloud', label: LoroI18n.t('Cloud'), material: 'cloud' },
      { id: 'terminal', label: 'Terminal', material: 'terminal' },
      { id: 'home', label: LoroI18n.t('Home'), material: 'home' },
      { id: 'work', label: LoroI18n.t('Work'), material: 'work' },
    ];

    function renderServerIconHtml(iconId) {
      const item = SERVER_ICONS.find(x => x.id === iconId) || SERVER_ICONS.find(x => x.id === 'server');
      return item.svg || `<span class="material-symbols-outlined text-[16px]">${item.material}</span>`;
    }

    let lastServerStatusMsg = LoroI18n.t('Offline');
    let lastServerTone = 'error';
