package dev.sergiomoral.loro.ui

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The header's orchestrator button: Worktree with an orchestration on screen, settings without one. */
class OrchestratorButtonTest {
    @Test
    fun opensWorktreeOnlyWithAnOrchestrationOnScreen() {
        assertTrue(orchestratorButtonOpensWorktree(true, "conv-1"))
        assertFalse(orchestratorButtonOpensWorktree(true, null))
        assertFalse(orchestratorButtonOpensWorktree(true, "  "))
        assertFalse(orchestratorButtonOpensWorktree(false, "conv-1"))
    }
}
