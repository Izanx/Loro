package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.AppLanguage
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** CAP-11: the orchestrator's events are short lines that keep the full text and the task to open. */
class OrchestratorEventsTest {
    private var next = 0
    private val lines = OrchestratorEventLines { next++ }

    @After
    fun reset() = AppLanguage.choose("es")

    @Test
    fun delegationIsOneLineWithTheFirstLineOfTheTask() {
        AppLanguage.choose("en")
        val line = lines.delegation("Codex", "## Fix the login\nThen run the tests.", "web area", "d1")
        assertEquals("Delegated to Codex · Fix the login", line.title)
        assertEquals(EVENT_KIND, line.kind)
        assertEquals("d1", line.delegationId)
        assertEquals("web area\n\n## Fix the login\nThen run the tests.", line.rawDetail)
    }

    @Test
    fun aLongTaskIsCutWithAnEllipsis() {
        val task = "x".repeat(200)
        assertEquals(80, shortTask(task).length)
        assertTrue(shortTask(task).endsWith("…"))
    }

    @Test
    fun reportSaysHowItEndedThenAppliedAndLinked() {
        AppLanguage.choose("en")
        val out = lines.report(ReportFacts(name = "Codex", text = "All good", delegationId = "d1", note = "gpt-5",
            files = listOf("a.kt", "b.kt"), status = "done_with_problems", applied = true, commits = 2))
        assertEquals(listOf("Codex finished · done with problems", "Applied the changes of Codex · 2 file(s)",
            "Linked 2 commit(s) of Codex"), out.map { it.title })
        assertEquals("warning", out[0].tone)
        assertEquals("All good", out[0].rawDetail)
        assertTrue(out[0].paths.isEmpty())
        assertEquals(listOf("a.kt", "b.kt"), out[1].paths)
        assertTrue(out.all { it.delegationId == "d1" })
    }

    @Test
    fun reportWithoutApplyingKeepsItsFilesAndSaysItInSpanish() {
        AppLanguage.choose("es")
        val out = lines.report(ReportFacts(name = "Codex", text = "Hecho", files = listOf("a.kt"), status = "done"))
        assertEquals(1, out.size)
        assertEquals("Codex acabó · hecho", out[0].title)
        assertEquals(listOf("a.kt"), out[0].paths)
    }

    @Test
    fun failedAndSkippedReports() {
        AppLanguage.choose("en")
        assertEquals("Codex failed", lines.report(ReportFacts(name = "Codex", text = "boom", failed = true)).single().title)
        assertEquals("Task not started", lines.report(ReportFacts(name = "Codex", text = "no quota", skipped = true)).single().title)
    }

    @Test
    fun aTaskStoppedByTheOwnerIsNotAFailure() {
        // Pruebas web 2, observación 1: a task stopped with «Stop» said «Claude Code failed», with the error icon.
        AppLanguage.choose("en")
        val line = lines.report(ReportFacts(name = "Claude Code", text = "stopped", failed = true, stoppedByOwner = true)).single()
        assertEquals("Stopped by you", line.title)
        assertEquals("orch_stopped", line.toolName)
        assertEquals("", line.tone)
    }
}
