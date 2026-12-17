package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

/** CAP-6 / UX-7: the «Go to the end» counter counts only what came after the reader's anchor. */
class ChatScrollEndCountTest {

    @Test
    fun countsTheMessagesThatCameAfterTheAnchor() {
        val ids = listOf("a", "b", "c", "d")
        assertEquals(2, messagesAfterAnchor(ids, "b"))
        assertEquals(0, messagesAfterAnchor(ids, "d"))
    }

    @Test
    fun aRefreshThatGrowsTheListAtTheTopIsNotNewMessages() {
        // The history comes back longer (older messages above) with new ids: the anchor is gone, nothing is new.
        val refreshed = listOf("x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8")
        assertEquals(0, messagesAfterAnchor(refreshed, "b"))
    }

    @Test
    fun noAnchorOrEmptyListCountsNothing() {
        assertEquals(0, messagesAfterAnchor(listOf("a", "b"), null))
        assertEquals(0, messagesAfterAnchor(emptyList(), "a"))
    }
}
