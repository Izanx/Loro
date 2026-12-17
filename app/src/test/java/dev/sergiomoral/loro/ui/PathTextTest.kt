package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.looksLikePath
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PathTextTest {
    @Test
    fun onlyAPathAloneIsCutFromTheStart() {
        assertTrue(looksLikePath("/Users/me/project/src/Main.kt"))
        assertTrue(looksLikePath("app/src/Main.kt"))
        assertFalse(looksLikePath("cd /Users/me; ls"))
        assertFalse(looksLikePath("Main.kt"))
    }
}
