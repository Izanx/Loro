package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ContractCheck
import dev.sergiomoral.loro.data.ContractCriterion
import dev.sergiomoral.loro.data.ContractDraft
import dev.sergiomoral.loro.data.TaskContract
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ContractTest {
    private val json = Json { ignoreUnknownKeys = true }

    @Test
    fun blankRowsAreDroppedAndHalfRowsStopTheStart() {
        val rows = listOf(ContractCriterion(" Pasa ", " pytest "), ContractCriterion("", ""))
        assertEquals(listOf(ContractCriterion("Pasa", "pytest")), completeCriteria(rows))
        assertNull(completeCriteria(listOf(ContractCriterion("Sin orden", ""))))
        assertNull(completeCriteria(listOf(ContractCriterion("", ""))))
    }

    @Test
    fun aFailedCommandSaysItsCode() {
        assertEquals("pytest", contractCommandLine(ContractCheck(command = "pytest", ok = true)))
        assertEquals("test -f a · código 1", contractCommandLine(ContractCheck(command = "test -f a", ok = false, code = 1)))
    }

    @Test
    fun theServerShapesAreRead() {
        val card = json.decodeFromString<TaskContract>(
            """{"status":"active","round":1,"max_rounds":3,"passed":1,"total":2,"heading":"Contrato · 1 de 2 cumplidos",
               "line":"x","results":[{"text":"a","command":"true","ok":true,"code":0,"output":""}],"extra":1}""")
        assertEquals(3, card.maxRounds)
        assertEquals("Contrato · 1 de 2 cumplidos", card.heading)
        val draft = json.decodeFromString<ContractDraft>("""{"ok":true,"criteria":[{"text":"a","command":"b"}],"source":"model"}""")
        assertEquals("model", draft.source)
    }
}
