package dev.sergiomoral.loro.voice

/**
 * C-85: tells, frame by frame (30 ms), when the microphone hears a voice over the noise of the room and over the echo of
 * the answer being said. While [learning] (the start, and the first moments of each answer) the level only teaches
 * what is normal; afterwards a voice is [framesNeeded] loud frames in a row above 2.4 times that level.
 */
internal class BargeInDetector(private val framesNeeded: Int) {
    private var noiseFloor = START_FLOOR
    private var hits = 0

    /** True when a voice was heard; [rms] is the loudness of the frame. */
    fun add(rms: Double, learning: Boolean): Boolean {
        if (learning) {
            noiseFloor = (FAST * noiseFloor + (1 - FAST) * rms).coerceIn(MIN_FLOOR, MAX_FLOOR)
            hits = 0
            return false
        }
        if (rms > maxOf(MIN_THRESHOLD, noiseFloor * ABOVE_NOISE)) {
            hits++
            return hits >= framesNeeded
        }
        hits = (hits - 1).coerceAtLeast(0)
        noiseFloor = (SLOW * noiseFloor + (1 - SLOW) * rms).coerceIn(MIN_FLOOR, MAX_FLOOR)
        return false
    }

    private companion object {
        const val START_FLOOR = 350.0
        const val MIN_FLOOR = 150.0
        const val MAX_FLOOR = 2_200.0
        const val MIN_THRESHOLD = 950.0
        const val ABOVE_NOISE = 2.4
        const val FAST = 0.8
        const val SLOW = 0.94
    }
}
