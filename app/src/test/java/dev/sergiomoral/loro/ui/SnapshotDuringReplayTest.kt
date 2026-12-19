package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class SnapshotDuringReplayTest {
    @Test
    fun `a snapshot replaces the text when no replay is running`() {
        assertEquals("full text", textAfterSnapshot(replaying = false, shown = "full", snapshot = "full text"))
    }

    @Test
    fun `an empty snapshot keeps what is shown`() {
        assertEquals("shown", textAfterSnapshot(replaying = false, shown = "shown", snapshot = ""))
    }

    @Test
    fun `during a replay the snapshot does not touch the text the events are rebuilding`() {
        assertEquals("La CI", textAfterSnapshot(replaying = true, shown = "La CI", snapshot = "La CI sigue en marcha."))
    }
}
