package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.parseAutomation
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class CrossReviewTest {
    @Test
    fun everyStateHasItsOwnBadgeAndUnknownHasNone() {
        assertEquals(CrossReviewBadgeKind.Passed, crossReviewBadge("passed"))
        assertEquals(CrossReviewBadgeKind.Notes, crossReviewBadge("notes"))
        assertEquals(CrossReviewBadgeKind.Fixed, crossReviewBadge("fixed"))
        assertEquals(CrossReviewBadgeKind.Unresolved, crossReviewBadge("unresolved"))
        assertEquals(CrossReviewBadgeKind.NotReviewed, crossReviewBadge("not_reviewed"))
        assertNull(crossReviewBadge(""))
        assertNull(crossReviewBadge("something new"))
        assertEquals(5, CrossReviewBadgeKind.entries.map { it.text }.toSet().size)  // never told apart by colour only
    }

    @Test
    fun theRefusalOfTheServerIsWhatTheOwnerReads() {
        assertEquals("The project is busy.", refusalDetail("HTTP 409: {\"detail\":\"The project is busy.\"}"))
        assertNull(refusalDetail("timeout"))
        assertNull(refusalDetail("HTTP 500: <html>"))
        assertNull(refusalDetail(null))
    }

    @Test
    fun theSwitchAndItsHint() {
        assertNull(parseAutomation("""{"automation":{"case_bank":true}}""")?.crossReview)
        val on = parseAutomation("""{"automation":{"case_bank":true,"cross_review":true},"automation_status":{"cross_review_needs_final_review":true}}""")
        assertEquals(true, on?.crossReview)
        assertTrue(on?.crossReviewNeedsFinalReview == true)
        assertFalse(parseAutomation("""{"automation":{"case_bank":true,"cross_review":false}}""")?.crossReviewNeedsFinalReview ?: true)
    }
}
