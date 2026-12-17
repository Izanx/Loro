package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RememberedStateTest {
    @Test
    fun `a global choice is kept and nothing is stored before the owner chooses`() {
        val store = MemoryRememberedStore()
        val choices = RememberedChoices(store)
        assertNull(choices.flag("queue_folded"))
        choices.setFlag("queue_folded", true)
        // A new view over the same store (the app reopened) reads the same choice.
        assertEquals(true, RememberedChoices(store).flag("queue_folded"))
        choices.setNumber("editor_font_sp", 17f)
        assertEquals(17f, RememberedChoices(store).number("editor_font_sp"))
    }

    @Test
    fun `item choices keep only the newest ones past the cap`() {
        val store = MemoryRememberedStore()
        val choices = RememberedChoices(store, cap = 3)
        listOf("a", "b", "c").forEach { choices.setItemFlag(it, true) }
        choices.setItemFlag("a", false) // touched again: now the newest
        choices.setItemFlag("d", true)
        assertNull(choices.itemFlag("b"))
        assertEquals(false, choices.itemFlag("a"))
        assertEquals(true, choices.itemFlag("c"))
        assertEquals(true, choices.itemFlag("d"))
        assertEquals(listOf("c", "a", "d"), store.order())
        assertEquals(3, store.flags.size)
    }

    @Test
    fun `the default cap is 300`() {
        val store = MemoryRememberedStore()
        val choices = RememberedChoices(store)
        repeat(ITEM_CAP + 20) { choices.setItemFlag("m$it", true) }
        assertEquals(ITEM_CAP, store.order().size)
        assertEquals(ITEM_CAP, store.flags.size)
        assertNull(choices.itemFlag("m0"))
        assertEquals(true, choices.itemFlag("m${ITEM_CAP + 19}"))
    }

    @Test
    fun `touching moves a key to the end and reports what falls out`() {
        assertEquals(listOf("b", "a") to emptyList<String>(), touchRecent(listOf("a", "b"), "a", cap = 5))
        assertEquals(listOf("b", "c") to listOf("a"), touchRecent(listOf("a", "b"), "c", cap = 2))
    }

    @Test
    fun `a message keeps its print across reloads and changes with its text`() {
        val first = messageFingerprint("ASSISTANT", "Hecho.  ")
        assertEquals(first, messageFingerprint("ASSISTANT", "Hecho."))
        assertNotEquals(first, messageFingerprint("ASSISTANT", "Hecho!"))
        assertNotEquals(first, messageFingerprint("USER", "Hecho."))
    }

    @Test
    fun `a message part has a key only inside a conversation and once the message is stable`() {
        assertEquals("claude:c1/m/steps", messageItemKey("claude:c1", "m", "steps"))
        assertNull(messageItemKey(null, "m", "steps"))
        assertNull(messageItemKey("claude:c1", null, "steps"))
        assertTrue(messageItemKey("a:1", "m", "x") != messageItemKey("a:2", "m", "x"))
        assertFalse(messageItemKey("a:1", "m", "x").isNullOrBlank())
    }
}
