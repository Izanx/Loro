package dev.sergiomoral.loro.ui.components

import org.junit.Test
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull

class PreviewNavigationTest {
    private val local = PreviewAddress.Local(5173, "")

    @Test
    fun aLinkInsideTheMacPageKeepsThePortAndTakesThePath() {
        val logical = logicalAddressOf("https://mac/preview/T/docs/b", "https://mac/preview/T/", local)
        assertEquals(PreviewAddress.Local(5173, "docs/b").address(), logical)
    }

    @Test
    fun aLinkToAnotherSiteBecomesAWebAddress() {
        val logical = logicalAddressOf("https://example.org/x", "https://mac/preview/T/", local)
        assertEquals(PreviewAddress.parse("https://example.org/x")?.address(), logical)
    }

    @Test
    fun blankPagesAreIgnored() {
        assertNull(logicalAddressOf("about:blank", "", null))
        assertNull(logicalAddressOf("", "", null))
    }

    @Test
    fun theAddressAskedForIsOpenedOrSelected() {
        val wanted = PreviewAddress.Local(3000, "").address()
        assertEquals(listOf(wanted, "x") to 0, initialTabs(listOf("", "x") to 0, 3000, ""))
        assertEquals(listOf(wanted) to 0, initialTabs(listOf(wanted) to 0, 3000, ""))
        assertEquals(listOf("a", wanted) to 1, initialTabs(listOf("a") to 0, 3000, ""))
    }
}
