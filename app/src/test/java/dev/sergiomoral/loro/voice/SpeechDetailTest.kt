package dev.sergiomoral.loro.voice

import dev.sergiomoral.loro.data.SpeechDetail
import dev.sergiomoral.loro.data.SpeechKind
import dev.sergiomoral.loro.data.speaks
import org.junit.Assert.assertEquals
import org.junit.Test

class SpeechDetailTest {
    private fun heard(detail: SpeechDetail) = SpeechKind.entries.filter { detail.speaks(it) }.toSet()

    @Test
    fun eachDetailSaysLessThanThePreviousOne() {
        assertEquals(
            setOf(SpeechKind.Progress, SpeechKind.LiveAnswer, SpeechKind.Extra, SpeechKind.Alert),
            heard(SpeechDetail.All)
        )
        assertEquals(setOf(SpeechKind.FinalAnswer, SpeechKind.Extra, SpeechKind.Alert), heard(SpeechDetail.Summary))
        assertEquals(setOf(SpeechKind.Alert), heard(SpeechDetail.Alerts))
    }
}
