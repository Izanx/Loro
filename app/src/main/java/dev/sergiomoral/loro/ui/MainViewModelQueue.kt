package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.network.UnreadableAttachmentException
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.data.QueuedPrompt
import dev.sergiomoral.loro.data.ServerQueueAttachment
import dev.sergiomoral.loro.data.ServerQueueItem
import dev.sergiomoral.loro.data.SpeechKind
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.delay
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

// Sending, the message queue, «Activity» and running a prompt with its watchdog.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

internal fun MainViewModel.sendPrompt(prompt: String, attachmentsOverride: List<PendingAttachment>? = null) {
    val state = _uiState.value
    if (state.isSwitchingEngine) return
    if (lastTurnWasVoice && handleVoiceCommand(prompt)) {
        setLastTurnWasVoice(false)
        return
    }
    if (state.settings.apiToken.isBlank()) {
        _uiState.update { it.copy(bannerMessage = tr("Set your API token in Settings first.")) }
        return
    }
    val attachments = attachmentsOverride ?: state.pendingAttachments
    val firstWord = prompt.trim().split(Regex("\\s+")).firstOrNull()?.lowercase().orEmpty()
    if (attachments.isEmpty() && firstWord == "/prompts") {
        _uiState.update { it.copy(openPromptsRequested = true) }
        return
    }
    if (attachments.isEmpty() && prompt.trim().lowercase() == "/compact" && isOrchestrating()) {
        // C-101: in the orchestrator it shortens the principal's conversation; it is no turn for the team.
        if (state.isStreaming || state.activeConversationId == null) {
            _uiState.update { it.copy(bannerMessage = tr(if (state.isStreaming) "Wait for the answer to finish to compact." else "There is no conversation to compact yet.")) }
        } else {
            pendingSharedText = null
            _uiState.update { it.copy(inputText = "") }
            orchestrator.shortenPrincipal("compact", false)
        }
        return
    }
    if (attachments.isEmpty() && firstWord in setOf("/estado", "/tests", "/lint", "/run", "/ayuda", "/diffs")) {
        runLocalSlashCommand(prompt.trim())
        return
    }

    // Antigravity-style & offline queue: enqueue if streaming, speaking audio, or disconnected
    if (state.isStreaming || voice.isSpeaking.value || !state.isConnected) {
        pendingContract = null  // it does not go out now: a later message must not take it (REV10-M1)
        val queued = QueuedPrompt(
            prompt = prompt,
            attachments = attachments,
            wasVoice = lastTurnWasVoice,
            conversationId = state.activeConversationId,
            engine = state.activeEngine,
            nodeId = state.settings.activeNode.id,
            workdir = state.activeWorkdir,
            model = state.activeModel, mode = state.activeMode, effort = state.activeEffort,
        )
        _uiState.update {
            it.copy(
                queuedPrompts = it.queuedPrompts + queued,
                pendingAttachments = if (attachmentsOverride == null) emptyList() else it.pendingAttachments,
                bannerMessage = if (!state.isConnected) tr("Offline: message queued (sent when back)") else null
            )
        }
        if (!state.isConnected) {
            reconnectAndLoadContext(state.settings)
        } else {
            flushOutbox()
        }
        return
    }

    if (attachmentsOverride == null) {
        _uiState.update { it.copy(pendingAttachments = emptyList()) }
    }
    activeTurnStartMs = System.currentTimeMillis()
    executePromptNow(prompt, attachments, lastTurnWasVoice)
}

fun MainViewModel.removeQueuedPrompt(itemId: String) {
    if (_uiState.value.queuedPrompts.none { it.id == itemId }) {
        queueAction("/$itemId", "DELETE")
        return
    }
    _uiState.update { st ->
        st.copy(queuedPrompts = st.queuedPrompts.filterNot { it.id == itemId })
    }
}

/** Changes the text of a waiting message, wherever it is kept. */
fun MainViewModel.editQueuedPrompt(itemId: String, text: String) {
    val clean = text.trim()
    if (clean.isEmpty()) return
    if (_uiState.value.queuedPrompts.none { it.id == itemId }) {
        queueAction("/$itemId", "PATCH", buildJsonObject { put("prompt", clean) }.toString())
        return
    }
    _uiState.update { st -> st.copy(queuedPrompts = st.queuedPrompts.map { if (it.id == itemId) it.copy(prompt = clean) else it }) }
}

/**
 * Saves what the owner changed in a waiting message: its text and its attachments. One the server already holds is patched
 * (new files are uploaded first); one this phone still holds is changed here and its files go up when it is sent.
 */
internal fun MainViewModel.editQueuedMessage(
    item: WaitingMessage, text: String, attachments: List<QueueAttachmentView>, onSaved: (String?) -> Unit,
) {
    val clean = text.trim()
    if (clean.isEmpty()) return
    val local = _uiState.value.queuedPrompts.firstOrNull { it.id == item.id }
    if (local != null) {
        val kept = attachments.mapNotNull { view ->
            local.attachments.firstOrNull { it.serverId != null && it.serverId == view.serverId }
                ?: local.attachments.firstOrNull { it.localUri == view.uri }
                ?: view.uri?.let { PendingAttachment(it, view.filename, view.isImage) }
        }
        _uiState.update { st -> st.copy(queuedPrompts = st.queuedPrompts.map { if (it.id == item.id) it.copy(prompt = clean, attachments = kept) else it }) }
        onSaved(null)
        return
    }
    val s = _uiState.value.settings
    val base = activeBaseUrl(s)
    viewModelScope.launch {
        val fresh = attachments.filter { it.serverId == null }
        val uploaded = catchingNonCancellation {
            api.uploadImages(getApplication(), base, s.apiToken, fresh.map { PendingAttachment(requireNotNull(it.uri), it.filename, it.isImage) })
                .also { files ->
                    if (files.size != fresh.size || files.any { it.id.isBlank() }) {
                        throw java.io.IOException(tr("The server did not confirm every attachment. Try again."))
                    }
                }
        }.getOrElse { e ->
            onSaved(tr("Could not upload the attachments: ${readableError(e.localizedMessage.orEmpty())}"))
            return@launch
        }
        val sent = catchingNonCancellation {
            val ids = fresh.zip(uploaded).associate { (view, up) -> view.key to up.id }
            val body = buildJsonObject {
                put("prompt", clean)
                put("attachments", kotlinx.serialization.json.buildJsonArray {
                    attachments.forEach { view ->
                        add(buildJsonObject {
                            put("id", view.serverId ?: ids.getValue(view.key))
                            put("filename", view.filename)
                            put("is_image", view.isImage)
                        })
                    }
                })
            }
            api.queueAction(base, s.apiToken, "/${item.id}", "PATCH", body.toString())
        }
        onSaved(sent.exceptionOrNull()?.let { e -> tr("Could not save: ${readableError(e.localizedMessage.orEmpty())}") })
    }
}

/** Holds one waiting message back (the others go on) or lets it go again. */
fun MainViewModel.toggleQueuedPause(itemId: String) {
    val local = _uiState.value.queuedPrompts.firstOrNull { it.id == itemId }
    if (local == null) {
        val paused = _uiState.value.serverQueue.firstOrNull { it.id == itemId }?.paused ?: return
        queueAction("/$itemId", "PATCH", buildJsonObject { put("paused", !paused) }.toString())
        return
    }
    _uiState.update { st -> st.copy(queuedPrompts = st.queuedPrompts.map { if (it.id == itemId) it.copy(paused = !it.paused) else it }) }
    if (local.paused) { flushOutbox(); tryFlushNextQueuedPrompt() }
}

fun MainViewModel.isServerItemInActiveChat(item: ServerQueueItem): Boolean {
    val state = _uiState.value
    return item.engine == state.activeEngine && (item.workdir.isBlank() || item.workdir == state.activeWorkdir) &&
        item.conversationId == state.activeConversationId
}

internal fun MainViewModel.queueAction(path: String, method: String = "POST", body: String = "{}") {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.queueAction(activeBaseUrl(s), s.apiToken, path, method, body) }.onFailure { e ->
            _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") }
        }
    }
}

/** A refusal of this message itself (its folder, conversation, engine or file), not of the network or a busy server. */
internal fun refusedForGood(failure: Throwable?): Boolean {
    if (failure is java.io.FileNotFoundException || failure is SecurityException || failure is UnreadableAttachmentException) return true
    val code = Regex("^HTTP (\\d{3})").find(failure?.message.orEmpty())?.groupValues?.get(1)?.toInt() ?: return false
    return code in 400..499 && code !in setOf(401, 403, 408, 409, 425, 429)
}

/** Hands the messages this phone still holds to the server, in order. */
internal fun MainViewModel.flushOutbox() {
    if (outboxJob?.isActive == true) return
    outboxJob = viewModelScope.launch {
        while (true) {
            val st = _uiState.value
            if (!st.isConnected) break
            val next = st.queuedPrompts.firstOrNull {
                // An orchestrator message waits in the server's queue too (C-105), once its orchestration exists.
                (it.engine != ORCHESTRATOR || !it.conversationId.isNullOrBlank()) && !it.paused &&
                    it.nodeId == st.settings.activeNode.id
            } ?: break
            val base = activeBaseUrl(st.settings)
            val token = st.settings.apiToken
            val sent = catchingNonCancellation {
                val uploaded = api.uploadImages(
                    getApplication(), base, token, next.attachments.filter { it.serverId == null },
                )
                val ids = next.attachments.mapNotNull { it.serverId } + uploaded.map { it.id }
                val ordered = next.attachments.filter { it.serverId != null } + next.attachments.filter { it.serverId == null }
                handedToServer[next.id] = next
                api.addToQueue(
                    base, token,
                    ServerQueueItem(
                        id = next.id, prompt = next.prompt, engine = next.engine, workdir = next.workdir,
                        // The ones it was written with, not those on screen now; an older queue has none and the server decides.
                        conversationId = next.conversationId, model = next.model, mode = next.mode, effort = next.effort,
                        voiceMode = st.isLiveMode, hold = next.held,
                        attachments = ids.zip(ordered).map { (id, a) -> ServerQueueAttachment(id, a.filename, a.isImage) },
                    ),
                )
            }
            if (sent.isFailure) {
                dev.sergiomoral.loro.util.LocalDiagnostics.log("WS", "Queue: ${sent.exceptionOrNull()?.message}")
                val failure = sent.exceptionOrNull()
                if (!refusedForGood(failure)) break
                // It will never be accepted as it is: it waits for the user, says why, and does not stop the others.
                handedToServer.remove(next.id)
                _uiState.update { s ->
                    s.copy(
                        queuedPrompts = s.queuedPrompts.map { if (it.id == next.id) it.copy(paused = true) else it },
                        bannerMessage = tr("A queued message could not be sent and is paused:") + " " + readableError(failure?.message.orEmpty()),
                    )
                }
                continue
            }
            // While it travelled the owner may have removed it or edited it here: the server must end up with that
            // (REV10-B9). Its copy of the local message is still the one that was sent.
            val meanwhile = _uiState.value.queuedPrompts.firstOrNull { q -> q.id == next.id }
            when {
                meanwhile == null -> queueAction("/${next.id}", "DELETE")
                meanwhile.prompt != next.prompt ->
                    queueAction("/${next.id}", "PATCH", buildJsonObject { put("prompt", meanwhile.prompt) }.toString())
            }
            _uiState.update { it.copy(queuedPrompts = it.queuedPrompts.filterNot { q -> q.id == next.id }) }
            if (meanwhile == null) stopOthersFor.remove(next.id)
            else if (stopOthersFor.remove(next.id)) sendServerQueuedNow(next.id, stop = true)
        }
    }
}

/** The server is sending a queued message: show it and its answer, if its chat is the one on screen. */
internal fun MainViewModel.showQueuedTurn(item: ServerQueueItem) {
    shownStreamId = null
    val original = handedToServer.remove(item.id)
    if (item.engine == ORCHESTRATOR) {
        if (isOrchestrating()) followQueuedOrchestration(item)
        return
    }
    if (isOrchestrating() || !isServerItemInActiveChat(item)) return
    sendSerial++  // a history load in flight was read before this turn: it must not erase it (ADV-05, 21-dic)
    shownStreamId = item.id
    lastSent = null
    val state = _uiState.value
    val lastUser = state.messages.lastOrNull { it.role == MessageRole.USER }?.text.orEmpty()
    if (state.isStreaming && isSamePrompt(lastUser, item.prompt)) return  // already followed from /status
    val assistantId = UUID.randomUUID().toString()
    activeAssistantMsgId = assistantId
    activeTurnStartMs = System.currentTimeMillis()
    replayHeardChars = 0
    lastPromptSent = item.prompt
    lastAttachmentsSent = original?.attachments.orEmpty()
    setLastTurnWasVoice(original?.wasVoice == true)
    pendingDisplayBuffer.clear()
    // The previous answer may still be read aloud: let it finish, the new one is read after it.
    val speaking = voice.isSpeaking.value
    if (!speaking) voice.resetStreamBuffer()
    holdingTextForAudio = !speaking && shouldSpeakActiveTurn() && hears(SpeechKind.LiveAnswer) && state.settings.useNeuralVoice
    val attachments = original?.attachments.orEmpty()
    // A message sent from another client has no local copy of its images: show them from the server.
    val baseUrl = activeBaseUrl(state.settings).trim().trimEnd('/')
    val remoteImages = if (attachments.isEmpty()) item.attachments.filter { it.isImage } else emptyList()
    _uiState.update { st ->
        st.copy(
            messages = st.messages.map { if (it.isStreaming) it.copy(isStreaming = false, statusHint = null) else it } +
                ChatMessage(
                    id = UUID.randomUUID().toString(), role = MessageRole.USER, text = item.prompt,
                    imageNames = item.attachments.filterNot { it.isImage }.map { it.filename },
                    imageUris = attachments.filter { it.isImage }.map { it.localUri },
                    remoteImageUrls = remoteImages.map { "$baseUrl/files/${it.id}" to it.filename },
                ) +
                ChatMessage(id = assistantId, role = MessageRole.ASSISTANT, text = "", isStreaming = true, statusHint = tr("Thinking…")),
            isStreaming = true,
            liveResponseSnippet = "",
            liveAttachments = emptyList(),
        )
    }
    lastWsEventAtMs = System.currentTimeMillis()
    startStreamWatchdog(assistantId)
}

fun MainViewModel.isQueuedPromptInActiveChat(item: QueuedPrompt): Boolean {
    val state = _uiState.value
    return item.engine == state.activeEngine && item.nodeId == state.settings.activeNode.id &&
        item.workdir == state.activeWorkdir && item.conversationId == state.activeConversationId
}

/** A turn working for this long asks before «Send now» cuts it. */
private const val LONG_TURN_MS = 120_000L

/** [confirmed]: the user agreed to stop the orchestration on screen; until then the message stays queued (C-32). */
fun MainViewModel.interruptAndSendQueued(itemId: String, confirmed: Boolean = false) {
    if (pendingAfterCancel != null) return  // ADV-14: a stop is still being confirmed; a second tap must not jump ahead of it
    val item = _uiState.value.queuedPrompts.firstOrNull { it.id == itemId && isQueuedPromptInActiveChat(it) }
    if (item == null) {
        if (_uiState.value.serverQueue.none { it.id == itemId }) return
        sendServerQueuedNow(itemId)  // the server stops the turn and sends this one next
        return
    }
    if (!confirmed && waitsForBackgroundWork(_uiState.value.isStreaming, _uiState.value.messages.lastOrNull()?.steps.orEmpty())) {
        // The agent already answered: sending now ends the commands it left running, so ask as the composer's Stop does.
        _uiState.update { it.copy(confirmStopBackground = true, stopBackgroundFor = itemId) }
        return
    }
    val turnMs = _uiState.value.messages.lastOrNull { it.isStreaming }?.turnStartedMs ?: 0L
    val longTurn = _uiState.value.settings.client.confirmInterrupt && _uiState.value.isStreaming && turnMs > 0 &&
        System.currentTimeMillis() - turnMs >= LONG_TURN_MS
    if (!confirmed && (sendNowStopsOrchestration(item, _uiState.value.isStreaming) || longTurn)) {
        _uiState.update { it.copy(stopOrchestrationFor = itemId) }
        return
    }
    _uiState.update { st ->
        st.copy(queuedPrompts = st.queuedPrompts.filterNot { it.id == itemId })
    }
    // Silencing the voice below ends "speaking", which would send the next queued message ahead of this one.
    holdingQueue = true
    val wasStreaming = _uiState.value.isStreaming
    if (wasStreaming) {
        // CONV-15: the new prompt goes out when the server confirms the stop, not after a guessed delay.
        pendingAfterCancel = item
        viewModelScope.launch {
            delay(4_000)
            val waiting = pendingAfterCancel
            if (waiting?.id == item.id) {
                pendingAfterCancel = null
                executePromptNow(item.prompt, item.attachments, item.wasVoice)
            }
        }
        api.sendCancel(_uiState.value.activeConversationId, _uiState.value.activeWorkdir)
    }
    silenceForInterruption()
    val prevId = activeAssistantMsgId
    activeAssistantMsgId = null
    _uiState.update { st ->
        st.copy(
            isStreaming = false,
            messages = if (prevId != null) {
                st.messages.map {
                    if (it.id == prevId && it.isStreaming) {
                        it.copy(
                            text = it.text.ifBlank { tr("(Interrupted)") },
                            isStreaming = false,
                            statusHint = null,
                            turnOutcome = ChatTurnOutcome.CANCELLED,
                        )
                    } else it
                }
            } else st.messages
        )
    }
    if (!wasStreaming) executePromptNow(item.prompt, item.attachments, item.wasVoice)
    holdingQueue = false
}

/** The answer to «This will stop the orchestration»: stop it and send, or leave the message where it was. */
fun MainViewModel.answerStopOrchestration(stop: Boolean) {
    val itemId = _uiState.value.stopOrchestrationFor ?: return
    _uiState.update { it.copy(stopOrchestrationFor = null) }
    if (stop) interruptAndSendQueued(itemId, confirmed = true)
}

/** «Send now» on a message the server keeps. An orchestration in the way is not stopped without asking (C-32). */
internal fun MainViewModel.sendServerQueuedNow(itemId: String, stop: Boolean = false) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.sendQueuedNow(activeBaseUrl(s), s.apiToken, itemId, stop) }
            .onSuccess { sent ->
                if (sent) {
                    silenceForInterruption()
                    return@onSuccess
                }
                val item = _uiState.value.serverQueue.firstOrNull { it.id == itemId } ?: return@onSuccess
                val prompt = QueuedPrompt(
                    id = item.id, prompt = item.prompt, conversationId = item.conversationId, engine = item.engine,
                    nodeId = s.activeNode.id, workdir = item.workdir, model = item.model, mode = item.mode, effort = item.effort,
                    attachments = item.attachments.map { PendingAttachment(android.net.Uri.EMPTY, it.filename, it.isImage, it.id) },
                )
                val reason = tr("An orchestration is working in this project and would stop halfway. The message can go in a copy instead, beside it, without stopping anything.")
                _uiState.update {
                    it.copy(copyOffer = CopyOffer(reason, canWait = false, refused = prompt, kind = CopyOfferKind.StopsOrchestration, queuedId = itemId))
                }
            }
            .onFailure { e -> _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") } }
    }
}

internal fun MainViewModel.silenceForInterruption() {
    voice.stopSpeaking()
    voice.resetStreamBuffer()
    holdingTextForAudio = false
    pendingDisplayBuffer.clear()
}

/** Sends the prompt the user interrupted with, once the stop is confirmed (or the wait gave up). */
internal fun MainViewModel.releasePendingAfterCancel() {
    val item = pendingAfterCancel ?: return
    pendingAfterCancel = null
    executePromptNow(item.prompt, item.attachments, item.wasVoice)
}

/** Opens «Te esperan» and asks the server what is waiting (UI-01). */
fun MainViewModel.openInbox() {
    val s = _uiState.value.settings
    _uiState.update { it.copy(inboxOpen = true, inboxLoading = true, inboxItems = emptyList(), history = emptyList(), historyNext = null, historyFailed = false) }
    viewModelScope.launch {
        val items = catchingNonCancellation { api.fetchInbox(activeBaseUrl(s), s.apiToken).items }.getOrElse {
            _uiState.update { st -> st.copy(bannerMessage = tr("Could not check “Waiting for you”.")) }
            emptyList()
        }
        val history = catchingNonCancellation { api.fetchActivity(activeBaseUrl(s), s.apiToken) }.getOrNull()
        _uiState.update {
            it.copy(
                inboxLoading = false, inboxItems = items, inboxCount = items.count { item -> item.kind != "proposals" },
                history = history?.items.orEmpty(), historyNext = history?.next, historyFailed = history == null,
            )
        }
        // A post that reads its report aloud: the newest one not yet heard on this device, once.
        items.firstOrNull { it.speech.isNotBlank() && it.runId != null && it.runId !in heardReports }?.let { report ->
            heardReports.add(report.runId.orEmpty())
            voice.speakOneShot(report.speech)
        }
    }
}

/** «Ver anteriores»: the next page of what has happened. */
fun MainViewModel.loadOlderActivity() {
    val s = _uiState.value.settings
    val before = _uiState.value.historyNext ?: return
    viewModelScope.launch {
        catchingNonCancellation { api.fetchActivity(activeBaseUrl(s), s.apiToken, before) }
            .onSuccess { page -> _uiState.update { it.copy(history = it.history + page.items, historyNext = page.next) } }
            .onFailure { _uiState.update { it.copy(historyFailed = true) } }
    }
}

/** Taps something that happened: its conversation (or orchestration) opens. */
fun MainViewModel.openActivityEntry(entry: dev.sergiomoral.loro.data.ActivityEntry) {
    val cid = entry.openConversation ?: return
    closeInbox()
    val engine = entry.openEngine
    if (!engine.isNullOrBlank() && engine != _uiState.value.activeEngine) selectEngine(engine, cid)
    else selectConversation(cid)
}

/** Asks the server how many things wait, for the badges; called every few seconds while the app is on screen. */
suspend fun MainViewModel.refreshInboxCount() {
    val s = _uiState.value.settings
    if (!_uiState.value.isConnected || s.apiToken.isBlank()) return
    catchingNonCancellation { api.fetchInboxCount(activeBaseUrl(s), s.apiToken) }
        .onSuccess { count -> _uiState.update { it.copy(inboxCount = count) } }
}

fun MainViewModel.closeInbox() {
    _uiState.update { it.copy(inboxOpen = false) }
}

/** Taps an item: a conversation opens; knowledge to review goes to its panel. */
fun MainViewModel.openInboxItem(item: dev.sergiomoral.loro.data.InboxItem) {
    closeInbox()
    val cid = item.conversationId
    val engine = item.engine
    if (!cid.isNullOrBlank() && !engine.isNullOrBlank() && engine != _uiState.value.activeEngine) selectEngine(engine, cid)
    else if (!cid.isNullOrBlank()) selectConversation(cid)
    else if (item.kind == "proposals" && (item.target == "orchestrator" || item.target == "adjustment")) orchestratorConfig.reviewOwnerNotices()
    else if (item.kind == "proposals") knowledge.openKnowledge(KnowledgeTab.Proposals)
    else if (item.kind == "memories") knowledge.openKnowledge(KnowledgeTab.Memories, reviewOnly = true)
}

/** «¿Qué me espera?»: the server says it in a sentence, without spending a turn (IDEA-14). */
internal fun MainViewModel.sayWhatIsWaiting() {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.fetchInbox(activeBaseUrl(s), s.apiToken) }
            .onSuccess { inbox ->
                _uiState.update { it.copy(liveResponseSnippet = if (it.isLiveMode) inbox.spoken else it.liveResponseSnippet) }
                voice.speakOneShot(inbox.spoken.ifBlank { tr("Could not check “Waiting for you”.") })
            }
            .onFailure { voice.speakOneShot(tr("Could not check “Waiting for you”.")) }
    }
}

internal fun MainViewModel.pauseQueueAfterStop() {
    _uiState.update { st -> if (st.queuedPrompts.none { it.engine == ORCHESTRATOR }) st else st.copy(queuePaused = true) }
}

/** «Seguir»: the user lets the paused queue go on. */
fun MainViewModel.resumeQueuedPrompts() {
    _uiState.update { it.copy(queuePaused = false, queuedPrompts = it.queuedPrompts.map { q -> q.copy(held = false) }) }
    if (_uiState.value.serverQueue.isNotEmpty()) queueAction("/resume")
    flushOutbox()
    tryFlushNextQueuedPrompt()
}

/** «Vaciar»: drops everything waiting, as the web client does. */
fun MainViewModel.clearQueuedPrompts() {
    if (_uiState.value.serverQueue.isNotEmpty()) queueAction("", "DELETE")
    _uiState.update { it.copy(queuedPrompts = emptyList(), queuePaused = false) }
}

internal fun MainViewModel.tryFlushNextQueuedPrompt() {
    if (!isOrchestrating()) return  // the server sends the rest
    val st = _uiState.value
    // The message the user chose to send first also goes before the rest while its stop is confirmed.
    val chosenFirst = holdingQueue || pendingAfterCancel != null
    if (!canFlushQueuedPrompt(st.queuePaused, st.isStreaming, st.isSwitchingEngine, voice.isSpeaking.value, st.isConnected, chosenFirst)) return
    // What has no orchestration yet is sent from here; the rest is the server's (C-105).
    val next = st.queuedPrompts.firstOrNull { !it.paused && it.conversationId.isNullOrBlank() && isQueuedPromptInActiveChat(it) } ?: return
    _uiState.update { it.copy(queuedPrompts = it.queuedPrompts.filterNot { prompt -> prompt.id == next.id }) }
    executePromptNow(next.prompt, next.attachments, next.wasVoice)
}

internal fun MainViewModel.executePromptNow(prompt: String, attachments: List<PendingAttachment>, wasVoice: Boolean) {
    dismissCompactHint()
    sendSerial++  // a history load that started before this send must not replace what it adds (ADV-05)
    val clientMessageId = UUID.randomUUID().toString()
    shownStreamId = clientMessageId
    lastSent = QueuedPrompt(
        prompt = prompt, attachments = attachments, wasVoice = wasVoice,
        conversationId = _uiState.value.activeConversationId, engine = _uiState.value.activeEngine,
        nodeId = _uiState.value.settings.activeNode.id, workdir = _uiState.value.activeWorkdir,
        model = _uiState.value.activeModel, mode = _uiState.value.activeMode, effort = _uiState.value.activeEffort,
    )
    lastAttachmentsSent = attachments
    replayHeardChars = 0
    _uiState.update { it.copy(queuePaused = false) }
    val state = _uiState.value
    setLastTurnWasVoice(wasVoice)
    lastPromptSent = prompt
    val userMsg = ChatMessage(
        id = UUID.randomUUID().toString(),
        role = MessageRole.USER,
        text = prompt,
        imageNames = attachments.filterNot { it.isImage }.map { it.filename },
        imageUris = attachments.filter { it.isImage }.map { it.localUri }
    )
    val assistantId = UUID.randomUUID().toString()
    activeAssistantMsgId = assistantId
    val assistantPlaceholder = ChatMessage(
        id = assistantId,
        role = MessageRole.ASSISTANT,
        text = "",
        isStreaming = true,
        statusHint = tr("Thinking…")
    )

    voice.stopSpeaking()
    voice.resetStreamBuffer()
    pendingDisplayBuffer.clear()
    holdingTextForAudio = shouldSpeakActiveTurn() && hears(SpeechKind.LiveAnswer) && state.settings.useNeuralVoice

    _uiState.update {
        it.copy(
            messages = it.messages + userMsg + assistantPlaceholder,
            isStreaming = true,
            liveResponseSnippet = "",
            liveAttachments = emptyList()
        )
    }
    if (isOrchestrating()) {
        pendingContract = null  // it does not go out with an orchestrator's message (REV10-M1)
        orchestrator.sendTurn(state.activeConversationId, prompt) {
            catchingNonCancellation {
                attachments.mapNotNull { it.serverId } + api.uploadImages(
                    getApplication(), activeBaseUrl(state.settings), state.settings.apiToken,
                    attachments.filter { it.serverId == null },
                ).map { it.id }
            }.getOrElse { e ->
                failActiveAssistant(tr("Could not upload the attachments: ${e.localizedMessage}"))
                null
            }
        }
        return
    }

    val contractId = takeContractFor(state.activeWorkdir, state.activeConversationId)  // goes with this message only
    viewModelScope.launch {
        try {
            val uploadedIds = attachments.mapNotNull { it.serverId } + api.uploadImages(
                getApplication(),
                activeBaseUrl(state.settings),
                state.settings.apiToken,
                attachments.filter { it.serverId == null }
            ).map { it.id }

            if (!_uiState.value.isConnected) {
                reconnectAndLoadContext(state.settings)
            }

            val send = {
                api.sendChat(
                prompt = prompt,
                model = state.activeModel,
                mode = state.activeMode,
                effort = state.activeEffort,
                workdir = state.activeWorkdir,
                conversationId = state.activeConversationId,
                imageIds = uploadedIds,
                engine = state.activeEngine,
                voiceMode = state.isLiveMode,
                clientMessageId = clientMessageId,
                contractId = contractId,
                )
            }
            // Only a server that acknowledges can tell a repeated send from a new one.
            unackedSend = send.takeIf { "client_message_id" in _uiState.value.serverStatus?.features.orEmpty() }
            unackedSendAtMs = System.currentTimeMillis()
            val sent = send()
            if (!sent) {
                unackedSend = null
                failActiveAssistant(tr("WebSocket not connected. Retrying…"))
                reconnectAndLoadContext(state.settings)
            } else {
                lastWsEventAtMs = System.currentTimeMillis()
                startStreamWatchdog(assistantId)
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            failActiveAssistant("Error: ${e.localizedMessage}")
        }
    }
}

internal fun MainViewModel.startStreamWatchdog(expectedMsgId: String) {
    streamWatchdogJob?.cancel()
    streamWatchdogJob = viewModelScope.launch {
        while (_uiState.value.isStreaming && activeAssistantMsgId == expectedMsgId) {
            delay(4000)
            if (!_uiState.value.isStreaming || activeAssistantMsgId != expectedMsgId) break
            if (System.currentTimeMillis() - lastWsEventAtMs < 4000L) continue
            val s = _uiState.value.settings
            val baseUrl = activeBaseUrl(s)
            if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) continue
            // Asked about this chat (or, still without an id, about its folder); never the shared session's chat,
            // which may be another client's: that attached this chat to a foreign turn or ended its own.
            val cid = _uiState.value.activeConversationId
            if (cid == null && _uiState.value.activeWorkdir.isBlank()) continue  // nothing to ask about yet: keep waiting
            val st = catchingNonCancellation {
                api.fetchStatus(baseUrl, s.apiToken, cid, workdir = _uiState.value.activeWorkdir.takeIf { cid == null }, engine = myEngine())
            }.getOrNull() ?: continue
            val run = st.activeRun
            if (run != null && runIsThisChats(run, cid, askedByFolder = cid == null && "status_by_folder" in st.features, unnamedIsMine = true, engine = myEngine())) {
                attachToActiveRun(run)
                if (!_uiState.value.isConnected) {
                    reconnectAndLoadContext(s)
                }
                break
            } else {
                _uiState.update { it.copy(isStreaming = false) }
                activeAssistantMsgId = null
                if (cid != null) {
                    syncActiveConversationIfNeeded(cid)
                }
                break
            }
        }
    }
}

/** The approved contract, once, and only if this message is for the project and chat it was approved in. */
internal fun MainViewModel.takeContractFor(workdir: String, conversationId: String?): String {
    val found = pendingContract
    pendingContract = null
    return contractIdFor(found, workdir, conversationId)
}

/** The id of [found] when a message of [workdir] and [conversationId] may carry it, else "" (REV10-M1). */
internal fun contractIdFor(found: PendingContract?, workdir: String, conversationId: String?): String {
    if (found == null || found.workdir != workdir) return ""
    if (found.conversationId.isNotEmpty() && found.conversationId != conversationId.orEmpty()) return ""
    return found.id
}
