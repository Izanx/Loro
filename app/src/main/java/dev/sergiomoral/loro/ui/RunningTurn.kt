package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole

private const val COMPARED_CHARS = 80

/** A prompt written down this long before its turn started belongs to an earlier turn with the same words. */
private const val PROMPT_SLACK_MS = 30_000L

private fun normalized(text: String): String = text.filterNot { it.isWhitespace() }.take(COMPARED_CHARS)

/** Whether a message already on screen is the prompt of the turn that is running. */
fun isSamePrompt(shown: String, runningPrompt: String): Boolean {
    val a = normalized(shown)
    val b = normalized(runningPrompt)
    return a.isNotEmpty() && b.isNotEmpty() && (a.startsWith(b) || b.startsWith(a))
}

/**
 * How many history messages to keep before adding the turn that is still running. The transcript may
 * already hold its prompt and part of the answer: the prompt stays (it carries the attached images),
 * the partial answer goes, because the live one replaces it.
 *
 * [userTexts] holds the text of each user message and null for the others, in order.
 */
fun messagesBeforeRunningTurn(userTexts: List<String?>, runningPrompt: String): Int {
    val last = userTexts.indexOfLast { it != null }
    if (last < 0 || !isSamePrompt(userTexts[last].orEmpty(), runningPrompt)) return userTexts.size
    return last + 1
}

private const val PROMPT_ANSWER_SLACK_MS = 2_000L

/**
 * The history with the running turn's partial answer taken out. The engine writes its answer down as it goes,
 * so a history read mid-turn holds the text so far as finished messages; the live bubble replaces them, or the
 * same answer shows twice (one closed, one running). Only when the last prompt is this turn's, and nothing
 * after it is already live.
 */
fun withoutHistoryCopyOfRunningTurn(messages: List<ChatMessage>, runningPrompt: String, startedMs: Long): List<ChatMessage> {
    val at = messages.indexOfLast { it.role == MessageRole.USER }
    if (at < 0 || !isSamePrompt(messages[at].text, runningPrompt)) return messages
    val created = messages[at].createdMs
    if (created > 0 && startedMs > 0 && created < startedMs - PROMPT_SLACK_MS) return messages
    val after = messages.subList(at + 1, messages.size)
    if (after.isEmpty() || after.any { it.role != MessageRole.ASSISTANT || it.isStreaming }) return messages
    // An answer that finished before this turn began is an earlier turn's, said with the same words (REV10-B11).
    if (startedMs > 0 && after.any { it.createdMs in 1 until startedMs - PROMPT_ANSWER_SLACK_MS }) return messages
    return messages.take(at + 1)
}
