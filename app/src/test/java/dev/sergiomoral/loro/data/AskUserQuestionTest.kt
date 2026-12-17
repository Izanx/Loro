package dev.sergiomoral.loro.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-44: the principal's card question arrives with its recommended option, live and in the saved history. */
class AskUserQuestionTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val question = """{"question":"¿Qué base de datos?","options":["SQLite","Postgres"],"is_multi_select":false,""" +
        """"recommended":"SQLite","allow_free_text":true}"""

    @Test
    fun liveEventCarriesRecommendedAndFreeText() {
        val ev = json.decodeFromString<WsEvent>("""{"type":"question","agent_role":"principal","questions":[$question]}""")
        val q = ev.questions.single()
        assertEquals("SQLite", q.recommended)
        assertTrue(q.allowFreeText)
        assertEquals(listOf("SQLite", "Postgres"), q.options)
    }

    @Test
    fun savedPrincipalMessageKeepsTheCard() {
        val m = json.decodeFromString<OrchestrationMessage>("""{"role":"principal","text":"Elige","meta":{"engine":"claude","questions":[$question]}}""")
        assertEquals("¿Qué base de datos?", m.meta.questions.single().question)
    }

    @Test
    fun engineQuestionsWithoutTheNewFieldsStillDecode() {
        val q = json.decodeFromString<QuestionItem>("""{"question":"¿Sigo?","options":["Sí","No"]}""")
        assertEquals("", q.recommended)
        assertFalse(q.allowFreeText)
    }
}
