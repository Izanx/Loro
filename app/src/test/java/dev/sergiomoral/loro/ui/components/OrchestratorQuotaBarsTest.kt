package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.OrchestratorExecutor
import dev.sergiomoral.loro.data.OrchestratorParticipant
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.ParticipantQuota
import dev.sergiomoral.loro.data.ParticipantQuotas
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OrchestratorQuotaBarsTest {
    private val profile = OrchestratorProfile(
        principal = OrchestratorParticipant(engine = "claude", model = "opus"),
        executors = listOf(
            OrchestratorExecutor(id = "sonnet", engine = "claude", model = "sonnet"),
            OrchestratorExecutor(id = "codex", engine = "codex", model = ""),
        ),
    )

    @Test
    fun showsThePrincipalAndEveryExecutorWithTheirModel() {
        val quotas = ParticipantQuotas(
            principal = ParticipantQuota(percent = 80),
            executors = mapOf("sonnet" to ParticipantQuota(percent = 12, belowReserve = true)),
        )
        val entries = quotaBarEntries(profile, quotas)
        assertEquals(listOf("opus", "sonnet", "codex"), entries.map { it.label })
        assertEquals(80, entries[0].quota?.percent)
        assertEquals(true, entries[1].quota?.belowReserve)
        assertNull(entries[2].quota)
    }

    @Test
    fun theScreenReaderHearsTheResetInTheAppLanguage() {
        dev.sergiomoral.loro.ui.i18n.AppLanguage.choose("es")
        val resetAt = java.time.OffsetDateTime.now().plusHours(3).toString()
        val said = ParticipantQuota(percent = 8, resetAt = resetAt).describe("haiku")
        assertTrue(said, said.startsWith("haiku: 8%, Reinicia en "))
    }

    @Test
    fun worksBeforeTheServerSendsAnyQuota() {
        assertEquals(3, quotaBarEntries(profile, null).size)
    }
}
