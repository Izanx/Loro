package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.OrchestrationMessage
import dev.sergiomoral.loro.data.OrchestrationPlan
import dev.sergiomoral.loro.data.OrchestrationPlanItem
import dev.sergiomoral.loro.data.OrchestratorProfile
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 73: the plan approved before delegating, as the app reads, shows and answers it. */
class OrchestrationPlanCardTest {
    private val json = Json { ignoreUnknownKeys = true }

    private val plan = OrchestrationPlan(
        id = "p1", status = "pending", rounds = 2, maxRounds = 3,
        items = listOf(
            OrchestrationPlanItem(1, 1, "Arregla A", executorId = "c1", engine = "codex", model = "gpt"),
            OrchestrationPlanItem(2, 1, "Arregla B", executorId = "c2", engine = "codex"),
            OrchestrationPlanItem(3, 2, "Prueba", unavailable = "Sin cuota"),
        ),
    )

    @Test
    fun tasksAreGroupedByStepInOrder() {
        val steps = planSteps(plan)
        assertEquals(listOf(1, 2), steps.map { it.first })
        assertEquals(listOf(1, 2), steps[0].second.map { it.n })
    }

    @Test
    fun whoSaysExecutorEngineAndModelOrNothing() {
        val name = { id: String -> if (id == "codex") "Codex" else id }
        assertEquals("c1 · Codex · gpt", planWho(plan.items[0], name))
        assertEquals("c2 · Codex", planWho(plan.items[1], name))
        assertNull(planWho(plan.items[2], name))
    }

    @Test
    fun statusLineFollowsTheAnswer() {
        assertEquals("Waiting for your answer", planStatusText(plan))
        assertEquals("Plan approved", planStatusText(plan.copy(status = "approved")))
        assertEquals("Plan cancelled", planStatusText(plan.copy(status = "cancelled")))
        assertEquals("Plan changed", planStatusText(plan.copy(status = "replaced")))
        assertTrue(plan.waiting)
        assertFalse(plan.copy(status = "approved").waiting)
    }

    @Test
    fun changeLastsOnlyWhileThePlanWaits() {
        val asking = ChatMessage("a1", MessageRole.ASSISTANT, "Plan", plan = plan)
        val reply = QuestionReply("a1", "Change the plan", plan = true)
        assertEquals(reply, activeReplyTo(reply, listOf(asking)))
        assertNull(activeReplyTo(reply, listOf(asking.copy(plan = plan.copy(status = "cancelled")))))
        assertNull(activeReplyTo(reply, listOf(asking.copy(isStreaming = true))))
        assertNull(activeReplyTo(reply, listOf(asking, ChatMessage("u1", MessageRole.USER, "otra cosa"))))
    }

    @Test
    fun serverShapesAreRead() {
        val raw = """{"id":"p1","status":"pending","rounds":1,"max_rounds":3,"items":[{"n":1,"step":1,"title":"Haz A",
            "instruction":"Haz A","executor_id":"c1","engine":"codex","model":"","area":"codigo","writes":true,
            "scope":[],"reason":"","unavailable":""}]}"""
        val event = json.decodeFromString<OrchestrationEvent>("""{"type":"plan","plan":$raw}""")
        assertEquals("c1", event.plan?.items?.single()?.executorId)
        val message = json.decodeFromString<OrchestrationMessage>("""{"role":"principal","text":"x","meta":{"plan":$raw}}""")
        assertEquals(3, message.meta.plan?.maxRounds)
        val live = json.decodeFromString<OrchestrationLiveView>(
            """{"home":{"running":[],"planned":[],"closed":[],"plan":{"id":"p1","rounds":1,"max_rounds":3,
            "items":[{"n":1,"step":1,"title":"Haz A","executor_id":"c1","engine":"codex","model":""}]}}}""")
        assertEquals("Haz A", live.home.plan?.items?.single()?.title)
        assertTrue(json.decodeFromString<OrchestratorProfile>("""{"plan_first":true}""").planFirst)
        assertFalse(OrchestratorProfile().planFirst)
    }

    @Test
    fun anyOtherMessageMarksTheWaitingPlanAsChanged() {  // 73: live, without reopening the conversation
        val old = ChatMessage(id = "a1", role = MessageRole.ASSISTANT, text = "", plan = plan)
        val done = ChatMessage(id = "a0", role = MessageRole.ASSISTANT, text = "", plan = plan.copy(id = "p0", status = "approved"))
        val user = ChatMessage(id = "u1", role = MessageRole.USER, text = "Cambia el paso 2")
        val changed = withWaitingPlansReplaced(listOf(done, old, user))
        assertEquals(listOf("approved", "replaced"), changed.mapNotNull { it.plan?.status })
        assertEquals("Plan changed", planStatusText(changed[1].plan!!))
        val fresh = ChatMessage(id = "a2", role = MessageRole.ASSISTANT, text = "", plan = plan.copy(id = "p2"))
        val kept = withWaitingPlansReplaced(listOf(old, fresh), except = "a2")
        assertEquals(listOf("replaced", "pending"), kept.map { it.plan?.status })
        val none = listOf(user)
        assertTrue(withWaitingPlansReplaced(none) === none)
    }
}
