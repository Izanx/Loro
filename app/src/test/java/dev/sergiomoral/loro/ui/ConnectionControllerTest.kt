package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.network.LoroApiClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.concurrent.atomic.AtomicInteger

/** REV-075: the connection's own state lives in [ConnectionController]; what it does with it is unchanged. */
class ConnectionControllerTest {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
    private val state = MutableStateFlow(MainUiState())
    private val reconnects = AtomicInteger()
    private var foreground = true
    private val connection = ConnectionController(
        scope, state, LoroApiClient(), isInForeground = { foreground }, reconnect = { reconnects.incrementAndGet() },
    )

    @After
    fun tearDown() = scope.cancel()

    @Test
    fun aDropIsBriefFirstAndClearsOnReconnect() {
        connection.watchDrops()
        state.update { it.copy(isConnected = true) }
        assertEquals(ConnectionDrop.None, state.value.connectionDrop)
        state.update { it.copy(isConnected = false) }
        assertEquals(ConnectionDrop.Brief, state.value.connectionDrop)
        state.update { it.copy(isConnected = true) }
        assertEquals(ConnectionDrop.None, state.value.connectionDrop)
    }

    @Test
    fun retryShowsTheNoticeAndReconnectsAtOnce() {
        connection.retry()
        assertEquals(ConnectionDrop.Brief, state.value.connectionDrop)
        assertEquals(1, reconnects.get())
    }

    @Test
    fun aScheduledTryWaitsForTheForegroundAndCanBeCancelled() {
        foreground = false
        connection.scheduleReconnect()
        foreground = true
        connection.scheduleReconnect()
        connection.cancelReconnect()
        // The first wait is 1.5 s ± 20 %: nothing may have run after it.
        Thread.sleep(2_000)
        assertEquals(0, reconnects.get())
        connection.resetBackoff()
        connection.scheduleReconnect()
        val deadline = System.currentTimeMillis() + 10_000 // wait for it, not a fixed time: a loaded machine is slower (ADR-24)
        while (reconnects.get() == 0 && System.currentTimeMillis() < deadline) Thread.sleep(50)
        assertEquals(1, reconnects.get())
    }
}
