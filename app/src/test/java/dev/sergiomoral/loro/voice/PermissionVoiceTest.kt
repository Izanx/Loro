package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PermissionVoiceTest {
    @Test fun explicitApprovalsApprove() {
        for (text in listOf("aprueba", "Aprobar.", "approve", "acepto!", "autorizo", " Authorize ")) {
            assertEquals(text, VoiceDecision.Approve, voicePermissionDecision(text))
        }
    }

    @Test fun genericAssentNeverApproves() {
        // A stray «sí» or «ok» must not authorise a command: before, all of these approved.
        for (text in listOf("sí", "si", "vale", "ok", "dale", "claro", "venga", "bien")) {
            assertNull(text, voicePermissionDecision(text))
        }
    }

    @Test fun everydayWordsNeverApprove() {
        // They are said to a person at the door or to the television: they must not authorise a command (ADR-25).
        for (text in listOf("adelante", "permite", "permitir", "allow", "proceed", "Adelante.")) {
            assertNull(text, voicePermissionDecision(text))
        }
    }

    @Test fun rejectionsStayGenerous() {
        for (text in listOf("no", "No.", "rechaza", "cancelar", "para", "deniega")) {
            assertEquals(text, VoiceDecision.Reject, voicePermissionDecision(text))
        }
    }

    @Test fun onlyTheWholeUtteranceCounts() {
        for (text in listOf("aprueba el cambio pero no ejecutes nada", "no sé qué hacer", "dile que adelante", "", "   ")) {
            assertNull(text, voicePermissionDecision(text))
        }
    }

    @Test
    fun a_spoken_option_is_picked_only_when_it_is_clearly_one_of_them() {
        assertEquals(0, voiceOptionIndex("uno", 3))
        assertEquals(1, voiceOptionIndex("Opción dos.", 3))
        assertEquals(2, voiceOptionIndex("3", 3))
        assertEquals(0, voiceOptionIndex("la primera", 3))
        assertEquals(null, voiceOptionIndex("cuatro", 3))
        assertEquals(null, voiceOptionIndex("sí", 3))
        assertEquals(null, voiceOptionIndex("uno de los dos, creo", 3))
    }
}
