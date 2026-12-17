package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Test

class MisleadingLinkTest {
    @Test
    fun aLabelThatNamesAnotherSiteShowsTheRealHost() {
        assertEquals(" (evil.example)", misleadingLinkNote("https://banco.es", "https://evil.example/x"))
        assertEquals(" (evil.example)", misleadingLinkNote("banco.es/login", "https://evil.example"))
    }

    @Test
    fun anHonestOrPlainLabelAddsNothing() {
        assertEquals("", misleadingLinkNote("https://banco.es", "https://www.banco.es/a"))
        assertEquals("", misleadingLinkNote("banco.es", "https://app.banco.es"))
        assertEquals("", misleadingLinkNote("see the docs", "https://evil.example"))
        assertEquals("", misleadingLinkNote("v1.2 notes", "https://evil.example"))
    }
}
