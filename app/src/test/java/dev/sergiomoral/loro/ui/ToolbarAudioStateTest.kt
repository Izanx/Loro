package dev.sergiomoral.loro.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ToolbarAudioStateTest {

    @Test
    fun dictatedTurnWithAutoSpeakShowsActiveAndBusyRedWhileStreamingOrSpeaking() {
        val preSend = resolveToolbarAudioState(
            autoReadTts = false,
            autoSpeakOnVoice = true,
            isVoiceTurnActive = true,
            isStreaming = false,
            isSpeaking = false
        )
        assertTrue(preSend.isActive)
        assertFalse(preSend.isBusy)
        assertTrue(preSend.shouldSilenceOnTap)

        val streaming = resolveToolbarAudioState(
            autoReadTts = false,
            autoSpeakOnVoice = true,
            isVoiceTurnActive = true,
            isStreaming = true,
            isSpeaking = false
        )
        assertTrue(streaming.isActive)
        assertTrue(streaming.isBusy)
        assertTrue(streaming.shouldSilenceOnTap)

        val speakingAfterDone = resolveToolbarAudioState(
            autoReadTts = false,
            autoSpeakOnVoice = true,
            isVoiceTurnActive = false,
            isStreaming = false,
            isSpeaking = true
        )
        assertTrue(speakingAfterDone.isActive)
        assertTrue(speakingAfterDone.isBusy)
        assertTrue(speakingAfterDone.shouldSilenceOnTap)

        val finished = resolveToolbarAudioState(
            autoReadTts = false,
            autoSpeakOnVoice = true,
            isVoiceTurnActive = false,
            isStreaming = false,
            isSpeaking = false
        )
        assertFalse(finished.isActive)
        assertFalse(finished.isBusy)
        assertFalse(finished.shouldSilenceOnTap)
    }

    @Test
    fun dictatedTurnWithoutAutoSpeakStaysInactiveWhenIdle() {
        val state = resolveToolbarAudioState(
            autoReadTts = false,
            autoSpeakOnVoice = false,
            isVoiceTurnActive = true,
            isStreaming = true,
            isSpeaking = false
        )
        assertFalse(state.isActive)
        assertFalse(state.isBusy)
        assertFalse(state.shouldSilenceOnTap)
    }

    @Test
    fun autoReadTtsIsActiveAlwaysAndBusyOnlyWhileStreamingOrSpeaking() {
        val idle = resolveToolbarAudioState(
            autoReadTts = true,
            autoSpeakOnVoice = true,
            isVoiceTurnActive = false,
            isStreaming = false,
            isSpeaking = false
        )
        assertTrue(idle.isActive)
        assertFalse(idle.isBusy)
        assertFalse(idle.shouldSilenceOnTap)

        val streaming = resolveToolbarAudioState(
            autoReadTts = true,
            autoSpeakOnVoice = true,
            isVoiceTurnActive = false,
            isStreaming = true,
            isSpeaking = false
        )
        assertTrue(streaming.isActive)
        assertTrue(streaming.isBusy)
    }

    @Test
    fun manualPlayOnMessageShowsBusyAndAllowsSilencing() {
        val playing = resolveToolbarAudioState(
            autoReadTts = false,
            autoSpeakOnVoice = false,
            isVoiceTurnActive = false,
            isStreaming = false,
            isSpeaking = true
        )
        assertTrue(playing.isActive)
        assertTrue(playing.isBusy)
        assertTrue(playing.shouldSilenceOnTap)
    }
}
