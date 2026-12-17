package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DictationSessionTest {
    @Test
    fun partialSurvivesARecognizerRestart() {
        val s = DictationSession(4_000, 0)
        s.onPartial("enciende la", 500)
        s.commitPartial()
        s.onPartial("luz del salón", 1_500)
        assertEquals("enciende la luz del salón", s.text)
    }

    @Test
    fun emptyResultKeepsThePartial() {
        val s = DictationSession(4_000, 0)
        s.onPartial("hola", 100)
        s.onResult("", 200)
        s.onPartial("mundo", 300)
        assertEquals("hola mundo", s.text)
    }

    @Test
    fun resultReplacesItsOwnPartial() {
        val s = DictationSession(4_000, 0)
        s.onPartial("abre el proy", 100)
        s.onResult("abre el proyecto", 200)
        assertEquals("abre el proyecto", s.text)
    }

    @Test
    fun constantNoiseCannotHoldTheDictationOpen() {
        val s = DictationSession(4_000, 0)
        s.onSpeechStart(1_000)
        s.onPartial("Vale, eso es todo.", 1_200)
        var now = 1_200L
        while (now < 60_000 && !s.isSilent(now)) {
            s.onLoudSound(now)
            now += 200
        }
        assertTrue("terminó a los $now ms", now <= 12_000)
    }

    @Test
    fun noiseWithoutSpeechEndsAfterTheStartGrace() {
        val s = DictationSession(2_000, 0)
        s.onLoudSound(3_000)
        assertFalse(s.isSilent(7_900))
        assertTrue(s.isSilent(8_000))
    }

    @Test
    fun silenceAfterSpeechUsesTheUserSetting() {
        val s = DictationSession(2_000, 0)
        s.onPartial("vale", 1_000)
        assertFalse(s.isSilent(2_900))
        assertTrue(s.isSilent(3_000))
    }

    @Test
    fun aSentenceLeftOpenWaitsALittleLonger() {
        val session = DictationSession(silenceLimitMs = 1_500, startedAtMs = 0)
        session.onSpeechStart(0)
        session.onPartial("Quiero que mires el archivo y", 0)
        assertEquals(false, session.isSilent(2_000))  // ends on «y»: 1.5 s + 1.5 s
        assertEquals(true, session.isSilent(3_100))
        val closed = DictationSession(silenceLimitMs = 1_500, startedAtMs = 0)
        closed.onSpeechStart(0)
        closed.onPartial("Quiero que mires el archivo.", 0)
        assertEquals(true, closed.isSilent(1_600))
    }
}
