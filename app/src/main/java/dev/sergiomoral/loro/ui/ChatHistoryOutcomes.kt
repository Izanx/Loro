package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.data.MessageRole
import kotlin.math.abs

private const val PROMPT_TIME_SLOP_MS = 60_000L

internal fun historyTurnOutcome(outcome: String?, errorKind: String): ChatTurnOutcome? =
    ChatTurnOutcome.entries.firstOrNull { it.name.equals(outcome, ignoreCase = true) } ?: when {
        errorKind == "quota" -> ChatTurnOutcome.QUOTA
        errorKind.isNotBlank() -> ChatTurnOutcome.ERROR
        else -> null
    }

/** Some engines persist the prompt but omit the failed answer or write it without a failure marker. */
internal fun restoreHistoryFailures(remote: List<ChatMessage>, local: List<ChatMessage>): List<ChatMessage> {
    val failures = local.zipWithNext().filter { (prompt, answer) ->
        prompt.role == MessageRole.USER && answer.role == MessageRole.ASSISTANT &&
            (answer.turnOutcome == ChatTurnOutcome.ERROR || answer.turnOutcome == ChatTurnOutcome.QUOTA)
    }
    if (failures.isEmpty()) return remote
    val history = remote.toMutableList()
    for ((prompt, answer) in failures) {
        val knownPrompt = history.matchingPromptIndex(prompt)
        if (knownPrompt == null) {
            // A turn the engine never wrote belongs at the end only if its prompt is newer than the transcript.
            val latest = history.lastOrNull { it.role == MessageRole.USER }
            if (latest == null || (latest.createdMs > 0 && prompt.createdMs > latest.createdMs)) {
                history.add(prompt.copy(restoredFromHistory = true))
                history.add(answer.copy(restoredFromHistory = true))
            }
        } else {
            val next = knownPrompt + 1
            val knownAnswer = history.getOrNull(next)?.takeIf { it.role == MessageRole.ASSISTANT }
            if (knownAnswer == null) {
                history.add(next, answer.copy(restoredFromHistory = true))
            } else if (knownAnswer.turnOutcome == null) {
                history[next] = knownAnswer.withFailureFrom(answer)
            }
        }
    }
    return history
}

private fun List<ChatMessage>.matchingPromptIndex(prompt: ChatMessage): Int? =
    indices.filter { index ->
        val known = this[index]
        val closeInTime = known.createdMs > 0 && prompt.createdMs > 0 &&
            abs(known.createdMs - prompt.createdMs) <= PROMPT_TIME_SLOP_MS
        known.role == MessageRole.USER && closeInTime && known.text.trim() == prompt.text.trim()
    }.minByOrNull { abs(this[it].createdMs - prompt.createdMs) }

private fun ChatMessage.withFailureFrom(answer: ChatMessage): ChatMessage {
    val warning = answer.text.trim().substringAfterLast('\n').takeIf { it.startsWith("⚠️") }
    val raw = text.trimEnd()
    val updated = when {
        warning == null || raw.endsWith(warning) -> text
        raw.substringAfterLast('\n').trim() == warning.removePrefix("⚠️").trim() ->
            "${raw.substringBeforeLast('\n', "").trimEnd()}\n\n$warning".trimStart()
        else -> "$raw\n\n$warning".trimStart()
    }
    return copy(text = updated, turnOutcome = answer.turnOutcome, errorKind = answer.errorKind)
}
