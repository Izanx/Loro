package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class MainBackTest {
    @Test
    fun settingsOpenedOverLiveClosesFirst() {
        // Live can start from the quick tile while settings is open; settings is drawn on top of it.
        assertEquals(MainBackTarget.Settings, mainBackTarget(settingsOpen = true, liveMode = true, drawerOpen = false, inChatSearch = false))
    }

    @Test
    fun eachLayerClosesFromTheTopDown() {
        assertEquals(MainBackTarget.Live, mainBackTarget(settingsOpen = false, liveMode = true, drawerOpen = true, inChatSearch = true))
        assertEquals(MainBackTarget.Drawer, mainBackTarget(settingsOpen = false, liveMode = false, drawerOpen = true, inChatSearch = true))
        assertEquals(MainBackTarget.InChatSearch, mainBackTarget(settingsOpen = false, liveMode = false, drawerOpen = false, inChatSearch = true))
    }

    @Test
    fun onlyWithNothingOpenDoesBackOfferToLeave() {
        assertEquals(MainBackTarget.ExitConfirm, mainBackTarget(settingsOpen = false, liveMode = false, drawerOpen = false, inChatSearch = false))
    }
}
