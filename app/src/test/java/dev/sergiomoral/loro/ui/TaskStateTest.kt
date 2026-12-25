package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.InterruptedRun
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.TaskState
import dev.sergiomoral.loro.data.parseAutomation
import dev.sergiomoral.loro.data.parseTaskState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

class TaskStateTest {
    private fun message(id: String, role: MessageRole) = ChatMessage(id = id, role = role, text = id)

    @Test
    fun sectionsListOnlyWhatHasWords() {
        val state = TaskState(goal = "Ship it", done = listOf("a", "b"), failed = emptyList(), next = "fix the grid")
        assertEquals(listOf("Goal", "Done so far", "Next"), taskStateSections(state).map { it.first })
        assertEquals(listOf("a", "b"), taskStateSections(state)[1].second)
        assertTrue(taskStateSections(TaskState()).isEmpty())
    }

    @Test
    fun theStateOfTheServerIsReadAndWhatIsNotAStateIsNot() {
        val body = """{"version":1,"goal":" Ship it ","done":["a"," ",3],"failed":[],"next":"go","notes":"x","finished":false}"""
        assertEquals(TaskState("Ship it", listOf("a"), emptyList(), "go"), parseTaskState(body))
        assertNull(parseTaskState("""{"done":["a"]}"""))
        assertNull(parseTaskState("not json"))
        assertNull(parseTaskState("[1]"))
    }

    @Test
    fun theLineOfTheInterruptedCardOnlyExistsWithAStep() {
        assertEquals("It saved where it was: fix the grid", savedNextLine(" fix the grid "))
        assertNull(savedNextLine(""))
        assertNull(savedNextLine("   "))
        assertEquals("", InterruptedRun(id = "1", engine = "claude").savedNext)
    }

    @Test
    fun theChipGoesOnTheLastMessageOfTheOwnerOnly() {
        val list = listOf(message("u1", MessageRole.USER), message("a1", MessageRole.ASSISTANT), message("u2", MessageRole.USER), message("a2", MessageRole.ASSISTANT))
        val marked = markResumedState(list)
        assertEquals(listOf(false, false, true, false), marked.map { it.resumedState })
        assertSame(marked, markResumedState(marked))  // already marked: nothing changes
        assertTrue(markResumedState(emptyList()).isEmpty())
        assertTrue(markResumedState(listOf(message("a", MessageRole.ASSISTANT))).none { it.resumedState })
        assertTrue(clearResumedState(marked).none { it.resumedState })
        assertSame(list, clearResumedState(list))
    }

    @Test
    fun theSwitchIsHiddenWithAServerThatDoesNotSendIt() {
        assertNull(parseAutomation("""{"automation":{"case_bank":true}}""")?.taskState)
        assertEquals(true, parseAutomation("""{"automation":{"case_bank":true,"task_state":true}}""")?.taskState)
        assertFalse(parseAutomation("""{"automation":{"case_bank":true,"task_state":false}}""")?.taskState ?: true)
        assertNull(parseAutomation("""{"automation":{"case_bank":true,"task_state":"yes"}}""")?.taskState)
    }
}
