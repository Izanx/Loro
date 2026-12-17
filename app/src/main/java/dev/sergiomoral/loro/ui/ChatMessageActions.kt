package dev.sergiomoral.loro.ui

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.CallSplit
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.BookmarkAdd
import androidx.compose.material.icons.rounded.Bookmarks
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.FormatQuote
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.ThumbDown
import androidx.compose.material.icons.rounded.ThumbUp
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.runtime.Composable
import androidx.compose.runtime.MutableState
import androidx.compose.ui.text.AnnotatedString
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.ui.components.LoroActionSheet
import dev.sergiomoral.loro.ui.components.SheetAction
import dev.sergiomoral.loro.voice.withoutInternalBlocks

@Composable
internal fun ChatMessageActions(
    expanded: MutableState<Boolean>,
    msg: ChatMessage,
    hasModels: Boolean,
    onRetryPrompt: (String) -> Unit,
    onEditPrompt: (String, String) -> Unit,
    onSaveMemory: (String) -> Unit,
    onSavePrompt: (String) -> Unit,
    onBranch: () -> Unit,
    onListen: () -> Unit,
    onRegenerate: () -> Unit,
    onQuote: (String) -> Unit,
    onRate: ((Boolean) -> Unit)?,
    onRetryWithModel: (String) -> Unit,
) {
    if (!expanded.value) return
    val clipboard = loroClipboard()
    val actions = when {
        msg.role == MessageRole.USER -> listOf(
            SheetAction(Icons.Rounded.ContentCopy, "Copy message") { clipboard.setText(AnnotatedString(msg.text)) },
            SheetAction(Icons.Rounded.Refresh, "Send again") { onRetryPrompt(msg.text) },
            SheetAction(Icons.Rounded.Edit, "Edit and send again") { onEditPrompt(msg.id, msg.text) },
            SheetAction(Icons.Rounded.BookmarkAdd, "Save as memory") { onSaveMemory(msg.text) },
            SheetAction(Icons.Rounded.Bookmarks, "Save as prompt") { onSavePrompt(msg.text) },
            SheetAction(Icons.AutoMirrored.Rounded.CallSplit, "Branch from here") { onBranch() },
        )
        msg.role == MessageRole.ASSISTANT && !msg.isStreaming && msg.text.isNotBlank() -> listOfNotNull(
            SheetAction(Icons.AutoMirrored.Rounded.VolumeUp, "Listen") { onListen() },
            SheetAction(Icons.Rounded.ContentCopy, "Copy") { clipboard.setText(AnnotatedString(withoutInternalBlocks(msg.text))) },
            SheetAction(Icons.Rounded.Refresh, "Regenerate") { onRegenerate() },
            SheetAction(Icons.Rounded.FormatQuote, "Quote") { onQuote(withoutInternalBlocks(msg.text)) },
            SheetAction(Icons.Rounded.BookmarkAdd, "Save as memory") { onSaveMemory(withoutInternalBlocks(msg.text)) },
            SheetAction(Icons.AutoMirrored.Rounded.CallSplit, "Branch from here") { onBranch() },
            onRate?.let { rate -> SheetAction(Icons.Rounded.ThumbUp, "Good result") { rate(true) } },
            onRate?.let { rate -> SheetAction(Icons.Rounded.ThumbDown, "Bad result") { rate(false) } },
            if (hasModels) SheetAction(Icons.Rounded.Tune, "Retry with another model") { onRetryWithModel("") } else null,
        )
        else -> emptyList()
    }
    if (actions.isEmpty()) expanded.value = false
    else LoroActionSheet(
        title = if (msg.role == MessageRole.USER) "Your message" else "Answer",
        icon = if (msg.role == MessageRole.USER) Icons.Rounded.Person else Icons.Rounded.Forum,
        actions = actions,
        onDismiss = { expanded.value = false },
    )
}
