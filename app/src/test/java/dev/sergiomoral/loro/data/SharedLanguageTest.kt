package dev.sergiomoral.loro.data

import org.junit.Assert.assertEquals
import org.junit.Test

class SharedLanguageTest {
    @Test
    fun followsTheServerOnlyWhenItChangesAfterTheFirstTime() {
        val first = followSharedLanguage(ClientPreferences(language = "en"), "es")
        assertEquals("en" to "es", first.language to first.serverLanguage)
        assertEquals("en", followSharedLanguage(first, "es").language)
        assertEquals("en" to "en", followSharedLanguage(first, "en").let { it.language to it.serverLanguage })
        assertEquals("system", followSharedLanguage(first, "auto").language)
        assertEquals(first, followSharedLanguage(first, ""))
        assertEquals("auto", sharedLanguageOf("system"))
    }
}
