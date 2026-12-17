package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Bookmarks
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.SavedPrompt
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

@Composable
fun PromptsSheet(
    prompts: List<SavedPrompt>,
    isLoading: Boolean,
    error: String?,
    prefillContent: String? = null,
    onLoad: () -> Unit,
    onAttach: (SavedPrompt) -> Unit,
    onSave: (id: String?, title: String, content: String, projectOnly: Boolean) -> Unit,
    onDelete: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    LaunchedEffect(Unit) { onLoad() }

    var editingPrompt by remember { mutableStateOf<SavedPrompt?>(null) }
    var creatingNew by remember(prefillContent) { mutableStateOf(!prefillContent.isNullOrBlank()) }
    var deletingPrompt by remember { mutableStateOf<SavedPrompt?>(null) }

    LoroBottomSheet(
        title = "Saved prompts",
        icon = Icons.Rounded.Bookmarks,
        subtitle = "Instructions ready to attach to the chat",
        onDismiss = onDismiss,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = if (prompts.isEmpty()) "No prompts yet"
                    else "${prompts.size} prompt${if (prompts.size == 1) "" else "s"}",
                    style = MaterialTheme.typography.bodySmall,
                    color = GeminiTextMuted
                )
                LoroTextButton(
                    onClick = { creatingNew = true },
                    style = LoroButtonStyle.Primary
                ) {
                    Text("New prompt")
                }
            }

            if (!error.isNullOrBlank()) {
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, GeminiError.copy(alpha = 0.5f)),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        text = error,
                        style = MaterialTheme.typography.bodySmall,
                        color = GeminiError,
                        modifier = Modifier.padding(12.dp)
                    )
                }
            }

            when {
                isLoading && prompts.isEmpty() -> {
                    Box(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 32.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        CircularProgressIndicator(color = GeminiBlue, modifier = Modifier.size(28.dp))
                    }
                }
                prompts.isEmpty() -> {
                    Surface(
                        shape = RoundedCornerShape(20.dp),
                        color = GeminiSurfaceLow,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier.padding(20.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.Bookmarks,
                                contentDescription = null,
                                tint = GeminiTextMuted,
                                modifier = Modifier.size(28.dp)
                            )
                            Text(
                                text = "Save frequent prompts here to reuse them with one tap.",
                                style = MaterialTheme.typography.bodyMedium,
                                color = GeminiTextMuted
                            )
                        }
                    }
                }
                else -> {
                    prompts.forEach { prompt ->
                        PromptItemCard(
                            prompt = prompt,
                            onAttach = {
                                onAttach(prompt)
                                onDismiss()
                            },
                            onEdit = { editingPrompt = prompt },
                            onDelete = { deletingPrompt = prompt }
                        )
                    }
                }
            }
        }
    }

    if (creatingNew || editingPrompt != null) {
        PromptEditorDialog(
            initial = editingPrompt,
            prefillContent = if (editingPrompt == null) prefillContent.orEmpty() else "",
            onDismiss = {
                creatingNew = false
                editingPrompt = null
            },
            onSave = { title, content, projectOnly ->
                onSave(editingPrompt?.id, title, content, projectOnly)
                creatingNew = false
                editingPrompt = null
            }
        )
    }

    deletingPrompt?.let { target ->
        LoroAlertDialog(
            onDismissRequest = { deletingPrompt = null },
            title = { Text("Delete prompt") },
            text = {
                Text(
                    text = "Delete “${target.title}”? This cannot be undone.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = GeminiTextMuted
                )
            },
            confirmButton = {
                LoroTextButton(
                    style = LoroButtonStyle.Danger,
                    onClick = {
                        onDelete(target.id)
                        deletingPrompt = null
                    }
                ) {
                    Text("Delete")
                }
            },
            dismissButton = {
                LoroTextButton(onClick = { deletingPrompt = null }) {
                    Text("Cancel")
                }
            }
        )
    }
}

@Composable
private fun PromptItemCard(
    prompt: SavedPrompt,
    onAttach: () -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
) {
    var menuOpen by remember { mutableStateOf(false) }

    Surface(
        shape = RoundedCornerShape(20.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onAttach)
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        androidx.compose.material3.Text(
                            text = prompt.title,
                            style = MaterialTheme.typography.titleMedium,
                            color = GeminiText,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f, fill = false)
                        )
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiOutlineVariant)
                        ) {
                            Text(
                                text = if (prompt.project.isNotBlank()) "Project" else "General",
                                style = MaterialTheme.typography.labelSmall,
                                color = GeminiTextMuted,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                            )
                        }
                    }
                }
                LoroTextButton(onClick = onAttach, style = LoroButtonStyle.Tonal) {
                    Text("Attach")
                }
                Box {
                    NamedIconButton(name = tr("More options"), onClick = { menuOpen = true }, modifier = Modifier.size(48.dp)) {
                        Icon(
                            imageVector = Icons.Rounded.MoreVert,
                            contentDescription = tr("More options"),
                            tint = GeminiTextMuted
                        )
                    }
                    LoroDropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                        LoroMenuItem(
                            text = "Edit",
                            icon = Icons.Rounded.Edit,
                            onClick = {
                                menuOpen = false
                                onEdit()
                            }
                        )
                        LoroMenuItem(
                            text = "Delete",
                            icon = Icons.Rounded.DeleteOutline,
                            danger = true,
                            onClick = {
                                menuOpen = false
                                onDelete()
                            }
                        )
                    }
                }
            }
            Text(
                text = prompt.content,
                style = MaterialTheme.typography.bodySmall,
                color = GeminiTextMuted,
                maxLines = 4,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

@Composable
private fun PromptEditorDialog(
    initial: SavedPrompt?,
    prefillContent: String = "",
    onDismiss: () -> Unit,
    onSave: (title: String, content: String, projectOnly: Boolean) -> Unit,
) {
    var title by remember(initial?.id) { mutableStateOf(initial?.title.orEmpty()) }
    var content by remember(initial?.id, prefillContent) {
        mutableStateOf(initial?.content ?: prefillContent)
    }
    var projectOnly by remember(initial?.id) { mutableStateOf(!initial?.project.isNullOrBlank()) }

    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (initial == null) "New prompt" else "Edit prompt") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                LoroTextField(
                    value = title,
                    onValueChange = { title = it },
                    placeholder = { Text("Title (e.g. Review PR)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                LoroTextField(
                    value = content,
                    onValueChange = { content = it },
                    placeholder = { Text("Write the prompt text here…") },
                    minLines = 3,
                    maxLines = 7,
                    modifier = Modifier.fillMaxWidth()
                )
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable(role = Role.Button) { projectOnly = !projectOnly },
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    LoroCheckbox(checked = projectOnly, onCheckedChange = { projectOnly = it })
                    Text(
                        text = "Only for this project",
                        style = MaterialTheme.typography.bodyMedium,
                        color = GeminiText
                    )
                }
                Spacer(modifier = Modifier.height(2.dp))
            }
        },
        confirmButton = {
            LoroTextButton(
                style = LoroButtonStyle.Primary,
                enabled = content.isNotBlank(),
                onClick = { onSave(title.trim(), content.trim(), projectOnly) }
            ) {
                Text("Save")
            }
        },
        dismissButton = {
            LoroTextButton(onClick = onDismiss) {
                Text("Cancel")
            }
        }
    )
}
