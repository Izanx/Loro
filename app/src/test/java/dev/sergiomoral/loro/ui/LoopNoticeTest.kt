package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LoopNotice
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class LoopNoticeTest {
    private val notice = LoopNotice("make test", 3)

    @Test
    fun sentenceNamesTheCommandAndTheCount() {
        assertEquals("The command `make test` has failed 3 times the same way.", loopSentence(notice))
    }

    @Test
    fun cardStatesFollowTheAnswer() {
        assertEquals(LoopCardMode.Asking, loopCardMode(notice, null, editing = false, streaming = true))
        assertEquals(LoopCardMode.Editing, loopCardMode(notice, null, editing = true, streaming = true))
        assertEquals(LoopCardMode.Sent, loopCardMode(notice, "Sent to the agent", editing = true, streaming = true))
    }

    @Test
    fun noCardWithoutNoticeOrWhenTheTurnEnds() {
        assertNull(loopCardMode(null, null, editing = false, streaming = true))
        assertNull(loopCardMode(notice, null, editing = false, streaming = false))
    }

    @Test
    fun sentTextDependsOnDelivery() {
        assertEquals("Sent to the agent", loopSentText("live"))
        assertEquals("The turn was restarted with your note", loopSentText("restarted"))
    }

    @Test
    fun eventWithoutCommandMakesNoNotice() {
        assertNull(loopNoticeOf(null, 2))
        assertNull(loopNoticeOf("  ", 2))
        assertEquals(LoopNotice("ls", 0), loopNoticeOf("ls", null))
    }

    @Test
    fun snapshotKeepsAnsweredCardAndClearsOtherwise() {
        assertEquals(notice, loopNoticeFromSnapshot(notice, null, null))
        assertEquals(notice, loopNoticeFromSnapshot(null, notice, "Sent to the agent"))
        assertNull(loopNoticeFromSnapshot(null, notice, null))
    }

    @Test
    fun attemptsStayBetweenTwoAndTen() {
        assertEquals(2, loopAttemptsStep(2, -1))
        assertEquals(10, loopAttemptsStep(10, 1))
        assertEquals(5, loopAttemptsStep(4, 1))
    }

    @Test
    fun theCommandIsCutOutAsCode() {
        assertEquals(
            listOf("La orden " to false, "make test" to true, " ha fallado 3 veces." to false),
            splitCode("La orden `make test` ha fallado 3 veces."),
        )
        assertEquals(listOf("sin marcas" to false), splitCode("sin marcas"))
        assertEquals(listOf("una ` suelta" to false), splitCode("una ` suelta"))
    }

    @Test
    fun `the number controls stay in range and the hours go round`() {
        assertEquals(1, automationStep(1, -1, 1, 1..100))
        assertEquals(100, automationStep(98, 1, 5, 1..100))
        assertEquals(200, automationStep(150, 1, 50, 10..5000))
        assertEquals(0, automationStep(23, 1, 1, 0..23, wrap = true))
        assertEquals(23, automationStep(0, -1, 1, 0..23, wrap = true))
    }
}
