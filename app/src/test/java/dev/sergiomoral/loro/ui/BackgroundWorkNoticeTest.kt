package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.AgentStep
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** A turn that already answered and only waits for the commands it left in the background says so (and Stop asks first). */
class BackgroundWorkNoticeTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    @Test
    fun theNoticeOfAnotherConversationNamesTheWaitAndItsButton() {
        assertEquals(
            BackgroundRunNotice("Waiting for background commands in another conversation", "Stop the commands"),
            backgroundRunNotice(2),
        )
        assertEquals(BackgroundRunNotice("Task running in another conversation", "Stop"), backgroundRunNotice(0))
    }

    @Test
    fun anOlderServerSendsNothingAndTheNoticeStaysAsBefore() {
        val run = json.decodeFromString<ActiveRunInfo>("""{"running":true,"conversation_id":"c1"}""")
        assertEquals(0, run.waitingBackground)
        assertEquals(emptyList<String>(), run.backgroundLabels)
        assertEquals("Task running in another conversation", backgroundRunNotice(run.waitingBackground).title)
    }

    @Test
    fun theFieldsOfTheServerAreRead() {
        val run = json.decodeFromString<ActiveRunInfo>(
            """{"running":true,"waiting_background":1,"background_labels":["sleep 60"]}""",
        )
        assertEquals(1, run.waitingBackground)
        assertEquals(listOf("sleep 60"), run.backgroundLabels)
    }

    @Test
    fun stopAsksOnlyWhileTheWaitingStepIsOpen() {
        val waiting = AgentStep(index = 3, title = "Waiting", toolName = BACKGROUND_WAIT_TOOL, phase = "RUNNING")
        val other = AgentStep(index = 1, title = "Command", toolName = "run_command", phase = "RUNNING")
        assertTrue(waitsForBackgroundWork(true, listOf(other, waiting)))
        assertFalse(waitsForBackgroundWork(true, listOf(other)))
        assertFalse(waitsForBackgroundWork(false, listOf(waiting)))
        assertFalse(waitsForBackgroundWork(true, listOf(waiting.copy(phase = "DONE", isDone = true))))
        assertFalse(waitsForBackgroundWork(true, listOf(waiting.copy(phase = "FAILED"))))
    }
}
