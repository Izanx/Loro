package dev.sergiomoral.loro.network

import java.net.ServerSocket
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.Assert.assertTrue
import org.junit.Test

/** Review ADR-01/ADV-01: cancelling the coroutine of a call to a server that never answers ends the call. */
class CancellableCallTest {
    @Test
    fun cancellingTheCoroutineCancelsAHungCall() = runBlocking {
        ServerSocket(0).use { silent ->
            val request = Request.Builder().url("http://127.0.0.1:${silent.localPort}/").build()
            val call = OkHttpClient.Builder().readTimeout(0, TimeUnit.MILLISECONDS).build().newCall(request)
            val job = launch(Dispatchers.IO) { call.executeCancellable() }
            delay(300)  // the server accepted the connection and says nothing
            withTimeout(5_000) { job.cancelAndJoin() }
            assertTrue("a cancelled call is a cancellation, not a failed job", job.isCancelled)
            assertTrue("the call must be cancelled, not left blocking its thread", call.isCanceled())
        }
    }

    @Test
    fun aSilentServerEndsWithTheReadTimeout() = runBlocking {
        ServerSocket(0).use { silent ->
            val request = Request.Builder().url("http://127.0.0.1:${silent.localPort}/").build()
            val client = OkHttpClient.Builder().readTimeout(1, TimeUnit.SECONDS).build()
            val failed = withTimeout(10_000) {
                withContext(Dispatchers.IO) { runCatching { client.newCall(request).executeCancellable() }.isFailure }
            }
            assertTrue(failed)
        }
    }
}
