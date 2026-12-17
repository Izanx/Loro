package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.network.LoroApiClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// UX-4: how the app checks its socket on coming back and how a lost connection is shown.

/** A drop shorter than this shows nothing (a phone waking up, a network change). Exact value: to decide. */
internal const val BRIEF_DISCONNECT_MS = 3_000L

/** Away from the app at least this long: the open orchestration is read again from the server on coming back. */
internal const val AWAY_RELOAD_MS = 10_000L

/** Back on screen, a ping without any answer in this time means a dead socket: reconnect at once. */
internal const val SOCKET_PROBE_TIMEOUT_MS = 2_500L

/** None: connected, or never was. Brief: lost less than [BRIEF_DISCONNECT_MS] ago. Long: explained with «Retry». */
enum class ConnectionDrop { None, Brief, Long }

/**
 * The connection to the server (REV-075): the reconnect back-off, the notice of a lost connection and the socket
 * check on coming back. Owned by [MainViewModel]; [reconnect] is its `reconnectAndLoadContext()`.
 */
internal class ConnectionController(
    private val scope: CoroutineScope,
    private val state: MutableStateFlow<MainUiState>,
    private val api: LoroApiClient,
    private val isInForeground: () -> Boolean,
    private val reconnect: () -> Unit,
) {
    private var reconnectJob: Job? = null
    private var reconnectAttempt: Int = 0
    private var dropNoticeJob: Job? = null
    private var socketProbeJob: Job? = null

    fun watchDrops() {
        scope.launch {
            var wasConnected = false
            state.map { it.isConnected }.distinctUntilChanged().collect { connected ->
                if (connected) {
                    dropNoticeJob?.cancel()
                    state.update { it.copy(connectionDrop = ConnectionDrop.None) }
                } else if (wasConnected) {
                    startDropNotice()
                }
                wasConnected = connected
            }
        }
    }

    /** Starts (or restarts) the short grace after which a drop is explained. */
    fun startDropNotice() {
        dropNoticeJob?.cancel()
        state.update { it.copy(connectionDrop = ConnectionDrop.Brief) }
        dropNoticeJob = scope.launch {
            delay(BRIEF_DISCONNECT_MS)
            state.update { if (it.isConnected) it else it.copy(connectionDrop = ConnectionDrop.Long) }
        }
    }

    /** «Retry» on the notice: reconnect now instead of waiting for the next scheduled try. */
    fun retry() {
        startDropNotice()
        reconnectAttempt = 0
        reconnect()
    }

    /** Sends a ping; with no message back in [SOCKET_PROBE_TIMEOUT_MS] the socket is replaced. */
    fun probeSocket() {
        val sentAt = System.currentTimeMillis()
        if (!api.sendPing()) {
            reconnect()
            return
        }
        socketProbeJob?.cancel()
        socketProbeJob = scope.launch {
            delay(SOCKET_PROBE_TIMEOUT_MS)
            if (isInForeground() && api.lastSocketMessageAtMs < sentAt) {
                dev.sergiomoral.loro.util.LocalDiagnostics.log("WS", "No answer to the ping on coming back: reconnecting")
                reconnect()
            }
        }
    }

    /** The next scheduled try starts again from the shortest wait. */
    fun resetBackoff() {
        reconnectAttempt = 0
    }

    fun cancelReconnect() {
        reconnectJob?.cancel()
        reconnectJob = null
    }

    /** Tries again later while on screen, waiting longer after each failed try. */
    fun scheduleReconnect() {
        if (!isInForeground()) return
        if (reconnectJob?.isActive == true) return
        // AVI-11: ±20 % of random spread, so the phone does not hit the server at the same moment as others.
        val base = minOf(15_000L, 1_500L * (1 shl minOf(reconnectAttempt, 4)))
        val delayMs = (base * (0.8 + kotlin.random.Random.nextDouble() * 0.4)).toLong()
        reconnectAttempt++
        reconnectJob = scope.launch {
            delay(delayMs)
            if (isInForeground() && !state.value.isConnected) {
                reconnect()
            }
        }
    }
}
