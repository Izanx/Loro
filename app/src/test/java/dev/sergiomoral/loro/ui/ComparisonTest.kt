package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.Comparisons
import dev.sergiomoral.loro.data.conclusionText
import dev.sergiomoral.loro.ui.components.figureLines
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** «Compare models» (block 11): what the server sends is read, and the winner is marked. */
class ComparisonTest {
    private val json = Json { ignoreUnknownKeys = true }
    private val sample = """
        {"reports": [{"id": "r1", "project": "/p/app", "origin": "new_model", "started": "2026-12-22T03:10", "repetitions": 2,
          "sides": [{"key": "codex:new", "engine": "codex", "model": "new", "label": "Codex · new"},
                    {"key": "codex:", "engine": "codex", "model": "", "label": "Codex · default"}],
          "cases": [{"id": "c1", "request": "fix it", "checks": ["test"]}], "left_out": 2, "not_reproducible": 1,
          "runs": [], "verdict": {"figures": {"codex:new": {"runs": 2, "passed": 2, "seconds": 120, "tokens": 10,
            "minutes_each": 1.0, "tokens_each": 5}}, "stable": true, "conclusion": "wins", "winner": "codex:new"},
          "proposal": {"model": "new", "engine": "codex", "posts": [{"id": "p1", "name": "Guard"}], "state": "open"},
          "headline": "Codex · new beat Codex · default"}],
         "running": {"id": "r2", "done": 3, "total": 8}, "calibrated": true, "enabled": false, "pending": [],
         "max_cases": 6, "repetitions": 2}
    """.trimIndent()

    @Test
    fun readsTheReportsAndTheRunningOne() {
        val data = json.decodeFromString<Comparisons>(sample)
        val report = data.reports.single()
        assertEquals(3, data.running?.done)
        assertEquals(2, report.leftOut)
        assertEquals(1, report.notReproducible)
        assertEquals("Guard", report.proposal?.posts?.single()?.name)
        assertEquals(1.0, report.verdict.figures["codex:new"]?.minutesEach ?: 0.0, 0.0)
    }

    @Test
    fun theWinnerIsMarkedAndAModelWithoutFiguresSaysSo() {
        val lines = figureLines(json.decodeFromString<Comparisons>(sample).reports.single())
        assertTrue(lines[0].first.startsWith("★ Codex · new"))
        assertTrue(lines[0].second)
        assertFalse(lines[1].second)
        assertTrue(lines[1].first.contains("sin medir"))
    }

    @Test
    fun everyConclusionHasItsOwnWords() {
        val words = listOf("calibration", "orientative", "nothing", "wins", "tie", "stopped", "").map(::conclusionText)
        assertEquals(words.size, words.toSet().size)
    }
}
