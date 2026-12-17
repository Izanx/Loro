package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.PermissionRequestInfo
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Review ADV-02: reopening a chat whose run waits for a permission must bring back the card that answers it. */
class PermissionReplayTest {
    private val waiting = ActiveRunInfo(running = true, pendingPermissionId = "p1", pendingKind = "permission")
    private val bubble = ChatMessage(id = "a1", role = MessageRole.ASSISTANT, text = "", isStreaming = true)

    @Test
    fun aWaitingRunWithoutCardAsksForItsEvents() {
        assertTrue(needsPermissionReplay(waiting, listOf(bubble), "a1"))
    }

    @Test
    fun aBubbleThatAlreadyHasTheCardIsLeftAlone() {
        val withCard = bubble.copy(permissionRequest = PermissionRequestInfo(requestId = "p1"))
        assertFalse(needsPermissionReplay(waiting, listOf(withCard), "a1"))
    }

    @Test
    fun aRunThatWaitsForNothingOrForAnAnswerIsLeftAlone() {
        assertFalse(needsPermissionReplay(waiting.copy(pendingKind = "none", pendingPermissionId = null), listOf(bubble), "a1"))
        assertFalse(needsPermissionReplay(waiting.copy(pendingKind = "question"), listOf(bubble), "a1"))
    }
}
