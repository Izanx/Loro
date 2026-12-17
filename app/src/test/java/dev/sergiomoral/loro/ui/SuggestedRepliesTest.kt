package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatTurnOutcome
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SuggestedRepliesTest {
    @Test fun `a turn that edited files suggests running the tests`() {
        assertEquals("Run the tests", suggestedReplies("Done.", 2, ChatTurnOutcome.DONE).first())
    }

    @Test fun `a long answer suggests a summary and a short one nothing`() {
        assertEquals(1, suggestedReplies("x".repeat(2000), 0, null).size)
        assertTrue(suggestedReplies("ok", 0, ChatTurnOutcome.DONE).isEmpty())
    }

    @Test fun `a failed or stopped turn suggests nothing`() {
        assertTrue(suggestedReplies("x".repeat(2000), 3, ChatTurnOutcome.ERROR).isEmpty())
        assertTrue(suggestedReplies("x".repeat(2000), 3, ChatTurnOutcome.CANCELLED).isEmpty())
    }
}
