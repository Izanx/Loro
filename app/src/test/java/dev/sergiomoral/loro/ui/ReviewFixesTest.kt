package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class ReviewFixesTest {
    @Test
    fun replayedTextIsNotSpokenAgain() {
        assertEquals("" to 6, unheardPart("hola", 10))
        assertEquals(" más" to 0, unheardPart("mundo más", 5))
        assertEquals("nuevo" to 0, unheardPart("nuevo", 0))
    }
}
