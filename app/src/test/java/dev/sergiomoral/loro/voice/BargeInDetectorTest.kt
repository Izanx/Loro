package dev.sergiomoral.loro.voice

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BargeInDetectorTest {
    private fun BargeInDetector.feed(rms: Double, frames: Int, learning: Boolean = false) =
        (1..frames).map { add(rms, learning) }.last()

    @Test
    fun aShortBurstOverASpeakerIsNotAVoice() {
        val detector = BargeInDetector(framesNeeded = 17)
        detector.feed(300.0, 20, learning = true)
        assertFalse(detector.feed(4_000.0, 16))
        assertTrue(detector.feed(4_000.0, 1))
    }

    @Test
    fun theEchoOfTheStartOfTheAnswerIsLearntNotHeard() {
        val detector = BargeInDetector(framesNeeded = 17)
        // The answer's own voice is loud (3000) in its first moments: while learning it becomes the normal level...
        detector.feed(3_000.0, 60, learning = true)
        // ...so the same loudness afterwards is not a voice, but a clearly louder one is.
        assertFalse(detector.feed(3_000.0, 100))
        assertTrue(detector.feed(9_000.0, 17))
    }

    @Test
    fun brokenBurstsDoNotAddUp() {
        val detector = BargeInDetector(framesNeeded = 5)
        repeat(20) {
            assertFalse(detector.feed(4_000.0, 3))
            assertFalse(detector.feed(100.0, 6))
        }
    }
}
