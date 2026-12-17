package dev.sergiomoral.loro.network

import java.net.ServerSocket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** ADR-11: a connection that fails at once is reported, not dropped for arriving before the socket was stored. */
class WebSocketRaceTest {
    @Test fun aRefusedConnectionIsReportedAsDisconnected() {
        val closedPort = ServerSocket(0).use { it.localPort }  // nobody listens there now
        val api = LoroApiClient()
        val reported = CountDownLatch(1)
        var connected: Boolean? = null
        api.connectWebSocket("http://127.0.0.1:$closedPort", "t", onEvent = {}) { isConnected, _ ->
            connected = isConnected
            reported.countDown()
        }
        assertTrue("the failure must reach the app", reported.await(10, TimeUnit.SECONDS))
        assertEquals(false, connected)
        api.disconnect()
    }
}
