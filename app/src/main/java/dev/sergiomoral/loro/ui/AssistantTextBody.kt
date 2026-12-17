package dev.sergiomoral.loro.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.text.AnnotatedString
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.ui.components.LocalFileOpener
import dev.sergiomoral.loro.ui.components.MarkdownText
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.voice.withoutInternalBlocks

/** The text of an assistant message, with its «stopped» notice or the warning of its last line. */
@Composable
internal fun AssistantTextBody(msg: ChatMessage, isLastMessage: Boolean, onRegenerate: () -> Unit, onWorkspaceFile: (String) -> Unit) {
val clipboard = loroClipboard()
    val trimmed = msg.text.trim()
    val marked = (msg.turnOutcome == null || msg.turnOutcome == ChatTurnOutcome.CANCELLED) && isStoppedMessage(trimmed)
    val isInterrupted = marked || msg.turnOutcome == ChatTurnOutcome.CANCELLED
    val warningLine = if (!isInterrupted && msg.turnOutcome != ChatTurnOutcome.DONE) {
        val lastLine = trimmed.substringAfterLast('\n').trim()
        if (lastLine.startsWith("⚠️")) lastLine.removePrefix("⚠️").trim() else null
    } else null
    val bodyText = when {
        marked -> withoutStopMark(trimmed)
        isInterrupted -> trimmed
        warningLine != null -> trimmed.substringBeforeLast('\n', "").trim()
        else -> msg.text
    }
    if (bodyText.isNotBlank()) {
        CompositionLocalProvider(LocalFileOpener provides onWorkspaceFile) {
            MarkdownText(markdown = withoutInternalBlocks(bodyText))
        }
    }
    if (isInterrupted) {
        StoppedNotice()
    } else if (!warningLine.isNullOrBlank()) {
        ErrorCard(
            detail = warningLine,
            kind = msg.errorKind,
            onRetry = if (isLastMessage) onRegenerate else null,
            onCopy = { clipboard.setText(AnnotatedString(warningLine)) },
        )
    }
}
