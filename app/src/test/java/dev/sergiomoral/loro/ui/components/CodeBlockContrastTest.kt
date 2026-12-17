package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import org.junit.Assert.assertTrue
import org.junit.Test

/** Review ADU-02: the text of a code block must be readable on its (always dark) background, in every theme. */
class CodeBlockContrastTest {
    private fun contrast(a: Color, b: Color): Float {
        val (hi, lo) = listOf(a.luminance(), b.luminance()).sortedDescending()
        return (hi + 0.05f) / (lo + 0.05f)
    }

    @Test
    fun plainCodeTextIsReadable() {
        assertTrue(contrast(CodeHighlighter.plainText, CodeHighlighter.background) >= 7f)
    }

    @Test
    fun everyHighlightColourIsReadable() {
        for ((kind, colour) in CodeHighlighter.palette) {
            assertTrue("$kind", contrast(colour, CodeHighlighter.background) >= 4.5f)
        }
    }
}
