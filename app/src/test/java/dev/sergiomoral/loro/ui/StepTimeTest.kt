package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class StepTimeTest {
    @Test
    fun elapsedUsesSecondsMinutesAndHours() {
        assertEquals("45s", formatElapsed(45))
        assertEquals("3m 12s", formatElapsed(192))
        assertEquals("1h 5m", formatElapsed(3900))
        assertEquals("0s", formatElapsed(-4))
    }

    @Test
    fun stepClockIsEmptyWithoutStartAndAddsDurationFromOneSecond() {
        assertNull(stepClock(0, 0))
        val quick = stepClock(1_000_000, 1_000_400)!!
        assertTrue(!quick.contains("·"))
        assertTrue(stepClock(1_000_000, 1_003_000)!!.endsWith("· 3s"))
    }
}
