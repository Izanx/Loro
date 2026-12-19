package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertTrue
import org.junit.Test

/** AND84-11: the answer is cut into blocks again at every token; this keeps that cut cheap for a long answer. */
class MarkdownSplitCostTest {
    @Test
    fun cuttingALongAnswerIsCheap() {
        val text = buildString {
            repeat(120) { i ->
                append("## Parte $i\n\nTexto con **negrita**, `código` y un [enlace](https://example.com/$i).\n\n")
                append("- uno\n  - anidado\n- dos\n\n> cita $i\n\n")
                append("```kotlin\nfun f$i() = $i\n```\n\n| a | b |\n|---|---|\n| $i | x |\n\n")
            }
        }
        repeat(30) { splitMarkdownBlocks(text) }  // warm-up
        val started = System.nanoTime()
        repeat(100) { splitMarkdownBlocks(text) }
        val millis = (System.nanoTime() - started) / 100 / 1_000_000.0
        println("splitMarkdownBlocks: ${text.length} chars, $millis ms per cut")
        assertTrue("a cut took $millis ms", millis < 20.0)
    }
}
