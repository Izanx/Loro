package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.CanaryEngine
import dev.sergiomoral.loro.data.parseAutomation
import dev.sergiomoral.loro.data.parseCanaryStatus
import dev.sergiomoral.loro.ui.components.canaryLine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class EngineCanaryTest {
    @Test
    fun theSwitchIsHiddenWithAServerThatDoesNotSendIt() {
        assertNull(parseAutomation("""{"automation":{"case_bank":true}}""")?.engineCanary)
        assertEquals(false, parseAutomation("""{"automation":{"case_bank":true,"engine_canary":false}}""")?.engineCanary)
    }

    @Test
    fun theLastResultOfEachEngine() {
        val status = parseCanaryStatus(
            """{"enabled":true,"running":true,"last_run":"2026-12-20T04:10:00","engines":{
               "claude":{"name":"Claude Code","version":"2.1.332","verdict":"broken","problems":["answer:no_done"],"diff":{"new_keys":[]}},
               "codex":{"skipped_at":"2026-12-20T04:11:00","refused":"quota","name":"Codex"},
               "agy":"not an object"}}""",
        )!!
        assertTrue(status.running)
        assertEquals(listOf("claude", "codex"), status.engines.map { it.id })
        assertEquals("Claude Code 2.1.332 · Loro no lo entiende", canaryLine(status.engines[0]))
        assertEquals("Codex · Sin comprobar: sin cuota", canaryLine(status.engines[1]))
        assertFalse(parseCanaryStatus("""{"engines":{}}""")!!.running)
        assertNull(parseCanaryStatus("[]"))
    }

    @Test
    fun eachVerdictHasItsWords() {
        fun line(verdict: String, refused: String = "") = canaryLine(CanaryEngine("x", "X", "1.0", verdict, refused))
        assertEquals("X 1.0 · Lo entiende", line("ok"))
        assertEquals("X 1.0 · Su salida cambió", line("changed"))
        assertEquals("X 1.0 · Sin comprobar: estaba trabajando para ti", line("", "busy"))
        assertEquals("X 1.0 · Sin comprobar", line("", "error"))
    }
}
