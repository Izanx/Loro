package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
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

    private fun user(text: String, at: Long) = ChatMessage(id = "u$at", role = MessageRole.USER, text = text, createdMs = at)
    private fun said(text: String, streaming: Boolean = false) =
        ChatMessage(id = text, role = MessageRole.ASSISTANT, text = text, isStreaming = streaming, createdMs = 0L)

    @Test
    fun partialAnswerOfTheRunningTurnLeavesForTheLiveBubble() {
        val started = 1_000_000L
        val history = listOf(user("sigue", 1_000L), said("antes"), user("sigue", started + 500), said("Leo"), said("Paso lint"))
        val kept = withoutHistoryCopyOfRunningTurn(history, "sigue", started)
        assertEquals(listOf("sigue", "antes", "sigue"), kept.map { it.text })
    }

    @Test
    fun sameWordsFromAnEarlierTurnKeepTheirAnswer() {
        val history = listOf(user("sigue", 1_000L), said("antes"))
        assertEquals(history, withoutHistoryCopyOfRunningTurn(history, "sigue", 1_000_000L))
    }

    @Test
    fun anAnswerFinishedBeforeTheTurnBeganIsKeptEvenIfThePromptHasNoDate() {
        val started = 1_000_000L
        val earlier = ChatMessage(id = "a", role = MessageRole.ASSISTANT, text = "antes", createdMs = 900_000L)
        val history = listOf(user("sigue", 0L), earlier)
        assertEquals(history, withoutHistoryCopyOfRunningTurn(history, "sigue", started))
    }

    @Test
    fun aBubbleAlreadyLiveIsLeftAlone() {
        val history = listOf(user("sigue", 1_000L), said("Leo", streaming = true))
        assertEquals(history, withoutHistoryCopyOfRunningTurn(history, "sigue", 1_000L))
    }
}
