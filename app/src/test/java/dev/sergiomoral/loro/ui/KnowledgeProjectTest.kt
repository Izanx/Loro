package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.KnowledgeOverview
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** C-79: with the orchestrator open, Knowledge lists the orchestration's project, not the folder of an
 * old direct session (which may no longer exist). */
class KnowledgeProjectTest {

    private val project = "/Users/owner/AndroidStudioProjects/VoxNode"
    private val deadCopy = "/Users/owner/Library/Application Support/VoxNode/worktrees/867f-e496"
    private val open = "o1" to project

    @Test
    fun theOrchestratorAsksForTheFolderOfItsOrchestration() {
        // The projects load put the direct session's dead folder in activeWorkdir after the orchestration opened.
        assertEquals(project, knowledgeProjectFor(ORCHESTRATOR, "o1", deadCopy, open))
    }

    @Test
    fun aDirectEngineUsesTheActiveFolder() {
        assertEquals(deadCopy, knowledgeProjectFor("claude", "o1", deadCopy, open))
        assertEquals(project, knowledgeProjectFor("claude", "c1", project, null))
    }

    @Test
    fun anotherOrNewOrchestrationDoesNotTakeTheFolderOfThePreviousOne() {
        assertEquals("/other", knowledgeProjectFor(ORCHESTRATOR, "o2", "/other", open))
        assertEquals("/other", knowledgeProjectFor(ORCHESTRATOR, null, "/other", open))
        assertEquals("/other", knowledgeProjectFor(ORCHESTRATOR, "o1", "/other", "o1" to ""))
    }

    @Test
    fun noFolderMeansTheGeneralKnowledge() {
        assertNull(knowledgeProjectFor("claude", null, "~", null))
        assertNull(knowledgeProjectFor(ORCHESTRATOR, null, "", null))
    }

    @Test
    fun theDirectSessionDoesNotMoveTheOrchestratorsFolder() {
        assertEquals(project, workdirFromSession(ORCHESTRATOR, project, deadCopy))
        // Before any folder is known, the server's one is better than none.
        assertEquals(deadCopy, workdirFromSession(ORCHESTRATOR, "~", deadCopy))
        assertEquals(deadCopy, workdirFromSession("claude", project, deadCopy))
        assertEquals(project, workdirFromSession("claude", project, ""))
    }

    @Test
    fun anAnswerAboutAnotherProjectIsNeverShown() {
        // Knowledge opened before the orchestration's folder arrived: it asked for the old folder.
        assertEquals(KnowledgeAnswer.Show, knowledgeAnswerFate(project, project, project, open = true))
        assertEquals(KnowledgeAnswer.Drop, knowledgeAnswerFate(deadCopy, project, project, open = true))
        assertEquals(KnowledgeAnswer.AskAgain, knowledgeAnswerFate(deadCopy, project, deadCopy, open = true))
        assertEquals(KnowledgeAnswer.Show, knowledgeAnswerFate(null, null, null, open = true))
        assertEquals(KnowledgeAnswer.Drop, knowledgeAnswerFate(project, project, project, open = false))
    }

    @Test
    fun theActionsUseTheProjectTheServerResolved() {
        // The dead folder was asked for and the server listed the default project: writes go there too.
        assertEquals(project, knowledgeWriteProject(KnowledgeOverview(project = project), deadCopy))
        assertEquals(deadCopy, knowledgeWriteProject(KnowledgeOverview(), deadCopy))
        assertEquals(deadCopy, knowledgeWriteProject(null, deadCopy))
        assertNull(knowledgeWriteProject(null, null))
    }

    @Test
    fun aNewOrchestrationTakesItsFolderWhenItsIdArrives() {
        val old = "o1" to "/old"
        assertEquals("o2" to project, orchestrationWorkdirOnStart("o2", project, "/sent", old))
        // Continued from another agent: the folder the turn was sent with.
        assertEquals("o2" to project, orchestrationWorkdirOnStart("o2", "", project, old))
        // Already known for that id: a stale folder sent with the turn does not replace it.
        assertEquals(old, orchestrationWorkdirOnStart("o1", "", deadCopy, old))
        assertEquals(old, orchestrationWorkdirOnStart("o2", "", "~", old))
        assertNull(orchestrationWorkdirOnStart("", project, project, null))
        // Then Knowledge asks for it.
        assertEquals(project, knowledgeProjectFor(ORCHESTRATOR, "o2", deadCopy, orchestrationWorkdirOnStart("o2", "", project, old)))
    }
}
