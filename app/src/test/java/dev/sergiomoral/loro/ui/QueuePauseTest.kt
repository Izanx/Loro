package dev.sergiomoral.loro.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class QueuePauseTest {

    @Test
    fun idleConnectedQueueFlows() {
        assertTrue(canFlushQueuedPrompt(paused = false, isStreaming = false, isSwitchingEngine = false, isSpeaking = false, isConnected = true))
    }

    @Test
    fun pausedQueueNeverFiresByItself() {
        assertFalse(canFlushQueuedPrompt(paused = true, isStreaming = false, isSwitchingEngine = false, isSpeaking = false, isConnected = true))
    }

    @Test
    fun busyOrDisconnectedQueueWaits() {
        assertFalse(canFlushQueuedPrompt(paused = false, isStreaming = true, isSwitchingEngine = false, isSpeaking = false, isConnected = true))
        assertFalse(canFlushQueuedPrompt(paused = false, isStreaming = false, isSwitchingEngine = true, isSpeaking = false, isConnected = true))
        assertFalse(canFlushQueuedPrompt(paused = false, isStreaming = false, isSwitchingEngine = false, isSpeaking = true, isConnected = true))
        assertFalse(canFlushQueuedPrompt(paused = false, isStreaming = false, isSwitchingEngine = false, isSpeaking = false, isConnected = false))
    }

    @Test
    fun nothingGoesAheadOfTheMessageSentNow() {
        assertFalse(canFlushQueuedPrompt(paused = false, isStreaming = false, isSwitchingEngine = false, isSpeaking = false, isConnected = true, chosenFirst = true))
    }
}
