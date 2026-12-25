package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.TaskState

/** What the sheet of the saved state shows, in order, with its lines; nothing empty is listed. The titles are English keys shown through `Text`. */
internal fun taskStateSections(state: TaskState): List<Pair<String, List<String>>> = listOf(
    "Goal" to listOfNotNull(state.goal.takeIf { it.isNotBlank() }),
    "Done so far" to state.done,
    "Failed" to state.failed,
    "Next" to listOfNotNull(state.next.takeIf { it.isNotBlank() }),
).filter { it.second.isNotEmpty() }

/** «It saved where it was: …» for the card of an interrupted turn; `null` when the server said nothing. The translation is a pattern: `{}` is the step. */
internal fun savedNextLine(next: String): String? =
    next.trim().takeIf { it.isNotEmpty() }?.let { "It saved where it was: $it" }

/** The turn started with the saved state: the last message of the owner shows the chip. */
internal fun markResumedState(messages: List<ChatMessage>): List<ChatMessage> {
    val index = messages.indexOfLast { it.role == MessageRole.USER }
    if (index < 0 || messages[index].resumedState) return messages
    return messages.toMutableList().also { it[index] = it[index].copy(resumedState = true) }
}

/** After «Forget this state» or a 404: no message shows the chip any more. */
internal fun clearResumedState(messages: List<ChatMessage>): List<ChatMessage> =
    if (messages.none { it.resumedState }) messages else messages.map { if (it.resumedState) it.copy(resumedState = false) else it }
