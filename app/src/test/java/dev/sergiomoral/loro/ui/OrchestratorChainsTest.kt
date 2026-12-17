package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.LiveTask
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.OrchestrationMessage
import dev.sergiomoral.loro.data.OrchestrationPlanItem
import dev.sergiomoral.loro.data.TeamRow
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 74: tasks that wait for others of their turn say «Waits for: …» in the chat, the team rows and Live. */
class OrchestratorChainsTest {
    private val json = Json { ignoreUnknownKeys = true }
    private var next = 0
    private val lines = OrchestratorEventLines { next++ }

    @After
    fun reset() = AppLanguage.choose("es")

    @Test
    fun theWaitingTaskAndTheOneThatStartsSayWhatTheyWaitFor() {
        AppLanguage.choose("en")
        val waiting = lines.waiting("Run the tests\nall of them", listOf("Change the API", "Fix the UI"))
        assertEquals("Waits for: Change the API, Fix the UI · Run the tests", waiting.title)
        assertEquals("orch_waiting", waiting.toolName)
        assertEquals("", waiting.delegationId)  // nothing to open until it starts
        val started = lines.delegation("Codex", "Run the tests", "", "d2", listOf("Change the API"))
        assertEquals("Delegated to Codex · Run the tests · Waits for: Change the API", started.title)
        assertEquals("Delegated to Codex · Change the API", lines.delegation("Codex", "Change the API", "", "d1").title)
    }

    @Test
    fun itIsSaidInSpanishToo() {
        AppLanguage.choose("es")
        assertEquals("Espera a: Cambia la API", waitsFor(listOf("Cambia la API")))
        assertEquals("", waitsFor(emptyList()))
    }

    @Test
    fun aWaitingRowHasNoExecutorClockNorSilence() {
        val row = TeamRow(delegationId = "d2", title = "Run the tests", startedAt = "2026-12-10T10:00:00+00:00",
            lastSignalAt = "2026-01-01T00:00:00+00:00", stallSeconds = 1, pending = true, after = listOf("Change the API"))
        val now = parseIsoMs("2026-12-10T11:00:00+00:00")
        assertEquals(-1L, teamQuietMinutes(row, now))
        assertEquals("Run the tests · Waits for: Change the API", teamRowText(row, now, "Waits", { it }))
    }

    @Test
    fun theNewFieldsArriveFromTheServer() {
        val ev = json.decodeFromString<OrchestrationEvent>(
            """{"type":"delegation_waiting","delegation_id":"d2","instruction":"Tests","after":["api"],"after_titles":["API"]}""")
        assertEquals(listOf("API"), ev.afterTitles)
        val saved = json.decodeFromString<OrchestrationMessage>(
            """{"role":"waiting","text":"Tests","meta":{"delegation_id":"d2","after_titles":["API"]}}""")
        assertEquals(listOf("API"), saved.meta.afterTitles)
        val row = json.decodeFromString<TeamRow>("""{"delegation_id":"d2","pending":true,"after":["API"]}""")
        assertTrue(row.pending)
        val task = json.decodeFromString<LiveTask>("""{"id":"d2","state":"queued","after":["API"]}""")
        assertEquals(listOf("API"), task.after)
        assertEquals(listOf(1), json.decodeFromString<OrchestrationPlanItem>("""{"n":2,"after":[1]}""").after)
        assertNull(json.decodeFromString<OrchestrationPlanItem>("""{"n":1}""").after)  // a plan from before 74
    }
}
