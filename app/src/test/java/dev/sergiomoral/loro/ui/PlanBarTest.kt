package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChecklistStep
import dev.sergiomoral.loro.ui.components.planPending
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PlanBarTest {
    @Test
    fun `the plan stays while something is left or the agent is working`() {
        val finished = listOf(ChecklistStep("a", "completed"), ChecklistStep("b", "done"))
        assertFalse(planPending(finished, working = false))
        assertTrue(planPending(finished, working = true))
        assertTrue(planPending(listOf(ChecklistStep("a", "pending")), working = false))
        assertFalse(planPending(emptyList(), working = true))
    }
}
