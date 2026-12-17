package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class OrchestratorSettingsTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true; coerceInputValues = true }

    @Test
    fun settingsWithoutSavedProfilesDecode() {
        // Seen on 2026-12-11: opening the orchestrator settings with no profiles failed on active_profile_id: null.
        val settings = json.decodeFromString<OrchestratorSettings>("""{"active_profile_id": null, "profiles": []}""")
        assertNull(settings.activeProfileId)
        assertEquals(emptyList<OrchestratorNamedProfile>(), settings.profiles)
    }
}
