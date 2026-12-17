package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.OwnerNotice
import dev.sergiomoral.loro.data.PendingProposalsInfo
import dev.sergiomoral.loro.data.WsEvent
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** C-54: a proposed orchestrator profile tells the owner like a memory proposal does. */
class OwnerNoticeTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    @Test
    fun theDoneCarriesTheNotices() {
        val ev = json.decodeFromString<WsEvent>(
            """{"type":"done","owner_notices":[{"kind":"orchestrator_profile","title":"Barato","id":"p1"}]}""",
        )
        assertEquals(listOf(OwnerNotice("orchestrator_profile", "Barato", "p1")), ev.ownerNotices)
        assertEquals(emptyList<OwnerNotice>(), json.decodeFromString<WsEvent>("""{"type":"done"}""").ownerNotices)
    }

    @Test
    fun theNoticeSaysWhatWasProposed() {
        assertNull(ownerNoticeText(emptyList()))
        assertEquals(
            "The agent proposes an orchestrator profile: “Barato”",
            ownerNoticeText(listOf(OwnerNotice("orchestrator_profile", "Barato", "p1"))),
        )
        assertEquals("There is something to review: “X”", ownerNoticeText(listOf(OwnerNotice("other", "X"))))
        assertEquals(
            "An executor passed a capability test; mark it «Yes»?: “haiku-1: Ejecutar comandos”",
            ownerNoticeText(listOf(OwnerNotice("capability", "haiku-1: Ejecutar comandos", "haiku-1|run_commands"))),
        )
        assertEquals(
            "2 new proposals for the orchestrator",
            ownerNoticeText(listOf(OwnerNotice("orchestrator_profile", "A"), OwnerNotice("orchestrator_profile", "B"))),
        )
    }

    @Test
    fun capabilitySuggestionsArriveWithTheAptitudeOnes() {
        val advice = json.decodeFromString<dev.sergiomoral.loro.data.AptitudeSuggestions>(
            """{"suggestions":[],"capabilities":[{"executor_id":"haiku-1","project":"/p",""" +
                """"capability":"build_and_test","label":"Compilar y probar","engine":"claude","model":"haiku"}]}""",
        )
        assertEquals("build_and_test", advice.capabilities.single().capability)
        assertEquals("/p", advice.capabilities.single().project)
    }

    @Test
    fun activityHasOneProposalRowPerPlace() {
        assertEquals(0, proposalRows(null))
        assertEquals(1, proposalRows(PendingProposalsInfo(memories = 2, skills = 1, total = 3)))
        assertEquals(1, proposalRows(PendingProposalsInfo(orchestrator = 1, total = 1)))
        assertEquals(2, proposalRows(PendingProposalsInfo(memories = 1, orchestrator = 1, total = 2)))
    }
}
