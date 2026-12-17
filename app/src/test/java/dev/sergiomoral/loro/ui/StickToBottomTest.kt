package dev.sergiomoral.loro.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The list stays at the end when the room below changes (pill, queue panel, composer, keyboard), but never drags a reader who went up. */
class StickToBottomTest {
    @Test
    fun followsWhenSomethingIsHiddenBelow() = assertTrue(shouldStickToBottom(following = true, dragging = false, hiddenBelowPx = 140))

    @Test
    fun doesNothingWhenAlreadyAtTheEnd() = assertFalse(shouldStickToBottom(true, false, 0))

    @Test
    fun doesNotMoveAReaderWhoScrolledUp() = assertFalse(shouldStickToBottom(false, false, 140))

    @Test
    fun doesNotFightTheFinger() = assertFalse(shouldStickToBottom(true, true, 140))

    @Test
    fun jumpsToTheLastItemWhenItIsOffScreenButNotForAReaderWhoScrolledUp() {
        assertTrue(shouldStickToBottom(true, false, Int.MAX_VALUE))
        assertFalse(shouldStickToBottom(false, false, Int.MAX_VALUE))
        assertFalse(shouldStickToBottom(true, true, Int.MAX_VALUE))
    }
}
