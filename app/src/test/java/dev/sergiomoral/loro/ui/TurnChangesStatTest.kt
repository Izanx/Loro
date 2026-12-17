package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.DiffFileItem
import dev.sergiomoral.loro.data.DiffResponse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** UX-9: the lines a file added and removed in the last turn, as the edited-files card shows them. */
class TurnChangesStatTest {
    private val session = DiffResponse(
        sessionFiles = listOf(
            DiffFileItem(path = "/repo/app/Foo.kt", displayPath = "app/Foo.kt", additions = 3, deletions = 2),
            DiffFileItem(path = "/repo/Bar.kt", displayPath = "Bar.kt", additions = null, deletions = null),
        ),
    )

    @Test
    fun aFileOfTheTurnGetsItsLinesByPathOrDisplayPath() {
        assertEquals(3, turnStat(session, "/repo/app/Foo.kt")?.additions)
        assertEquals(2, turnStat(session, "/elsewhere/app/Foo.kt", workdir = "/elsewhere")?.deletions)
        assertNull(turnStat(session, "/elsewhere/app/Foo.kt"))
    }

    @Test
    fun aFileTheServerDidNotCountHasNoNumbers() {
        assertNull(turnStat(session, "/repo/Bar.kt")?.additions)
        assertNull(turnStat(null, "/repo/app/Foo.kt"))
    }
}
