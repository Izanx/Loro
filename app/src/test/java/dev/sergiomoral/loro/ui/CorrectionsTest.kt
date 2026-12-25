package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.data.parseAutomation
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CorrectionsTest {
    @Test
    fun theSwitchIsHiddenWithAServerThatDoesNotSendIt() {
        assertNull(parseAutomation("""{"automation":{"case_bank":true}}""")?.learnCorrections)
        assertEquals(true, parseAutomation("""{"automation":{"case_bank":true,"learn_corrections":true}}""")?.learnCorrections)
    }

    @Test
    fun aLearnedProposalCarriesItsReasons() {
        val entry = Json { ignoreUnknownKeys = true }.decodeFromString(MemoryEntry.serializer(),
            """{"id":"a","scope":"project","category":"preferencia","text":"No toques la API","origin":"learned",
               "learned_from":[{"reason":"cambió la API","at":"2026-12-20T10:00:00+00:00"},{"reason":"otra vez la API","at":"2026-12-20T11:00:00+00:00"}]}""")
        assertEquals(2, entry.learnedFrom.size)
        assertEquals("cambió la API", entry.learnedFrom[0].reason)
    }

    @Test
    fun theReasonHasTheServerLimit() {
        assertEquals(300, MAX_WHY)
    }
}
