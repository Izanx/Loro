package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.data.DiffFileItem
import dev.sergiomoral.loro.data.DiffResponse
import org.junit.Assert.assertNull
import org.junit.Assert.assertEquals
import org.junit.Test

class EditedFilesExtractionTest {

    @Test
    fun `extractEditedPaths captures live and orchestrator edits and ignores temp paths`() {
        val steps = listOf(
            AgentStep(
                index = 0,
                kind = "tool",
                toolName = "read_file",
                title = "Leyendo MainScreen.kt",
                paths = listOf("/repo/MainScreen.kt"),
                isDone = true,
            ),
            AgentStep(
                index = 1,
                kind = "tool",
                toolName = "edit_file",
                title = "Editando CodeFileViewerDialog.kt",
                paths = listOf("/repo/CodeFileViewerDialog.kt", "/tmp/scratch.txt"),
                isDone = false,
            ),
            AgentStep(
                index = 2,
                kind = "tool",
                toolName = "",
                title = "Ejecutor 1 · Escribiendo Foo.kt",
                paths = listOf("/repo/Foo.kt", "/repo/CodeFileViewerDialog.kt"),
                isDone = false,
            ),
            AgentStep(
                index = 3,
                kind = "tool",
                toolName = "edit_file",
                title = "Editando Bar.kt",
                rawDetail = "/repo/Bar.kt",
                paths = emptyList(),
                isDone = false,
            ),
        )

        assertEquals(
            listOf("/repo/CodeFileViewerDialog.kt", "/repo/Foo.kt", "/repo/Bar.kt"),
            extractEditedPaths(steps),
        )
    }

    @Test
    fun `paths relative to the project share the recorded turn counts`() {
        val workdir = "/tmp/nocturna/proj"
        val file = DiffFileItem("/private/tmp/nocturna/proj/src/a.txt", "src/a.txt", additions = 3, deletions = 1)
        val data = DiffResponse(workdir = workdir, sessionFiles = listOf(file))
        assertEquals(file, turnStat(data, "src/a.txt"))
        assertEquals(file, turnStat(data, "/tmp/nocturna/proj/src/a.txt"))
        assertNull(turnStat(data, "/elsewhere/src/a.txt"))
        assertEquals("src", shortFolder(file.path, null, workdir))
        assertEquals("", shortFolder("$workdir/root.txt", null, workdir))
    }

    @Test
    fun `shortFolder keeps the last two folders of an absolute path`() {
        assertEquals("…/nocturna/proj", shortFolder("/private/tmp/nocturna/proj/a.txt", null))
        assertEquals("src/util", shortFolder("src/util/c.txt", null))
    }
}
