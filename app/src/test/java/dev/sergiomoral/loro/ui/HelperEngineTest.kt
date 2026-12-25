package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.parseAutomation
import dev.sergiomoral.loro.ui.components.helperEngineChoices
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class HelperEngineTest {
    @Test
    fun anOlderServerHasNoCardAndNoneIsEmpty() {
        assertNull(parseAutomation("""{"automation":{"case_bank":true}}""")?.helperEngine)
        val none = parseAutomation("""{"automation":{"case_bank":true,"helper_engine":"","helper_model":""}}""")
        assertEquals("", none?.helperEngine)
    }

    @Test
    fun theChoicesAreNoEngineTheInstalledOnesAndAMissingChoiceMarked() {
        val body = """{"automation":{"case_bank":true,"helper_engine":"agy","helper_model":"m"},
            "automation_status":{"day_after_engines":[{"id":"claude","name":"Claude"}]}}"""
        val setting = parseAutomation(body)!!
        assertEquals("m", setting.helperModel)
        val choices = helperEngineChoices(setting)
        assertEquals(listOf("", "claude", "agy"), choices.map { it.first })
        assertEquals("Ninguno", choices.first().second)
        assertEquals("agy · no instalado", choices.last().second)
    }
}
