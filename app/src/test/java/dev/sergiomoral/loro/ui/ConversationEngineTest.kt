package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.RunSummaryInfo
import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.data.SessionInfo
import dev.sergiomoral.loro.data.StatusResponse
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 21-dic: a conversation opens with its own engine. Notices, «Follow» and answers ready used to open it with the
 * engine on screen: the server took it as that engine's, and it showed empty.
 */
class ConversationEngineTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true; coerceInputValues = true }

    @Test
    fun theActivityBoardSaysWhoseConversationItIs() {
        val state = MainUiState(activity = listOf(ActivityItem(conversationId = "c1", engine = "claude", state = "done")))
        assertEquals("claude", engineOf(state, "c1"))
        assertEquals("", engineOf(state, "c2"))
    }

    @Test
    fun aRunningTaskSaysItToo() {
        val status = json.decodeFromString(StatusResponse.serializer(),
            """{"runs":[{"conversation_id":"c3","engine":"codex"},{"conversation_id":"c4","engine":"orchestrator"}]}""")
        val state = MainUiState(serverStatus = status)
        assertEquals("codex", engineOf(state, "c3"))
        assertEquals("", engineOf(state, "c4"))  // an orchestration is not an engine to switch to
    }

    @Test
    fun followKnowsTheEngineOfTheTurn() {
        val run = json.decodeFromString(ActiveRunInfo.serializer(), """{"running":true,"conversation_id":"c5","engine":"agy"}""")
        assertEquals("agy", run.engine)
        assertNull(json.decodeFromString(ActiveRunInfo.serializer(), """{"running":true}""").engine)
    }

    @Test
    fun theStatusIsAskedAboutTheConversationOnScreen() {
        // The shared session may point at another client's conversation: asking without an id showed this one finished.
        assertEquals("mine", statusConversation(MainUiState(activeConversationId = "mine")))
        assertNull(statusConversation(MainUiState(activeConversationId = null)))
        assertNull(statusConversation(MainUiState(activeConversationId = "")))
    }

    @Test
    fun aSessionMovedByAnotherClientDoesNotSwitchThisChat() {
        val theirs = SessionInfo(engine = "codex", conversationId = "their-chat", model = "gpt", workdir = "/b")
        val kept = sessionForThisDevice(theirs, MyChat("claude", "my-chat"))
        assertEquals("claude", kept.engine)
        assertEquals("my-chat", kept.conversationId)
        assertEquals("", kept.model)  // blank: the screen keeps its own model and folder
        assertEquals("", kept.workdir)
        // The same engine but another conversation is someone else's too.
        assertEquals("my-chat", sessionForThisDevice(theirs.copy(engine = "claude"), MyChat("claude", "my-chat")).conversationId)
        // When the session is this device's, or the device claims nothing, it is read as it is.
        val ours = SessionInfo(engine = "claude", conversationId = "my-chat", model = "opus")
        assertEquals(ours, sessionForThisDevice(ours, MyChat("claude", "my-chat")))
        assertEquals(theirs, sessionForThisDevice(theirs, null))
    }

    @Test
    fun onlyThisChatsTurnIsFollowed() {
        val theirs = ActiveRunInfo(running = true, conversationId = "theirs")
        assertEquals(false, runIsThisChats(theirs, "mine", askedByFolder = false, unnamedIsMine = true))
        assertEquals(true, runIsThisChats(theirs.copy(conversationId = "mine"), "mine", askedByFolder = false, unnamedIsMine = false))
        assertEquals(false, runIsThisChats(theirs.copy(running = false, conversationId = "mine"), "mine", false, true))
        // A new chat: the run of its folder is its own (the server only returns that one when asked by folder).
        assertEquals(true, runIsThisChats(theirs, null, askedByFolder = true, unnamedIsMine = false))
        assertEquals(false, runIsThisChats(theirs, null, askedByFolder = false, unnamedIsMine = true))
        assertEquals(true, runIsThisChats(ActiveRunInfo(running = true), null, askedByFolder = false, unnamedIsMine = true))
        assertEquals(false, runIsThisChats(null, "mine", askedByFolder = true, unnamedIsMine = true))
        // N-33: a new Codex chat never takes the Claude turn that works in the same folder.
        val claudes = theirs.copy(engine = "claude")
        assertEquals(false, runIsThisChats(claudes, null, askedByFolder = true, unnamedIsMine = true, engine = "codex"))
        assertEquals(true, runIsThisChats(claudes, null, askedByFolder = true, unnamedIsMine = true, engine = "claude"))
    }

    @Test
    fun theBarOffersTheTurnOfAnotherConversation() {  // N-34
        val items = listOf(
            ActivityItem("mine", "claude", "running"), ActivityItem("read", "claude", "unread"),
            ActivityItem("a", "gemini", "running"), ActivityItem("b", "codex", "waiting"),
        )
        assertEquals("a", conversationElsewhere(items, "mine", null))
        assertEquals("b", conversationElsewhere(items, "mine", "b"))
        assertEquals(null, conversationElsewhere(items.take(2), "mine", "a"))
        assertEquals(null, conversationElsewhere(items, null, null))

        val a = ActiveRunInfo(running = true, conversationId = "a", engine = "gemini")
        val mine = a.copy(conversationId = "mine", engine = "claude")
        assertEquals(a, runElsewhere(StatusResponse(activeRun = a), "mine", null))
        // The chat on screen works too: the server describes its turn, and the bar keeps the other one while it lasts.
        assertEquals(a, runElsewhere(StatusResponse(activeRun = mine, runs = listOf(RunSummaryInfo("a", "gemini"))), "mine", a))
        assertEquals(null, runElsewhere(StatusResponse(activeRun = mine), "mine", a))
        assertEquals(null, runElsewhere(StatusResponse(activeRun = a, runs = listOf(RunSummaryInfo("a", "gemini"))), "a", a))
    }

    @Test
    fun a_conversation_of_another_engine_opens_in_its_own_history_even_from_the_orchestrator() {
        assertTrue(opensInAnotherHistory("codex", ORCHESTRATOR))
        assertTrue(opensInAnotherHistory(ORCHESTRATOR, "claude"))
        assertFalse(opensInAnotherHistory("claude", "claude"))
        assertFalse(opensInAnotherHistory("", ORCHESTRATOR))
    }
}
