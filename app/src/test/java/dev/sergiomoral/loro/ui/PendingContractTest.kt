package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

/** REV10-M1: the approved contract goes only with a message of its own project and chat. */
class PendingContractTest {
    private val found = PendingContract("K1", "/projA", "c1")

    @Test
    fun goesWithAMessageOfTheSameProjectAndChat() {
        assertEquals("K1", contractIdFor(found, "/projA", "c1"))
    }

    @Test
    fun neverFollowsAnotherProjectOrChat() {
        assertEquals("", contractIdFor(found, "/projB", "c1"))
        assertEquals("", contractIdFor(found, "/projA", "c2"))
        assertEquals("", contractIdFor(null, "/projA", "c1"))
    }

    @Test
    fun aContractApprovedBeforeTheChatHadAnIdGoesWithItsFirstMessage() {
        assertEquals("K2", contractIdFor(PendingContract("K2", "/projA", ""), "/projA", null))
    }
}
