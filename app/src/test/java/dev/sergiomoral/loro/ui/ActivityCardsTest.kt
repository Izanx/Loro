package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ActivityCost
import dev.sergiomoral.loro.data.CostPart
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ActivityCardsTest {
    @Test
    fun tokensAreAbbreviated() {
        assertEquals("15.2M", activityTokens(15_200_000))
        assertEquals("1.3K", activityTokens(1_300))
        assertEquals("999", activityTokens(999))
        assertEquals("2B", activityTokens(2_000_000_000))
        assertEquals("1K", activityTokens(1_000))
        assertEquals("0", activityTokens(0))
    }

    @Test
    fun quotaAboveOneHundredIsCapped() {
        assertEquals(">100 %", activityQuota(139))
        assertEquals(">100 %", activityQuota(107))
        assertEquals("≈100 %", activityQuota(100))
        assertEquals("≈42 %", activityQuota(42))
    }

    @Test
    fun durationsReadShort() {
        val start = "2026-12-15T10:00:00Z"
        assertEquals("45 s", activityDuration(start, "2026-12-15T10:00:45Z", 0))
        assertEquals("12 min", activityDuration(start, "2026-12-15T10:12:10Z", 0))
        assertEquals("2 h 05 min", activityDuration(start, "2026-12-15T12:05:00Z", 0))
        assertEquals("", activityDuration("", "", 1))
        assertEquals("3 min", activityDuration(start, null, java.time.Instant.parse("2026-12-15T10:03:00Z").toEpochMilli()))
    }

    @Test
    fun aTitleIsShortAndNeverAnInternalPrompt() {
        assertEquals("Analiza la documentación", activityShortTitle("[Informes de 1 encargos en paralelo — ronda 1 de 3]\nAnaliza la documentación"))
        assertEquals("Orquestación", activityShortTitle("[Revisión final del cambio, por otro agente]", "Orquestación"))
        val long = activityShortTitle("Rama sprint/09-publicacion " + "x".repeat(200))
        assertEquals(60, long.length)
        assertTrue(long.endsWith("…"))
    }

    @Test
    fun manyTasksShowThreeAndFoldTheRest() {
        val rows = listOf(1, 2, 3, 4, 5)
        assertEquals(listOf(1, 2, 3) to 2, splitTasks(rows, open = false))
        assertEquals(rows to 0, splitTasks(rows, open = true))
        assertEquals(listOf(1, 2) to 0, splitTasks(listOf(1, 2), open = false))
    }

    @Test
    fun theBreakdownIsAListWithProportionalBars() {
        val cost = ActivityCost(
            tokens = 14_100_000, principalTokens = 3_600_000,
            executors = listOf(CostPart(id = "haiku-2", tokens = 1_300_000), CostPart(id = "sonnet", tokens = 9_200_000)),
        )
        val rows = activityBreakdown(cost, "Principal")
        assertEquals(listOf("sonnet", "Principal", "haiku-2"), rows.map { it.name })
        assertEquals(100, rows[0].share)
        assertTrue(rows[1].share > rows[2].share)
        assertTrue(rows[1].principal)
    }

    @Test
    fun anExecutorKeepsItsColour() {
        assertEquals(activityColorIndex("sonnet-1", 5), activityColorIndex("sonnet-1", 5))
        assertTrue(activityColorIndex("x", 5) in 0 until 5)
    }
}
