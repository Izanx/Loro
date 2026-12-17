package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.data.ConversationItem
import org.junit.Assert.assertEquals
import org.junit.Test

class ConversationBucketsTest {
    @Test
    fun whatNeedsTheUserBeatsBeingPinned() {
        assertEquals(ConversationBucket.NEEDS, conversationBucket("waiting", pinned = true))
        assertEquals(ConversationBucket.NEEDS, conversationBucket("failed", pinned = false))
    }

    @Test
    fun workingThenReviewThenPinnedThenTheRest() {
        assertEquals(ConversationBucket.WORKING, conversationBucket("running", pinned = true))
        assertEquals(ConversationBucket.REVIEW, conversationBucket("changes", pinned = false))
        assertEquals(ConversationBucket.REVIEW, conversationBucket("done", pinned = true))
        assertEquals(ConversationBucket.PINNED, conversationBucket("", pinned = true))
        assertEquals(ConversationBucket.REST, conversationBucket("", pinned = false))
    }

    @Test
    fun theStateComesFromTheActivityBoardOrFromTheFlags() {
        val conv = ConversationItem(id = "c1", running = true)
        assertEquals("waiting", conversationState(conv, listOf(ActivityItem(conversationId = "c1", state = "waiting"))))
        assertEquals("running", conversationState(conv, emptyList()))
        assertEquals("done", conversationState(ConversationItem(id = "c2", hasUnread = true), emptyList()))
        assertEquals("", conversationState(ConversationItem(id = "c3"), emptyList()))
    }
}
