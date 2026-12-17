package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class VoiceCommandsTest {

    @Test
    fun the_old_destinations_still_work_with_accents_and_punctuation() {
        assertEquals(VoiceCommand.OpenDestination("terminal"), parseVoiceCommand("Abre la consola."))
        assertEquals(VoiceCommand.OpenDestination("git"), parseVoiceCommand("muestra los cambios"))
    }

    @Test
    fun switching_project_is_read_from_the_order() {
        assertEquals(VoiceCommand.SwitchProject("loro"), parseVoiceCommand("cambia al proyecto loro"))
    }

    @Test
    fun repeat_and_skip_are_local_orders() {
        assertEquals(VoiceCommand.RepeatLast, parseVoiceCommand("¡Repite!"))
        assertEquals(VoiceCommand.RepeatLast, parseVoiceCommand("otra vez"))
        assertEquals(VoiceCommand.SkipSpeech, parseVoiceCommand("Calla."))
        assertEquals(VoiceCommand.SkipSpeech, parseVoiceCommand("salta"))
    }

    @Test
    fun anything_else_goes_to_the_agent() {
        assertNull(parseVoiceCommand("repite la prueba de la base de datos"))
        assertNull(parseVoiceCommand("hola, ¿qué tal?"))
        assertNull(parseVoiceCommand(""))
    }

    @Test
    fun a_local_result_is_said_in_one_sentence() {
        assertEquals("tests: correcto.", spokenLocalSummary("/tests", null, 0))
        assertEquals("lint: fallaron, código 2. Revisa el detalle en pantalla.", spokenLocalSummary("/lint", null, 2))
        assertEquals("El proyecto está limpio, sin cambios.", spokenLocalSummary("/estado", 0, null))
        assertEquals("Hay 3 cambios pendientes.", spokenLocalSummary("/estado", 3, null))
        assertNull(spokenLocalSummary("/ayuda", null, null))
    }

    @Test
    fun the_changed_files_are_said_in_one_sentence() {
        assertNull(spokenChangesSummary(emptyList()))
        assertEquals("Cambié un archivo: MainViewModel.kt.", spokenChangesSummary(listOf("app/src/MainViewModel.kt")))
        assertEquals("Cambié 2 archivos: a.kt y b.kt.", spokenChangesSummary(listOf("x/a.kt", "b.kt")))
        assertEquals("Cambié 5 archivos, entre ellos a.kt, b.kt y c.kt.", spokenChangesSummary(listOf("a.kt", "b.kt", "c.kt", "d.kt", "e.kt")))
    }

    @Test
    fun askingWhatIsWaitingIsAnOrderButAQuestionToTheAgentIsNot() {
        assertEquals(VoiceCommand.WhatIsWaiting, parseVoiceCommand("¿Qué me espera?"))
        assertEquals(VoiceCommand.WhatIsWaiting, parseVoiceCommand("What did I miss?"))
        assertNull(parseVoiceCommand("qué me espera si borro la base de datos"))
    }
}
