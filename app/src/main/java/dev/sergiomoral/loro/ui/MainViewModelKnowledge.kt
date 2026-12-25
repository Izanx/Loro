package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ContextChoice
import dev.sergiomoral.loro.data.ContextPartial
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// Quota and task hints, context options, interrupted runs and stopping tasks (knowledge: KnowledgeController).
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

fun MainViewModel.dismissQuotaOffer() = _uiState.update { it.copy(quotaOffer = null) }

/** 65: «Carry on when it is back»: the server runs that conversation again a minute after the quota returns. */
fun MainViewModel.resumeAfterQuota(offer: QuotaOffer) {
    val state = _uiState.value
    val conversation = offer.conversationId ?: state.activeConversationId ?: return
    val project = offer.workdir ?: state.activeWorkdir
    dismissQuotaOffer()
    viewModelScope.launch {
        catchingNonCancellation { maintenance().resumeAfterQuota(conversation, offer.engine, project, offer.resetAt) }
            .onSuccess { _uiState.update { it.copy(bannerMessage = tr("It will carry on by itself.")) } }
            .onFailure { err -> _uiState.update { it.copy(bannerMessage = "Error: ${err.message}") } }
    }
}

internal fun MainViewModel.offerTaskHint(reason: String, conversationId: String?) {
    val key = "hint_${conversationId ?: return}"
    if (relayPrefs.getBoolean(key, false)) return
    relayPrefs.edit().putBoolean(key, true).apply()
    _uiState.update { it.copy(taskHint = reason) }
}

fun MainViewModel.dismissTaskHint() = _uiState.update { it.copy(taskHint = null) }

fun MainViewModel.dismissCompactHint() = _uiState.update { it.copy(compactHint = null) }

/** Each engine shortens a conversation its own way; the ones that cannot get a new one. */
fun MainViewModel.shortenConversation() {
    val hint = _uiState.value.compactHint ?: return
    dismissCompactHint()
    shorten(hint.canCompact, hint.engine)
}

/** The same from the context meter, which knows the engine of the open conversation. */
fun MainViewModel.shortenFromMeter() {
    val engine = _uiState.value.activeEngine
    dismissCompactHint()
    shorten(engineCanCompact(engine), engine)
    _uiState.update { it.copy(contextGauge = null, contextGaugeConversation = null) }
}

/** Engines whose own conversation can be shortened in place; the others start a new one. */
internal fun engineCanCompact(engine: String): Boolean = engine in setOf("agy", "claude")

/** «Compact» in the options sheet: only where the engine can shorten the open conversation (Claude, Antigravity; the orchestrator's principal). */
internal fun compactAction(state: MainUiState, viewModel: MainViewModel): (() -> Unit)? {
    val orchestrating = state.activeEngine == ORCHESTRATOR
    val engine = if (orchestrating) state.orchestratorProfile?.principal?.engine.orEmpty() else state.activeEngine
    val nothingToShorten = state.messages.isEmpty() || state.activeConversationId == null
    val cannotNow = !state.isConnected || state.isStreaming
    if (cannotNow || nothingToShorten) return null
    if (!engineCanCompact(engine)) return null
    return if (orchestrating) ({ viewModel.orchestrator.shortenPrincipal("compact", false) }) else ({ viewModel.shorten(true, engine) })
}

internal fun MainViewModel.shorten(canCompact: Boolean, engine: String) {
    when {
        !canCompact -> startNewSession()
        engine == "claude" -> sendPrompt("/compact", emptyList())
        else -> compactConversation()
    }
}

internal fun MainViewModel.serverError(e: Throwable, area: String = "conocimiento"): String {
    val raw = e.localizedMessage.orEmpty()
    val detail = Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(raw)?.groupValues?.get(1)
    return (detail ?: raw.ifBlank { tr("Connection error") }).also { reportToServer(area, it) }
}

fun MainViewModel.speechModels(): LoroApiClient.Speech {
    val s = _uiState.value.settings
    return api.Speech(activeBaseUrl(s), s.apiToken)
}

fun MainViewModel.openContextOptions(general: Boolean) {
    val s = _uiState.value.settings
    val conversationId = if (general) null else _uiState.value.activeConversationId
    viewModelScope.launch {
        catchingNonCancellation { api.contextOptions(activeBaseUrl(s), s.apiToken, conversationId) }
            .onSuccess { got ->
                _uiState.update {
                    it.copy(contextEditor = ContextEditor(general, conversationId, got.defaults, if (general) got.defaults else got.effective))
                }
            }
            .onFailure { err -> _uiState.update { it.copy(bannerMessage = "Error: ${err.message}") } }
    }
}

fun MainViewModel.closeContextOptions() = _uiState.update { it.copy(contextEditor = null) }

fun MainViewModel.saveContextOptions(choice: ContextChoice) {
    val editor = _uiState.value.contextEditor ?: return
    val s = _uiState.value.settings
    val base = if (editor.general) ContextChoice() else editor.defaults
    val same = choice == base
    val scope = if (editor.general) "general" else if (editor.conversationId.isNullOrBlank()) "new" else "conversation"
    val options = if (same) null else ContextPartial(choice.knowledge, choice.tools, choice.title, choice.proposals, choice.progress)
    closeContextOptions()
    viewModelScope.launch {
        catchingNonCancellation { api.saveContextOptions(activeBaseUrl(s), s.apiToken, scope, editor.conversationId, options) }
            .onSuccess { _uiState.update { it.copy(bannerMessage = tr("Saved")) } }
            .onFailure { err -> _uiState.update { it.copy(bannerMessage = "Error: ${err.message}") } }
    }
}

/** Reloads the engines menu: after adding or removing an ACP agent (block 12). */
fun MainViewModel.refreshEngines() {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.fetchEngines(activeBaseUrl(s), s.apiToken) }
            .onSuccess { engines ->
                dev.sergiomoral.loro.data.EngineNames.learn(engines.engines)
                _uiState.update { it.copy(engines = engines.engines) }
            }
    }
}

fun MainViewModel.maintenance(): LoroApiClient.Maintenance {
    val s = _uiState.value.settings
    return api.Maintenance(activeBaseUrl(s), s.apiToken)
}

/** Loads the relay links shown above the messages of the open conversation. */
fun MainViewModel.refreshTaskLinks() {
    val st = _uiState.value
    val cid = st.activeConversationId ?: run { _uiState.update { it.copy(taskLinks = null) }; return }
    val s = st.settings
    viewModelScope.launch {
        val links = catchingNonCancellation { api.taskLinks(activeBaseUrl(s), s.apiToken, st.activeEngine, cid) }.getOrNull()
        if (_uiState.value.activeConversationId == cid) _uiState.update { it.copy(taskLinks = links) }
    }
}

/** Finds a turn of the open chat (or of a new chat in this engine) cut off by a server restart. */
fun MainViewModel.refreshInterruptedRun() {
    val st = _uiState.value
    val s = st.settings
    val cid = st.activeConversationId
    viewModelScope.launch {
        val runs = catchingNonCancellation { api.interruptedRuns(activeBaseUrl(s), s.apiToken) }.getOrNull() ?: return@launch
        val match = runs.firstOrNull { it.engine == st.activeEngine && it.conversationId != null && it.conversationId == cid }
            ?: runs.firstOrNull { cid == null && it.conversationId == null && it.engine == st.activeEngine }
        if (_uiState.value.activeConversationId == cid) _uiState.update { it.copy(interruptedRun = match) }
    }
}

internal fun MainViewModel.acknowledgeInterrupted(): dev.sergiomoral.loro.data.InterruptedRun? {
    val run = _uiState.value.interruptedRun ?: return null
    val s = _uiState.value.settings
    _uiState.update { it.copy(interruptedRun = null) }
    viewModelScope.launch { catchingNonCancellation { api.acknowledgeRun(activeBaseUrl(s), s.apiToken, run.id) } }
    return run
}

fun MainViewModel.dismissInterrupted() { acknowledgeInterrupted() }

/** Proposes (does not send) a prompt that continues from the real state of the files. */
fun MainViewModel.continueInterrupted() {
    val run = acknowledgeInterrupted() ?: return
    val effects = if (run.hadEffects != 0) tr(" after running commands or editing files") else ""
    onInputTextChange(
        tr("The previous turn was interrupted because the Loro server restarted$effects.") +
            tr("First check the real state of the files and continue from there, without repeating what is done.") +
            tr("The request was: ${run.prompt}")
    )
}

fun MainViewModel.relayInterrupted() {
    acknowledgeInterrupted() ?: return
    openRelay(tr("The previous turn was interrupted by a server restart."))
}

fun MainViewModel.openLinkedConversation(engine: String, conversationId: String) {
    if (engine == ORCHESTRATOR) {
        if (isOrchestrating()) orchestrator.openOrchestration(conversationId, activate = true) else orchestrator.enterOrchestrator(openId = conversationId)
        return
    }
    viewModelScope.launch { finishRelay(engine, conversationId) }
}

/** Some changes need the project idle: ask instead of showing the error. */
internal fun MainViewModel.reportSessionError(e: Exception, retry: () -> Unit) {
    val message = e.localizedMessage.orEmpty()
    if (Regex("\\bHTTP\\s+409\\b").containsMatchIn(message) || message.contains("BUSY_MESSAGE")) {
        busyChange = retry
        _uiState.update { it.copy(pendingBusyChange = true) }
    } else {
        _uiState.update { it.copy(bannerMessage = "Error: $message") }
    }
}

fun MainViewModel.dismissBusyChange() {
    busyChange = null
    _uiState.update { it.copy(pendingBusyChange = false) }
}

fun MainViewModel.stopTaskAndApplyChange() {
    val change = busyChange
    dismissBusyChange()
    stopRunningTask(then = change)
}

fun MainViewModel.followBackgroundRun() {
    val run = _uiState.value.backgroundRun ?: return
    val cid = run.conversationId ?: return
    // The server leaves the engine out for an orchestration; the activity board names it.
    val engine = run.engine ?: _uiState.value.activity.firstOrNull { it.conversationId == cid }?.engine
    selectConversation(cid, engine.orEmpty())
}

/** «Stop» in the bar of a turn elsewhere: that turn, never the one of the chat on screen. */
fun MainViewModel.stopBackgroundRun() {
    val state = _uiState.value
    val cid = state.backgroundRun?.conversationId ?: return
    viewModelScope.launch {
        catchingNonCancellation { api.cancelRun(activeBaseUrl(state.settings), state.settings.apiToken, cid, workdir = "") }
            .onSuccess { _uiState.update { if (it.backgroundRun?.conversationId == cid) it.copy(backgroundRun = null) else it } }
            .onFailure { e -> _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") } }
    }
}

/** Stops the turn of the chat on screen, then does what was asked. */
fun MainViewModel.stopRunningTask(then: (() -> Unit)? = null) {
    val s = _uiState.value.settings
    val cid = _uiState.value.activeConversationId
    streamWatchdogJob?.cancel()
    activeRunPollJob?.cancel()
    api.sendCancel(cid, _uiState.value.activeWorkdir)
    voice.stopSpeaking()
    viewModelScope.launch {
        catchingNonCancellation { api.cancelRun(activeBaseUrl(s), s.apiToken, cid, _uiState.value.activeWorkdir) }
        // Wait until the server has really freed the project.
        for (attempt in 0 until 20) {
            if (catchingNonCancellation { api.fetchStatus(activeBaseUrl(s), s.apiToken, cid) }.getOrNull()?.busy != true) break
            delay(500)
        }
        _uiState.update { it.copy(backgroundRun = null, isStreaming = false) }
        activeAssistantMsgId = null
        if (then != null) then() else refreshContext()
    }
}

/** The composer's Stop. While the turn only waits for background commands, it asks first: stopping ends them. */
fun MainViewModel.cancelActiveChat() {
    val state = _uiState.value
    if (!isOrchestrating() && waitsForBackgroundWork(state.isStreaming, state.messages.lastOrNull()?.steps.orEmpty())) {
        _uiState.update { it.copy(confirmStopBackground = true) }
        return
    }
    cancelActiveChatNow()
}

fun MainViewModel.answerStopBackground(stop: Boolean) {
    val queued = _uiState.value.stopBackgroundFor
    _uiState.update { it.copy(confirmStopBackground = false, stopBackgroundFor = null) }
    if (!stop) return
    if (queued != null) interruptAndSendQueued(queued, confirmed = true) else cancelActiveChatNow()
}

private fun MainViewModel.cancelActiveChatNow() {
    if (isOrchestrating()) {
        val s = _uiState.value.settings
        val cid = _uiState.value.activeConversationId
        viewModelScope.launch { catchingNonCancellation { api.cancelRun(activeBaseUrl(s), s.apiToken, cid, _uiState.value.activeWorkdir) } }
        voice.stopSpeaking()
        return
    }
    streamWatchdogJob?.cancel()
    api.sendCancel(_uiState.value.activeConversationId, _uiState.value.activeWorkdir)
    voice.stopSpeaking()
}
