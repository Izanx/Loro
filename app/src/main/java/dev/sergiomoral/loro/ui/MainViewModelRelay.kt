package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.EngineUpdateOutcome
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

// Relays to another agent, metrics, MCP, updates and exporting a task.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

/** Opens the relay sheet; asks to stop the running turn first if there is one. */
fun MainViewModel.openRelay(reason: String? = null, source: Triple<String, String, String>? = null) {
    val st = _uiState.value
    val cid = source?.second ?: st.activeConversationId ?: run {
        _uiState.update { it.copy(bannerMessage = tr("Open a conversation before continuing with another agent.")) }
        return
    }
    val base = RelaySheetState(RelayPhase.Loading, source?.first ?: st.activeEngine, cid, source?.third ?: st.activeWorkdir, reason)
    // A chat that is not the one on screen has already stopped (C-59): the running turn on screen is not its own.
    if (st.isStreaming && (source == null || source.second == st.activeConversationId)) {
        val phase = base.copy(phase = RelayPhase.ConfirmStop, stopsOrchestration = isOrchestrating())
        _uiState.update { it.copy(relay = phase, quotaOffer = null, taskHint = null) }
    } else {
        _uiState.update { it.copy(relay = base, quotaOffer = null, taskHint = null) }
        loadRelayPreview()
    }
}

/** «Continue in a copy»: nothing stops; the server runs the handover in a copy of the busy project (C-32). */
fun MainViewModel.continueRelayInCopy() {
    _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Loading, inCopy = true)) }
    loadRelayPreview()
}

fun MainViewModel.confirmStopForRelay() {
    val s = _uiState.value.settings
    _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Loading, progress = tr("Stopping the running task…"))) }
    streamWatchdogJob?.cancel()
    api.sendCancel(_uiState.value.activeConversationId, _uiState.value.activeWorkdir)
    val source = _uiState.value.relay?.sourceConversationId
    viewModelScope.launch {
        catchingNonCancellation { api.cancelRun(activeBaseUrl(s), s.apiToken, source, _uiState.value.activeWorkdir) }
        for (attempt in 0 until 20) {
            val run = catchingNonCancellation { api.fetchStatus(activeBaseUrl(s), s.apiToken, source) }.getOrNull()?.activeRun
            if (run == null || !run.running || run.conversationId != source) break
            delay(500)
        }
        _uiState.update { it.copy(isStreaming = false, backgroundRun = null) }
        activeAssistantMsgId = null
        loadRelayPreview()
    }
}

internal fun MainViewModel.loadRelayPreview() {
    val s = _uiState.value.settings
    val relay = _uiState.value.relay ?: return
    viewModelScope.launch {
        catchingNonCancellation { api.handoffPreview(activeBaseUrl(s), s.apiToken, relay.sourceEngine, relay.sourceConversationId) }
            .onSuccess { preview ->
                val target = _uiState.value.engines.firstOrNull { it.available && it.id != relay.sourceEngine }?.id
                val orchestrator = relay.sourceEngine != "orchestrator" &&
                    catchingNonCancellation { api.orchestratorSettings(activeBaseUrl(s), s.apiToken).profile != null }.getOrDefault(false)
                _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Form, preview = preview, targetEngine = target,
                    progress = "", orchestratorAvailable = orchestrator)) }
            }
            .onFailure { e ->
                _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Failed, error = tr("Could not prepare the handover: ${e.localizedMessage}"))) }
            }
    }
}

fun MainViewModel.closeRelay() {
    // A running relay keeps going on the server; it is re-joined from the saved request id.
    _uiState.update { it.copy(relay = null) }
}

/** Real model catalog of a relay destination, loaded when it is selected. */
fun MainViewModel.loadRelayModels(engine: String) {
    if (engine == ORCHESTRATOR || _uiState.value.relay?.models?.containsKey(engine) == true) return
    val s = _uiState.value.settings
    viewModelScope.launch {
        val models = catchingNonCancellation { api.orchestratorModels(activeBaseUrl(s), s.apiToken, engine).models }.getOrDefault(emptyList())
        _uiState.update { st -> st.copy(relay = st.relay?.let { it.copy(models = it.models + (engine to models)) }) }
    }
}

fun MainViewModel.openMetrics(days: Int = _uiState.value.metricsDays ?: _uiState.value.settings.client.statsDays) {
    val s = _uiState.value.settings
    _uiState.update { it.copy(metricsDays = days, metrics = null, metricsError = null) }
    viewModelScope.launch {
        catchingNonCancellation { api.metrics(activeBaseUrl(s), s.apiToken, days) }
            .onSuccess { data -> _uiState.update { if (it.metricsDays == days) it.copy(metrics = data) else it } }
            .onFailure { e -> _uiState.update { it.copy(metricsError = tr("Could not load them: ${e.localizedMessage}")) } }
    }
}

fun MainViewModel.closeMetrics() = _uiState.update { it.copy(metricsDays = null, metrics = null, metricsError = null) }

fun MainViewModel.openMcp() {
    _uiState.update { it.copy(mcpOpen = true) }
    loadMcp()
}

/** Reads the MCP configuration without opening its own page (the settings tab shows it in place). */
fun MainViewModel.loadMcp() {
    val s = _uiState.value.settings
    _uiState.update { it.copy(mcpConfig = null, mcpMessage = null) }
    viewModelScope.launch {
        catchingNonCancellation { api.mcpConfig(activeBaseUrl(s), s.apiToken) }
            .onSuccess { data -> _uiState.update { it.copy(mcpConfig = data) } }
            .onFailure { e -> _uiState.update { it.copy(mcpMessage = tr("Could not load: ${e.localizedMessage}")) } }
    }
}

fun MainViewModel.saveMcp(disabledTools: List<String>, timeout: Int, actions: Map<String, String>) {
    val s = _uiState.value.settings
    val root = _uiState.value.mcpConfig?.project?.root.orEmpty()
    viewModelScope.launch {
        catchingNonCancellation { api.saveMcpConfig(activeBaseUrl(s), s.apiToken, disabledTools, timeout, actions, root) }
            .onSuccess { data -> _uiState.update { it.copy(mcpConfig = data, mcpMessage = tr("Saved. It applies on the next turn.")) } }
            .onFailure { e -> _uiState.update { it.copy(mcpMessage = tr("Could not save: ${e.localizedMessage}")) } }
    }
}

fun MainViewModel.openUpdates() {
    _uiState.update { it.copy(updatesOpen = true) }
    loadUpdates()
}

fun MainViewModel.closeUpdates() = _uiState.update { it.copy(updatesOpen = false) }

fun MainViewModel.loadUpdates(repository: String? = null) {
    val s = _uiState.value.settings
    _uiState.update { it.copy(updates = null, updatesMessage = null) }
    viewModelScope.launch {
        catchingNonCancellation {
            if (repository == null) api.updates(activeBaseUrl(s), s.apiToken)
            else api.saveUpdateRepository(activeBaseUrl(s), s.apiToken, repository)
        }
            .onSuccess { data -> _uiState.update { it.copy(updates = data) } }
            .onFailure { e -> _uiState.update { it.copy(updatesMessage = tr("Could not check: ${e.localizedMessage}")) } }
    }
}

/** «Install new versions by itself when idle»: the switch changes at once and goes back with a message if the server refuses. */
fun MainViewModel.setAutoUpdate(enabled: Boolean) {
    val s = _uiState.value.settings
    val before = _uiState.value.updates ?: return
    _uiState.update { it.copy(updates = before.copy(server = before.server.copy(autoUpdate = enabled))) }
    viewModelScope.launch {
        catchingNonCancellation { api.setAutoUpdate(activeBaseUrl(s), s.apiToken, enabled) }
            .onSuccess { data -> _uiState.update { it.copy(updates = data) } }
            .onFailure { e -> _uiState.update { it.copy(updates = before, updatesMessage = tr("Could not change this setting") + ": " + e.localizedMessage) } }
    }
}

fun MainViewModel.updateEngine(engineId: String) {
    val s = _uiState.value.settings
    // The engine's own row says it is updating and then how it went: no message on top of the screen (21-dic).
    _uiState.update { it.copy(updatesBusy = true, updatesMessage = null, updatingEngine = engineId, engineUpdates = it.engineUpdates - engineId) }
    viewModelScope.launch {
        catchingNonCancellation { api.updateEngine(activeBaseUrl(s), s.apiToken, engineId) }
            .onSuccess { result ->
                _uiState.update { st ->
                    st.copy(
                        updatesBusy = false,
                        updatingEngine = null,
                        engineUpdates = st.engineUpdates + (engineId to EngineUpdateOutcome(result.ok, result.output)),
                        updates = st.updates?.copy(engines = st.updates.engines.map { if (it.id == engineId) result.engine else it }),
                    )
                }
            }
            .onFailure { e ->
                _uiState.update {
                    it.copy(updatesBusy = false, updatingEngine = null,
                        engineUpdates = it.engineUpdates + (engineId to EngineUpdateOutcome(false, tr("Could not update: ${e.localizedMessage}"))))
                }
            }
    }
}

/** Downloads or updates a speech model from the updates screen, following its progress. */
fun MainViewModel.updateSpeech(model: String) {
    val s = _uiState.value.settings
    _uiState.update { it.copy(updatesBusy = true, updatesMessage = null) }
    viewModelScope.launch {
        catchingNonCancellation {
            val speech = api.Speech(activeBaseUrl(s), s.apiToken)
            var status = speech.change(model, download = true)
            while (status.models.values.any { it.downloading }) {
                val now = status
                _uiState.update { st ->
                    st.copy(updates = st.updates?.copy(speech = st.updates.speech.map { item ->
                        now.models[item.id]?.let { m ->
                            item.copy(installed = m.installed, downloading = m.downloading, received = m.received, error = m.error)
                        } ?: item
                    }))
                }
                delay(2_000L)
                status = speech.status()
            }
        }
            .onSuccess { _uiState.update { it.copy(updatesBusy = false) }; loadUpdates() }
            .onFailure { e -> _uiState.update { it.copy(updatesBusy = false, updatesMessage = tr("Could not update: ${e.localizedMessage}")) } }
    }
}

fun MainViewModel.closeMcp() = _uiState.update { it.copy(mcpOpen = false, mcpConfig = null, mcpMessage = null) }

/** Whole task as Markdown, handed to the system "save as" flow. */
fun MainViewModel.exportTask(taskId: String, onReady: (name: String, bytes: ByteArray) -> Unit) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.exportTask(activeBaseUrl(s), s.apiToken, taskId) }
            .onSuccess { bytes ->
                val title = _uiState.value.taskLinks?.task?.title.orEmpty()
                val slug = title.lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-').take(50).ifBlank { "tarea" }
                onReady("$slug.md", bytes)
            }
            .onFailure { e -> _uiState.update { it.copy(bannerMessage = serverError(e, "relevo").let { m -> tr("Could not export: $m") }) } }
    }
}

fun MainViewModel.startRelay(targetEngine: String, goal: String, packet: String, workdir: String, model: String = "") {
    val s = _uiState.value.settings
    val relay = _uiState.value.relay ?: return
    if (targetEngine == "orchestrator") {
        _uiState.update { it.copy(relay = null) }
        orchestrator.startOrchestrationFromRelay(packet, goal, workdir, relay.sourceEngine to relay.sourceConversationId)
        return
    }
    val requestId = UUID.randomUUID().toString()
    _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Running, targetEngine = targetEngine, requestId = requestId, progress = tr("Preparing…"), error = null)) }
    viewModelScope.launch {
        try {
            api.prepareRelay(activeBaseUrl(s), s.apiToken, requestId, relay.sourceEngine, relay.sourceConversationId,
                targetEngine, goal, packet, workdir, model)
            relayPrefs.edit().putString("request_id", requestId).putString("target", targetEngine).apply()
            followRelay(requestId, targetEngine, reattach = false)
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Form, error = e.localizedMessage)) }
        }
    }
}

/** Called when (re)connecting: re-join a relay that was running when the app closed. */
fun MainViewModel.resumePendingRelay() {
    val requestId = relayPrefs.getString("request_id", null) ?: return
    val target = relayPrefs.getString("target", null) ?: return
    val st = _uiState.value
    if (st.relay != null) return
    _uiState.update {
        it.copy(relay = RelaySheetState(RelayPhase.Running, "", "", st.activeWorkdir, targetEngine = target,
            requestId = requestId, progress = tr("Recovering the handover…")))
    }
    viewModelScope.launch { followRelay(requestId, target, reattach = true) }
}

/**
 * Follows the handover until it ends. A loop, not a call to itself: a long handover or a long offline spell would stack one
 * call per round (ADV-07). It also keeps trying while there is no connection, so the sheet does not stay on its spinner.
 */
internal suspend fun MainViewModel.followRelay(requestId: String, target: String, reattach: Boolean) {
    var again = reattach
    while (true) {
        val waitMs = followRelayOnce(requestId, target, again) ?: return
        delay(waitMs)
        if (_uiState.value.relay?.requestId != requestId) return  // the user closed the sheet or another handover took it
        again = true
    }
}

/** One pass: null when the handover is settled, else how long to wait before following it again. */
private suspend fun MainViewModel.followRelayOnce(requestId: String, target: String, reattach: Boolean): Long? {
    val s = _uiState.value.settings
    var outcome: dev.sergiomoral.loro.data.WsEvent? = null
    try {
        api.streamRelay(activeBaseUrl(s), s.apiToken, requestId, reattach, _uiState.value.relay?.inCopy == true) { ev ->
            when (ev.type) {
                "delta" -> _uiState.update { st -> st.copy(relay = st.relay?.copy(progress = tr("Working…"),
                    streamedText = ((st.relay.streamedText) + (ev.text ?: "")).takeLast(4000))) }
                "status" -> _uiState.update { st -> st.copy(relay = st.relay?.copy(progress = ev.toolName?.let { "Using $it…" } ?: tr("Thinking…"))) }
                "done", "error" -> outcome = ev
            }
        }
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        // Connection dropped or the live run is gone: the persisted state decides below.
    }
    val final = outcome
    when {
        final?.type == "done" && final.conversationId != null -> finishRelay(target, final.conversationId)
        final?.type == "error" -> failRelay(
            (final.message ?: tr("The handover did not finish.")) +
                if (final.hadEffects) tr(" The agent made changes: check the files before retrying.") else ""
        )
        else -> return settleRelay(requestId, target)
    }
    return null
}

/** Asks what became of the handover: null when it is settled, else how long to wait to follow it again. */
private suspend fun MainViewModel.settleRelay(requestId: String, target: String): Long? {
    val s = _uiState.value.settings
    val state = catchingNonCancellation { api.relayState(activeBaseUrl(s), s.apiToken, requestId) }.getOrNull()
    when (state?.state) {
        "completed" -> state.targetConversationId?.let { finishRelay(target, it) } ?: failRelay(tr("The handover ended without a conversation."))
        "running", "pending" -> {
            _uiState.update { st -> st.copy(relay = st.relay?.copy(progress = tr("Connection lost; it continues on the computer. Retrying…"))) }
            return RELAY_RETRY_MS
        }
        "interrupted" -> failRelay(tr("The handover was interrupted by a server restart. Check the files and start another if needed."))
        null -> {
            _uiState.update { st -> st.copy(relay = st.relay?.copy(progress = tr("No connection to the server. It resumes when back."))) }
            return RELAY_OFFLINE_RETRY_MS  // keeps trying: nothing else would follow it again
        }
        else -> failRelay(tr("The handover did not finish. Check the files before trying again."))
    }
    return null
}

private const val RELAY_RETRY_MS = 2_000L
private const val RELAY_OFFLINE_RETRY_MS = 5_000L

internal fun MainViewModel.orchestratorError(e: Throwable, fallback: String): String =
    (e.message ?: fallback).also { reportToServer("orquestador", "$fallback ${e.message.orEmpty()}") }

/** Leaves a client-side failure in the server log, where manual tests are reviewed. */
internal fun MainViewModel.reportToServer(area: String, message: String) {
    val s = _uiState.value.settings
    android.util.Log.w("Loro", "$area: $message")
    viewModelScope.launch { api.reportClientLog(activeBaseUrl(s), s.apiToken, area, message) }
}

/** Forgets the relay in progress only: the same file keeps the task hints already shown (`hint_<conversation>`). */
private fun MainViewModel.forgetRelayRequest() {
    relayPrefs.edit().remove("request_id").remove("target").apply()
}

internal fun MainViewModel.failRelay(message: String) {
    reportToServer("relevo", message)
    forgetRelayRequest()
    _uiState.update { st -> st.copy(relay = st.relay?.copy(phase = RelayPhase.Failed, error = message)) }
}

/** Switch to the destination engine and open the new conversation, like a normal engine switch. */
internal suspend fun MainViewModel.finishRelay(target: String, conversationId: String) {
    forgetRelayRequest()
    orchestrator.forgetOrchestratorMode()
    val s = _uiState.value.settings
    try {
        api.updateSession(activeBaseUrl(s), s.apiToken, engine = target)
        val res = api.updateSession(activeBaseUrl(s), s.apiToken, conversationId = conversationId, includeConversationId = true)
        _uiState.update {
            it.copy(
                relay = null, orchestrator = null, activeEngine = res.session.engine, activeModel = res.session.model,
                activeWorkdir = res.session.workdir, activeConversationId = conversationId,
                messages = emptyList(), conversations = emptyList(), models = emptyList(), quotas = emptyList(),
            )
        }
        loadContext(restoringEngine = true)
        openConversation(conversationId, activate = false)
    } catch (e: CancellationException) {
        throw e
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e  // AND84-04: cancelling a job is not an error to show
    } catch (e: Exception) {
        failRelay(tr("The handover finished but the conversation could not be opened: ${e.localizedMessage}"))
    }
}
