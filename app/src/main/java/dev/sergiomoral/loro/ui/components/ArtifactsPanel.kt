package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ProjectArtifact
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import androidx.compose.material3.Text as PlainText

/**
 * CAP-23: the «Artifacts» tool, the files agents produced in the active project (plans, reports…). Tap one to read
 * it; its conversation opens from the row; «Remove from list» only takes it off the list, never deletes the file.
 */
@Composable
fun ArtifactsPanel(
    workdir: String,
    artifacts: List<ProjectArtifact>,
    loading: Boolean,
    error: String?,
    onRefresh: () -> Unit,
    onOpen: (ProjectArtifact) -> Unit,
    onOpenConversation: (ProjectArtifact) -> Unit,
    onRemove: (ProjectArtifact) -> Unit,
) {
    LaunchedEffect(workdir) { onRefresh() }
    var query by remember { mutableStateOf("") }
    var removing by remember { mutableStateOf<ProjectArtifact?>(null) }
    val shown = remember(artifacts, query) {
        val q = query.trim()
        if (q.isEmpty()) artifacts else artifacts.filter { it.name.contains(q, ignoreCase = true) }
    }
    Column(Modifier.fillMaxSize().padding(top = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        LoroTextField(
            value = query,
            onValueChange = { query = it },
            singleLine = true,
            placeholder = { Text("Search artifacts") },
            leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null, tint = GeminiTextMuted) },
            modifier = Modifier.fillMaxWidth(),
        )
        when {
            error != null && artifacts.isEmpty() -> EmptyNote(error) { LoroTextButton(onClick = onRefresh) { Text("Try again") } }
            loading && artifacts.isEmpty() -> EmptyNote(tr("Loading…"))
            artifacts.isEmpty() -> EmptyNote(tr("No artifacts in this project yet. When the agent writes a plan or a report, it appears here."))
            shown.isEmpty() -> EmptyNote(tr("Nothing matches your search."))
            else -> LazyColumn(Modifier.fillMaxWidth().weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(shown, key = { it.id }) { artifact ->
                    ArtifactRow(artifact, onOpen, onOpenConversation) { removing = artifact }
                }
            }
        }
    }
    removing?.let { artifact ->
        LoroAlertDialog(
            onDismissRequest = { removing = null },
            title = { Text("Remove from list") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    PlainText(artifact.name, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                    Text("It stops showing in this list. The file stays on the disk.")
                }
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = { removing = null; onRemove(artifact) }) { Text("Remove") }
            },
            dismissButton = { LoroTextButton(onClick = { removing = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun EmptyNote(message: String, action: (@Composable () -> Unit)? = null) {
    Column(
        Modifier.fillMaxWidth().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        PlainText(message, style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
        action?.invoke()
    }
}

@Composable
private fun ArtifactRow(
    artifact: ProjectArtifact,
    onOpen: (ProjectArtifact) -> Unit,
    onOpenConversation: (ProjectArtifact) -> Unit,
    onRemove: () -> Unit,
) {
    val missing = !artifact.exists
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().alpha(if (missing) 0.55f else 1f),
    ) {
        Row(Modifier.padding(start = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Row(
                Modifier.weight(1f).heightIn(min = 56.dp).clickable(role = Role.Button, enabled = !missing) { onOpen(artifact) }.padding(vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Icon(Icons.Rounded.Description, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(20.dp))
                Column(Modifier.weight(1f)) {
                    PlainText(artifact.name, style = MaterialTheme.typography.bodyMedium, color = GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    val detail = listOf(lastUseLabel(artifact.updatedAt), sizeText(artifact.size)).filter { it.isNotBlank() }.joinToString(" · ")
                    PlainText(detail, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                    if (missing) {
                        Text("The file no longer exists", style = MaterialTheme.typography.labelSmall, color = GeminiError)
                    } else if (artifact.conversationId.isNotBlank()) {
                        Text(
                            "Open conversation",
                            style = MaterialTheme.typography.labelMedium,
                            color = GeminiBlue,
                            modifier = Modifier.clickable(role = Role.Button) { onOpenConversation(artifact) }.heightIn(min = 28.dp).padding(top = 4.dp),
                        )
                    }
                }
            }
            NamedIconButton(name = tr("Remove from list"), onClick = onRemove, modifier = Modifier.size(48.dp)) {
                Icon(Icons.Rounded.DeleteOutline, contentDescription = tr("Remove from list"), tint = GeminiTextMuted, modifier = Modifier.size(20.dp))
            }
        }
    }
}
