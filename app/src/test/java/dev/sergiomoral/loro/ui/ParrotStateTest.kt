package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.data.ChecklistStep
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.OrchestrationPlan
import dev.sergiomoral.loro.data.OrchestrationVersions
import dev.sergiomoral.loro.data.PermissionRequestInfo
import dev.sergiomoral.loro.data.QuestionItem
import dev.sergiomoral.loro.data.SandboxDraft
import dev.sergiomoral.loro.data.SubagentBadge
import dev.sergiomoral.loro.data.decodeOfflineChat
import dev.sergiomoral.loro.data.encodeOfflineChat
import dev.sergiomoral.loro.ui.theme.LoroBrandIcons
import dev.sergiomoral.loro.ui.theme.LoroParrotBrandIcon
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ParrotStateTest {
    private val draft = ChatMessage("reply", MessageRole.ASSISTANT, "", isStreaming = true)
    private val history = draft.copy(isStreaming = false)
    private val tool = AgentStep(0, "Read")

    @Test
    fun livePoseFollowsThoughtToolsDelegationAndText() {
        assertPose(ParrotState.THINKING, draft)
        assertPose(ParrotState.THINKING, draft.copy(steps = listOf(tool.copy(kind = "thought"))))
        assertPose(ParrotState.WORKING, draft.copy(steps = listOf(tool)))
        val delegation = tool.copy(kind = "event", toolName = "orch_delegation")
        assertPose(ParrotState.WORKING, draft.copy(steps = listOf(delegation)))
        assertPose(ParrotState.WORKING, draft.copy(checklist = listOf(ChecklistStep(status = "IN_PROGRESS"))))
        val answer = draft.copy(text = "Hi")
        assertPose(ParrotState.WORKING, answer.copy(subagents = listOf(SubagentBadge(done = false))))
        assertPose(ParrotState.WORKING, answer.copy(steps = listOf(tool.copy(phase = "RUNNING"))))
        assertPose(ParrotState.TALKING, answer.copy(steps = listOf(tool.copy(phase = "DONE", isDone = true))))
        // The pill still says «Editing…» after the edit ended: the agent has not written text since, so it keeps working.
        val finished = tool.copy(phase = "DONE", isDone = true)
        assertPose(ParrotState.WORKING, answer.copy(steps = listOf(finished), statusHint = "Editing x.kt"))
        assertPose(ParrotState.THINKING, answer.copy(steps = listOf(finished.copy(kind = "thought")), statusHint = "Thinking…"))
        assertPose(ParrotState.TALKING, answer.copy(steps = listOf(finished), statusHint = null))
        assertPose(ParrotState.TALKING, answer.copy(text = "⚠️ Draft"))
    }

    @Test
    fun waitingTakesPriorityUntilTheOwnerResponds() {
        assertPose(ParrotState.WAITING, draft.copy(pendingPermissionId = "ask"))
        assertPose(ParrotState.WAITING, draft.copy(permissionRequest = PermissionRequestInfo()))
        assertPose(ParrotState.THINKING, draft.copy(permissionRequest = PermissionRequestInfo(resolved = false)))
        val question = history.copy(questions = listOf(QuestionItem(question = "Go on?")))
        assertPose(ParrotState.WAITING, question)
        assertPose(ParrotState.IDLE, question, isLast = false)
        assertPose(ParrotState.WAITING, history.copy(plan = OrchestrationPlan(status = "pending")))
        assertPose(ParrotState.WAITING, history.copy(versions = OrchestrationVersions(status = "pending")))
        assertPose(ParrotState.WAITING, history.copy(turnOutcome = ChatTurnOutcome.DONE, sandbox = SandboxDraft()))
    }

    @Test
    fun onlyTheLatestLiveSuccessCelebratesAndCancelledTurnsSettle() {
        val done = history.copy(turnOutcome = ChatTurnOutcome.DONE, text = "Ready")
        assertPose(ParrotState.DONE, done)
        assertPose(ParrotState.IDLE, done, isLast = false)
        // The last answer of a finished conversation stays «done»; one from the history does not hop again.
        assertPose(ParrotState.DONE, history.copy(text = "History"))
        org.junit.Assert.assertFalse(parrotMoves(history.copy(text = "History"), true, ParrotState.DONE))
        org.junit.Assert.assertTrue(parrotMoves(done, true, ParrotState.DONE))
        val cancelled = history.copy(turnOutcome = ChatTurnOutcome.CANCELLED, text = "Partial", questions = listOf(QuestionItem()))
        assertPose(ParrotState.IDLE, cancelled)
        assertPose(ParrotState.IDLE, history.copy(text = "Partial\n⚠️ interrupted"), isLast = false)
        assertPose(ParrotState.IDLE, history.copy(text = "(Cancelled)"))
    }

    @Test
    fun errorsAndQuotaKeepTheirPoseInHistory() {
        assertPose(ParrotState.ERROR, history.copy(text = "⚠️ Engine failure"), isLast = false)
        assertPose(ParrotState.ERROR, history.copy(text = "Partial\n\n⚠️ Engine failure"))
        assertPose(ParrotState.ERROR, history.copy(turnOutcome = ChatTurnOutcome.ERROR), isLast = false)
        assertPose(ParrotState.QUOTA, history.copy(turnOutcome = ChatTurnOutcome.QUOTA, text = "⚠️ Engine failure"), isLast = false)
        // A turn known to end well keeps its success pose although its last line is a ⚠️ notice.
        assertPose(ParrotState.DONE, history.copy(turnOutcome = ChatTurnOutcome.DONE, text = "Ready\n⚠️ Tests skipped"))
    }

    @Test
    fun aFailureSurvivesTheOfflineCopyAndAnUnmarkedTranscript() {
        val user = ChatMessage("prompt", MessageRole.USER, "Hello", createdMs = 100_000)
        val failed = history.copy(text = "⚠️ Model failed", turnOutcome = ChatTurnOutcome.ERROR)
        val saved = requireNotNull(decodeOfflineChat(encodeOfflineChat(listOf(user, failed))) { "offline" })
        val unmarked = history.copy(text = "Model failed", restoredFromHistory = true)
        val remote = listOf(user.copy(createdMs = 101_000), unmarked)
        assertPose(ParrotState.ERROR, restoreHistoryFailures(remote, saved).last())
        assertPose(ParrotState.ERROR, restoreHistoryFailures(remote.take(1), saved).last(), isLast = false)
        val success = unmarked.copy(turnOutcome = historyTurnOutcome("done", ""))
        assertEquals(success, restoreHistoryFailures(listOf(remote.first(), success), saved).last())
        assertFalse(parrotMoves(success, true, ParrotState.DONE))
    }

    @Test
    fun onlyAnotherIconGoesInABubble() {
        assertFalse(avatarHasBubble(LoroParrotBrandIcon))
        val others = LoroBrandIcons.filter { it.id != "loro" }
        assertTrue(others.isNotEmpty())
        others.forEach { assertTrue(it.id, avatarHasBubble(it.icon)) }
    }

    @Test
    fun onlyTheMessageInProgressAndTheLastOneLoop() {
        assertTrue(parrotLoops(draft, isLast = true))
        assertTrue(parrotLoops(draft, isLast = false))
        assertTrue(parrotLoops(history, isLast = true))
        assertFalse(parrotLoops(history, isLast = false))
        assertFalse(parrotLoops(history.copy(text = "⚠️ Engine failure"), isLast = false))
    }

    @Test
    fun stopMarksAreFoundAndRemovedInEitherLanguage() {
        assertTrue(isStoppedMessage("Partial\n(Cancelado)"))
        assertTrue(isStoppedMessage("Partial [Request interrupted by user]"))
        assertFalse(isStoppedMessage("The task was cancelled"))
        assertTrue(isStoppedMessage("⚠️ (Cancelled)"))  // what an orchestration saves when its owner stops it
        assertFalse(isStoppedMessage("Run cancelled after 90 s waiting for an approval nobody answered."))
        assertEquals("Partial", withoutStopMark("Partial\n\n⚠️ interrupted"))
        assertEquals("Partial", withoutStopMark("Partial\n(cancelado)"))
        assertEquals("Partial", withoutStopMark("Partial [Request interrupted by user]"))
        assertEquals("", withoutStopMark("(Cancelled)"))
    }

    private fun assertPose(expected: ParrotState, message: ChatMessage, isLast: Boolean = true) =
        assertEquals(expected, messageParrotState(message, isLast))
}
