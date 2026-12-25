package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.EndedRun
import dev.sergiomoral.loro.data.StoredPrompt
import dev.sergiomoral.loro.data.decodeQueue
import dev.sergiomoral.loro.data.encodeQueue
import dev.sergiomoral.loro.network.UnreadableAttachmentException
import dev.sergiomoral.loro.network.socketBase
import java.io.IOException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The Android fixes of the 0.9.0 review that can be told without a phone. */
class ReviewFixesTest {
    @Test
    fun aQueuedMessageKeepsTheModelModeAndEffortItWasWrittenWith() {
        val kept = decodeQueue(encodeQueue(listOf(StoredPrompt("hi", model = "opus", mode = "plan", effort = "high")))).single()
        assertEquals(listOf("opus", "plan", "high"), listOf(kept.model, kept.mode, kept.effort))
        // A queue saved by an older version says nothing: the server decides, not the screen.
        assertNull(decodeQueue("""[{"prompt":"old"}]""").single().mode)
    }

    @Test
    fun onlyAMessageRefusedForGoodStepsAside() {
        assertTrue(refusedForGood(IOException("HTTP 404: gone")))
        assertTrue(refusedForGood(IOException("HTTP 400: engine")))
        assertTrue(refusedForGood(UnreadableAttachmentException("no file")))
        for (passing in listOf("HTTP 409: full", "HTTP 401: key", "HTTP 429: wait", "HTTP 503: busy", "timeout")) {
            assertFalse(passing, refusedForGood(IOException(passing)))
        }
        assertFalse(refusedForGood(null))
    }

    @Test
    fun aTaskThatFailedIsNotToldAsFinished() {
        val runs = listOf(EndedRun("c1", outcome = "error"), EndedRun("c2", outcome = "cancelled"), EndedRun("c1", outcome = "done"))
        assertEquals("error", lastOutcome(runs, "c1", 0L))
        assertEquals("cancelled", lastOutcome(runs, "c2", 0L))
        assertEquals("", lastOutcome(runs, "c3", 0L))
    }

    @Test
    fun theSocketAcceptsASchemeInCapitals() {
        assertEquals("wss://loro.example.com", socketBase("Https://loro.example.com/"))
        assertEquals("ws://192.168.1.10:8765", socketBase("HTTP://192.168.1.10:8765"))
        assertEquals("wss://loro.example.com", socketBase("loro.example.com"))
    }
}
