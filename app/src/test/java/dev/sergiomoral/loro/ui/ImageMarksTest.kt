package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.Area
import dev.sergiomoral.loro.ui.components.Point
import dev.sergiomoral.loro.ui.components.areaOf
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ImageMarksTest {
    @Test
    fun `a crop stays inside the image in any drag direction and ignores a mere tap`() {
        assertEquals(Area(0, 10, 50, 90), areaOf(listOf(Point(50f, 500f), Point(-20f, 10f)), 100, 100))
        assertNull(areaOf(listOf(Point(5f, 5f), Point(8f, 8f)), 100, 100))
    }
}
