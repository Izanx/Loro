package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.automaticVariable
import dev.sergiomoral.loro.ui.components.fillTemplate
import dev.sergiomoral.loro.ui.components.templateVariables
import org.junit.Assert.assertEquals
import org.junit.Test

class PromptTemplateTest {
    @Test
    fun `variables are found once and filled everywhere`() {
        val template = "Revisa {{ archivo }} en {{rama}}; {{archivo}} otra vez. Un {json} no cuenta."
        assertEquals(listOf("archivo", "rama"), templateVariables(template))
        assertEquals(
            "Revisa a.kt en main; a.kt otra vez. Un {json} no cuenta.",
            fillTemplate(template, mapOf("archivo" to "a.kt", "rama" to "main")),
        )
        assertEquals("branch", automaticVariable("Rama"))
    }
}
