package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** ADU-05: what is open on the chat screen comes back after a rotation. */
class MainScreenUiSavedTest {
    @Test fun openSheetsSearchesAndTypedTextSurviveARecreation() {
        val before = MainScreenUi()
        before.showInChatSearchState.value = true
        before.inChatSearchQueryState.value = "factura"
        before.inChatSearchIdxState.value = 3
        before.showSettingsScreenState.value = true
        before.editingMessageTargetState.value = "m1" to "texto a medias"
        before.templateState.value = "plantilla"
        before.autoFollowState.value = false
        val after = MainScreenUi.fromSaved(before.toSaved())
        assertTrue(after.showInChatSearchState.value)
        assertEquals("factura", after.inChatSearchQueryState.value)
        assertEquals(3, after.inChatSearchIdxState.value)
        assertTrue(after.showSettingsScreenState.value)
        assertEquals("m1" to "texto a medias", after.editingMessageTargetState.value)
        assertEquals("plantilla", after.templateState.value)
        assertFalse(after.autoFollowState.value)
    }

    @Test fun aFreshScreenRestoresAsAFreshScreenAndAnOldSaveIsIgnored() {
        val fresh = MainScreenUi.fromSaved(MainScreenUi().toSaved())
        assertNull(fresh.editingMessageTargetState.value)
        assertTrue(fresh.autoFollowState.value)
        assertFalse(MainScreenUi.fromSaved(listOf("short")).showSettingsScreenState.value)
    }
}
