package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.parseAutomation
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DayAfterSettingTest {
    @Test
    fun theReviewIsHiddenWithAServerThatDoesNotSendIt() {
        val old = parseAutomation("""{"automation":{"case_bank":true}}""")
        assertNull(old?.dayAfter)
        assertEquals(emptyList<Pair<String, String>>(), old?.dayAfterEngines)
    }

    @Test
    fun readsTheChoiceTheCountAndTheEngines() {
        val setting = parseAutomation(
            """{"automation":{"case_bank":true,"day_after":true,"day_after_engine":"codex","day_after_model":""},
               "automation_status":{"day_after_today":2,"day_after_max":6,
               "day_after_engines":[{"id":"claude","name":"Claude Code"},{"id":"codex"},{"name":"no id"}]}}"""
        )
        assertEquals(true, setting?.dayAfter)
        assertEquals("codex", setting?.dayAfterEngine)
        assertEquals("", setting?.dayAfterModel)
        assertEquals(2, setting?.dayAfterToday)
        assertEquals(listOf("claude" to "Claude Code", "codex" to "codex"), setting?.dayAfterEngines)
    }
}
