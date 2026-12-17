package dev.sergiomoral.loro.network

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RequestActivityTest {
    @Test
    fun pollingAndStreamsDoNotCount() {
        listOf("/status", "/chat/stream", "/ws/chat", "/terminal/sessions/abc", "/tts").forEach { assertTrue(it, isQuietRequest(it)) }
        listOf("/updates", "/usage/all", "/conversations", "/terminal/sessions", "/mcp/config", "/tts/voices")
            .forEach { assertFalse(it, isQuietRequest(it)) }
    }

    @Test
    fun theCounterReturnsToZeroEvenWhenARequestFails() {
        val activity = RequestActivity()
        activity.track("/updates") { assertEquals(1, activity.pending.value) }
        runCatching { activity.track("/knowledge") { error("sin red") } }
        assertEquals(0, activity.pending.value)
    }
}
