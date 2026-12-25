package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.ProofBook
import dev.sergiomoral.loro.data.TranscriptMessage
import kotlinx.coroutines.Job
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HistoryLoadTest {
    @Test fun aReconnectionJoinsTheDownloadOnItsWay() {
        val load = HistoryLoad("c", "http://mac", 1_000, Job())
        assertTrue(load.serves("c", "http://mac", 5_000))
        assertFalse(load.serves("other", "http://mac", 5_000))
        assertFalse(load.serves("c", "http://other", 5_000))
        assertFalse("one that hangs is replaced", load.serves("c", "http://mac", 40_000))
        load.job.cancel()
        assertFalse(load.serves("c", "http://mac", 5_000))
    }

    @Test fun aMissingCardMakesTheAnswerDifferent() {
        val local = ChatMessage(id = "a", role = MessageRole.ASSISTANT, text = "done")
        val remote = TranscriptMessage(role = "assistant", text = "done")
        assertFalse(lastAnswerDiffers(remote, local))
        assertTrue(lastAnswerDiffers(remote.copy(proof = ProofBook()), local))
        assertFalse(lastAnswerDiffers(remote.copy(proof = ProofBook()), local.copy(proof = ProofBook())))
    }
}
