package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.util.TaskMonitorService
import dev.sergiomoral.loro.network.branchContext
import dev.sergiomoral.loro.ui.i18n.tr
import android.net.Uri
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.data.ArtifactRef
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.data.PermissionRequestInfo
import dev.sergiomoral.loro.data.QueuedPrompt
import dev.sergiomoral.loro.data.ServerQueueItem
import dev.sergiomoral.loro.data.SpeechKind
import dev.sergiomoral.loro.util.catchingNonCancellation
import dev.sergiomoral.loro.voice.spokenChangesSummary
import dev.sergiomoral.loro.voice.speakableText
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.util.NotificationHelper
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.UUID

// Events of a running turn, offers to continue in a copy, failures and background notices.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

/**
 * The chat on screen runs a turn that this phone did not send (another device or the web): open it again when it starts, so
 * the phone follows it, and once more when it ends, so the finished answer and the changes are there without leaving.
 */
private fun hasUnlistedConversation(items: List<ActivityItem>, shown: MainUiState): Boolean {
    val known = shown.conversations.mapTo(HashSet()) { it.id }
    return items.any { it.engine == shown.activeEngine && it.conversationId != null && it.conversationId !in known }
}

internal fun MainViewModel.followRemoteTurn(items: List<ActivityItem>) {
    val shown = _uiState.value
    // A conversation born on another device is not in the list yet: read it, so the drawer has it without being reopened.
    val now = System.currentTimeMillis()
    if (!isOrchestrating() && now - lastActivityListReadAtMs > 3_000 && hasUnlistedConversation(items, shown)) {
        lastActivityListReadAtMs = now
        viewModelScope.launch { refreshConversationList() }
    }
    val open = shown.activeConversationId
    if (open == null || isOrchestrating() || _uiState.value.isStreaming) {
        if (remoteRunSeen != open) remoteRunSeen = null
        return
    }
    val running = items.any { it.conversationId == open && it.state == "running" }
    when {
        running && remoteRunSeen != open -> {
            remoteRunSeen = open
            viewModelScope.launch { openConversation(open, activate = false) }
        }
        !running && remoteRunSeen == open -> {
            remoteRunSeen = null
            viewModelScope.launch { openConversation(open, activate = false) }
        }
    }
}

/** A turn started in another conversation while this one is open: the bar with «Follow» appears then, not on the next reload. */
private fun MainViewModel.showRunElsewhere(items: List<ActivityItem>) {
    val state = _uiState.value
    val chat = state.activeConversationId
    val elsewhere = if (isOrchestrating() || state.isSwitchingEngine) null else conversationElsewhere(items, chat, state.backgroundRun?.conversationId)
    if (elsewhere == null) {
        if (state.backgroundRun != null) _uiState.update { it.copy(backgroundRun = null) }
        return
    }
    if (state.backgroundRun?.conversationId == elsewhere) return
    val s = state.settings
    viewModelScope.launch {
        val run = catchingNonCancellation { api.fetchStatus(activeBaseUrl(s), s.apiToken, elsewhere) }.getOrNull()?.activeRun
        if (run?.running != true || run.conversationId != elsewhere) return@launch
        _uiState.update { if (it.activeConversationId == chat && !it.isSwitchingEngine) it.copy(backgroundRun = run) else it }
    }
}

internal fun MainViewModel.handleWsEvent(ev: WsEvent) {
    if (ev.type == "queue") {
        // A server of another version may send an item without an id or prompt: skip it instead of closing the app.
        val queued = ev.items.mapNotNull { runCatching { eventJson.decodeFromJsonElement(ServerQueueItem.serializer(), it) }.getOrNull() }
        _uiState.update { it.copy(serverQueue = queued, serverQueuePaused = ev.paused) }
        return
    }
    if (ev.type == "activity") {
        val items = ev.items.mapNotNull { runCatching { eventJson.decodeFromJsonElement(ActivityItem.serializer(), it) }.getOrNull() }
        _uiState.update { it.copy(activity = items) }
        followRemoteTurn(items)
        showRunElsewhere(items)
        return
    }
    if (ev.type == "queue_started") {
        ev.item?.let(::showQueuedTurn)
        return
    }
    if (ev.type == "team") {  // 64: only the orchestration on screen changes what is shown
        if (isOrchestrating() && _uiState.value.activeConversationId == ev.orchestrationId) {
            _uiState.update { it.copy(orchestratorTeam = ev.team) }
        }
        if (isOrchestrating()) ev.orchestrationId?.let { orchestrator.teamChanged(it, ev.team) }
        orchestrationLive.onSocket(ev.orchestrationId)
        return
    }
    if (ev.type == "orchestration_update") {
        ev.orchestrationId?.let { orchestrator.orchestrationUpdated(it, ev.title.orEmpty()) }
        orchestrationLive.onSocket(ev.orchestrationId)
        return
    }
    if (ev.type == "orchestration_live") {  // ORQ-VISTA: a task of a turn in the foreground moved
        orchestrationLive.onSocket(ev.orchestrationId)
        return
    }
    if (ev.type == "owner_notice") {  // C-59: whatever chat is on screen
        ev.notice?.takeIf { it.kind == QUOTA_NOTICE }?.let(::onQuotaNotice)
        return
    }
    if (ev.streamId != null && ev.streamId != shownStreamId) {  // it belongs to a chat not on screen
        if (ev.type == "done" && ev.sandbox?.needsApproval == true) {
            val message = tr("Another conversation has changes waiting for your approval.")
            _uiState.update { it.copy(bannerMessage = message) }
            notifyBackground(tr("Changes to approve"), message, _uiState.value.settings.client.notifyCompleted)
        }
        return
    }
    if (ev.type == "accepted" && ev.clientMessageId != null && ev.clientMessageId != shownStreamId) return
    lastWsEventAtMs = System.currentTimeMillis()
    val msgId = activeAssistantMsgId
    if (ev.type == "done" || ev.type == "error" || ev.type == "cancelled") {
        unackedSend = null
        if (ev.type != "cancelled") markSeenOnScreen()
        conversationTeam.onSocket()
    }
    when (ev.type) {
        "accepted" -> {
            unackedSend = null
            if (ev.duplicate) replayCurrentRun()  // it is already running: follow it
        }
        "init" -> {
            _uiState.update { st ->
                st.copy(
                    activeConversationId = ev.conversationId ?: st.activeConversationId,
                    queuedPrompts = if (st.activeConversationId == null && ev.conversationId != null) {
                        st.queuedPrompts.map { item ->
                            if (isQueuedPromptInActiveChat(item)) item.copy(conversationId = ev.conversationId) else item
                        }
                    } else st.queuedPrompts,
                    messages = st.messages.map {
                        if (it.id == msgId) it.copy(statusHint = tr("Thinking…")) else it
                    }.let { shown -> if (ev.taskStateResumed) markResumedState(shown) else shown }
                )
            }
        }
        "permission_resolved" -> ev.requestId?.let { id ->
            // Answered here or on another device: the card stops asking (72: or the next executor's takes it).
            _uiState.update { st ->
                st.copy(messages = st.messages.map {
                    val message = if (it.pendingPermissionId == id) it.copy(pendingPermissionId = null) else it
                    PermissionQueue.resolved(message, id, ev.approved ?: false, ev.code == "unanswered")
                })
            }
        }
        "permission_request" -> {
            // 72: a delegated executor asks the owner; the card names its engine.
            val asker = ev.executorEngine?.takeIf { ev.agentRole == "executor" && it.isNotBlank() }
                ?.let { id -> _uiState.value.engines.firstOrNull { it.id == id }?.name ?: id }.orEmpty()
            val pr = PermissionRequestInfo(
                requestId = ev.requestId.orEmpty(),
                toolName = ev.toolName.orEmpty().ifBlank { "tool" },
                detail = ev.detail.orEmpty(),
                title = ev.title.orEmpty().ifBlank { tr("Confirm action") },
                asker = asker,
                order = ev.askOrder ?: 0,
                full = ev.full.orEmpty(),
                reason = ev.reason.orEmpty(),
                paths = ev.paths,
                canExplain = ev.canExplain,
            )
            val current = _uiState.value.messages.firstOrNull { it.id == msgId } ?: return
            // A replay brings back requests already shown: do not announce them twice.
            val changed = PermissionQueue.asked(current, pr) ?: return
            _uiState.update { st ->
                st.copy(
                    messages = st.messages.map {
                        if (it.id == msgId) {
                            (PermissionQueue.asked(it, pr) ?: it).copy(statusHint = tr("Waiting for approval…"))
                        } else it
                    }
                )
            }
            if (changed.permissionRequest?.requestId != pr.requestId) return  // it waits behind another one
            notifyBackground(tr("Loro needs approval"), tr("The agent is waiting for your decision."), _uiState.value.settings.client.notifyApproval)
            if (_uiState.value.isLiveMode) {
                // Say what is asked before asking for the decision (VOZ-11).
                val asked = speakableText(pr.detail).take(160).trim()
                val what = if (asked.isBlank()) pr.title else "${pr.title}: $asked"
                voice.speakOneShot("Permission requested. $what. Say approve or reject.")
            } else if (shouldSpeakActiveTurn()) {
                speakMessage(tr("Loro needs your approval."))
            }
        }
        "status" -> {
            // C-32: the project was busy, so this answer only reads and may see files halfway through a change.
            if (ev.toolName == "read_only_turn") _uiState.update { it.copy(bannerMessage = ev.detail) }
            val rawTool = ev.toolName.orEmpty().trim()
            val rawState = ev.state.orEmpty().trim()
            val ignoredInternal = setOf("system_message", "ephemeral_message", "agent_response", "user_input", "checkpoint", "planner_response")
            if (rawTool in ignoredInternal || (rawTool.isBlank() && rawState in ignoredInternal)) return
            if (isGenericAgentResponse(rawTool, rawState, ev.label.orEmpty(), ev.detail.orEmpty(), ev.output.orEmpty(),
                    ev.command.orEmpty(), ev.paths)) return
            val isThought = rawState in listOf("thinking", "thought", "reasoning") && rawTool.isBlank()
            val detail = ev.detail.orEmpty().trim()
            val output = ev.output.orEmpty().trim()
            val isDone = ev.stepState.equals("DONE", ignoreCase = true)
            val stepIdx = ev.stepIndex ?: -1
            val newStep = formatAgentStep(
                index = if (stepIdx >= 0) stepIdx else 0,
                kind = if (isThought) "thought" else "tool",
                toolName = rawTool.ifBlank { ev.state.orEmpty() },
                rawDetail = detail,
                output = output,
                isDone = isDone,
                serverLabel = ev.label.orEmpty(),
            ).copy(
                paths = ev.paths,
                command = ev.command.orEmpty(),
                exitCode = ev.exitCode,
                phase = ev.stepState.orEmpty(),
                // SUB-1: the times the server saw (tools in parallel overlap in them); without them, when it arrived.
                startedMs = parseIsoMs(ev.startedAt.orEmpty()).takeIf { it > 0 } ?: System.currentTimeMillis(),
                endedMs = parseIsoMs(ev.endedAt.orEmpty()).takeIf { it > 0 } ?: System.currentTimeMillis(),
            )
            val hint = agentStepHint(newStep)
            // A finished step may have written files: the diffs of the turn at work follow it.
            if (!isThought && (isDone || ev.stepState.equals("FAILED", ignoreCase = true))) files.refreshDiffSoon(ev.paths)

            _uiState.update { st ->
                st.copy(
                    messages = st.messages.map { msg ->
                        if (msg.id != msgId) return@map msg
                        val indexedStep = newStep.copy(index = if (stepIdx >= 0) stepIdx else msg.steps.size)
                        val updatedSteps = if (stepIdx >= 0 && msg.steps.any { it.index == stepIdx }) {
                            msg.steps.map { existing ->
                                if (existing.index != stepIdx) existing
                                else if (isThought && existing.kind == "thought") {
                                    val combined = (existing.detail + (ev.detail ?: "")).take(600)
                                    existing.copy(detail = combined, rawDetail = combined)
                                } else {
                                    indexedStep.copy(
                                        startedMs = existing.startedMs.takeIf { it > 0 } ?: indexedStep.startedMs,
                                        detail = indexedStep.detail.ifBlank { existing.detail },
                                        rawDetail = indexedStep.rawDetail.ifBlank { existing.rawDetail },
                                        output = indexedStep.output.ifBlank { existing.output },
                                        paths = indexedStep.paths.ifEmpty { existing.paths },
                                        command = indexedStep.command.ifBlank { existing.command },
                                        exitCode = indexedStep.exitCode ?: existing.exitCode,
                                    )
                                }
                            }
                        } else {
                            val prev = msg.steps.lastOrNull()
                            if (isThought && prev != null && prev.kind == "thought") {
                                val combined = (prev.detail + (ev.detail ?: "")).take(600)
                                msg.steps.dropLast(1) + prev.copy(detail = combined, rawDetail = combined)
                            } else if (prev != null && prev.kind == indexedStep.kind && prev.title == indexedStep.title && prev.detail == indexedStep.detail) {
                                val mergedPaths = (prev.paths + indexedStep.paths).distinct()
                                if (mergedPaths == prev.paths && prev.isDone == (prev.isDone || indexedStep.isDone)) {
                                    msg.steps
                                } else {
                                    msg.steps.dropLast(1) + prev.copy(
                                        endedMs = indexedStep.endedMs,
                                        paths = mergedPaths,
                                        isDone = prev.isDone || indexedStep.isDone,
                                    )
                                }
                            } else {
                                msg.steps + indexedStep
                            }
                        }
                        val mergedEdited = (msg.editedFiles + extractEditedPaths(updatedSteps)).distinct()
                        msg.copy(
                            statusHint = hint,
                            steps = updatedSteps,
                            editedFiles = mergedEdited,
                            turnStartedMs = msg.turnStartedMs.takeIf { it > 0 }
                                ?: activeTurnStartMs.takeIf { it > 0 } ?: System.currentTimeMillis(),
                        )
                    }
                )
            }
        }
        "loop_suspected" -> handleLoopSuspected(ev, msgId)
        "retrying" -> {
            // UX-5: the engine waits to retry a request (rate limit, overloaded); cleared when the answer comes.
            val hint = if (ev.active == false) tr("Thinking…") else retryStatusHint(ev.reason, ev.errorStatus, ev.attempt, ev.maxRetries)
            _uiState.update { st ->
                st.copy(messages = st.messages.map { if (it.id == msgId) it.copy(statusHint = hint) else it })
            }
        }
        "checklist" -> {
            val chk = ev.steps
            _uiState.update { st ->
                st.copy(
                    messages = st.messages.map {
                        if (it.id == msgId) it.copy(checklist = chk) else it
                    }
                )
            }
        }
        "question" -> {
            val qs = ev.questions
            _uiState.update { st ->
                st.copy(
                    messages = st.messages.map {
                        if (it.id == msgId) it.copy(questions = qs) else it
                    }
                )
            }
            if (_uiState.value.isLiveMode && qs.isNotEmpty() && qs.first().options.isNotEmpty()) {
                val options = qs.first().options.take(6).mapIndexed { i, opt -> "${i + 1}, $opt" }
                val best = qs.first().recommended
                voice.speakOneShot(
                    if (best.isBlank()) "Question: ${qs.first().question}. Options: ${options.joinToString(". ")}. Say the number."
                    else "Question: ${qs.first().question}. Options: ${options.joinToString(". ")}. Recommended: $best. Say the number."
                )
            }
        }
        "progress_voice" -> {
            val hint = ev.text.orEmpty().trim()
            if (hint.isNotEmpty()) {
                _uiState.update { st ->
                    st.copy(
                        messages = st.messages.map {
                            if (it.id == msgId) it.copy(statusHint = hint) else it
                        }
                    )
                }
                val st = _uiState.value
                val shouldSpeak = st.isLiveMode || st.settings.autoReadTts || (lastTurnWasVoice && st.settings.autoSpeakOnVoice)
                if (shouldSpeak && hears(SpeechKind.Progress) && !voice.isSpeaking.value) {
                    lastVoiceProgressAtMs = System.currentTimeMillis()
                    lastSpokenProgressHint = hint
                    voice.speakOneShot(hint)
                }
            }
        }
        "subagent" -> {
            // SUB-1: the event is the whole state of one subagent: it replaces what the phone had under that id.
            val item = subagentFromEvent(ev, tr("Subagent"))
            _uiState.update { st ->
                st.copy(messages = st.messages.map { msg ->
                    if (msg.id != msgId) msg else msg.copy(subagents = mergeSubagent(msg.subagents, item))
                })
            }
            conversationTeam.onSocket()
        }
        "artifact" -> {
            val apath = ev.path.orEmpty()
            val aname = ev.name.orEmpty().ifBlank { apath.substringAfterLast('/') }
            if (apath.isNotBlank()) {
                _uiState.update { st ->
                    st.copy(
                        messages = st.messages.map { msg ->
                            if (msg.id != msgId) msg
                            else if (msg.artifacts.any { it.path == apath }) msg
                            else msg.copy(artifacts = msg.artifacts + ArtifactRef(path = apath, name = aname))
                        }
                    )
                }
            }
        }
        "delta" -> {
            val delta = ev.text.orEmpty()
            if (delta.isEmpty()) return
            val (unheard, stillHeard) = unheardPart(delta, replayHeardChars)
            replayHeardChars = stillHeard
            if (shouldSpeakActiveTurn() && hears(SpeechKind.LiveAnswer) && unheard.isNotEmpty()) {
                voice.appendStreamingDelta(unheard)
            }
            if (holdingTextForAudio) {
                pendingDisplayBuffer.append(delta)
                return
            }
            _uiState.update { st ->
                val updatedMsgs = st.messages.map {
                    if (it.id == msgId) {
                        it.copy(text = it.text + delta, statusHint = null)
                    } else {
                        it
                    }
                }
                val snippet = updatedMsgs.firstOrNull { it.id == msgId }?.text.orEmpty()
                st.copy(
                    messages = updatedMsgs,
                    liveResponseSnippet = cleanLiveSnippet(snippet)
                )
            }
        }
        "done" -> {
            activeRunPollJob?.cancel()
            activeRunPollJob = null
            if (ev.needsWrite && !isOrchestrating()) offerAfterReadOnly(ev.canCopy)
            files.refreshDiffSoon(emptyList(), whole = true)
            // UX-9 / CAP-3/4: the turn's files with their lines, and the project's changes chip, read at the turn's end.
            files.loadTurnChanges()
            viewModelScope.launch { refreshConversationList() }
            ev.taskSuggestion?.let { hint -> offerTaskHint(hint, ev.conversationId) }
            ev.contextUsage?.let { gauge ->
                _uiState.update { it.copy(contextGauge = gauge, contextGaugeConversation = ev.conversationId ?: it.activeConversationId) }
            }
            ev.compactHint?.takeIf { _uiState.value.settings.client.compactNotices }?.let { hint -> _uiState.update { it.copy(compactHint = hint) } }
            if (ev.memoryProposals.isNotEmpty()) _uiState.update { it.copy(proposalHint = ev.memoryProposals) }
            ev.skillProposals.firstOrNull()?.let { p -> _uiState.update { it.copy(skillProposalHint = p.name) } }
            if (ev.ownerNotices.isNotEmpty()) _uiState.update { it.copy(ownerNotices = ev.ownerNotices) }
            orchestratorConfig.refreshPendingProposals()
            val shouldSpeak = shouldSpeakActiveTurn()
            if (shouldSpeak) {
                val doneMessage = _uiState.value.messages.firstOrNull { it.id == msgId }
                if (hears(SpeechKind.FinalAnswer)) {
                    voice.appendStreamingDelta(ev.response?.takeIf { it.isNotBlank() } ?: doneMessage?.text.orEmpty())
                }
                voice.flushStreamingBuffer()
                // IDEA-03: say which files the turn changed, after the answer.
                if (hears(SpeechKind.Extra)) spokenChangesSummary(doneMessage?.editedFiles.orEmpty())?.let { voice.speakNext(it) }
                ev.spokenChecks?.takeIf { hears(SpeechKind.Extra) }?.let { voice.speakNext(it) }
                ev.spokenTook?.takeIf { hears(SpeechKind.Extra) }?.let { voice.speakNext(it) }
                if (ev.sandbox?.needsApproval == true) voice.speakNext(tr("The changes are in a separate copy, waiting for your approval."))
                if (ev.compactHint != null && _uiState.value.settings.client.compactNotices && hears(SpeechKind.Extra)) {
                    voice.speakNext(tr("This conversation is getting long: it is a good time to shorten it."))
                }
            }
            setLastTurnWasVoice(false)
            val finalText = ev.response
            val tokens = ev.usage?.effectiveNewTokens()?.takeIf { it > 0L }
            val procTokens = ev.usage?.effectiveProcessedTokens()?.takeIf { it > (tokens ?: 0L) }
            val revealNow = !holdingTextForAudio || !shouldSpeak
            if (revealNow) {
                holdingTextForAudio = false
                pendingDisplayBuffer.clear()
                _uiState.update { st ->
                    st.copy(
                        isStreaming = false,
                        activeConversationId = ev.conversationId ?: st.activeConversationId,
                        liveResponseSnippet = if (st.isLiveMode) {
                            finalText?.let(::cleanLiveSnippet) ?: cleanLiveSnippet(st.messages.firstOrNull { it.id == msgId }?.text.orEmpty())
                        } else st.liveResponseSnippet,
                        liveAttachments = if (st.isLiveMode) ev.attachments else st.liveAttachments,
                        messages = st.messages.map {
                            if (it.id == msgId) {
                                val resolvedText = if (!finalText.isNullOrBlank()) {
                                    finalText
                                } else {
                                    it.text.replace(Regex("\\[\\[SEND_FILE:[^\\]]+\\]\\]"), "").trim()
                                }
                                val localElapsed = if (activeTurnStartMs > 0L) {
                                    ((System.currentTimeMillis() - activeTurnStartMs) / 1000L).toInt().coerceAtLeast(1)
                                } else null
                                val serverDur = ev.durationSeconds?.toInt()
                                val resolvedDur = when {
                                    localElapsed != null && (serverDur == null || serverDur > localElapsed * 2 + 10) -> localElapsed
                                    else -> serverDur ?: localElapsed
                                }
                                it.copy(
                                    text = resolvedText,
                                    isStreaming = false,
                                    statusHint = null,
                                    downloadableFiles = ev.attachments,
                                    tokensUsed = tokens,
                                    processedTokensUsed = procTokens,
                                    durationSeconds = resolvedDur,
                                    sandbox = ev.sandbox,
                                    proof = ev.proof,
                                    contract = ev.contract,
                                    turnOutcome = ChatTurnOutcome.DONE,
                                )
                            } else {
                                it
                            }
                        }
                    )
                }
                activeAssistantMsgId = null
            } else {
                val capturedId = msgId
                viewModelScope.launch {
                    delay(3000L)
                    if (holdingTextForAudio && activeAssistantMsgId == capturedId) {
                        releaseHeldText()
                    }
                    // ADV-15: if the person already started another turn in these 3 seconds, that one is the one streaming.
                    val noNewTurn = activeAssistantMsgId == capturedId || activeAssistantMsgId == null
                    _uiState.update { st ->
                        st.copy(
                            isStreaming = if (noNewTurn) false else st.isStreaming,
                            activeConversationId = ev.conversationId ?: st.activeConversationId,
                            messages = st.messages.map {
                                if (it.id == capturedId) {
                                    val resolvedText = if (!finalText.isNullOrBlank()) {
                                        finalText
                                    } else {
                                        it.text.replace(Regex("\\[\\[SEND_FILE:[^\\]]+\\]\\]"), "").trim()
                                    }
                                    it.copy(
                                        text = resolvedText,
                                        isStreaming = false,
                                        statusHint = null,
                                        downloadableFiles = ev.attachments,
                                        tokensUsed = tokens,
                                        processedTokensUsed = procTokens,
                                        sandbox = ev.sandbox,
                                        proof = ev.proof,
                                        contract = ev.contract,
                                        turnOutcome = ChatTurnOutcome.DONE,
                                    )
                                } else it
                            }
                        )
                    }
                    if (activeAssistantMsgId == capturedId) activeAssistantMsgId = null
                    if (!voice.isSpeaking.value) {
                        tryFlushNextQueuedPrompt()
                    }
                }
            }
            if (ev.sandbox?.needsApproval == true) {
                notifyBackground(tr("Changes to approve"), tr("Changes waiting for your approval"), _uiState.value.settings.client.notifyCompleted)
            } else {
                notifyBackground(
                    tr("Loro finished"),
                    finishedMessage(tr("The task has finished."), tr("It took"), ev.durationSeconds?.toLong()),
                    _uiState.value.settings.client.notifyCompleted,
                )
            }
            if (!voice.isSpeaking.value) {
                tryFlushNextQueuedPrompt()
            }
            if (_uiState.value.isLiveMode && _uiState.value.settings.handsFreeLive && !voice.isSpeaking.value) {
                startLiveListening()
            }
        }
        "cancelled" -> {
            activeRunPollJob?.cancel()
            activeRunPollJob = null
            voice.stopSpeaking()
            setLastTurnWasVoice(false)
            _uiState.update { st ->
                st.copy(
                    isStreaming = false,
                    messages = st.messages.map {
                        if (it.id == msgId) {
                            it.copy(
                                text = it.text.ifBlank { tr("(Cancelled)") },
                                isStreaming = false,
                                turnOutcome = ChatTurnOutcome.CANCELLED,
                                statusHint = null,
                                durationSeconds = turnSecondsSoFar()
                            )
                        } else it
                    }
                )
            }
            activeAssistantMsgId = null
            viewModelScope.launch { refreshConversationList() }
            if (pendingAfterCancel != null) releasePendingAfterCancel() else pauseQueueAfterStop()
        }
        "error" -> {
            if (ev.canCopy && lastSent != null && !isOrchestrating()) {
                offerCopy(ev.message.orEmpty(), canWait = ev.errorKind == "busy")
                return
            }
            if (ev.errorKind == "busy" && lastSent != null && !isOrchestrating()) {
                queueWhatWasRefused()
                return
            }
            val alert = shouldSpeakActiveTurn()
            setLastTurnWasVoice(false)
            val quota = ev.errorKind == "quota"
            failActiveAssistant(ev.message ?: tr("Unknown error"), quota = quota, kind = ev.errorKind.orEmpty())
            viewModelScope.launch { refreshConversationList() }
            pauseQueueAfterStop()
            if (quota) quotaFailedOnScreen(ev.hadEffects)
            if (alert) speakMessage(tr("The task ended with an error. Check it in the chat."))
        }
    }
}

/** The conversation cannot go on in the project folder: say why and let the user choose. */
internal fun MainViewModel.offerCopy(reason: String, canWait: Boolean) {
    val refused = lastSent ?: return
    lastSent = null
    streamWatchdogJob?.cancel()
    activeAssistantMsgId = null
    _uiState.update { st ->
        st.copy(isStreaming = false, messages = st.messages.dropLast(2), copyOffer = CopyOffer(reason, canWait, refused))
    }
    if (refused.wasVoice) speakMessage(tr("I could not send it. Choose on the screen how to go on."))
}

/** C-32: the answer could only read (its project was busy) and it needs to change files. */
internal fun MainViewModel.offerAfterReadOnly(canCopy: Boolean) {
    val st = _uiState.value
    val asked = lastSent ?: QueuedPrompt(
        prompt = lastPromptSent ?: st.messages.lastOrNull { it.role == MessageRole.USER }?.text ?: return,
        conversationId = st.activeConversationId, engine = st.activeEngine, nodeId = st.settings.activeNode.id,
        workdir = st.activeWorkdir, model = st.activeModel, mode = st.activeMode, effort = st.activeEffort,
    )
    val reason = tr("The project is busy with other work, so this answer could only read. It can wait until the project is free, go on in a copy, or stop the other work.")
    _uiState.update {
        it.copy(copyOffer = CopyOffer(reason, canWait = true, refused = asked.copy(id = UUID.randomUUID().toString()),
            kind = CopyOfferKind.NeedsWrite, canCopy = canCopy))
    }
}

/** «Stop the other work» / «Stop and send»: what keeps the project busy stops and this message goes next. */
fun MainViewModel.stopOtherAndSend() {
    val offer = _uiState.value.copyOffer ?: return
    _uiState.update { it.copy(copyOffer = null) }
    val queued = offer.queuedId
    if (queued != null) {
        sendServerQueuedNow(queued, stop = true)
        return
    }
    val prompt = offer.refused.copy(conversationId = _uiState.value.activeConversationId)
    stopOthersFor.add(prompt.id)
    _uiState.update { it.copy(queuedPrompts = it.queuedPrompts + prompt) }
    flushOutbox()
}

fun MainViewModel.waitForProject() {
    val offer = _uiState.value.copyOffer ?: return
    _uiState.update {
        it.copy(
            copyOffer = null,
            queuedPrompts = it.queuedPrompts + offer.refused,
            bannerMessage = tr("Queued: it goes out when the project is free."),
        )
    }
    flushOutbox()
}

/** Nothing was sent: the message goes back to the composer. */
fun MainViewModel.dismissCopyOffer() {
    val offer = _uiState.value.copyOffer ?: return
    if (offer.kind != CopyOfferKind.Refused) {  // it was sent (or still waits in the queue): nothing to give back
        _uiState.update { it.copy(copyOffer = null) }
        return
    }
    _uiState.update {
        it.copy(copyOffer = null, inputText = offer.refused.prompt, pendingAttachments = offer.refused.attachments)
    }
    saveDraft(_uiState.value.activeConversationId, offer.refused.prompt)
}

/** A new conversation gets the history and the message; its project being busy, it works in a copy. */
fun MainViewModel.continueInCopy() {
    val offer = _uiState.value.copyOffer ?: return
    _uiState.update { it.copy(copyOffer = null) }
    // Held while the copy is made and removed only once it went there: a copy that fails leaves it waiting (C-32).
    val wasPaused = _uiState.value.serverQueue.firstOrNull { it.id == offer.queuedId }?.paused ?: false
    offer.queuedId?.let { queueAction("/$it", "PATCH", buildJsonObject { put("paused", true) }.toString()) }
    val s = _uiState.value.settings
    val history = _uiState.value.messages.filter { it.text.isNotBlank() }
        .map { (if (it.role == MessageRole.USER) "user" else "assistant") to it.text }
    viewModelScope.launch {
        catchingNonCancellation {
            val file = if (history.isEmpty()) null else api.branchContext(activeBaseUrl(s), s.apiToken, history)
            file to api.updateSession(activeBaseUrl(s), s.apiToken, newSession = true, engine = myEngine())
        }.onSuccess { (file, res) ->
            offer.queuedId?.let { queueAction("/$it", "DELETE") }  // it goes in the copy instead of waiting
            leaveRunningChat()
            _uiState.update {
                it.copy(activeConversationId = res.session.conversationId, messages = emptyList(), inputText = loadDraft(null))
            }
            val context = file?.let { listOf(PendingAttachment(Uri.EMPTY, it.filename, serverId = it.id)) }.orEmpty()
            executePromptNow(offer.refused.prompt, offer.refused.attachments + context, offer.refused.wasVoice)
        }.onFailure { e ->
            offer.queuedId?.let { queueAction("/$it", "PATCH", buildJsonObject { put("paused", wasPaused) }.toString()) }
            _uiState.update { it.copy(copyOffer = offer, bannerMessage = e.localizedMessage) }
        }
    }
}

/** The project is working on another conversation: what was just sent waits its turn. */
internal fun MainViewModel.queueWhatWasRefused() {
    val refused = lastSent ?: return
    lastSent = null
    streamWatchdogJob?.cancel()
    activeAssistantMsgId = null
    _uiState.update { st ->
        st.copy(
            isStreaming = false,
            messages = st.messages.dropLast(2),
            queuedPrompts = queueWithRefused(st.queuedPrompts, refused),
            bannerMessage = tr("Queued: it goes out when the project is free."),
        )
    }
    flushOutbox()
}

/** Leaving a chat that is working: the turn goes on by itself, this phone just stops showing it. */
internal fun MainViewModel.leaveRunningChat() {
    dismissCompactHint()
    replayJob?.cancel()
    activeRunPollJob?.cancel()
    activeRunPollJob = null
    streamWatchdogJob?.cancel()
    shownStreamId = null
    lastSent = null
    unackedSend = null
    pendingAfterCancel?.let { waiting ->  // its stop was not confirmed yet: it goes back to the queue instead of being lost (B2)
        _uiState.update { it.copy(queuedPrompts = listOf(waiting) + it.queuedPrompts) }
    }
    pendingAfterCancel = null
    if (_uiState.value.isStreaming) {
        silenceForInterruption()
        setLastTurnWasVoice(false)
    }
    activeAssistantMsgId = null
    // The bubble too: if the switch then fails, the old list must not keep a spinner nothing will ever stop (ADV-08).
    _uiState.update { st ->
        st.copy(
            isStreaming = false, backgroundRun = null, orchestratorStatus = OrchestratorStatus(),
            messages = st.messages.map { if (it.isStreaming) it.copy(isStreaming = false) else it },
        )
    }
}

/** How long the turn ran until now, for a turn that ended without a final event (cancelled or failed). */
internal fun MainViewModel.turnSecondsSoFar(): Int? =
    if (activeTurnStartMs > 0L) ((System.currentTimeMillis() - activeTurnStartMs) / 1000L).toInt().coerceAtLeast(1) else null

/**
 * The chat on screen ran out of quota. The server's notice usually came first (C-59) with the reset time: keep it and
 * add whether the turn changed files; without it (an older server) offer the relay and notify here.
 */
internal fun MainViewModel.quotaFailedOnScreen(hadEffects: Boolean) {
    val known = _uiState.value.quotaOffer?.takeIf { it.conversationId == null && it.engine == _uiState.value.activeEngine }
    _uiState.update { it.copy(quotaOffer = known?.copy(hadEffects = hadEffects) ?: QuotaOffer(it.activeEngine, hadEffects)) }
    if (known == null) {
        val state = _uiState.value
        val name = state.engines.firstOrNull { it.id == state.activeEngine }?.name ?: state.activeEngine
        notifyBackground(quotaNoticeText(name, ""), tr("Open Loro to continue with another agent."), state.settings.client.notifyQuota)
    }
}

/**
 * An engine ran out of quota somewhere (C-59): a chat, a queued message, a relay or an orchestration. A chat offers
 * to continue with another agent (from that chat, when it is not the one on screen); an orchestration, which changes
 * engines by itself, only says it. Away from the app, a system notice says it with the reset time.
 */
internal fun MainViewModel.onQuotaNotice(notice: dev.sergiomoral.loro.data.OwnerNotice) {
    val state = _uiState.value
    val name = state.engines.firstOrNull { it.id == notice.engine }?.name ?: notice.title.ifBlank { notice.engine }
    val text = quotaNoticeText(name, notice.resetAt)
    val conversation = notice.conversationId.ifBlank { null }
    when {
        conversation == null -> _uiState.update { it.copy(bannerMessage = text) }
        conversation == state.activeConversationId && !isOrchestrating() -> _uiState.update {
            it.copy(quotaOffer = QuotaOffer(notice.engine, it.quotaOffer?.hadEffects ?: false, resetAt = notice.resetAt, engineName = name))
        }
        else -> _uiState.update {
            it.copy(quotaOffer = QuotaOffer(notice.engine, false, conversation, notice.workdir.ifBlank { null }, notice.resetAt, name))
        }
    }
    if (isInForeground || !state.settings.client.notifyQuota) return
    val project = notice.workdir.ifBlank { state.activeWorkdir }.substringAfterLast('/').trim()
    val message = tr("Open Loro to continue with another agent.")
    val body = if (state.settings.client.privateNotifications || project.isBlank()) message else "$project · $message"
    NotificationHelper.notifyTaskFinished(getApplication(), text, body, conversationId = conversation ?: notice.orchestrationId.ifBlank { null })
}

internal fun MainViewModel.failActiveAssistant(rawError: String, quota: Boolean = false, kind: String = "") {
    val errorMsg = readableError(rawError)
    activeRunPollJob?.cancel()
    activeRunPollJob = null
    releaseHeldText()
    val msgId = activeAssistantMsgId
    _uiState.update { st ->
        st.copy(
            isStreaming = false,
            messages = st.messages.map {
                if (it.id == msgId) {
                    it.copy(
                        text = if (it.text.isBlank()) "⚠️ $errorMsg" else "${it.text}\n\n⚠️ $errorMsg",
                        isStreaming = false,
                        turnOutcome = if (quota) ChatTurnOutcome.QUOTA else ChatTurnOutcome.ERROR,
                        errorKind = if (quota) "quota" else kind,
                        statusHint = null,
                        durationSeconds = turnSecondsSoFar()
                    )
                } else it
            }
        )
    }
    activeAssistantMsgId = null
    if (!quota) notifyBackground("Loro — Error", tr("The task ended with an error."), _uiState.value.settings.client.notifyError)
    if (pendingAfterCancel != null) releasePendingAfterCancel() else pauseQueueAfterStop()
}

internal fun MainViewModel.notifyBackground(title: String, message: String, enabled: Boolean) {
    // While the background watch runs, it is the one that tells: the same thing must not be announced twice (B5).
    if (isInForeground || !enabled || TaskMonitorService.watching) return
    val state = _uiState.value
    val project = state.activeWorkdir.substringAfterLast('/').trim()
    val body = if (state.settings.client.privateNotifications || project.isBlank()) message else "$project · $message"
    NotificationHelper.notifyTaskFinished(getApplication(), title, body, conversationId = state.activeConversationId)
}

/** How long after a voice interruption words must arrive for it to count: otherwise it was the speaker's own echo. */
private const val BARGE_CONFIRM_MS = 2_500L

/**
 * C-85: the voice monitor heard something. Stop and listen, but if no words come in a moment it was not you (the
 * answer's own echo, a noise): go on reading where it was. After two false ones in a row it stops interrupting.
 */
fun MainViewModel.interruptByVoice() {
    if (falseBargeIns >= 2) return
    val rest = voice.unspokenSentences()
    interruptAndListen()
    bargeResumeJob?.cancel()
    bargeResumeJob = viewModelScope.launch {
        delay(BARGE_CONFIRM_MS)
        val st = _uiState.value
        val noWords = st.liveTranscript.isBlank() && !voice.isTranscribing.value
        if (st.isLiveMode && noWords && rest.isNotEmpty()) {
            falseBargeIns++
            voice.stopListening()
            voice.resumeSpeaking(rest)
        }
    }
}

fun MainViewModel.interruptAndListen() {
    cancelLiveSend()
    if (_uiState.value.isStreaming) {
        api.sendCancel(_uiState.value.activeConversationId, _uiState.value.activeWorkdir)
    }
    voice.stopSpeaking()
    voice.resetStreamBuffer()
    if (_uiState.value.isLiveMode) {
        startLiveListening()
    } else {
        toggleDictation()
    }
}

/** UX-5: «Request limit · retrying (attempt 2 of 10)», with as much as the engine said. */
internal fun retryStatusHint(reason: String?, errorStatus: Int?, attempt: Int?, maxRetries: Int?): String {
    val limited = reason == "rate_limit" || reason == "overloaded" || errorStatus == 429 || errorStatus == 529
    val label = tr(if (limited) "Request limit · retrying" else "The API is not answering · retrying")
    if (attempt == null || attempt <= 0) return label
    val count = if (maxRetries != null && maxRetries > 0) tr("(attempt $attempt of $maxRetries)") else tr("(attempt $attempt)")
    return "$label $count"
}
