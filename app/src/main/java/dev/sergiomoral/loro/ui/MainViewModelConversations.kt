package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.util.NotificationHelper
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

// Choosing engine, project and conversation, opening one, re-attaching to a running turn, the folder browser and search.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

// --- Context & Session Actions ---
fun MainViewModel.selectEngine(engineId: String, thenOpen: String? = null) {
    val state = _uiState.value
    if (state.isSwitchingEngine || state.activeEngine == engineId) return
    leaveRunningChat()
    if (engineId == ORCHESTRATOR) { orchestrator.enterOrchestrator(); return }
    if (state.activeEngine == ORCHESTRATOR) orchestrator.forgetOrchestratorMode()
    val s = state.settings
    contextJob?.cancel()
    conversationJob?.cancel()
    searchJob?.cancel()
    saveDraft(state.activeConversationId, state.inputText)
    _uiState.update { it.copy(isSwitchingEngine = true, conversationSearchResults = null) }
    viewModelScope.launch {
        try {
            val res = api.updateSession(activeBaseUrl(s), s.apiToken, engine = engineId)
            _uiState.update {
                it.copy(
                    activeEngine = res.session.engine,
                    activeModel = res.session.model,
                    activeWorkdir = res.session.workdir,
                    activeConversationId = res.session.conversationId,
                    messages = emptyList(),
                    offlineCopyShown = false,
                    conversations = emptyList(),
                    models = emptyList(),
                    quotas = emptyList(),
                    inputText = loadDraft(res.session.conversationId)
                )
            }
            val context = loadContext(restoringEngine = true)
            if (thenOpen == null) res.session.conversationId?.let { openConversation(it, activate = false) }?.join()
            context?.join()
            if (thenOpen != null && _uiState.value.activeEngine == engineId) {
                openConversation(thenOpen, activate = true).join()
            }
            applyEnginePreference(s, engineId, thenOpen)

        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") }
        } finally {
            _uiState.update { it.copy(isSwitchingEngine = false, isContextLoading = false) }
            tryFlushNextQueuedPrompt()
        }
    }
}

/** The engine's last model, mode and effort come back after switching to it (not for an opened conversation: it has its own). */
private suspend fun MainViewModel.applyEnginePreference(s: dev.sergiomoral.loro.data.AppSettings, engineId: String, thenOpen: String?) {
    val current = _uiState.value
    val preference = s.client.node(s.activeNodeId).engines[engineId]
    if (preference != null && current.settings.activeNodeId == s.activeNodeId && current.activeEngine == engineId) {
        // An opened conversation keeps its own model and effort; the engine's last ones are for a new chat.
        val model = preference.model.takeIf { id -> thenOpen == null && current.models.any { it.id == id } && id != current.activeModel }
        val modes = if (engineId == "opencode") setOf("auto", "plan") else setOf("auto", "plan", "accept-edits")
        val mode = preference.mode.takeIf { it in modes && it != current.activeMode }
        val effort = preference.effort.takeIf { thenOpen == null && it in setOf("low", "medium", "high", "xhigh", "max") && it != current.activeEffort }
        if (model != null || mode != null || effort != null) {
            val session = api.updateSession(activeBaseUrl(s), s.apiToken, model = model, mode = mode, effort = effort, engine = myEngine()).session
            if (session.engine == engineId) _uiState.update {
                it.copy(activeModel = session.model, activeMode = session.mode, activeEffort = session.effort)
            }
        }
    }
}

/** A working copy of the repository, opened as a project of its own. */
fun MainViewModel.openWorktree(path: String) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.addProject(activeBaseUrl(s), s.apiToken, path) }
            .onSuccess { res ->
                _uiState.update { it.copy(projects = res.projects, diffViewerOpen = false) }
                selectProject(path)
            }
            .onFailure { e -> _uiState.update { it.copy(bannerMessage = e.localizedMessage) } }
    }
}

fun MainViewModel.selectProject(path: String) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        try {
            val left = _uiState.value.activeWorkdir
            val res = api.updateSession(activeBaseUrl(s), s.apiToken, workdir = path, engine = myEngine())
            // The conversation on screen belongs to the project being left.
            if (res.session.workdir != left && (_uiState.value.activeConversationId != null || _uiState.value.isStreaming)) {
                startNewSession()
            }
            _uiState.update {
                it.copy(
                    activeWorkdir = res.session.workdir,
                    bannerMessage = "${tr("Project")}: ${path.substringAfterLast('/')}"
                )
            }
            catchingNonCancellation { api.getProjectSharing(activeBaseUrl(s), s.apiToken) }
                .onSuccess { sharing -> _uiState.update { it.copy(projectSharing = sharing) } }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            reportSessionError(e) { selectProject(path) }
        }
    }
}

/**
 * The conversation list, with what each project's folder has changed (the chip over the composer reads it, CAP-3).
 * Read when the context loads and again when a turn ends, so the chip does not wait for the drawer (CAP-4).
 */
internal suspend fun MainViewModel.refreshConversationList() {
    if (orchestrator.orchestratorRemembered()) { orchestrator.loadOrchestrations(); return }
    val requested = _uiState.value
    val s = requested.settings
    val engine = myEngine()
    val serial = conversationListSerial.incrementAndGet()
    catchingNonCancellation { api.fetchConversations(activeBaseUrl(s), s.apiToken, engine = engine) }
        .onSuccess { convs ->
            _uiState.update { now ->
                if (serial == conversationListSerial.get() && now.activeEngine == requested.activeEngine &&
                    now.settings.activeNodeId == s.activeNodeId
                ) now.copy(conversations = convs.conversations) else now
            }
        }
}

internal suspend fun MainViewModel.syncActiveConversationIfNeeded(conversationId: String) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    val history = catchingNonCancellation {
        api.fetchConversationMessages(baseUrl, s.apiToken, conversationId, engine = myEngine())
    }.getOrNull() ?: return
    val remoteMsgs = history.messages
    if (remoteMsgs.isEmpty()) return
    if (_uiState.value.offlineCopyShown) {
        openConversation(conversationId, activate = false)
        return
    }
    val localMsgs = _uiState.value.messages
    val lastRemote = remoteMsgs.lastOrNull()
    val lastLocal = localMsgs.lastOrNull()
    val needsSync = remoteMsgs.size > localMsgs.size ||
        (lastRemote != null && lastLocal != null && (
            lastRemote.text.trim() != lastLocal.text.trim() ||
                lastRemote.attachments.size != lastLocal.downloadableFiles.size ||
                lastLocal.isStreaming
            ))
    if (needsSync && _uiState.value.activeConversationId == conversationId &&
        !_uiState.value.isSwitchingEngine
    ) {
        openConversation(conversationId, activate = false)
    }
}

/**
 * A notice opened the app on a conversation. With the app dead, the settings (address and key) and the connection
 * arrive after the first frame: asking at once goes to the default address without a key and fails (FAB84-07).
 * Waits for the connection, as Live does, and then opens it; if it never comes, it opens what the phone kept.
 */
fun MainViewModel.selectConversationWhenReady(conversationId: String) {
    viewModelScope.launch {
        if (!_uiState.value.isConnected) {
            kotlinx.coroutines.withTimeoutOrNull(LIVE_CONNECT_WAIT_MS) { _uiState.first { it.isConnected } }
        }
        selectConversation(conversationId)
    }
}

/** [engine] is set for search hits, which may belong to another engine: switch to it first. */
fun MainViewModel.selectConversation(conversationId: String, engine: String = "") {
    val state = _uiState.value
    if (state.isSwitchingEngine) return
    // Tapping the chat that is already working: nothing to change (the server would refuse it).
    if (state.isStreaming && conversationId == state.activeConversationId) return
    if (engine.isNotBlank() && engine != state.activeEngine && !isOrchestrating()) {
        selectEngine(engine, thenOpen = conversationId)
    } else {
        openConversation(conversationId, activate = true)
    }
}

internal fun MainViewModel.openConversation(conversationId: String, activate: Boolean): Job {
    if (isInForeground) NotificationHelper.dismissSeen(getApplication(), conversationId)
    if (isOrchestrating()) return orchestrator.openOrchestration(conversationId, activate)
    if (activate) {
        saveDraft(_uiState.value.activeConversationId, _uiState.value.inputText)
        leaveRunningChat()
        contextJob?.cancel()  // a context load in flight would bring the screen back to the chat being left (ADV-06)
    }
    val restoredDraft = loadDraft(conversationId)
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    val serialAtStart = sendSerial
    conversationJob?.cancel()
    _uiState.update { it.copy(loadingHistory = true) }
    return viewModelScope.launch {
        try {
            // UX-8: what the phone kept shows at once; the server then has the last word.
            paintOfflineCopy(conversationId)
            val session = if (activate) api.updateSession(
                baseUrl,
                s.apiToken,
                engine = myEngine(),
                conversationId = conversationId,
                includeConversationId = true
            ).session else null
            val history = api.fetchConversationMessages(baseUrl, s.apiToken, conversationId, engine = myEngine())

            val loadedMsgs = history.messages.map { tm ->
                val isUser = tm.role == "user"
                val userImages = if (isUser) {
                    tm.attachments.filter { it.looksLikeImage }.map { att ->
                        // No token in the URL: the image is fetched with the Authorization header.
                        "${baseUrl.trim().trimEnd('/')}/files/${att.id}" to att.displayName
                    }
                } else emptyList()
                val userOtherFiles = if (isUser) {
                    tm.attachments.filter { !it.looksLikeImage }.map { it.displayName }
                } else emptyList()

                val mappedSteps = mutableListOf<AgentStep>()
                tm.steps.forEachIndexed { idx, step ->
                    if (step.toolName == "system_message" || step.toolName == "agent_response") return@forEachIndexed
                    mappedSteps.add(formatAgentStep(
                        index = idx,
                        kind = step.kind,
                        toolName = step.toolName,
                        rawDetail = step.detail.ifBlank { step.text },
                        output = step.output,
                        isDone = step.stepState.isBlank() || step.stepState.equals("DONE", true),
                        serverLabel = step.label,
                    ).copy(
                        paths = step.paths,
                        command = step.command,
                        exitCode = step.exitCode,
                        phase = step.stepState,
                        startedMs = parseIsoMs(step.startedAt),
                        endedMs = parseIsoMs(step.endedAt),
                    ))
                }
                val durSec = tm.durationSeconds?.takeIf { it > 0 }?.let { Math.round(it).toInt().coerceAtLeast(1) } ?: runCatching {
                    if (tm.startedAt.isNotBlank() && tm.createdAt.isNotBlank()) {
                        // Servers send both "…Z" and "…+00:00"; OffsetDateTime accepts either.
                        val startMs = java.time.OffsetDateTime.parse(tm.startedAt).toInstant().toEpochMilli()
                        val endMs = java.time.OffsetDateTime.parse(tm.createdAt).toInstant().toEpochMilli()
                        val diff = ((endMs - startMs) / 1000L).toInt()
                        if (diff > 0) diff else null
                    } else null
                }.getOrNull()

                ChatMessage(
                    id = UUID.randomUUID().toString(),
                    role = if (isUser) MessageRole.USER else MessageRole.ASSISTANT,
                    text = tm.text,
                    steps = mappedSteps,
                    imageNames = userOtherFiles,
                    remoteImageUrls = userImages,
                    downloadableFiles = if (isUser) emptyList() else tm.attachments,
                    tokensUsed = tm.tokens.takeIf { it > 0 },
                    processedTokensUsed = tm.processedTokens.takeIf { it > tm.tokens },
                    durationSeconds = durSec,
                    createdMs = parseIsoMs(tm.createdAt),
                    compacted = tm.compacted,
                    checklist = if (isUser) emptyList() else tm.checklist,
                    questions = if (isUser) emptyList() else tm.questions,
                    subagents = if (isUser) emptyList() else tm.subagents,
                    artifacts = if (isUser) emptyList() else tm.artifacts,
                    sandbox = tm.sandbox,
                    restoredFromHistory = true,
                    turnOutcome = if (isUser) null else historyTurnOutcome(tm.turnOutcome, tm.errorKind),
                    errorKind = tm.errorKind,
                )
            }

            val local = _uiState.value.takeIf { it.activeConversationId == conversationId && it.settings.activeNodeId == s.activeNodeId }
            val restored = restoreHistoryFailures(loadedMsgs, local?.messages.orEmpty())
            val fallbackBanner = if (restored.isEmpty()) {
                listOf(
                    ChatMessage(
                        id = UUID.randomUUID().toString(),
                        role = MessageRole.SYSTEM,
                        text = "Conversation resumed: ${conversationId.take(8)}"
                    )
                )
            } else {
                restored
            }

            // A refresh that took long and meets a message sent meanwhile would erase it and its answer (ADV-05).
            if (!activate && serialAtStart != sendSerial) return@launch
            _uiState.update {
                val lastAssistant = fallbackBanner.lastOrNull()?.takeIf { m -> m.role == MessageRole.ASSISTANT }
                // Each conversation brings back the model and effort it last used (the server remembers them).
                val own = session?.takeIf { s -> s.engine == it.activeEngine }
                it.copy(
                    activeConversationId = conversationId,
                    activeWorkdir = session?.workdir ?: it.activeWorkdir,
                    activeModel = own?.model?.ifBlank { null } ?: it.activeModel,
                    activeEffort = own?.effort?.ifBlank { null } ?: it.activeEffort,
                    messages = fallbackBanner,
                    offlineCopyShown = false,
                    inputText = restoredDraft,
                    liveResponseSnippet = if (it.isLiveMode && lastAssistant != null) cleanLiveSnippet(lastAssistant.text) else it.liveResponseSnippet,
                    liveAttachments = if (it.isLiveMode && lastAssistant != null) lastAssistant.downloadableFiles else it.liveAttachments,
                    conversations = it.conversations.map { c ->
                        if (c.id == conversationId) c.copy(hasUnread = false) else c
                    }
                )
            }
            if (!activate) return@launch
            val st = catchingNonCancellation { api.fetchStatus(baseUrl, s.apiToken, conversationId) }.getOrNull()
            val run = st?.activeRun
            // The card of a run elsewhere goes away once that run is on screen or has ended.
            if (st != null && (run?.running != true || run.conversationId == conversationId)) {
                _uiState.update { it.copy(backgroundRun = null) }
            }
            if (run != null && run.running && run.conversationId == conversationId) {
                attachToActiveRun(run)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            // With the copy on screen, a server that cannot be reached is not an error: the banner says it.
            if (!_uiState.value.offlineCopyShown) reportSessionError(e) { openConversation(conversationId, activate) }
        } finally {
            // A newer opening replaces this one: only the latest says that loading has ended.
            if (conversationJob === coroutineContext[Job]) _uiState.update { it.copy(loadingHistory = false) }
        }
    }.also { conversationJob = it }
}

/**
 * The run waits for a permission and the bubble that follows it has no card to answer it: the snapshot of the run
 * only brings the request's id, the card itself (command, reason, paths) comes with the `permission_request` event.
 */
internal fun needsPermissionReplay(run: ActiveRunInfo, messages: List<ChatMessage>, bubbleId: String?): Boolean =
    run.pendingKind == "permission" && !run.pendingPermissionId.isNullOrBlank() &&
        messages.firstOrNull { it.id == bubbleId }?.permissionRequest == null

/** What the bubble of a run in progress says it is doing (the step it names, or the status in words). */
private fun MainViewModel.runStatusHint(status: String, steps: List<AgentStep>): String? {
    val rawStatus = status.trim()
    if (rawStatus.isBlank()) return null
    return steps.lastOrNull { it.toolName.equals(rawStatus, ignoreCase = true) }?.let(::agentStepHint)
        ?: agentToolLabel(rawStatus)?.let { "$it…" }
        ?: rawStatus.replace('_', ' ')
}

/** The card is rebuilt from the run's own events, because the snapshot of the run has no title or detail. */
private fun MainViewModel.replayPermissionCardIfMissing(run: ActiveRunInfo) {
    if (needsPermissionReplay(run, _uiState.value.messages, activeAssistantMsgId) && replayJob?.isActive != true) {
        replayCurrentRun()
    }
}

/**
 * The reply text once a snapshot of the run arrives. While a replay rebuilds the reply from the run's own events, the
 * snapshot must not replace it: the events still to come would be added on top of text that already has them (a repeated
 * paragraph, sometimes cut in the middle).
 */
internal fun textAfterSnapshot(replaying: Boolean, shown: String, snapshot: String): String =
    if (replaying) shown else snapshot.ifBlank { shown }

internal fun MainViewModel.attachToActiveRun(run: ActiveRunInfo) {
    if (!run.running) return
    _uiState.update { state ->
        val msgs = state.messages.toMutableList()
        val lastUser = msgs.lastOrNull { it.role == MessageRole.USER }
        if (run.prompt.isNotBlank() && !isSamePrompt(lastUser?.text.orEmpty(), run.prompt)) {
            // A bubble still marked as streaming belongs to the previous turn (its end was missed while offline):
            // it closes, and the new prompt and its answer go after it, in order.
            msgs.replaceAll { if (it.isStreaming) it.copy(isStreaming = false, statusHint = null) else it }
            msgs.add(
                ChatMessage(
                    id = UUID.randomUUID().toString(),
                    role = MessageRole.USER,
                    text = run.prompt
                )
            )
        }
        val existingStream = msgs.lastOrNull { it.role == MessageRole.ASSISTANT && it.isStreaming }
        val mappedSteps = run.steps.mapIndexed { position, st ->
            val idx = st.stepIndex ?: position
            val formatted = formatAgentStep(
                index = idx,
                kind = st.kind,
                toolName = st.toolName,
                rawDetail = st.detail.ifBlank { st.text },
                output = st.output,
                isDone = st.stepState.equals("DONE", ignoreCase = true),
                serverLabel = st.label,
            )
            val prevPaths = existingStream?.steps
                ?.firstOrNull { it.index == idx || (it.toolName == formatted.toolName && it.rawDetail == formatted.rawDetail && it.paths.isNotEmpty()) }
                ?.paths.orEmpty()
            formatted.copy(
                paths = st.paths.ifEmpty { prevPaths },
                command = st.command,
                exitCode = st.exitCode,
                phase = st.stepState,
                startedMs = parseIsoMs(st.startedAt),
                endedMs = parseIsoMs(st.endedAt),
            )
        }
        val statusHint = runStatusHint(run.status, mappedSteps)
        if (existingStream == null) {
            val msgId = UUID.randomUUID().toString()
            activeAssistantMsgId = msgId
            msgs.add(
                ChatMessage(
                    id = msgId,
                    role = MessageRole.ASSISTANT,
                    text = run.text,
                    steps = mappedSteps,
                    editedFiles = extractEditedPaths(mappedSteps),
                    statusHint = statusHint ?: tr("Running…"),
                    isStreaming = true,
                    turnStartedMs = parseIsoMs(run.startedAt.orEmpty()),
                    checklist = run.checklist,
                    questions = run.questions,
                    pendingPermissionId = run.pendingPermissionId,
                    subagents = run.subagents,
                    artifacts = run.artifacts
                )
            )
        } else {
            activeAssistantMsgId = existingStream.id
            val i = msgs.indexOfFirst { it.id == existingStream.id }
            if (i >= 0) {
                msgs[i] = existingStream.copy(
                    text = textAfterSnapshot(replaying = replayJob?.isActive == true, shown = existingStream.text, snapshot = run.text),
                    steps = mappedSteps.ifEmpty { existingStream.steps },
                    editedFiles = (existingStream.editedFiles + extractEditedPaths(mappedSteps)).distinct(),
                    statusHint = statusHint ?: existingStream.statusHint,
                    turnStartedMs = existingStream.turnStartedMs.takeIf { it > 0 } ?: parseIsoMs(run.startedAt.orEmpty()),
                    checklist = run.checklist.ifEmpty { existingStream.checklist },
                    questions = run.questions.ifEmpty { existingStream.questions },
                    pendingPermissionId = run.pendingPermissionId,
                    subagents = mergeSubagents(existingStream.subagents, run.subagents),
                    artifacts = run.artifacts.ifEmpty { existingStream.artifacts }
                )
            }
        }
        state.copy(isStreaming = true, messages = msgs)
    }
    replayPermissionCardIfMissing(run)
    if (activeRunPollJob?.isActive == true) return
    activeRunPollJob = viewModelScope.launch {
        while (true) {
            delay(1500)
            val s = _uiState.value.settings
            val baseUrl = activeBaseUrl(s)
            val cid = _uiState.value.activeConversationId ?: break
            val st = catchingNonCancellation { api.fetchStatus(baseUrl, s.apiToken, cid) }.getOrNull() ?: continue
            val nextRun = st.activeRun
            if (nextRun != null && nextRun.running && nextRun.conversationId == cid) {
                // While connected and already showing the reply, its events are the truth: a snapshot would repeat them.
                val live = _uiState.value
                val showing = live.messages.any { it.role == MessageRole.ASSISTANT && it.isStreaming }
                if (!(live.isConnected && showing)) attachToActiveRun(nextRun)
            } else {
                val startedMs = _uiState.value.messages.lastOrNull { it.isStreaming }?.turnStartedMs ?: 0L
                _uiState.update { it.copy(isStreaming = false) }
                activeAssistantMsgId = null
                selectConversation(cid)
                refreshContext()
                notifyBackground(
                    tr("Loro finished"),
                    finishedMessage(
                        tr("The task has finished."), tr("It took"),
                        if (startedMs > 0) (System.currentTimeMillis() - startedMs) / 1000 else null,
                    ),
                    _uiState.value.settings.client.notifyCompleted,
                )
                break
            }
        }
    }
}

internal fun MainViewModel.resumeAfterReconnect() {
    val send = unackedSend
    if (send != null && _uiState.value.isStreaming && System.currentTimeMillis() - unackedSendAtMs < 120_000L) send()
    else replayCurrentRun()
}

/** After a drop, rebuild the streaming reply from the run's own events, from the first one (CONV-05). */
internal fun MainViewModel.replayCurrentRun() {
    val msgId = activeAssistantMsgId ?: return
    if (!_uiState.value.isStreaming || isOrchestrating()) return
    val s = _uiState.value.settings
    replayJob?.cancel()
    replayJob = viewModelScope.launch {
        val job = coroutineContext[Job]
        try {
            val open = _uiState.value.activeConversationId
            val run = api.fetchStatus(activeBaseUrl(s), s.apiToken, open).activeRun
            if (run == null || !run.running || (open != null && run.conversationId != null && run.conversationId != open)) return@launch
            var cleared = false
            api.streamCurrentRun(activeBaseUrl(s), s.apiToken, open) { ev ->
                viewModelScope.launch {
                    if (job?.isActive == false && job.isCancelled) return@launch
                    // Cleared on the first event, so a failed replay leaves what was on screen.
                    if (!cleared) {
                        cleared = true
                        clearForReplay(msgId)
                    }
                    handleWsEvent(ev)
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            // No running turn (410) or no network: what is on screen stays.
            dev.sergiomoral.loro.util.LocalDiagnostics.log("WS", tr("Could not redo the answer: ${e.message}"))
        }
    }
}

internal fun MainViewModel.clearForReplay(msgId: String) {
    val shown = _uiState.value.messages.firstOrNull { it.id == msgId }?.text.orEmpty()
    replayHeardChars = maxOf(replayHeardChars, shown.length + pendingDisplayBuffer.length)
    holdingTextForAudio = false  // replayed text is shown at once: most of it was already heard
    pendingDisplayBuffer.clear()
    _uiState.update { st -> st.copy(messages = st.messages.map { if (it.id == msgId) it.copy(text = "", steps = emptyList()) else it }) }
}

fun MainViewModel.openFolderBrowser() {
    _uiState.update { it.copy(folderBrowserOpen = true) }
    browseFolder(_uiState.value.activeWorkdir)
}

fun MainViewModel.closeFolderBrowser() {
    _uiState.update { it.copy(folderBrowserOpen = false) }
}

fun MainViewModel.browseFolder(path: String?) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    viewModelScope.launch {
        _uiState.update { it.copy(folderBrowserLoading = true) }
        catchingNonCancellation { api.browseFs(baseUrl, s.apiToken, path) }
            .onSuccess { data ->
                _uiState.update { it.copy(folderBrowserLoading = false, folderBrowserData = data) }
            }
            .onFailure { e ->
                _uiState.update { it.copy(folderBrowserLoading = false, bannerMessage = e.localizedMessage) }
            }
    }
}

/** `onDone` gets the error to show, or null once the new folder is open in the browser. */
fun MainViewModel.createProjectFolder(parent: String, name: String, git: Boolean, onDone: (String?) -> Unit) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.createFolder(activeBaseUrl(s), s.apiToken, parent, name, git) }
            .onSuccess { path ->
                onDone(null)
                browseFolder(path)
            }
            .onFailure { e -> onDone(e.localizedMessage.orEmpty()) }
    }
}

fun MainViewModel.selectCustomProjectFolder(path: String) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    viewModelScope.launch {
        catchingNonCancellation { api.addProject(baseUrl, s.apiToken, path) }
            .onSuccess { res ->
                _uiState.update {
                    it.copy(
                        activeWorkdir = res.activeWorkdir.ifBlank { path },
                        projects = res.projects,
                        folderBrowserOpen = false
                    )
                }
            }
            .onFailure { e ->
                _uiState.update { it.copy(bannerMessage = e.localizedMessage) }
            }
    }
}

fun MainViewModel.searchConversationsContent(query: String) {
    if (_uiState.value.isSwitchingEngine) return
    searchJob?.cancel()
    val q = query.trim()
    if (q.length < 2) {
        _uiState.update { it.copy(conversationSearchResults = null) }
        return
    }
    searchJob = viewModelScope.launch {
        delay(250)
        val s = _uiState.value.settings
        val baseUrl = activeBaseUrl(s)
        catchingNonCancellation { api.searchConversations(baseUrl, s.apiToken, q, allEngines = !isOrchestrating()) }
            .onSuccess { res ->
                _uiState.update { it.copy(conversationSearchResults = res.conversations) }
            }
    }
}
