package dev.sergiomoral.loro.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class QueueStoreTest {
    @Test
    fun theQueueComesBackWithItsConversationAndAttachments() {
        val queue = listOf(
            StoredPrompt(
                "sigue", conversationId = "c1", engine = "claude", workdir = "/p",
                attachments = listOf(StoredAttachment("file:///q/a-0", "foto.jpg", isImage = true)),
            )
        )
        assertEquals(queue, decodeQueue(encodeQueue(queue)))
        assertTrue(decodeQueue("no es json").isEmpty())
    }

    @Test
    fun aDamagedEntryOrANewerFieldDoesNotEmptyTheQueue() {
        val raw = """[{"prompt":"uno","engine":"claude","futuro":true},{"prompt":5,"engine":[]},{"prompt":"tres"}]"""
        assertEquals(listOf("uno", "tres"), decodeQueue(raw).map { it.prompt })
    }
}
