package dev.sergiomoral.loro.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class KeepAwakeSettingTest {
    @Test
    fun readsTheSettingTheComputerSupportAndWhetherItIsHeld() {
        val setting = parseKeepAwake("""{"keep_awake": true, "keep_awake_available": true, "keep_awake_active": true, "language": "es"}""")
        assertEquals(KeepAwakeSetting(enabled = true, available = true, active = true), setting)
    }

    @Test
    fun aComputerWithoutAWayToHoldItIsMarkedUnavailable() {
        val setting = parseKeepAwake("""{"keep_awake": false, "keep_awake_available": false}""")
        assertEquals(KeepAwakeSetting(enabled = false, available = false, active = false), setting)
    }

    @Test
    fun anOlderServerWithoutTheSettingGivesNothing() {
        assertNull(parseKeepAwake("""{"sandbox_turns": false, "language": "es"}"""))
    }
}
