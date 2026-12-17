package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.uploadFolder
import org.junit.Assert.assertEquals
import org.junit.Test

class UploadFolderTest {
    @Test
    fun `each file of an uploaded folder keeps its place`() {
        assertEquals("docs/fotos/2026", uploadFolder("docs", "fotos/2026/a.jpg"))
        assertEquals("", uploadFolder("", "a.jpg"))
    }
}
