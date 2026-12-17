package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.BatchSummary
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test

class BatchSummaryLineTest {
    private val busy = BatchSummary(
        index = 3, seconds = 720, tokens = 84_000, delegations = 5, appliedAuto = 4, appliedByHand = 1,
        retries = 1, parallelism = 1.8, maxParallel = 3,
    )
    private val rough = BatchSummary(
        index = 1, seconds = 40, tokens = 1_250_000, delegations = 1, appliedAuto = 1, failed = 1, notLaunched = 2,
        running = 2, parallelism = 0.6,
    )

    @After
    fun backToSpanish() = AppLanguage.choose("es")

    @Test
    fun `spanish line as in the web`() {
        AppLanguage.choose("es")
        assertEquals("Tanda 3 · 12 min · 84k tokens · 5 encargos (4 solos, 1 a mano) · 1 repetición · paralelo ×1,8", batchLine(busy))
        assertEquals(
            "Tanda 1 · 40 s · 1,3M tokens · 1 encargo (1 solo, 1 con error, 2 sin lanzar, 2 en marcha) · paralelo ×0,6",
            batchLine(rough),
        )
    }

    @Test
    fun `english line as in the web`() {
        AppLanguage.choose("en")
        assertEquals("Batch 3 · 12 min · 84k tokens · 5 tasks (4 alone, 1 by hand) · 1 retry · parallel ×1.8", batchLine(busy))
        assertEquals(
            "Batch 1 · 40 s · 1.3M tokens · 1 task (1 alone, 1 with errors, 2 not launched, 2 still working) · parallel ×0.6",
            batchLine(rough),
        )
    }

    @Test
    fun `durations and token counts`() {
        assertEquals("59 s", batchDuration(59))
        assertEquals("1 min", batchDuration(60))
        assertEquals("1 h 5 min", batchDuration(3_900))
        assertEquals("850", batchTokens(850))
        assertEquals("12k", batchTokens(12_400))
    }

    @Test
    fun `several of each use the plural`() {
        AppLanguage.choose("es")
        val many = BatchSummary(index = 2, seconds = 120, tokens = 0, delegations = 3, failed = 3, retries = 2, parallelism = 1.0)
        assertEquals("Tanda 2 · 2 min · 0 tokens · 3 encargos (3 con error) · 2 repeticiones · paralelo ×1,0", batchLine(many))
    }
}
