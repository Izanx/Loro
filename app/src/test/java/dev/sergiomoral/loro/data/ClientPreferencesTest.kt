package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ClientPreferencesTest {
    @Test
    fun rotationIsAllowedByDefaultAndResetRestoresIt() {
        val defaults = ClientPreferences()
        assertTrue(defaults.allowRotation)

        val locked = defaults.copy(allowRotation = false, compactChat = true, textScale = 1.15f)
        assertFalse(locked.allowRotation)

        val reset = locked.resetAppearance()
        assertTrue(reset.allowRotation)
    }

    @Test
    fun missingAllowRotationFieldDecodesAsTrue() {
        val json = Json { ignoreUnknownKeys = true }
        val decoded = json.decodeFromString<ClientPreferences>("""{"compactChat":true}""")
        assertTrue(decoded.compactChat)
        assertTrue(decoded.allowRotation)
    }
}
