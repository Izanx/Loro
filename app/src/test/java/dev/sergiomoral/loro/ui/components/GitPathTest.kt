package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Test

/** ADF-03: the paths of a diff header, as Git writes them. */
class GitPathTest {
    @Test fun plainNamesLoseTheirPrefix() {
        assertEquals("src/a.kt", gitPath("b/src/a.kt"))
        assertEquals("src/a.kt", gitPath("a/src/a.kt"))
        assertEquals("/dev/null", gitPath("/dev/null"))
    }

    @Test fun quotedNamesAreDecoded() {
        assertEquals("canción.txt", gitPath("\"b/canci\\303\\263n.txt\""))
        assertEquals("a \"b\".txt", gitPath("\"b/a \\\"b\\\".txt\""))
    }

    @Test fun aTimestampAfterATabIsDropped() {
        assertEquals("x.txt", gitPath("b/x.txt\t"))
    }
}
