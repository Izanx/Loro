package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ConversationMessagesResponse
import dev.sergiomoral.loro.data.ConversationTeamActivity
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.SubagentAction
import dev.sergiomoral.loro.data.SubagentBadge
import dev.sergiomoral.loro.data.WsEvent
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** SUB-1: the subagents of a conversation: the `subagent` event, merging by id, and the team JSON of the server. */
class SubagentTeamTest {
    // The same settings as the API client.
    private val json = Json { ignoreUnknownKeys = true; isLenient = true; coerceInputValues = true }
    // And as the socket's.
    private val eventJson = Json { ignoreUnknownKeys = true; isLenient = true }

    private fun event(text: String): WsEvent = eventJson.decodeFromString(WsEvent.serializer(), text)

    @Test
    fun theSubagentEventCarriesTheWholeState() {
        val ev = event(
            """{"type":"subagent","id":"toolu_01","role":"Buscar usos","type_name":"Explore","done":false,"state":"running",
            "started_at":"2026-12-12T10:00:10+00:00","ended_at":null,"last_action":{"label":"Read","detail":"a.py","tool_name":"Read"},
            "tool_count":4,"tokens":1200,"detail":"Read a.py","step_count":4,"future_field":1}""",
        )
        val sa = subagentFromEvent(ev, "Subagent")
        assertEquals("toolu_01", sa.id)
        assertEquals("Buscar usos", sa.role)
        assertTrue(sa.running)
        assertEquals("Read", sa.lastAction?.label)
        assertEquals(4, sa.toolCount)
        assertEquals(1200L, sa.tokens)
        assertNull(sa.report)
    }

    @Test
    fun anOldServerEventWithoutStateStillWorks() {
        val sa = subagentFromEvent(event("""{"type":"subagent","id":"a","role":"Old","done":true,"detail":"x","step_count":2}"""), "Subagent")
        assertEquals("done", sa.state)
        assertFalse(sa.running)
        val blank = subagentFromEvent(event("""{"type":"subagent","id":"b"}"""), "Subagent")
        assertEquals("Subagent", blank.role)
        assertTrue(blank.running)
    }

    @Test
    fun theEndCarriesItsReport() {
        val sa = subagentFromEvent(
            event("""{"type":"subagent","id":"a","done":true,"state":"failed","report":"It broke","report_truncated":true}"""), "S",
        )
        assertTrue(sa.failed)
        assertEquals("It broke", sa.report)
        assertTrue(sa.reportTruncated)
    }

    @Test
    fun mergeReplacesBySameIdAndAddsNewOnes() {
        val a = SubagentBadge(id = "a", role = "A", state = "running", toolCount = 1)
        val b = SubagentBadge(id = "b", role = "B", state = "running")
        val list = mergeSubagent(mergeSubagent(emptyList(), a), b)
        assertEquals(listOf("a", "b"), list.map { it.id })
        val updated = mergeSubagent(list, a.copy(toolCount = 3, lastAction = SubagentAction("Read", "x.kt", "Read")))
        assertEquals(2, updated.size)
        assertEquals(3, updated[0].toolCount)
        assertEquals("Read", updated[0].lastAction?.label)
    }

    @Test
    fun mergeKeepsWhatAnEventWithoutItLacksAndDoesNotReviveTheDone() {
        val running = SubagentBadge(id = "a", role = "A", state = "running", startedAt = "2026-12-12T10:00:00+00:00",
            lastAction = SubagentAction("Run", "pytest", "Bash"))
        val noStart = mergeSubagent(listOf(running), SubagentBadge(id = "a", role = "A", state = "running", toolCount = 2))
        assertEquals("2026-12-12T10:00:00+00:00", noStart[0].startedAt)
        assertEquals("Run", noStart[0].lastAction?.label)
        val done = mergeSubagent(noStart, SubagentBadge(id = "a", role = "A", done = true, state = "done", report = "ok"))
        assertTrue(done[0].done)
        assertEquals("ok", done[0].report)
        val late = mergeSubagent(done, SubagentBadge(id = "a", role = "A", state = "running"))
        assertTrue(late[0].done)
        assertEquals("ok", late[0].report)
    }

    @Test
    fun aBlankIdMatchesByDescription() {
        val first = mergeSubagent(emptyList(), SubagentBadge(role = "Same"))
        val second = mergeSubagent(first, SubagentBadge(role = "Same", done = true))
        assertEquals(1, second.size)
        assertTrue(second[0].done)
    }

    @Test
    fun theServerListOverTheOneOnThePhone() {
        val phone = listOf(SubagentBadge(id = "a", state = "running"), SubagentBadge(id = "z", state = "running"))
        val server = listOf(SubagentBadge(id = "a", done = true, state = "done"), SubagentBadge(id = "b", state = "running"))
        val merged = mergeSubagents(phone, server)
        assertEquals(listOf("a", "z", "b"), merged.map { it.id })
        assertTrue(merged[0].done)
    }

    @Test
    fun secondsRunUntilTheEndOrUntilNow() {
        val start = "2026-12-12T10:00:00+00:00"
        val startMs = isoMillis(start)
        val running = SubagentBadge(id = "a", state = "running", startedAt = start)
        assertEquals(30L, subagentSeconds(running, startMs + 30_000))
        val done = SubagentBadge(id = "a", state = "done", done = true, startedAt = start, endedAt = "2026-12-12T10:01:00+00:00")
        assertEquals(60L, subagentSeconds(done, startMs + 999_000))
        assertEquals(0L, subagentSeconds(SubagentBadge(id = "x"), startMs))
        assertEquals(100L, subagentsSpanSeconds(listOf(running, done.copy(id = "b")), startMs + 100_000))
    }

    @Test
    fun theHistoryMessagesCarrySubagents() {
        val text = """{"conversation_id":"c1","messages":[{"role":"assistant","text":"ok","subagents":[
            {"id":"toolu_01","role":"Buscar","type_name":"Explore","done":true,"state":"done","started_at":"2026-12-12T10:00:10+00:00",
             "ended_at":"2026-12-12T10:01:10+00:00","last_action":null,"tool_count":4,"tokens":1200,"report":"3 usos","report_truncated":false,
             "detail":"","step_count":4}]}]}"""
        val sa = json.decodeFromString(ConversationMessagesResponse.serializer(), text).messages.single().subagents.single()
        assertEquals("done", sa.state)
        assertEquals("3 usos", sa.report)
        assertNull(sa.lastAction)
    }

    private fun team(): OrchestrationLiveView =
        json.decodeFromString(OrchestrationLiveView.serializer(), javaClass.getResourceAsStream("/conversation_team.json")!!.bufferedReader().readText())

    @Test
    fun theTeamViewOfAConversationDecodes() {
        val view = team()
        assertTrue(view.isConversation)
        assertEquals("background", view.state)
        assertEquals(listOf("principal", "toolu_01", "toolu_02"), view.participants.map { it.id })
        assertEquals("Buscar usos", liveName(view.participants[1]))
        assertEquals("Explore", view.participants[1].typeName)
        val first = view.tasks[0]
        assertTrue(first.isSubagent)
        assertEquals("Explore", liveTaskWho(first))
        assertEquals("Read", first.lastAction?.label)
        assertEquals(1200L, first.tokens)
        assertEquals("Encontré 3 usos", first.report?.text)
        assertTrue(first.parallel)
        assertTrue(view.tasks[1].open)
        assertEquals("Run", view.tasks[1].now?.step)
        assertEquals(1500L, view.summary.tokens)
    }

    @Test
    fun anOrchestratorTaskIsNotASubagent() {
        val task = json.decodeFromString(dev.sergiomoral.loro.data.LiveTask.serializer(), """{"id":"d1","executor_id":"codex-1"}""")
        assertFalse(task.isSubagent)
        assertEquals("codex-1", liveTaskWho(task))
    }

    @Test
    fun theNewestRunIsPickedWhateverTheOrder() {
        val view = team()
        val older = view.runs.first().copy(id = 1, state = "done")
        val newer = older.copy(id = 2)
        assertEquals(2, livePickRun(listOf(newer, older), emptyList(), null)?.id)
        assertEquals(2, livePickRun(listOf(older, newer), emptyList(), null)?.id)
    }

    @Test
    fun theActivityAnswerDecodes() {
        val text = """{"conversation_id":"c1","task_id":"toolu_01","live":false,"state":"done","activity":[
            {"kind":"tool","label":"Read","icon":"description","detail":"a.py","tool_name":"Read","state":"done","at":"2026-12-12T10:00:11+00:00"}]}"""
        val answer = json.decodeFromString(ConversationTeamActivity.serializer(), text)
        assertEquals("toolu_01", answer.taskId)
        assertEquals("Read", answer.activity.single().label)
    }

    @Test
    fun theChipSeesTheLastAssistantMessageOnly() {
        val sa = SubagentBadge(id = "a")
        fun msg(role: dev.sergiomoral.loro.data.MessageRole, subs: List<SubagentBadge>) =
            dev.sergiomoral.loro.data.ChatMessage(id = role.name + subs.size, role = role, text = "t", subagents = subs)
        val roles = object { val USER = dev.sergiomoral.loro.data.MessageRole.USER; val ASSISTANT = dev.sergiomoral.loro.data.MessageRole.ASSISTANT }
        assertEquals(listOf(sa), lastSubagents(listOf(msg(roles.USER, emptyList()), msg(roles.ASSISTANT, listOf(sa)))))
        assertEquals(emptyList<SubagentBadge>(), lastSubagents(listOf(msg(roles.ASSISTANT, listOf(sa)), msg(roles.USER, emptyList()), msg(roles.ASSISTANT, emptyList()))))
    }
}
