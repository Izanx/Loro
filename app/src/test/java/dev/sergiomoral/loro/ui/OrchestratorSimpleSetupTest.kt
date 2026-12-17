package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.OrchestratorExecutor
import dev.sergiomoral.loro.data.OrchestratorParticipant
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.OrchestratorSimpleSettings
import dev.sergiomoral.loro.data.OrchestratorTemplate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** CAP-29: the simple orchestrator settings keep old profiles as they were and fill in the rest. */
class OrchestratorSimpleSetupTest {
    private val simple = OrchestratorSimpleSettings(
        roleAptitudes = mapOf("simple" to mapOf("interfaz" to 2), "all" to mapOf("interfaz" to 3), "complex" to mapOf("interfaz" to 5)),
        deducedCapabilities = mapOf("plan" to mapOf("build_and_test" to "no"), "auto" to mapOf("build_and_test" to "unknown")),
    )

    @Test
    fun oldProfileKeepsItsDefaultFirstAndCustomReserve() {
        val old = OrchestratorProfile(
            principal = OrchestratorParticipant("claude"),
            minExecutorRemainingPercent = 20,
            fallbackEngines = listOf("codex"),
            executors = listOf(OrchestratorExecutor(id = "codex-1", engine = "codex"),
                OrchestratorExecutor(id = "claude-1", engine = "claude", default = true)),
        )
        val draft = OrchestratorSimpleSetup.initialDraft(old, listOf("claude", "codex"))
        assertEquals(listOf("claude-1", "codex-1"), draft.executors.map { it.id })
        assertEquals(listOf(true, false), draft.executors.map { it.default })
        assertEquals("", draft.quotaReserve)
        assertEquals(false, draft.fallbackAuto)
    }

    @Test
    fun untouchedReservesReadAsNothingAndNoBackupsAsAutomatic() {
        val draft = OrchestratorSimpleSetup.initialDraft(OrchestratorProfile(principal = OrchestratorParticipant("claude")), listOf("claude"))
        assertEquals("none", draft.quotaReserve)
        assertEquals(true, draft.fallbackAuto)
        assertEquals("Default", draft.name)
    }

    @Test
    fun roleSetsItsStartingSkills() {
        val worker = OrchestratorExecutor(id = "codex-1", engine = "codex", aptitudes = mapOf("interfaz" to 4), role = "all")
        assertEquals(mapOf("interfaz" to 5), OrchestratorSimpleSetup.withRole(worker, "complex", simple).aptitudes)
        // Choosing the same role again keeps the skills the ratings adjusted.
        assertEquals(worker, OrchestratorSimpleSetup.withRole(worker, "all", simple))
    }

    @Test
    fun savedProfileMarksTheFirstAsDefault() {
        val draft = OrchestratorProfile(principal = OrchestratorParticipant("claude"), executors = listOf(
            OrchestratorExecutor(id = "codex-1", engine = "codex", model = "m"), OrchestratorExecutor(id = "claude-1", engine = "claude", default = true)))
        val saved = OrchestratorSimpleSetup.forSave(draft, "Mine")
        assertEquals(listOf(true, false), saved.executors.map { it.default })
        assertEquals("codex", saved.executor?.engine)
        assertEquals("Mine", saved.name)
        assertEquals(true, saved.fallbackAuto)
    }

    @Test
    fun templateKeepsTheNameAndFillsSkills() {
        val template = OrchestratorTemplate("mixed", "Mix", "", OrchestratorProfile(
            principal = OrchestratorParticipant("claude"), quotaReserve = "none", fallbackAuto = true,
            executors = listOf(OrchestratorExecutor(id = "claude-1", engine = "claude", role = "complex", default = true))))
        val draft = OrchestratorSimpleSetup.fromTemplate(template, simple, "Mine")
        assertEquals("Mine", draft.name)
        assertEquals(mapOf("interfaz" to 5), draft.executors.single().aptitudes)
    }

    @Test
    fun newExecutorIsForEverythingWithAFreeId() {
        val team = listOf(OrchestratorExecutor(id = "codex-1", engine = "codex", default = true))
        val added = OrchestratorSimpleSetup.newExecutor(team, "codex", simple)
        assertEquals("codex-2", added.id)
        assertEquals("all", added.role)
        assertFalse(added.default)
        assertTrue(OrchestratorSimpleSetup.newExecutor(emptyList(), "codex", simple).default)
    }

    @Test
    fun deducedCapabilityLabel() {
        assertEquals("No (read only)", OrchestratorSimpleSetup.deducedLabel(simple, "plan", "build_and_test"))
        assertEquals("Not known", OrchestratorSimpleSetup.deducedLabel(simple, "auto", "build_and_test"))
        assertNull(OrchestratorProfile().fallbackAuto)
    }
}
