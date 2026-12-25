package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.SystemLimits
import dev.sergiomoral.loro.ui.components.limitsModes
import dev.sergiomoral.loro.ui.components.limitsStatus
import dev.sergiomoral.loro.ui.components.timesText
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** «System limits» (block 13): what the server sends is read and said. */
class SystemLimitsTest {
    private val json = Json { ignoreUnknownKeys = true }

    @Test
    fun readsTheLimitsAndSaysWhereTheyWork() {
        val data = json.decodeFromString<SystemLimits>(
            """{"available": true, "reason": "", "platform": "macos", "mode": "all", "network": true,
                "network_available": true, "proxy_port": 5000, "allowed_hosts": ["pypi.org"],
                "default_hosts": ["anthropic.com"], "blocked": [{"host": "evil.test", "count": 3, "last": 1.5}]}"""
        )
        assertEquals("all", data.mode)
        assertTrue(data.networkAvailable)
        assertEquals(listOf("pypi.org"), data.allowedHosts)
        assertEquals(3, data.blocked.single().count)
        assertTrue(limitsStatus(data).contains("macOS"))
        assertEquals(listOf("team", "all", "off"), limitsModes.map { it.first })
        assertEquals("1 vez", timesText(1))
        assertEquals("3 veces", timesText(3))
    }

    @Test
    fun whenTheSystemCannotHoldEnginesItSaysWhy() {
        val data = json.decodeFromString<SystemLimits>(
            """{"available": false, "reason": "Not available on Windows yet", "platform": "windows"}"""
        )
        assertEquals("team", data.mode)
        assertTrue(limitsStatus(data).endsWith("Not available on Windows yet"))
    }
}
