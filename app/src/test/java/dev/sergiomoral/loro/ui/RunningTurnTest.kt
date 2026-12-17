package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RunningTurnTest {
    @Test
    fun transcriptThatAlreadyHasTheRunningTurnIsTrimmed() {
        val history = listOf("primera", null, "arregla el  menú\nlateral", null, null)
        // The prompt itself stays, with its attached images; only the partial answer is dropped.
        assertEquals(3, messagesBeforeRunningTurn(history, "arregla el menú lateral"))
    }

    @Test
    fun promptComparisonIgnoresSpacingAndRejectsEmpties() {
        assertTrue(isSamePrompt("mira  eso\n", "mira eso"))
        assertFalse(isSamePrompt("", "mira eso"))
        assertFalse(isSamePrompt("otra cosa", "mira eso"))
    }

    @Test
    fun olderHistoryIsKeptWhole() {
        assertEquals(2, messagesBeforeRunningTurn(listOf("primera", null), "una pregunta nueva"))
    }

    @Test
    fun emptyPromptOrHistoryKeepsEverything() {
        assertEquals(2, messagesBeforeRunningTurn(listOf("a", null), ""))
        assertEquals(0, messagesBeforeRunningTurn(emptyList(), "hola"))
    }
}
