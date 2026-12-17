package dev.sergiomoral.loro.network

import java.io.IOException
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CleartextGuardTest {
    @Test fun httpsAndNonHttpSchemesAreNeverBlocked() {
        for (url in listOf("https://example.com", "HTTPS://203.0.113.9", "data:text/html,hi", "about:blank", "blob:x", "")) {
            assertFalse(url, isPlainHttpBlocked(url) { false })
        }
    }

    @Test fun plainHttpToThePrivateNetworkIsAllowed() {
        for (url in listOf("http://localhost:5173", "http://127.0.0.1:8765/x", "http://192.168.1.10", "http://mac.local")) {
            assertFalse(url, isPlainHttpBlocked(url) { false })
        }
    }

    @Test fun plainHttpToThePublicInternetIsBlocked() {
        for (url in listOf("http://example.com", "HTTP://example.com/page", "http://203.0.113.9:8080", " http://8.8.8.8 ")) {
            assertTrue(url, isPlainHttpBlocked(url) { true })
        }
    }

    @Test fun tailscaleDependsOnTheVpnAndItIsOnlyAskedWhenItMatters() {
        assertTrue(isPlainHttpBlocked("http://100.100.1.2:8765") { false })
        assertFalse(isPlainHttpBlocked("http://100.100.1.2:8765") { true })
        assertFalse(isPlainHttpBlocked("http://mac.tail1234.ts.net") { true })
        var asked = 0
        isPlainHttpBlocked("http://192.168.1.10") { asked++; true }
        isPlainHttpBlocked("https://example.com") { asked++; true }
        assertEquals(0, asked)
    }

    private fun client(): OkHttpClient = OkHttpClient.Builder()
        .addInterceptor(CleartextGuard { false })
        // Stands in for the network: whatever the guard lets through answers 200.
        .addInterceptor { chain ->
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(200).message("OK")
                .body("".toResponseBody()).build()
        }
        .build()

    private fun call(url: String): Int = client().newCall(Request.Builder().url(url).build()).execute().use { it.code }

    @Test fun theGuardLetsPrivateHttpAndHttpsThrough() {
        assertEquals(200, call("http://192.168.1.10:8765/health"))
        assertEquals(200, call("https://example.com/health"))
        assertEquals(200, call("ws://127.0.0.1:8765/ws"))
    }

    @Test(expected = IOException::class)
    fun theGuardRefusesPublicHttp() {
        call("http://example.com/health")
    }

    @Test(expected = IOException::class)
    fun theGuardRefusesPublicPlainWebSockets() {
        call("ws://example.com/ws")
    }
}
