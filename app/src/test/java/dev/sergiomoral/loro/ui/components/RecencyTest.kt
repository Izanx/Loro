package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.AppLanguage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RecencyTest {
    private val now = 1_800_000_000L

    @Test
    fun `labels are at most four characters`() {
        AppLanguage.choose("es")
        val cases = mapOf(
            0L to "0m", 5 * 60L to "5m", 31 * 60L to "31m", 3600L to "1h", 4 * 3600L to "4h", 18 * 3600L to "18h",
            86_400L to "1d", 5 * 86_400L to "5d", 7 * 86_400L to "1s", 60 * 86_400L to "2me", 400 * 86_400L to "12me",
        )
        for ((age, expected) in cases) assertEquals(expected, lastUseLabel(now - age, now))
        assertTrue(cases.values.all { it.length <= 4 })
    }

    @Test
    fun `months and weeks follow the language`() {
        AppLanguage.choose("en")
        assertEquals("1w", lastUseLabel(now - 8 * 86_400L, now))
        assertEquals("2mo", lastUseLabel(now - 65 * 86_400L, now))
        AppLanguage.choose("es")
    }

    @Test
    fun `unknown date gives no label`() {
        assertEquals("", lastUseLabel(0, now))
    }

    @Test
    fun `sorts by date or name, pinned first and no date last`() {
        data class Item(val name: String, val time: Long, val pinned: Boolean = false)
        val items = listOf(Item("beta", 100), Item("alfa", 300), Item("gamma", 0), Item("zeta", 200, pinned = true))
        fun order(mode: SortMode) = sortedBy(items, mode, { it.name }, { it.time }, { it.pinned }).map { it.name }
        assertEquals(listOf("zeta", "alfa", "beta", "gamma"), order(SortMode.RECENT))
        assertEquals(listOf("zeta", "beta", "alfa", "gamma"), order(SortMode.OLDEST))
        assertEquals(listOf("zeta", "alfa", "beta", "gamma"), order(SortMode.NAME_ASC))
        assertEquals(listOf("zeta", "gamma", "beta", "alfa"), order(SortMode.NAME_DESC))
    }
}
