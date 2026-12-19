package dev.sergiomoral.loro.ui

import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.components.LoroAlertDialog
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.LoroTextField
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/**
 * «Edit the waiting message»: its text and its attachments. Each attachment is a thumbnail; tapping it shows it bigger
 * with a button to take it off, and «+» adds another one. Nothing changes until «Save».
 */
@Composable
internal fun QueuedMessageEditor(
    item: WaitingMessage,
    onDismiss: () -> Unit,
    onSave: (text: String, attachments: List<QueueAttachmentView>, onSaved: (String?) -> Unit) -> Unit,
) {
    val context = LocalContext.current
    var text by rememberSaveable(item.id) { mutableStateOf(item.prompt) }
    var attachments by remember(item.id) { mutableStateOf(item.attachments) }
    var selected by remember(item.id) { mutableStateOf<String?>(null) }
    var addMenu by remember { mutableStateOf(false) }
    var saving by remember(item.id) { mutableStateOf(false) }
    var saveError by remember(item.id) { mutableStateOf<String?>(null) }
    val onPicked = { uris: List<Uri>, fromGallery: Boolean ->
        val added = uris.map { uri ->
            val mime = context.contentResolver.getType(uri).orEmpty()
            val name = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) cursor.getString(0) else null
            } ?: uri.lastPathSegment.orEmpty().ifBlank { "file" }
            QueueAttachmentView(key = uri.toString(), filename = name, isImage = fromGallery || mime.startsWith("image/"), uri = uri)
        }
        attachments = attachments + added.filter { new -> attachments.none { it.key == new.key } }
    }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { onPicked(it, false) }
    val galleryPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(maxItems = 4)) { onPicked(it, true) }
    LoroAlertDialog(
        onDismissRequest = { if (!saving) onDismiss() },
        title = { Text("Edit the waiting message") },
        text = {
            Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                LoroTextField(text, { text = it }, Modifier.fillMaxWidth(), enabled = !saving, label = { Text("Message") }, minLines = 2, maxLines = 8)
                saveError?.let { Text(it, color = GeminiError, style = MaterialTheme.typography.bodyMedium) }
                Row(
                    Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    attachments.forEach { att ->
                        val chosen = selected == att.key
                        val toggle = { selected = if (chosen) null else att.key }
                        Box(
                            Modifier.size(60.dp).clip(RoundedCornerShape(12.dp))
                                .clickable(role = Role.Button, onClick = toggle),
                        ) {
                            AttachmentThumb(att, 60.dp, toggle)
                            if (chosen) Surface(Modifier.matchParentSize(), color = GeminiBlue.copy(alpha = 0.25f), border = BorderStroke(2.dp, GeminiBlue)) {}
                        }
                    }
                    Box {
                        Surface(
                            shape = RoundedCornerShape(12.dp), color = GeminiSurfaceHigh, border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.size(60.dp).clip(RoundedCornerShape(12.dp)).clickable(role = Role.Button, enabled = !saving, onClickLabel = tr("Attach")) { addMenu = true },
                        ) {
                            Box(contentAlignment = Alignment.Center) { Icon(Icons.Rounded.Add, contentDescription = tr("Attach"), tint = GeminiText) }
                        }
                        DropdownMenu(expanded = addMenu, onDismissRequest = { addMenu = false }) {
                            DropdownMenuItem(
                                text = { Text("Gallery") },
                                leadingIcon = { Icon(Icons.Rounded.Image, null) },
                                onClick = {
                                    addMenu = false
                                    galleryPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                                },
                            )
                            DropdownMenuItem(
                                text = { Text("Files") },
                                leadingIcon = { Icon(Icons.Rounded.Description, null) },
                                onClick = { addMenu = false; filePicker.launch("*/*") },
                            )
                        }
                    }
                }
                attachments.firstOrNull { it.key == selected }?.let { att ->
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)), contentAlignment = Alignment.Center) { AttachmentThumb(att, 180.dp) }
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            androidx.compose.material3.Text(att.filename, Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted, maxLines = 1)
                            LoroTextButton(style = LoroButtonStyle.Danger, enabled = !saving, onClick = {
                                attachments = attachments.filterNot { it.key == att.key }
                                selected = null
                            }) {
                                Icon(Icons.Rounded.Delete, null, Modifier.size(16.dp), tint = GeminiError)
                                Text("Remove")
                            }
                        }
                    }
                }
            }
        },
        dismissButton = { LoroTextButton(enabled = !saving, onClick = onDismiss) { Text("Cancel") } },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = !saving && text.isNotBlank(), onClick = {
                saving = true
                saveError = null
                onSave(text, attachments) { error ->
                    saving = false
                    saveError = error
                    if (error == null) onDismiss()
                }
            }) { Text(if (saving) "Saving…" else "Save") }
        },
    )
}

/** An attachment as a square: the picture when it is one (from the phone or from the server), else a document mark. */
@Composable
private fun AttachmentThumb(att: QueueAttachmentView, size: androidx.compose.ui.unit.Dp, onClick: () -> Unit = {}) {
    when {
        att.isImage && att.uri != null -> UriThumbnail(uri = att.uri, size = size)
        // The picture has its own click handler: it must be the one that selects, or the tap never reaches the square around it.
        att.isImage && att.url != null -> RemoteThumbnail(url = att.url, size = size, onClick = onClick)
        else -> Surface(Modifier.size(size), color = GeminiSurfaceHigh) {
            Column(Modifier.padding(6.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                Icon(Icons.Rounded.Description, null, tint = GeminiBlue)
                androidx.compose.material3.Text(att.filename, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 2)
            }
        }
    }
}
