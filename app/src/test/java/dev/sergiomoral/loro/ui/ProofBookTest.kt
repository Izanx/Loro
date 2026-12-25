package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ProofBook
import dev.sergiomoral.loro.data.ProofClaim
import dev.sergiomoral.loro.data.ProofWarning
import dev.sergiomoral.loro.data.TranscriptMessage
import dev.sergiomoral.loro.data.WsEvent
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ProofBookTest {
    private val json = Json { ignoreUnknownKeys = true }
    private val book = """{"claims":[{"kind":"tests","text":"Las pruebas pasan.","state":"failed","command":"pytest",
        "exit_code":1,"label":"Pruebas: la última vez falló"}],"warnings":[{"kind":"fixed_in_tests",
        "files":["tests/test_a.py"],"label":"Una prueba falló…"}],"summary":{"verified":0,"unproven":1}}"""

    @Test
    fun theEndOfTheTurnAndTheHistoryBringTheBook() {
        val done = json.decodeFromString<WsEvent>("""{"type":"done","proof":$book}""")
        assertEquals("failed", done.proof?.claims?.single()?.state)
        assertEquals(1, done.proof?.claims?.single()?.exitCode)
        assertEquals(listOf("tests/test_a.py"), done.proof?.warnings?.single()?.files)
        val loaded = json.decodeFromString<TranscriptMessage>("""{"role":"assistant","text":"x","proof":$book}""")
        assertEquals("Pruebas: la última vez falló", loaded.proof?.claims?.single()?.label)
        assertNull(json.decodeFromString<TranscriptMessage>("""{"role":"assistant","text":"x"}""").proof)
    }

    @Test
    fun everyStateHasItsToneAndAnUnknownOneIsLeftOut() {
        assertEquals(ProofTone.Good, proofTone("verified"))
        assertEquals(ProofTone.Bad, proofTone("failed"))
        assertEquals(ProofTone.Doubt, proofTone("masked"))
        assertEquals(ProofTone.Doubt, proofTone("partial"))
        assertEquals(ProofTone.Doubt, proofTone("stale"))
        assertEquals(ProofTone.Unknown, proofTone("unverified"))
        assertNull(proofTone("something new"))
    }

    @Test
    fun theHeadingCountsProvenAndNotProven() {
        val claims = listOf(ProofClaim(state = "verified"), ProofClaim(state = "stale"), ProofClaim(state = "weird"))
        assertEquals("Libro de pruebas · probado: 1 · sin probar: 1", proofHeading(ProofBook(claims = claims)))
        assertEquals("Libro de pruebas", proofHeading(ProofBook(warnings = listOf(ProofWarning(kind = "tests_edited")))))
    }
}
