package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class MacRecordingTest {
    private fun SpeechEndDetector.feed(level: Double, blocks: Int) = (1..blocks).map { add(level, 100) }.last()

    @Test
    fun aPauseAfterSpeakingEndsTheDictation() {
        val detector = SpeechEndDetector(silenceMs = 1_000, startGraceMs = 5_000)
        assertEquals(SpeechEndDetector.State.Listening, detector.feed(100.0, 10))
        assertEquals(SpeechEndDetector.State.Listening, detector.feed(4_000.0, 20))
        assertEquals(SpeechEndDetector.State.Listening, detector.feed(100.0, 9))
        assertEquals(SpeechEndDetector.State.Ended, detector.feed(100.0, 1))
    }

    @Test
    fun softWordsInTheMiddleDoNotCutTheSentence() {
        val detector = SpeechEndDetector(silenceMs = 1_000, startGraceMs = 5_000)
        detector.feed(4_000.0, 10)
        // A quiet stretch (the speaker lowers the voice) that is still above the room noise: it is not a pause.
        assertEquals(SpeechEndDetector.State.Listening, detector.feed(450.0, 30))
        assertEquals(SpeechEndDetector.State.Listening, detector.feed(100.0, 9))
        assertEquals(SpeechEndDetector.State.Ended, detector.feed(100.0, 1))
    }

    @Test
    fun softWordsDoNotRaiseTheNoiseLevelAndLoseTheNormalVoiceAfterwards() {
        val detector = SpeechEndDetector(silenceMs = 1_000, startGraceMs = 5_000)
        detector.feed(4_000.0, 10)
        detector.feed(250.0, 8) // below the soft limit: counted as quiet, but must not drag the floor up
        detector.feed(800.0, 5) // ordinary speech again
        assertEquals(SpeechEndDetector.State.Listening, detector.feed(100.0, 9))
        assertEquals(SpeechEndDetector.State.Ended, detector.feed(100.0, 1))
    }

    @Test
    fun silenceFromTheStartMeansNothingWasSaid() {
        val detector = SpeechEndDetector(silenceMs = 1_000, startGraceMs = 3_000)
        assertEquals(SpeechEndDetector.State.NothingHeard, detector.feed(300.0, 30))
    }

    @Test
    fun theWavHeaderMatchesTheAudio() {
        val wav = wavOf(ByteArray(320))
        assertEquals(364, wav.size)
        assertEquals("RIFF", String(wav, 0, 4))
        assertEquals("data", String(wav, 36, 4))
    }

    @Test
    fun theWaitForTheEndIsNotSentToTheMac() {
        // 16 kHz, 16 bit: 32 bytes per millisecond. 5 s recorded, the last 1.5 s of them quiet: keep 0.4 s of it.
        val pcm = ByteArray(5_000 * 32)
        assertEquals((5_000 - 1_100) * 32, withoutLongSilence(pcm, 1_500).size)
        // Less silence than the margin, or none: untouched.
        assertEquals(pcm.size, withoutLongSilence(pcm, 300).size)
        assertEquals(pcm.size, withoutLongSilence(pcm, 0).size)
    }
}
