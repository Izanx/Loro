package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.voice.VoiceManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ErrorTextTest {
    @Test
    fun serverDetailIsShownWithoutTheTechnicalWrapping() {
        val raw = "Error: HTTP 409: {\"detail\":\"Hay una tarea del agente en curso.\"}"
        assertEquals("Hay una tarea del agente en curso.", readableError(raw))
        assertEquals(
            "No se pudo guardar: El proyecto abierto ha cambiado.",
            readableError("No se pudo guardar: HTTP 409: {\"detail\":\"El proyecto abierto ha cambiado.\"}"),
        )
    }

    @Test
    fun missingFileInFilesIsJustTheDetail() {
        val raw = "HTTP 404: {\"detail\":\"El archivo o la carpeta no está en esta copia del proyecto.\"}"
        assertEquals("El archivo o la carpeta no está en esta copia del proyecto.", readableError(raw))
    }

    @Test
    fun aDictationWithoutVoiceIsNotASlowServer() {
        for (error in listOf(VoiceManager.SILENCE_TIMEOUT, VoiceManager.NOT_UNDERSTOOD)) {
            val shown = dictationProblem(error)
            assertTrue(shown != error)
            assertEquals(shown, readableError(shown))
        }
    }

    @Test
    fun otherMessagesAreLeftAlone() {
        assertEquals("Sin conexión", readableError("Sin conexión"))
        assertEquals("Error: algo raro", readableError("Error: algo raro"))
    }

    @Test
    fun technicalFailuresSayWhatHappenedAndWhatToDo() {
        val unreachable = readableError("Error: Failed to connect to /192.168.1.20:8775")
        assertTrue(unreachable.startsWith("El servidor no contesta"))
        assertTrue(readableError("No se pudo compactar: timeout").startsWith("No se pudo compactar: El servidor ha tardado"))
        assertTrue(readableError("Error: HTTP 500: boom").startsWith("El servidor ha tenido un problema"))
        assertTrue(readableError("Unable to resolve host \"mac.local\": No address").startsWith("No se encuentra el servidor"))
        assertTrue(readableError("HTTP 401: ").startsWith("La clave ya no vale"))
        assertTrue(readableError("unexpected end of stream on http://192.168.1.20:8775/...").startsWith("Se cortó la conexión"))
    }
}
