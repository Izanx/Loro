package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsIndexTest {
    private val spanish = mapOf("Token counter" to "Contador de tokens")

    @Test fun `finds a setting by its english or translated name`() {
        val tr = { text: String -> spanish[text] ?: text }
        assertEquals(SettingsSection.Chat, searchSettings("counter", tr).single().section)
        assertEquals(SettingsSection.Chat, searchSettings("contador", tr).single().section)
    }

    @Test fun `one letter or nothing finds nothing`() {
        assertTrue(searchSettings("t", { it }).isEmpty())
        assertTrue(searchSettings("  ", { it }).isEmpty())
    }
}
