package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.OrchestrationMessage
import dev.sergiomoral.loro.data.OrchestrationVersion
import dev.sergiomoral.loro.data.OrchestrationVersions
import dev.sergiomoral.loro.data.VersionCandidate
import dev.sergiomoral.loro.data.VersionsPreview
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 67: «Several versions» as the app reads, describes and resolves it. */
class OrchestrationVersionsTest {
    private val json = Json { ignoreUnknownKeys = true }
    private val name = { id: String -> mapOf("codex" to "Codex", "agy" to "Antigravity")[id] ?: id }

    private val set = OrchestrationVersions(
        id = "s1", status = "pending", recommended = 2,
        items = listOf(
            OrchestrationVersion(n = 1, executorId = "c1", engine = "codex", model = "gpt"),
            OrchestrationVersion(n = 2, executorId = "a1", engine = "agy"),
        ),
    )

    @After
    fun backToSpanish() = AppLanguage.choose("es")

    @Test
    fun theServerSetIsRead() {
        val raw = """{"type":"versions","versions":{"id":"s1","status":"pending","recommended":2,"recommendation":"RECOMIENDO: 2",
            "reviewer":{"engine":"claude","executor_id":"r1"},"items":[{"n":1,"engine":"codex","files":["a.py"],
            "stat":{"files":1,"added":3,"removed":1},"summary":"a.py +3 −1","check":"`make`: OK","usage":{"total_tokens":120},
            "diff_clipped":true,"copy":{"root":"/tmp/x"}}]}}"""
        val ev = json.decodeFromString<OrchestrationEvent>(raw)
        val item = ev.versions!!.items.single()
        assertEquals(Triple(1, 3, 1), Triple(item.stat.files, item.stat.added, item.stat.removed))
        assertEquals(120L, item.usage?.totalTokens)
        assertTrue(item.diffClipped)
        assertEquals("claude", ev.versions!!.reviewer.engine)
        val saved = json.decodeFromString<OrchestrationMessage>("""{"role":"principal","text":"x","meta":{"versions":{"id":"s1","status":"applied","chosen":1}}}""")
        assertEquals(1, saved.meta.versions?.chosen)
    }

    @Test
    fun theUserDecidesAndTheStatusSaysWhatHappened() {
        AppLanguage.choose("en")
        assertEquals("The reviewer recommends version 2 (Antigravity). You decide.", versionsRecommendationLine(set, name))
        assertEquals("The reviewer did not recommend any. You decide.", versionsRecommendationLine(set.copy(recommended = 0), name))
        assertEquals("Waiting for your choice", versionsStatusText(set))
        assertEquals("Version 1 applied", versionsStatusText(set.copy(status = "applied", chosen = 1)))
        assertEquals("All discarded", versionsStatusText(set.copy(status = "discarded")))
        assertTrue(set.waiting)
        assertFalse(set.copy(status = "applied").waiting)
        assertEquals("Codex · gpt · c1", versionWho(set.items[0], name))
    }

    @Test
    fun theCostNamesEachEngineAndItsQuotaInSpanishToo() {
        val preview = VersionsPreview(counts = listOf(2, 3), versions = listOf(
            VersionCandidate("c1", "codex", remainingPercent = 62), VersionCandidate("a1", "agy"),
        ))
        assertEquals(listOf(2), versionCounts(preview))
        val text = versionsCostText(preview, 2, name)
        assertTrue(text, text.contains("unas 2 veces"))
        assertTrue(text, text.contains("Codex (queda un 62% de cuota), Antigravity (cuota desconocida)"))
    }
}
