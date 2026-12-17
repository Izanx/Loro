package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep
import org.junit.Assert.assertEquals
import org.junit.Test

class StepsSummaryTest {
    private fun step(tool: String, exit: Int? = null, phase: String = "") =
        AgentStep(index = 0, title = tool, toolName = tool, exitCode = exit, phase = phase)

    @Test
    fun countsEachGroupAndPutsFailuresLast() {
        val steps = listOf(
            step("read_file"), step("view_file"), step("edit_file"), step("run_command", exit = 1),
            step("run_command", exit = 0), step("grep_search"), step("weird_tool"),
        )
        assertEquals(
            listOf(StepsSummary.READ to 2, StepsSummary.EDIT to 1, StepsSummary.RUN to 2, StepsSummary.SEARCH to 1, StepsSummary.FAILED to 1),
            stepBreakdown(steps),
        )
    }

    @Test
    fun aFailedPhaseCountsEvenWithoutAnExitCode() {
        assertEquals(listOf(StepsSummary.EDIT to 1, StepsSummary.FAILED to 1), stepBreakdown(listOf(step("write_file", phase = "FAILED"))))
    }

    @Test
    fun unknownToolsAndEventsAreLeftOut() {
        assertEquals(emptyList<Pair<StepsSummary, Int>>(), stepBreakdown(listOf(step("mystery"), AgentStep(index = 1, title = "x", kind = "event"))))
    }
}
