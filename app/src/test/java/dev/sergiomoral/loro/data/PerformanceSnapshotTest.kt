package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

class PerformanceSnapshotTest {
    @Test
    fun decodesProcessMetricsAndWarnsOverTheServerThreshold() {
        val snapshot = Json.decodeFromString<PerformanceSnapshot>(
            """
            {
              "server":{"rss_bytes":2147483649,"cpu_percent":164.2},
              "engines":[{"pid":121,"engine":"claude","conversation_id":"c-1",
                "started_at":1710000000.1,"rss_bytes":1048576,"cpu_percent":12.5,
                "uptime_seconds":65,"in_turn":false,"can_restart":true}],
              "memory_warning_bytes":2147483648
            }
            """.trimIndent(),
        )
        assertTrue(snapshot.memoryWarning)
        assertFalse(snapshot.copy(server = ProcessUsage(snapshot.memoryWarningBytes, 0.0)).memoryWarning)
        assertEquals(164.2, snapshot.server.cpuPercent, 0.0)
        val engine = snapshot.engines.single()
        assertEquals("c-1", engine.conversationId)
        assertTrue(engine.restartAllowed)
        assertFalse(engine.copy(inTurn = true).restartAllowed)
        assertFalse(engine.copy(inTurn = null).restartAllowed)
        assertFalse(engine.copy(canRestart = false).restartAllowed)
    }

    @Test
    fun formatsMemoryCpuAndUptime() {
        assertEquals("1.5 MiB", formatPerformanceMemory(1_572_864, Locale.US))
        assertEquals("2 GiB", formatPerformanceMemory(2_147_483_648, Locale.US))
        assertEquals("153,2", formatPerformanceNumber(153.21, Locale.forLanguageTag("es-ES")))
        assertEquals("59 s", formatPerformanceUptime(59))
        assertEquals("1 min", formatPerformanceUptime(60))
        assertEquals("1 h 1 min", formatPerformanceUptime(3661))
    }
}
