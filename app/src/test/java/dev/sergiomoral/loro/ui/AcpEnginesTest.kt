package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AcpCatalog
import dev.sergiomoral.loro.data.ModelsResponse
import dev.sergiomoral.loro.ui.components.acpAgentDetail
import dev.sergiomoral.loro.ui.components.acpShown
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** «More engines (ACP)» and the «Local» models (block 12): what the server sends is read. */
class AcpEnginesTest {
    private val json = Json { ignoreUnknownKeys = true }

    @Test
    fun readsTheCatalogueAndLeavesOutTheTakenNames() {
        val data = json.decodeFromString<AcpCatalog>(
            """{"agents": [
                {"id": "gemini", "name": "Gemini CLI", "vendor": "Google", "site": "https://x", "bin": "gemini",
                 "command": "gemini --acp", "installed": true, "added": true, "taken": false},
                {"id": "goose", "name": "goose", "vendor": "Block", "command": "goose acp", "installed": false,
                 "added": false, "taken": false},
                {"id": "kiro", "name": "Kiro", "command": "kiro-cli acp", "taken": true}],
               "snapshot": "2026-12-22", "registry": "https://cdn"}"""
        )
        assertEquals("2026-12-22", data.snapshot)
        assertEquals(listOf("gemini", "goose"), acpShown(data).map { it.id })
        val detail = acpAgentDetail(data.agents[0])
        assertTrue(detail.startsWith("gemini --acp · "))
        assertFalse(acpAgentDetail(data.agents[1]).contains(" · Added"))
    }

    @Test
    fun aLocalModelIsMarkedAndTheRestAreNot() {
        val data = json.decodeFromString<ModelsResponse>(
            """{"models": [{"id": "ollama/qwen3:8b", "name": "ollama/qwen3:8b", "local": true},
                           {"id": "groq/gpt", "name": "groq/gpt"}]}"""
        )
        assertEquals(listOf(true, false), data.models.map { it.local })
    }
}
