package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class VoiceDictionaryTest {

    @Test
    fun a_misheard_name_becomes_the_written_one() {
        assertEquals("abre Loro y revisa", VoiceDictionary.apply("abre box node y revisa"))
        assertEquals("Loro", VoiceDictionary.apply("Box Node"))
    }

    @Test
    fun only_whole_words_are_replaced() {
        assertEquals("boxnodes sigue igual", VoiceDictionary.apply("boxnodes sigue igual"))
    }

    @Test
    fun a_custom_entry_is_applied_and_longest_first() {
        val entries = mapOf("niño" to "Niño", "niño feliz" to "Niño Feliz")
        assertEquals("Niño Feliz y Niño", VoiceDictionary.apply("niño feliz y niño", entries))
    }
}
