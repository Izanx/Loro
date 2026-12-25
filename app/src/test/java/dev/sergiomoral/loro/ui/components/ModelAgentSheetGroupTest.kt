package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ModelItem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ModelAgentSheetGroupTest {
    private val groups = groupBaseModels(
        listOf(
            ModelItem("gpt-a-low", "Model A (Low)"),
            ModelItem("gpt-a-high", "Model A (High)"),
            ModelItem("gpt-b-low", "Model B (Low)"),
            ModelItem("gpt-b-high", "Model B (High)"),
        ),
        engineId = "codex",
    )

    @Test
    fun anActiveModelMissingFromTheListShowsNoLevels() {
        assertNull(activeBaseGroupOf(groups, "gpt-renamed"))
        assertNull(activeBaseGroupOf(groups, ""))
    }

    @Test
    fun theNamesOfTheEngineAreShownWhole() {
        val names = groupBaseModels(listOf(
            ModelItem("default", "Default (recommended) · Opus 5.5"),
            ModelItem("claude-opus-5-6@high", "Opus 5.6 (high)", alias = "opus@high"),
            ModelItem("gemini-pro-orchestrator", "Orchestrator (Carbon)"),
        ), engineId = "claude").map { it.baseName to it.family }
        assertEquals(listOf("Default (recommended) · Opus 5.5" to "Claude", "Opus 5.6" to "Claude",
            "Orchestrator (Carbon)" to "Orchestrator"), names)
    }

    @Test
    fun theLevelsAreThoseOfTheActiveModel() {
        assertEquals("Model B", activeBaseGroupOf(groups, "gpt-b-high")?.baseName)
        assertEquals("Model A", activeBaseGroupOf(groups, "gpt-a-low")?.baseName)
    }
}
