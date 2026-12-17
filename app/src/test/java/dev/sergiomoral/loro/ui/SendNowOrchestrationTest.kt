package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.QueuedPrompt
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-32: «Send now» on a message for an orchestration that is working asks first, and a message the
 * orchestration did not take goes back to the queue instead of being lost. */
class SendNowOrchestrationTest {

    private val forOrchestration = QueuedPrompt(id = "o", prompt = "para la orquestación", engine = ORCHESTRATOR)
    private val forChat = QueuedPrompt(id = "c", prompt = "para el chat", engine = "claude")

    @Test
    fun sendingNowIntoAWorkingOrchestrationAsksFirst() {
        assertTrue(sendNowStopsOrchestration(forOrchestration, isStreaming = true))
    }

    @Test
    fun anIdleOrchestrationOrAChatSendsWithoutAsking() {
        assertFalse(sendNowStopsOrchestration(forOrchestration, isStreaming = false))
        assertFalse(sendNowStopsOrchestration(forChat, isStreaming = true))  // a chat's own turn: as always
    }

    @Test
    fun aMessageTheOrchestrationRefusedGoesBackFirstAndTheServerSendsIt() {
        val waiting = listOf(QueuedPrompt(id = "w", prompt = "otro", engine = ORCHESTRATOR))
        val queue = queueWithRefused(waiting, forOrchestration)
        assertEquals(listOf("o", "w"), queue.map { it.id })
        assertFalse(queue.first().paused)  // C-105: it is not held; the server's queue sends it when the turn ends
    }

    @Test
    fun aChatMessageRefusedWaitsLastAsBefore() {
        val waiting = listOf(QueuedPrompt(id = "w", prompt = "otro", engine = "claude"))
        val queue = queueWithRefused(waiting, forChat)
        assertEquals(listOf("w", "c"), queue.map { it.id })
        assertFalse(queue.last().paused)
    }
}
