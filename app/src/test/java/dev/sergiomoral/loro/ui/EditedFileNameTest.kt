package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

/** The changed-files card shows the name of a Windows path, not the whole path. */
class EditedFileNameTest {
    @Test
    fun readsTheNameOfAnyPath() {
        assertEquals("a.service.ts", fileNameOf("C:\\Users\\x\\src\\app\\a.service.ts"))
        assertEquals("b.ts", fileNameOf("/home/u/src/b.ts"))
        assertEquals("c.ts", fileNameOf("c.ts"))
    }

    @Test
    fun theFolderOfAWindowsPathIsShortened() {
        assertEquals("…/src/app", shortFolder("C:\\Users\\x\\src\\app\\a.ts", null))
    }
}
