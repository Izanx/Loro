package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.OrchestratorStatus.Phase
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.OrchestrationMessageMeta
import dev.sergiomoral.loro.data.TeamRow
import dev.sergiomoral.loro.data.WsEvent
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.assertNull
import org.junit.Test

class OrchestratorStatusTest {
    private fun OrchestratorStatus.on(type: String, task: String = "", background: Int = 0, agentRole: String = "") =
        after(type, task, "agy", background, agentRole, 5)

    @Test
    fun followsTheTurnFromThePrincipalToItsExecutorsAndBack() {
        val working = OrchestratorStatus().on("orchestration").on("delegation", "a").on("delegation", "b")
        assertEquals(Phase.EXECUTORS to 2, working.phase to working.executors.size)
        assertEquals(Phase.EXECUTORS, working.on("report", "a").phase)
        val reviewing = working.on("report", "a").on("report", "b")
        assertEquals(Phase.REVIEWING, reviewing.phase)
        assertEquals(Phase.REVIEWING, reviewing.on("error", agentRole = "executor").phase)
        assertEquals(Phase.IDLE, reviewing.on("done").phase)
        assertEquals(Phase.BACKGROUND, reviewing.on("done", background = 1).phase)
    }

    @Test
    fun thePrincipalsOwnFailureOrStopEndsTheTurn() {
        val working = OrchestratorStatus().on("orchestration")
        assertEquals(Phase.IDLE, working.on("error", agentRole = "principal").phase)  // e.g. out of quota
        assertEquals(Phase.IDLE, working.on("cancelled", agentRole = "principal").phase)
        assertEquals(Phase.PRINCIPAL, working.on("status", agentRole = "principal").phase)
    }

    @Test
    fun eachTaskStatusGetsItsToneAndOldReportsNone() {
        assertEquals("Task done" to TaskTone.DONE, taskStatusLook("done"))
        assertEquals("Task done with problems" to TaskTone.PROBLEMS, taskStatusLook("done_with_problems"))
        assertEquals("Task not done" to TaskTone.NOT_DONE, taskStatusLook("not_done"))
        assertEquals("Status not reported" to TaskTone.UNKNOWN, taskStatusLook(""))
        assertNull(taskStatusLook(null))
    }

    @Test
    fun theStatusArrivesFromTheServerOrIsMissingInOldReports() {
        val json = Json { ignoreUnknownKeys = true }
        assertEquals("not_done", json.decodeFromString<OrchestrationMessageMeta>("""{"failed":true,"status":"not_done"}""").status)
        assertNull(json.decodeFromString<OrchestrationMessageMeta>("""{"failed":false}""").status)
        assertEquals("done_with_problems", json.decodeFromString<OrchestrationEvent>("""{"type":"report","status":"done_with_problems"}""").status)
    }

    @Test
    fun aTeamRowSaysWhoWhatHowLongAndWhatNow() {
        val start = parseIsoMs("2026-12-10T10:00:00+00:00")
        val now = start + 4 * 60_000 + 5_000
        val row = TeamRow(delegationId = "d1", executorId = "codex-1", engine = "codex", title = "Fix login",
            startedAt = "2026-12-10T10:00:00+00:00", step = "Running")
        val name = { id: String -> if (id == "codex") "Codex" else id }
        assertEquals("codex-1 · Fix login · In progress · 4 min · Running", teamRowText(row, now, "Waits", name))
        assertEquals("codex-1 · Fix login · In progress · 4 min · tests half way", teamRowText(row.copy(progress = "tests half way"), now, "Waits", name))
        assertEquals("codex-1 · Fix login · In progress · 4 min · Waits", teamRowText(row.copy(waiting = true, progress = "x"), now, "Waits", name))
        assertEquals("Codex · Fix login · In progress · 4 min · Running", teamRowText(row.copy(executorId = ""), now, "Waits", name))
        assertEquals("codex-1 · Fix login · In progress · 1 h 9 min",
            teamRowText(row.copy(startedAt = "2026-12-10T08:55:00+00:00", step = ""), now, "Waits", name))
    }

    @Test
    fun aFoldedRowKeepsTheShortLineAndLeavesTheCommandOut() {
        val start = parseIsoMs("2026-12-10T10:00:00+00:00")
        val now = start + 4 * 60_000
        val row = TeamRow(delegationId = "d1", executorId = "codex-1", engine = "codex", title = "C-91 Fix login",
            startedAt = "2026-12-10T10:00:00+00:00", step = "Running cd /tmp", progress = "long note")
        val name = { id: String -> id }
        assertEquals("codex-1 · C-91 Fix login" to "In progress · 4 min",
            teamRowParts(row, now, "Waits", name, withProgress = false))
        assertEquals("codex-1 · C-91 Fix login" to "In progress · 4 min · Waits",
            teamRowParts(row.copy(waiting = true), now, "Waits", name, withProgress = false))
        assertEquals("Fix login" to "Waits for: a, b",
            teamRowParts(TeamRow(delegationId = "d2", title = "Fix login", pending = true, after = listOf("a", "b")), now, "Waits", name))
    }

    @Test
    fun aTaskWithoutSignsPastTheThresholdSaysSo() {
        val start = parseIsoMs("2026-12-10T10:00:00+00:00")
        val now = start + 4 * 60_000 + 5_000
        val row = TeamRow(delegationId = "d1", executorId = "codex-1", title = "Fix login", step = "Running",
            startedAt = "2026-12-10T10:00:00+00:00", lastSignalAt = "2026-12-10T10:01:00+00:00", stallSeconds = 120)
        val name = { id: String -> id }
        assertEquals(3L, teamQuietMinutes(row, now))
        assertEquals("codex-1 · Fix login · In progress · 4 min · Quiet 3", teamRowText(row, now, "Waits", name) { "Quiet $it" })
        assertEquals(-1L, teamQuietMinutes(row.copy(stallSeconds = 300), now))  // not yet
        assertEquals(-1L, teamQuietMinutes(row.copy(waiting = true), now))  // it waits for the user, not quiet
        assertEquals(-1L, teamQuietMinutes(row.copy(stallSeconds = 0), now))  // an older server sends no threshold
    }

    @Test
    fun aNewPermissionReopensTheFoldEvenWithTheSameCount() {
        val hidden = setOf("first", "second")
        assertTrue(hasUnhiddenTeamPermission(setOf("second", "third"), hidden))
    }

    @Test
    fun removingAHiddenPermissionKeepsTheFoldClosed() {
        val hidden = setOf("first", "second")
        assertFalse(hasUnhiddenTeamPermission(setOf("second"), hidden))
        assertFalse(hasUnhiddenTeamPermission(emptySet(), hidden))
    }

    @Test
    fun theTeamEventArrivesWithItsRows() {
        val json = Json { ignoreUnknownKeys = true }
        val ev = json.decodeFromString<WsEvent>(
            """{"type":"team","orchestration_id":"o1","team":[{"delegation_id":"d1","executor_id":"codex-1","title":"Fix login","waiting":true}]}""")
        assertEquals("o1", ev.orchestrationId)
        assertEquals(listOf("d1" to true), ev.team.map { it.delegationId to it.waiting })
    }

    @Test
    fun anOrchestrationListsItsTasksAsChildren() {
        val json = Json { ignoreUnknownKeys = true }
        val list = json.decodeFromString<dev.sergiomoral.loro.data.OrchestrationList>(
            """{"orchestrations":[{"id":"o1","title":"Login","running":true,"children":[""" +
                """{"delegation_id":"d2","engine":"codex","title":"Run tests","started_at":"2026-12-10T10:00:00+00:00","ended_at":null,"state":"waiting"},""" +
                """{"delegation_id":"d1","engine":"codex","title":"Fix login","started_at":"2026-12-10T09:00:00+00:00","ended_at":"2026-12-10T09:04:00+00:00","state":"done_with_problems"}]}]}""")
        val children = list.orchestrations.single().children
        assertEquals(listOf("d2" to true, "d1" to false), children.map { it.delegationId to it.live })
        assertEquals("done_with_problems", children[1].state)
    }

    @Test
    fun twoTasksOfTheSameExecutorInTheSameRoundDoNotOverwriteEachOther() {
        val a = executorStepKey("d1", "codex-1", 1, 0, 0)
        val b = executorStepKey("d2", "codex-1", 1, 0, 0)
        assert(a != b)
        assertEquals(a, executorStepKey("d1", "codex-1", 1, 0, 0))  // the same task and step update their own row
        assert(executorStepKey("d1", "codex-1", 1, 0, 1) != a)
    }

    @Test
    fun twoAttemptsOfTheSameTaskDoNotOverwriteEachOther() {
        assert(executorStepKey("d1", "codex-1", 1, 0, 2) != executorStepKey("d1", "claude-1", 1, 1, 2))
    }

    @Test
    fun delegationIdsWithTheSameHashDoNotCollide() {
        // "Aa" and "BB" have the same hashCode: the key is not truncated.
        assertEquals("Aa".hashCode(), "BB".hashCode())
        assert(executorStepKey("Aa", "x", 0, 0, 0) != executorStepKey("BB", "x", 0, 0, 0))
    }

    @Test
    fun anOldEventWithoutDelegationIdKeepsTheExecutorAndRoundKey() {
        val old = executorStepKey("", "codex-1", 2, 0, 3)
        assertEquals(old, executorStepKey("", "codex-1", 2, 0, 3))
        assert(old != executorStepKey("", "codex-1", 3, 0, 3))
        val json = Json { ignoreUnknownKeys = true }
        val ev = json.decodeFromString<OrchestrationEvent>("""{"type":"status","executor_id":"codex-1","round":2,"step_index":3}""")
        assertEquals("", ev.delegationId)
        assertEquals(0, ev.attempt)
        assertEquals(old, executorStepKey(ev.delegationId, ev.executorId, ev.round, ev.attempt, ev.stepIndex ?: 0))
    }

    @Test
    fun twoRowsOfTheSameExecutorStayApartByDelegationId() {
        val json = Json { ignoreUnknownKeys = true }
        val ev = json.decodeFromString<WsEvent>(
            """{"type":"team","team":[{"delegation_id":"d1","executor_id":"codex-1","title":"A"},{"delegation_id":"d2","executor_id":"codex-1","title":"B"}]}""")
        assertEquals(listOf("d1" to "A", "d2" to "B"), ev.team.map { it.delegationId to it.title })
        assertEquals(1, ev.team.map { it.executorId }.toSet().size)
    }
}
