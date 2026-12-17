package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.QuotaItem
import dev.sergiomoral.loro.data.UsageResponse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** C-23 (REV-071): the screen paints the number and window the server decides; the rule lives only on the server. */
class QuotaScopeTest {
    private val quotas = listOf(
        QuotaItem("Claude", "5h", 80),
        QuotaItem("Claude", "Semanal", 10),
        QuotaItem("Claude", "Semanal (Opus)", 0, modelScope = "opus"),
    )

    @Test
    fun paintsTheNumberAndWindowTheServerSends() {
        val usage = UsageResponse(quotas, availablePercent = 80, limiting = quotas[0])
        val counted = countedQuotaOf(usage)
        assertEquals(80, counted?.percent)
        assertEquals("5h", counted?.window?.window)
    }

    @Test
    fun doesNotApplyAnyRuleOfItsOwn() {
        // The server says 80 with the 5 h window: the client must not pick the 10 % weekly window itself.
        val usage = UsageResponse(quotas, availablePercent = 80, limiting = quotas[0])
        assertEquals(80, countedQuotaOf(usage)?.percent)
    }

    @Test
    fun noWindowCountingIsUnknownNotAnotherWindowsNumber() {
        assertNull(countedQuotaOf(UsageResponse(quotas, availablePercent = null, limiting = null)))
    }

    @Test
    fun serverWithoutTheCountingFieldsShowsTheLowestWindowWithoutFloor() {
        val old = UsageResponse(quotas, countsOnServer = false)
        val counted = countedQuotaOf(old)
        assertEquals(0, counted?.percent)
        assertEquals("Semanal (Opus)", counted?.window?.window)
        val lowest = countedQuotaOf(UsageResponse(quotas.take(2), countsOnServer = false))
        assertEquals(10, lowest?.percent)
        assertEquals("Semanal", lowest?.window?.window)
    }

    @Test
    fun percentOutOfRangeIsClamped() {
        assertEquals(100, countedQuotaOf(UsageResponse(quotas, availablePercent = 140, limiting = quotas[0]))?.percent)
    }
}
