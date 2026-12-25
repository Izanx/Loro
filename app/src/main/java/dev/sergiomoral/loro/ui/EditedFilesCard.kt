package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.NamedIconButton
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.SpanStyle
import dev.sergiomoral.loro.data.DiffFileItem
import dev.sergiomoral.loro.data.DiffResponse
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// Which files a turn changed and the card that lists them.
// Moved out of MainScreen.kt (tarea 19).

internal val EDIT_TOOL_NAMES = setOf(
    "edit_file", "write_file", "replace_file_content", "multi_replace_file_content",
    "write_to_file", "edit", "write", "patch", "apply_patch", "create_file",
)

internal fun extractEditedPaths(steps: List<dev.sergiomoral.loro.data.AgentStep>): List<String> =
    steps
        .filter { step ->
            val tool = step.toolName.lowercase()
            val title = step.title.lowercase().substringAfter("·").trim()
            tool in EDIT_TOOL_NAMES ||
                title.startsWith("edit") ||
                title.startsWith("escrib") ||
                title.startsWith("crea") ||
                title.startsWith("modif") ||
                title.startsWith("parche")
        }
        .flatMap { step ->
            step.paths.ifEmpty {
                val raw = step.rawDetail.trim()
                if (raw.contains('/') && !raw.contains('\n') && !raw.contains(' ')) listOf(raw)
                else emptyList()
            }
        }
        .filter { path ->
            path.isNotBlank() &&
                !path.startsWith("/var/folders/") &&
                !path.startsWith("/tmp/") &&
                !path.startsWith("/private/var/")
        }
        .distinct()

/** UX-9: what the last turn with changes did, per file; null until it is read. */
internal class TurnChangesHost(val data: DiffResponse?, val workdir: String = "", val load: () -> Unit)

internal val LocalTurnChanges = androidx.compose.runtime.staticCompositionLocalOf { TurnChangesHost(null) {} }

/** The lines [path] adds and removes in the turn, when the server's list covers it. */
internal fun turnStat(data: DiffResponse?, path: String, workdir: String = ""): DiffFileItem? =
    data?.let { found ->
        val relative = relativeEditedPath(path, workdir) ?: relativeEditedPath(path, found.workdir)
        (found.sessionFiles.ifEmpty { found.files }).firstOrNull {
            it.path == path || (relative != null && it.displayPath == relative)
        }
    }

private fun relativeEditedPath(rawPath: String, rawWorkdir: String): String? {
    val path = rawPath.replace('\\', '/')  // a Windows path (`C:\proj\a.ts`) is absolute too
    val workdir = rawWorkdir.replace('\\', '/')
    if (!path.startsWith('/') && !Regex("^[A-Za-z]:/").containsMatchIn(path)) return path.removePrefix("./")
    if (workdir.isBlank()) return null
    val root = macTempPath(workdir).trimEnd('/') + "/"
    return macTempPath(path).takeIf { it.startsWith(root) }?.removePrefix(root)
}

private fun macTempPath(path: String): String =
    if (path.startsWith("/private/tmp/") || path.startsWith("/private/var/")) path.removePrefix("/private") else path

/** The part of a unified diff that belongs to [name] (a path relative to the project). */
internal fun diffOfFile(diff: String, name: String): String =
    diff.split(Regex("(?m)^(?=diff --git )")).firstOrNull { chunk ->
        val head = chunk.lineSequence().firstOrNull().orEmpty()
        head.endsWith(" b/$name")
    }.orEmpty()

@Composable
internal fun EditedFilesCard(
    editedPaths: List<String>,
    onWorkspaceFile: (String) -> Unit,
    onOpenDiff: (String) -> Unit,
    isLastMessage: Boolean = false,
) {
    var filesExpanded by rememberMessageBoolean("edited_files")
    val turn = LocalTurnChanges.current
    // Not only while the data is missing: the data kept from an earlier turn has none of this turn's files.
    // Reads again on opening and whenever the turn's files change (the turn's end also reads it, see the "done" event).
    androidx.compose.runtime.LaunchedEffect(filesExpanded, isLastMessage, turn.workdir, editedPaths) {
        if (filesExpanded && isLastMessage) turn.load()
    }
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 48.dp)
                    .clickable(role = Role.Button) { filesExpanded = !filesExpanded }
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Icon(
                    Icons.Rounded.Code,
                    contentDescription = null,
                    tint = GeminiBlue,
                    modifier = Modifier.size(18.dp),
                )
                Column(Modifier.weight(1f)) {
                    Text(
                        text = if (editedPaths.size == 1) {
                            "Changed file"
                        } else {
                            tr("Changed files ({})").replace("{}", editedPaths.size.toString())
                        },
                        style = MaterialTheme.typography.labelLarge,
                        color = GeminiText,
                    )
                    Text(
                        text = editedPaths.joinToString(", ") { fileNameOf(it) },
                        style = MaterialTheme.typography.bodySmall,
                        color = GeminiTextMuted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
                Icon(
                    foldIcon(filesExpanded),
                    contentDescription = tr(if (filesExpanded) "Hide" else "Show"),
                    tint = GeminiTextMuted,
                )
            }
            AnimatedVisibility(visible = filesExpanded) {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .padding(start = 12.dp, end = 12.dp, bottom = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(0.dp),
                ) {
                    editedPaths.forEach { path ->
                        val stat = if (isLastMessage) turnStat(turn.data, path, turn.workdir) else null
                        EditedFileRow(path, stat, shortFolder(path, stat, turn.workdir), onWorkspaceFile, onOpenDiff)
                    }
                }
            }
        }
    }
}

/** The file name of a path from any system: a Windows one uses `\` and showed whole. */
internal fun fileNameOf(path: String): String = path.substringAfterLast('/').substringAfterLast('\\')

/** Show the project-relative folder, or an abbreviated location for a path outside the project. */
internal fun shortFolder(path: String, stat: DiffFileItem?, workdir: String = ""): String {
    val relative = stat?.displayPath?.takeIf { it.isNotBlank() && !it.startsWith('/') } ?: relativeEditedPath(path, workdir)
    if (relative != null) return relative.substringBeforeLast('/', "")
    val folder = path.replace('\\', '/').substringBeforeLast('/', "").split('/').filter { it.isNotEmpty() }
    return if (folder.isEmpty()) "" else "…/" + folder.takeLast(2).joinToString("/")
}

@Composable
private fun EditedFileRow(
    path: String,
    stat: DiffFileItem?,
    dirName: String,
    onWorkspaceFile: (String) -> Unit,
    onOpenDiff: (String) -> Unit,
) {
    val fileName = fileNameOf(path)
    // One line per file: name, lines changed and the folder in muted text; the two buttons keep their size.
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 44.dp)
            .padding(start = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text(
            text = androidx.compose.ui.text.buildAnnotatedString {
                append(fileName)
                stat?.additions?.let { added ->
                    append("  ")
                    withStyle(SpanStyle(color = GeminiSuccess)) { append("+$added") }
                }
                stat?.deletions?.let { removed ->
                    append(" ")
                    withStyle(SpanStyle(color = GeminiError)) { append("−$removed") }
                }
                if (dirName.isNotBlank()) withStyle(SpanStyle(color = GeminiTextMuted)) { append("  ·  $dirName") }
            },
            modifier = Modifier.weight(1f),
            style = MaterialTheme.typography.labelMedium,
            color = GeminiText,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        NamedIconButton(name = tr("Open"), onClick = { onWorkspaceFile(path) }, modifier = Modifier.size(44.dp)) {
            Icon(Icons.AutoMirrored.Rounded.OpenInNew, contentDescription = tr("Open"), tint = GeminiBlue, modifier = Modifier.size(20.dp))
        }
        NamedIconButton(name = tr("Diff"), onClick = { onOpenDiff(path) }, modifier = Modifier.size(44.dp)) {
            Icon(Icons.Rounded.Code, contentDescription = tr("Diff"), tint = GeminiTextMuted, modifier = Modifier.size(20.dp))
        }
    }
}
