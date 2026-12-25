package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AutomationSetting
import dev.sergiomoral.loro.data.KnowledgeOverview
import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.data.parseAutomation
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Dead ends and memories that may be outdated: the labels and the new fields of the server. */
class KnowledgeLabelsTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    @Test
    fun theDeadEndCategoryHasItsOwnLabelAndAnUnknownOneShowsItsName() {
        assertTrue(MEMORY_CATEGORIES.any { it.first == "descartado" })
        // The names come through `tr` (the language of the phone): the label is whatever the list says.
        assertEquals(MEMORY_CATEGORIES.first { it.first == "descartado" }.second, memoryCategoryLabel("descartado"))
        assertEquals(MEMORY_CATEGORIES.first { it.first == "entorno" }.second, memoryCategoryLabel("entorno"))
        assertEquals("algo-nuevo", memoryCategoryLabel("algo-nuevo"))  // a newer server: its own name, not a crash
    }

    @Test
    fun theChangedFilesShowThreeAndHowManyMore() {
        assertEquals("", changedFilesText(emptyList()))
        assertEquals("a.py", changedFilesText(listOf("a.py")))
        assertEquals("a.py, b.py, c.py", changedFilesText(listOf("a.py", "b.py", "c.py")))
        assertEquals("a.py, b.py, c.py +2", changedFilesText(listOf("a.py", "b.py", "c.py", "d.py", "e.py")))
    }

    @Test
    fun aMemoryReadsTheNewFieldsAndAnOlderServerWithoutThemStillWorks() {
        val body = """{"project":"/p","memories":[
            {"id":"m1","text":"Mira src/app.py","category":"descartado","paths":["src/app.py"],"stale":true,"stale_paths":["src/app.py"]},
            {"id":"m2","text":"Antigua"}]}"""
        val memories = json.decodeFromString<KnowledgeOverview>(body).memories
        assertEquals(listOf("src/app.py"), memories[0].paths)
        assertTrue(memories[0].stale)
        assertEquals(listOf("src/app.py"), memories[0].stalePaths)
        assertFalse(memories[1].stale)
        assertEquals(emptyList<String>(), memories[1].stalePaths)
        assertEquals(MemoryEntry(id = "m2", text = "Antigua"), memories[1])
    }

    @Test
    fun theSecondSwitchIsReadAndHidesOnAServerThatDoesNotSendIt() {
        assertEquals(AutomationSetting(true, true), parseAutomation("""{"automation":{"case_bank":true,"stale_memories":true}}"""))
        assertEquals(AutomationSetting(true, false), parseAutomation("""{"automation":{"case_bank":true,"stale_memories":false}}"""))
        assertNull(parseAutomation("""{"automation":{"case_bank":true}}""")?.staleMemories)  // that switch is not shown
        assertNull(parseAutomation("""{"language":"es"}"""))  // an older server: no section at all
    }
}
