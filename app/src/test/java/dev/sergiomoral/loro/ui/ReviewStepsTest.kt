package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import dev.sergiomoral.loro.ui.i18n.AppLanguage

/** The final review folds into one step; the generic «agent response» marker is no step; its card has no «View task». */
class ReviewStepsTest {
    @After
    fun reset() = AppLanguage.choose("es")

    @Test
    fun genericAgentResponseIsDroppedForAnySpelling() {
        assertTrue(isGenericAgentResponse("agent_response", "", "", "", "", "", emptyList()))
        assertTrue(isGenericAgentResponse("", "agent response", "", "", "", "", emptyList()))
        assertTrue(isGenericAgentResponse("", "", "Agent Response", "", "", "", emptyList()))
    }

    @Test
    fun agentResponseWithTextOrToolIsKept() {
        assertFalse(isGenericAgentResponse("agent_response", "", "", "Found a bug", "", "", emptyList()))
        assertFalse(isGenericAgentResponse("agent_response", "", "", "", "", "", listOf("a.js")))
        assertFalse(isGenericAgentResponse("read_file", "", "", "a.js", "", "", emptyList()))
    }

    @Test
    fun reviewEventsAreRecognised() {
        assertTrue(isReviewEvent(false, "review-gemini-1"))
        assertTrue(isReviewEvent(true, ""))
        assertFalse(isReviewEvent(false, "sonnet-1"))
    }

    @Test
    fun reviewStepsFoldIntoOneStepAndUpdateInPlace() {
        val work = AgentStep(index = 0, title = "sonnet-1 · Reading", key = "x")
        var steps = listOf(work)
        steps = foldReviewStep(steps, "review-g-1", "Final review · Antigravity", AgentStep(0, "Reading", key = "a"))
        steps = foldReviewStep(steps, "review-g-1", "Final review · Antigravity", AgentStep(0, "Running", key = "b"))
        steps = foldReviewStep(steps, "review-g-1", "Final review · Antigravity", AgentStep(0, "Reading", key = "a", phase = "DONE"))
        assertEquals(2, steps.size)
        val group = steps[1]
        assertEquals(REVIEW_KIND, group.kind)
        assertEquals(2, group.children.size)
        assertEquals("DONE", group.children[0].phase)
        assertFalse(group.isDone)
        assertTrue(finishReviewSteps(steps)[1].isDone)
    }

    @Test
    fun theReviewCardHasNoViewTaskButAnExecutorReportKeepsIt() {
        var next = 0
        val lines = OrchestratorEventLines { next++ }
        val review = lines.report(ReportFacts(name = "Antigravity", text = "OK", delegationId = "review-g-1-abc", review = true))
        assertEquals("", review.first().delegationId)
        assertEquals("OK", review.first().rawDetail)  // «Full text» is still there
        val task = lines.report(ReportFacts(name = "Claude", text = "done", delegationId = "d1", status = "done"))
        assertEquals("d1", task.first().delegationId)
    }
}
