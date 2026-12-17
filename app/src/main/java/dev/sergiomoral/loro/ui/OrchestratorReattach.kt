package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * C-81: what the app does when the stream of an orchestrator turn drops before the turn ends (network change, the
 * phone suspends the app). The principal keeps working on the Mac, so the bubble says «Reconnecting…» and the app
 * follows the same turn again through `/orchestrations/{id}/events` (never sending the user's message again).
 */
internal enum class ReattachStep {
    /** The turn is still running: follow its events again. */
    REATTACH,

    /** The turn ended while we were away: reload the orchestration from its history to show the final answer. */
    RELOAD,

    /** The server could not be reached yet: wait and ask again. */
    WAIT,

    /** Too long without reaching the server: show the usual notice (a later reconnect still re-attaches). */
    GIVE_UP,
}

/** Waits between attempts: 1, 2, 4, 8 and 15 s, then every 30 s. */
internal val REATTACH_DELAYS_MS = listOf(1_000L, 2_000L, 4_000L, 8_000L, 15_000L)
internal const val REATTACH_STEADY_DELAY_MS = 30_000L

/** How long the server may stay unreachable before the bubble shows the connection notice. */
internal const val REATTACH_GIVE_UP_MS = 120_000L

/** The wait before attempt number [attempt] (0 = the first one). */
internal fun reattachDelayMs(attempt: Int): Long = REATTACH_DELAYS_MS.getOrElse(attempt) { REATTACH_STEADY_DELAY_MS }

/**
 * The next step after asking the server about the orchestration. [running] is its `running` flag, or null when the
 * server could not be reached; [unreachableMs] is how long it has been unreachable without a break.
 */
internal fun reattachStep(running: Boolean?, unreachableMs: Long, giveUpMs: Long = REATTACH_GIVE_UP_MS): ReattachStep = when {
    running == true -> ReattachStep.REATTACH
    running == false -> ReattachStep.RELOAD
    unreachableMs >= giveUpMs -> ReattachStep.GIVE_UP
    else -> ReattachStep.WAIT
}

/**
 * Back in touch with the server (reconnect or the app in the foreground), with an orchestration open: whether it must
 * be reopened from its history. Reopening re-attaches to a running turn, so it is needed when the turn runs and
 * nothing follows it, when the screen is empty, when the last answer was left broken by a drop, or when the app was
 * away for a while: reports and background turns arrive on the server meanwhile and nothing on the screen shows it.
 */
internal fun reopenOnReconnect(
    running: Boolean, following: Boolean, hasMessages: Boolean, lastAnswerBroken: Boolean, awayLong: Boolean = false,
): Boolean = !following && (running || !hasMessages || lastAnswerBroken || awayLong)

/**
 * Applies what [open] sends one by one, in order, on [scope]. When the caller is cancelled (another conversation
 * took the screen) what is still queued is dropped: applying it would write the old turn into the new one.
 */
internal suspend fun relayInOrder(
    scope: CoroutineScope, apply: (String) -> Unit, open: suspend (send: (String) -> Unit) -> Unit,
) {
    val events = Channel<String>(Channel.UNLIMITED)
    val consumer = scope.launch { for (raw in events) { ensureActive(); apply(raw) } }  // a buffered element never checks for cancellation by itself
    try {
        open { events.trySend(it) }
    } finally {
        events.close()
        if (currentCoroutineContext().isActive) consumer.join() else consumer.cancel()
    }
}

/** What one SSE request delivered: any event, and the end of the turn. */
internal class StreamSeen(var any: Boolean = false, var ended: Boolean = false)

/**
 * C-81: follows an orchestrator turn again after its stream drops, and after a reconnect. Owned by
 * [OrchestratorController]; the recovery runs inside its `orchestrationJob`, so a turn never has two followers.
 */
internal class OrchestratorReattach(private val vm: MainViewModel, private val orch: OrchestratorController) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope

    /** Cuts the current wait of [recoverDroppedTurn] short (the connection came back). */
    private var wake: CompletableDeferred<Unit>? = null

    /** The orchestration whose dropped turn is being recovered, and the job doing it. */
    private var recoveringId: String? = null
    private var recoveryJob: Job? = null

    /** The orchestration whose answer a drop left broken (the connection notice), until it is reopened. */
    private var brokenByDrop: String? = null

    private val dropNotice get() = tr("The connection dropped. Open the conversation to reattach.")

    /** Starts following a turn; a recovery of a dropped turn gives way to it, so there are never two followers. */
    fun launchFollow(block: suspend () -> Unit): Job {
        recoveryJob?.cancel()
        return scope.launch { block() }
    }

    /** The orchestration was (re)loaded from its history: an answer a drop left broken is gone. */
    fun opened(id: String) {
        if (brokenByDrop == id) brokenByDrop = null
    }

    /** Runs [open] (one SSE request) applying its events to the active bubble in order; exceptions go to the caller. */
    suspend fun stream(sentWorkdir: String, seen: StreamSeen, open: suspend (onEvent: (OrchestrationEvent, String) -> Unit) -> Unit) {
        orch.orchestrationSegment = 0
        relayInOrder(scope, { raw -> orch.applyOrchestrationEvent(raw, sentWorkdir) }) { send ->
            open { ev, raw ->
                seen.any = true
                if (ev.type in setOf("done", "error", "cancelled")) seen.ended = true
                send(raw)
            }
        }
    }

    /**
     * The stream of a running turn dropped. The bubble says «Reconnecting…» and, with growing waits, the app asks
     * whether the turn still runs: if so it follows the same turn again (its events from the first one, into the same
     * bubble); if it ended, the orchestration is reloaded from its history. Only after [REATTACH_GIVE_UP_MS] without
     * reaching the server does the bubble show the connection notice; a later reconnect still re-attaches.
     */
    suspend fun recoverDroppedTurn(id: String, sentWorkdir: String) {
        val bubble = vm.activeAssistantMsgId ?: return
        recoveringId = id
        recoveryJob = currentCoroutineContext()[Job]
        orch.updateActiveAssistant { it.copy(isStreaming = true, statusHint = tr("Reconnecting…")) }
        try {
            retryUntilSettled(id, sentWorkdir, bubble)
        } finally {
            recoveringId = null
            recoveryJob = null
            wake = null
            // A new turn took over (or the chat moved on): the old bubble stops saying «Reconnecting…».
            if (vm.activeAssistantMsgId != bubble) state.update { st ->
                st.copy(messages = st.messages.map { if (it.id == bubble && it.isStreaming) it.copy(isStreaming = false, statusHint = null) else it })
            }
        }
    }

    private suspend fun retryUntilSettled(id: String, sentWorkdir: String, bubble: String) {
        var attempt = 0
        var unreachableSince = 0L
        while (vm.isOrchestrating() && state.value.activeConversationId == id && vm.activeAssistantMsgId == bubble) {
            waitBeforeRetry(reattachDelayMs(attempt++))
            val s = state.value.settings
            val running = catchingNonCancellation { api.orchestration(vm.activeBaseUrl(s), s.apiToken, id).running }.getOrNull()
            val now = System.currentTimeMillis()
            unreachableSince = if (running != null) 0L else unreachableSince.takeIf { it > 0L } ?: now
            when (reattachStep(running, if (unreachableSince > 0L) now - unreachableSince else 0L)) {
                ReattachStep.WAIT -> Unit
                ReattachStep.GIVE_UP -> return giveUp(id)
                ReattachStep.RELOAD -> return reloadAfterDrop(id, bubble)
                ReattachStep.REATTACH -> {
                    val seen = reattachOnce(id, sentWorkdir)
                    if (seen.ended) return
                    if (seen.any) attempt = 0  // it was following again: a new drop starts with the short waits
                }
            }
        }
    }

    /** One re-attach to the running turn. The replay starts from its first event, so the bubble starts over. */
    private suspend fun reattachOnce(id: String, sentWorkdir: String): StreamSeen {
        orch.updateActiveAssistant {
            ChatMessage(id = it.id, role = MessageRole.ASSISTANT, text = "", isStreaming = true, statusHint = tr("Reconnecting…"))
        }
        val s = state.value.settings
        val seen = StreamSeen()
        try {
            stream(sentWorkdir, seen) { onEvent ->
                api.streamOrchestration(vm.activeBaseUrl(s), s.apiToken, id, null, null, reattach = true, onEvent = onEvent)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            android.util.Log.i("Loro", "Re-attach to the orchestration failed: ${e.message}")
        }
        if (!seen.ended) orch.updateActiveAssistant { it.copy(isStreaming = true, statusHint = tr("Reconnecting…")) }
        return seen
    }

    private fun giveUp(id: String) {
        brokenByDrop = id
        vm.failActiveAssistant(dropNotice)
    }

    /** Waits [ms], or less when the connection comes back ([resumeOnReconnect]). */
    private suspend fun waitBeforeRetry(ms: Long) {
        val signal = CompletableDeferred<Unit>()
        wake = signal
        withTimeoutOrNull(ms) { signal.await() }
    }

    /** The turn ended while the stream was down: the history has its final answer (and no duplicated bubble). */
    private suspend fun reloadAfterDrop(id: String, bubble: String) {
        // This job ends here: let the reload follow a turn that started meanwhile (from another device).
        if (orch.orchestrationJob == currentCoroutineContext()[Job]) orch.orchestrationJob = null
        orch.openOrchestration(id, activate = false).join()
        if (vm.activeAssistantMsgId == bubble) {
            if (state.value.messages.any { it.id == bubble }) return giveUp(id)  // the history could not be read
            vm.activeAssistantMsgId = null
        }
        scope.launch { orch.loadOrchestrations() }
        vm.tryFlushNextQueuedPrompt()
    }

    /**
     * Back in touch with the server (reconnect, or the app in the foreground) with orchestration [id] open. A recovery
     * waiting to retry goes now; with nothing following, a running turn is re-attached and an answer a drop left
     * broken is reloaded from the history, even when the chat already shows messages.
     */
    fun resumeOnReconnect(id: String, afterAbsence: Boolean = false) {
        if (orch.isFollowing()) {
            if (recoveringId == id) wake?.complete(Unit)
            return
        }
        val st = state.value
        val last = st.messages.lastOrNull()
        val broken = brokenByDrop == id || (last?.role == MessageRole.ASSISTANT && last.isStreaming)
        val staleAfterAbsence = afterAbsence && !st.isStreaming
        if (st.messages.isEmpty() || broken || staleAfterAbsence) {
            orch.openOrchestration(id, activate = false)
            return
        }
        val s = st.settings
        scope.launch {
            val running = catchingNonCancellation { api.orchestration(vm.activeBaseUrl(s), s.apiToken, id).running }.getOrNull() ?: return@launch
            val now = state.value
            if (now.activeConversationId != id || !vm.isOrchestrating() || now.isStreaming) return@launch
            if (reopenOnReconnect(running, orch.isFollowing(), now.messages.isNotEmpty(), brokenByDrop == id)) {
                orch.openOrchestration(id, activate = false)
            }
        }
    }
}
