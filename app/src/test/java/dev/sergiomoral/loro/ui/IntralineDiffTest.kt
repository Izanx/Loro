package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.changedRanges
import dev.sergiomoral.loro.ui.components.hunkTexts
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class IntralineDiffTest {
    @Test
    fun `only the part that changed is marked`() {
        val (old, new) = changedRanges("val limit = 10", "val limit = 250")!!
        assertEquals("1" to "25", "val limit = 10".substring(old) to "val limit = 250".substring(new))
    }

    @Test
    fun `an insertion marks nothing on the old side`() {
        val (old, new) = changedRanges("a(b)", "a(b, c)")!!
        assertEquals("" to ", c", "a(b)".substring(old) to "a(b, c)".substring(new))
    }

    @Test
    fun `each block keeps its own lines, without the next file's header`() {
        val diff = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n@@ -9 +9 @@\n c\ndiff --git a/y b/y\n"
        assertEquals(listOf("@@ -1 +1 @@\n-a\n+b", "@@ -9 +9 @@\n c"), hunkTexts(diff))
    }

    @Test
    fun `lines with nothing in common are left alone`() {
        assertNull(changedRanges("    return one", "    x = 2"))
    }
}
