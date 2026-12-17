package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.PermissionRequestInfo
import dev.sergiomoral.loro.data.TeamRow
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.tr
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 72: several executors ask the owner at once; one card at a time, in the order of their tasks. */
class PermissionQueueTest {
    private val empty = ChatMessage(id = "m", role = MessageRole.ASSISTANT, text = "")
    private fun ask(id: String, order: Int) = PermissionRequestInfo(requestId = id, title = id, asker = "Codex", order = order)

    @After
    fun backToSpanish() = AppLanguage.choose("es")

    @Test
    fun requestsWaitBehindTheShownOneInTheOrderOfTheirTasks() {
        var msg = PermissionQueue.asked(empty, ask("a", 5))!!
        msg = PermissionQueue.asked(msg, ask("c", 9))!!
        msg = PermissionQueue.asked(msg, ask("b", 7))!!
        assertEquals("a", msg.permissionRequest?.requestId)
        assertEquals(listOf("b", "c"), msg.permissionQueue.map { it.requestId })
        assertNull(PermissionQueue.asked(msg, ask("b", 7)))  // a replay brings it back: nothing changes
        assertNull(PermissionQueue.asked(msg, ask("a", 5)))
    }

    @Test
    fun theNextTakesTheCardWhenTheShownOneIsAnsweredOrWithdrawn() {
        var msg = PermissionQueue.asked(PermissionQueue.asked(PermissionQueue.asked(empty, ask("a", 1))!!, ask("b", 2))!!, ask("c", 3))!!
        msg = PermissionQueue.resolved(msg, "a", approved = true, unanswered = false)
        assertEquals("b", msg.permissionRequest?.requestId)
        msg = PermissionQueue.withdrawn(msg, "b")
        assertEquals("c", msg.permissionRequest?.requestId)
        assertTrue(msg.permissionQueue.isEmpty())
        msg = PermissionQueue.resolved(msg, "c", approved = false, unanswered = true)
        assertEquals(false, msg.permissionRequest?.resolved)
        assertTrue(msg.permissionRequest!!.unanswered)
    }

    @Test
    fun oneAnsweredElsewhereLeavesTheQueue() {
        var msg = PermissionQueue.asked(PermissionQueue.asked(empty, ask("a", 1))!!, ask("b", 2))!!
        msg = PermissionQueue.resolved(msg, "b", approved = true, unanswered = false)
        assertEquals("a", msg.permissionRequest?.requestId)
        assertTrue(msg.permissionQueue.isEmpty())
    }

    @Test
    fun theServerFieldsAreRead() {
        val json = Json { ignoreUnknownKeys = true }
        val ev = json.decodeFromString<WsEvent>(
            """{"type":"permission_request","request_id":"r","agent_role":"executor","executor_engine":"codex","ask_order":4}""")
        assertEquals(Triple("executor", "codex", 4), Triple(ev.agentRole, ev.executorEngine, ev.askOrder))
        assertEquals("unanswered", json.decodeFromString<WsEvent>("""{"type":"permission_resolved","code":"unanswered"}""").code)
        val row = json.decodeFromString<TeamRow>(
            """{"delegation_id":"d","waiting":true,"permission":{"request_id":"r","title":"Allow","detail":"ls","executor_engine":"codex"}}""")
        assertEquals("r", row.permission?.requestId)
        assertNull(json.decodeFromString<TeamRow>("""{"delegation_id":"d","permission":null}""").permission)
    }

    @Test
    fun theCardSaysWhichExecutorAsks() {
        AppLanguage.choose("es")
        assertEquals("El ejecutor Codex pide permiso", tr("The Codex executor asks for permission"))
        assertEquals("2 más esperando", tr("2 more waiting"))
        AppLanguage.choose("en")
        assertEquals("The Codex executor asks for permission", tr("The Codex executor asks for permission"))
    }
}
