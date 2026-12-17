package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.QuestionItem

/**
 * Every picked answer in one message. One question: its options, comma separated. Several: one line per answered
 * question, «question → answers», so the agent knows which answer goes with which.
 */
fun combinedAnswers(questions: List<QuestionItem>, picks: Map<Int, List<String>>): String {
    val answered = questions.mapIndexedNotNull { i, q -> picks[i]?.takeIf { it.isNotEmpty() }?.let { q to it } }
    if (questions.size == 1) return answered.firstOrNull()?.second?.joinToString(", ").orEmpty()
    return answered.joinToString("\n") { (q, list) -> questionReplyText(q.question, list.joinToString(", ")) }
}

/**
 * CAP-10: the question the user answers in their own words («Replying to»), and the message that asked it.
 * 73: with [plan], what the user writes is the change to the plan of that message, sent as it is.
 */
data class QuestionReply(val messageId: String, val question: String, val plan: Boolean = false)

/** The answer as the agent receives it: «question → answer», like several answers sent together. */
fun questionReplyText(question: String, answer: String): String = "$question → $answer"

/** «Replying to» only lasts while its question is still the one waiting for an answer (the last message). */
fun activeReplyTo(reply: QuestionReply?, messages: List<ChatMessage>): QuestionReply? {
    if (reply == null) return null
    val last = messages.lastOrNull() ?: return null
    val stillAsking = last.id == reply.messageId && last.role == MessageRole.ASSISTANT &&
        if (reply.plan) last.plan?.waiting == true && !last.isStreaming else last.questions.any { it.question == reply.question }
    return reply.takeIf { stillAsking }
}
