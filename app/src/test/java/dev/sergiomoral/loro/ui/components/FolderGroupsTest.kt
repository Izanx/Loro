package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.DiffFileItem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class FolderGroupsTest {
    private fun file(path: String) = DiffFileItem(path = "/p/$path", displayPath = path)

    @Test fun `one folder makes no groups`() {
        assertTrue(folderGroups(listOf(file("a/x.kt"), file("a/y.kt")), emptyMap()).isEmpty())
    }

    @Test fun `each folder totals its files and lines`() {
        val files = listOf(file("a/x.kt"), file("a/y.kt"), file("b/z.kt"))
        val stats = mapOf("/p/a/x.kt" to (3 to 1), "/p/a/y.kt" to (2 to 0))
        val groups = folderGroups(files, stats)
        assertEquals(listOf("a", "b"), groups.map { it.folder })
        assertEquals(5, groups[0].added)
        assertEquals(1, groups[0].removed)
        assertTrue(groups[0].measured)
        assertTrue(!groups[1].measured)
    }
}
