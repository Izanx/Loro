package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-47: files the orchestrator's principal sends arrive as downloads, live and in the saved history. */
class PrincipalSentFilesTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val file = """{"id":"85f7a5f26ef644f7","name":"informe.txt","filename":"informe.txt","is_image":false,"size":23}"""

    @Test
    fun orchestratorDoneCarriesTheAttachments() {
        val ev = json.decodeFromString<WsEvent>(
            """{"type":"done","response":"Aquí tienes el informe.","orchestration_id":"o1","attachments":[$file]}""",
        )
        assertEquals("informe.txt", ev.attachments.single().displayName)
        assertEquals("85f7a5f26ef644f7", ev.attachments.single().id)
    }

    @Test
    fun savedPrincipalMessageKeepsItsFiles() {
        val m = json.decodeFromString<OrchestrationMessage>(
            """{"role":"principal","text":"Aquí tienes el informe.","meta":{"engine":"claude","attachments":[$file]}}""",
        )
        assertEquals(23L, m.meta.attachments.single().size)
    }

    @Test
    fun olderMessagesWithoutFilesStillDecode() {
        val m = json.decodeFromString<OrchestrationMessage>("""{"role":"principal","text":"Hecho","meta":{"engine":"claude"}}""")
        assertTrue(m.meta.attachments.isEmpty())
    }
}
