package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.clampPan
import org.junit.Assert.assertEquals
import org.junit.Test

class ZoomableImageTest {
    @Test
    fun `a fitted image does not move and a zoomed one stops at its edges`() {
        assertEquals(0f to 0f, clampPan(50f, -50f, 1f, 1000, 2000))
        assertEquals(500f to -1000f, clampPan(900f, -1500f, 2f, 1000, 2000))
    }
}
