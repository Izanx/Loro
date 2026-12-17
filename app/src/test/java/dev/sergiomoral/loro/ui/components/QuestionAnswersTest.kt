package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.QuestionItem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** ORCA-UIW-02: answers to several questions travel together, none is lost. */
class QuestionAnswersTest {
    @Test
    fun severalQuestionsKeepEachAnswerWithItsQuestion() {
        val questions = listOf(QuestionItem("Base de datos", listOf("SQLite", "Postgres")), QuestionItem("Tests", listOf("Sí", "No")))
        assertEquals("Base de datos → Postgres\nTests → Sí", combinedAnswers(questions, mapOf(0 to listOf("Postgres"), 1 to listOf("Sí"))))
        assertEquals("Tests → No", combinedAnswers(questions, mapOf(1 to listOf("No"))))
    }

    @Test
    fun oneMultiSelectQuestionListsItsPicks() {
        val questions = listOf(QuestionItem("Plataformas", listOf("Android", "Web", "iOS"), isMultiSelect = true))
        assertEquals("Android, Web", combinedAnswers(questions, mapOf(0 to listOf("Android", "Web"))))
    }

    @Test
    fun ownAnswerGoesNextToItsQuestion() {
        assertEquals("¿Base de datos? → La que ya hay", questionReplyText("¿Base de datos?", "La que ya hay"))
    }

    @Test
    fun replyingToLastsOnlyWhileItsQuestionWaits() {
        val asking = ChatMessage("a1", MessageRole.ASSISTANT, "", questions = listOf(QuestionItem("¿Base de datos?")))
        val reply = QuestionReply("a1", "¿Base de datos?")
        assertEquals(reply, activeReplyTo(reply, listOf(asking)))
        assertNull(activeReplyTo(reply, listOf(asking, ChatMessage("u1", MessageRole.USER, "otra cosa"))))
        assertNull(activeReplyTo(reply.copy(messageId = "old"), listOf(asking)))
        assertNull(activeReplyTo(null, listOf(asking)))
        assertNull(activeReplyTo(reply, emptyList()))
    }
}
