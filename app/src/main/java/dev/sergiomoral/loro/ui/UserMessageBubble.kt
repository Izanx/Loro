package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.CallSplit
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.BookmarkAdd
import androidx.compose.material.icons.rounded.Bookmarks
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono

/** The bubble of a message of the user: attached images, the text and its action row. */
@Composable
internal fun UserMessageBubble(
    msg: ChatMessage,
    longPress: Modifier,
    onPreviewImage: (Any, String) -> Unit,
    onRetryPrompt: (String) -> Unit,
    onEditPrompt: (String, String) -> Unit,
    onSaveMemory: (String) -> Unit,
    onSavePrompt: (String) -> Unit,
    onBranch: () -> Unit,
) {
val clipboard = loroClipboard()
    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = Alignment.End,
        verticalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        if (msg.imageUris.isNotEmpty() || msg.remoteImageUrls.isNotEmpty() || msg.imageNames.isNotEmpty()) {
            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                msg.imageUris.forEach { uri ->
                    UriThumbnail(
                        uri = uri,
                        size = 76.dp,
                        modifier = Modifier
                            .clip(RoundedCornerShape(14.dp))
                            .clickable(role = Role.Button) { onPreviewImage(uri, "Image") }
                    )
                }
                msg.remoteImageUrls.forEach { (url, fname) ->
                    RemoteThumbnail(
                        url = url,
                        size = 76.dp,
                        modifier = Modifier.clip(RoundedCornerShape(14.dp)),
                        onClick = { onPreviewImage(url, fname) }
                    )
                }
                msg.imageNames.forEach { name ->
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant)
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            Icon(
                                Icons.Rounded.Description,
                                contentDescription = null,
                                tint = GeminiBlue,
                                modifier = Modifier.size(14.dp)
                            )
                            Text(
                                text = name,
                                style = MaterialTheme.typography.labelSmall,
                                fontFamily = LoroMono,
                                color = GeminiTextMuted
                            )
                        }
                    }
                }
            }
        }
        Surface(
            shape = RoundedCornerShape(20.dp, 6.dp, 20.dp, 20.dp),
            color = GeminiSurfaceHigh,
            modifier = Modifier.widthIn(max = 320.dp).then(longPress)
        ) {
            UserMessageText(
                text = msg.text,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp)
            )
        }
        Row(
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            if (LocalShowMessageTimes.current) MessageTimeLabel(msg.createdMs)
            MessageActionBubble(Icons.Rounded.ContentCopy, "Copy message") {
                clipboard.setText(AnnotatedString(msg.text))
            }
            MessageActionBubble(Icons.Rounded.Refresh, "Send again") {
                onRetryPrompt(msg.text)
            }
            MessageActionBubble(Icons.Rounded.Edit, "Edit and send again") {
                onEditPrompt(msg.id, msg.text)
            }
            MessageMoreMenu(
                MessageMenuEntry("Save as memory", Icons.Rounded.BookmarkAdd) { onSaveMemory(msg.text) },
                MessageMenuEntry("Save as prompt", Icons.Rounded.Bookmarks) { onSavePrompt(msg.text) },
                MessageMenuEntry("Branch from here", Icons.AutoMirrored.Rounded.CallSplit, onClick = onBranch),
            )
        }
    }
}
