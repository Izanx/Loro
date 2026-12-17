package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ImageFilesTest {
    @Test
    fun onlySingleImagePathsOpenTheViewer() {
        assertTrue(isImagePath("/a/interno/capturas/tray icon.PNG"))
        assertTrue(isImagePath("photo.jpeg"))
        assertFalse(isImagePath("notes.md"))
        assertFalse(isImagePath("cat a.txt\nls b.png"))
        assertEquals(1, imageSampleSize(1260, 2800))
        assertEquals(4, imageSampleSize(12000, 400))
    }
}
