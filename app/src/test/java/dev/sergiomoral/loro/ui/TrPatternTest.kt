package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import org.junit.Assert.assertEquals
import org.junit.Test

class TrPatternTest {
    @Test
    fun theMostSpecificPatternWins() {
        assertEquals("Sin descargar · 563 MB", tr("Not downloaded · 563 MB"))
        assertEquals("Descargado · 12 MB", tr("Downloaded · 12 MB"))
    }
}
