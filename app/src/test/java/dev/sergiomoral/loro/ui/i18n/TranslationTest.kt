package dev.sergiomoral.loro.ui.i18n

import dev.sergiomoral.loro.voice.VoiceCommand
import dev.sergiomoral.loro.voice.VoiceDecision
import dev.sergiomoral.loro.voice.parseVoiceCommand
import dev.sergiomoral.loro.voice.spokenAction
import dev.sergiomoral.loro.voice.spokenChangesSummary
import dev.sergiomoral.loro.voice.voiceOptionIndex
import dev.sergiomoral.loro.voice.voicePermissionDecision
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TranslationTest {
    @After
    fun reset() = AppLanguage.choose("es")

    @Test
    fun spanishIsTheDefaultAndTheCodeIsEnglish() {
        assertEquals("Cancelar", tr("Cancel"))
        assertEquals("Reinicia en 2h 5m (18:00)", tr("Resets in 2h 5m (18:00)"))
        assertEquals("¿Eliminar a.txt?", tr("Delete a.txt?"))
        assertEquals("a text that is not listed", tr("a text that is not listed"))
        assertTrue(SPANISH.size > 800)
        AppLanguage.choose("en")
        assertEquals("Cancel", tr("Cancel"))
    }

    @Test
    fun voiceOrdersWorkInBothLanguagesAndALooseYesNeverApproves() {
        assertEquals(VoiceDecision.Approve, voicePermissionDecision("Approve."))
        assertEquals(VoiceDecision.Approve, voicePermissionDecision("aprueba"))
        assertEquals(VoiceDecision.Reject, voicePermissionDecision("deny"))
        assertNull(voicePermissionDecision("yes"))
        assertNull(voicePermissionDecision("ok"))
        assertEquals(1, voiceOptionIndex("the second", 3))
        assertEquals(VoiceCommand.OpenDestination("terminal"), parseVoiceCommand("Open the terminal"))
        assertEquals(VoiceCommand.OpenDestination("terminal"), parseVoiceCommand("abre la terminal"))
        assertEquals("Cambié un archivo: a.py.", spokenChangesSummary(listOf("src/a.py")))
        AppLanguage.choose("en")
        assertEquals("I am reading", spokenAction("Reading"))
        assertEquals("I changed one file: a.py.", spokenChangesSummary(listOf("src/a.py")))
    }
}
