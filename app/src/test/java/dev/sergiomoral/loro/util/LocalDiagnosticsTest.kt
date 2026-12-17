package dev.sergiomoral.loro.util

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LocalDiagnosticsTest {

    @Test
    fun ringBufferKeepsMostRecentEvents() {
        for (i in 1..140) {
            LocalDiagnostics.log("Red", "evento-$i")
        }
        val lines = LocalDiagnostics.dump()
        assertTrue(lines.size <= 120)
        assertFalse(lines.any { it.endsWith("evento-1") })
        assertTrue(lines.any { it.endsWith("evento-140") })
    }
}
