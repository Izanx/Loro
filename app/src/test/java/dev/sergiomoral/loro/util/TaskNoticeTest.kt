package dev.sergiomoral.loro.util

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TaskNoticeTest {

    @Test
    fun two_finished_turns_are_two_notices_and_a_decision_stays_one() {
        val first = NotificationHelper.noticeTag(decision = false, conversationId = "a")
        val second = NotificationHelper.noticeTag(decision = false, conversationId = "b")
        assertTrue(first != second)
        assertEquals(first, NotificationHelper.noticeTag(decision = false, conversationId = "a"))
        assertNull(NotificationHelper.noticeTag(decision = true, conversationId = "a"))
        assertNull(NotificationHelper.noticeTag(decision = false, conversationId = null))
    }

    @Test
    fun a_permission_or_a_question_is_announced_by_its_kind() {
        assertEquals("Loro necesita aprobación", pendingNotice("permission")?.first)
        assertEquals("Loro tiene una pregunta", pendingNotice("question")?.first)
    }

    @Test
    fun the_older_status_text_still_counts_as_a_permission() {
        assertEquals("Loro necesita aprobación", pendingNotice("permission")?.first)
    }

    @Test
    fun nothing_pending_means_no_notice() {
        assertNull(pendingNotice("none"))
    }

    @Test
    fun onlyNoticesAboutWhatIsOnScreenAreRemoved() {
        assertTrue(isSeen("a", "a"))
        assertTrue(isSeen("", "a"))
        assertFalse(isSeen("b", "a"))
        assertFalse(isSeen("b", null))
    }

    @Test
    fun delegationsStillWorkingMeanTheTaskHasNotFinished() {
        assertTrue(stillWorkingInBackground(listOf("c1"), "c1"))
        assertFalse(stillWorkingInBackground(listOf("c2"), "c1"))
        assertTrue(stillWorkingInBackground(listOf("c2"), ""))
        assertFalse(stillWorkingInBackground(emptyList(), ""))
    }
}
