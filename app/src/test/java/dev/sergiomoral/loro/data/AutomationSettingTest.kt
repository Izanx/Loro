package dev.sergiomoral.loro.data

import dev.sergiomoral.loro.ui.components.SettingsSection
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The Automation settings: what the server says, an older server that says nothing, and the count of the record. */
class AutomationSettingTest {
    @Test
    fun theSwitchIsReadFromTheAutomationObject() {
        assertEquals(AutomationSetting(true), parseAutomation("""{"language":"es","automation":{"case_bank":true}}"""))
        assertEquals(AutomationSetting(false), parseAutomation("""{"automation":{"case_bank":false,"future_switch":true}}"""))
    }

    @Test
    fun anOlderServerWithoutTheObjectGivesNull() {
        assertNull(parseAutomation("""{"language":"es","keep_awake":false}"""))
        assertNull(parseAutomation("""{"automation":null}"""))
        assertNull(parseAutomation("""{"automation":"x"}"""))
        assertNull(parseAutomation("""{"automation":{}}"""))
        assertNull(parseAutomation("""{"automation":{"case_bank":"yes"}}"""))
    }

    @Test
    fun theCountComesFromTheSummary() {
        assertEquals(7, parseCaseCount("""{"count":7,"oldest":"2026-12-20","by_outcome":{"unknown":7},"disk_refs":7}"""))
        assertEquals(0, parseCaseCount("""{"count":0,"oldest":"","by_outcome":{},"disk_refs":0}"""))
        assertNull(parseCaseCount("""{"oldest":""}"""))
    }

    @Test
    fun theTabSitsBeforeTheLimitsLikeOnTheWeb() {
        val tabs = SettingsSection.tabs
        assertTrue(SettingsSection.Automation in tabs)
        assertEquals(tabs.indexOf(SettingsSection.Usage) - 1, tabs.indexOf(SettingsSection.Automation))
    }
}
