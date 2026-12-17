package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.Draft
import dev.sergiomoral.loro.ui.components.DraftStore
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DraftStoreTest {
    @Test
    fun `a draft is kept per file, except for those holding secrets`() {
        val folder = Files.createTempDirectory("drafts").toFile()
        val drafts = DraftStore(folder)
        drafts.write("/p", "a.kt", Draft("rev", "uno\ndos"))
        drafts.write("/p", ".env.local", Draft("rev", "KEY=1"))
        assertEquals(Draft("rev", "uno\ndos"), drafts.read("/p", "a.kt"))
        assertNull(drafts.read("/p", ".env.local"))
        assertNull(drafts.read("/otro", "a.kt"))
        drafts.remove("/p", "a.kt")
        assertNull(drafts.read("/p", "a.kt"))
        folder.deleteRecursively()
    }
}
