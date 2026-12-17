package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class SplitQuoteTest {
    @Test
    fun quotedLinesAreSeparatedFromTheReply() {
        val (quote, own) = splitQuote("> Primera línea\n>\n> - Segunda\n\nsi")
        assertEquals("Primera línea\n- Segunda", quote)
        assertEquals("si", own)
    }

    @Test
    fun aMessageWithoutQuoteStaysWhole() {
        assertEquals("" to "hola > mundo", splitQuote("hola > mundo"))
    }
}

class QuotedPromptTest {
    @Test
    fun theQuoteGoesBeforeTheTextOnItsOwnLines() {
        assertEquals("> uno\n>\n> dos\n\nsi", quotedPrompt("uno\n\ndos", "si"))
    }
}
