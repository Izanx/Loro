package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.DropdownMenu
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Undo
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Remove
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.coerceIn
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.GitHistoryItem
import dev.sergiomoral.loro.data.GitWorkspaceFile
import dev.sergiomoral.loro.data.GitWorkspaceStatus
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import java.time.Duration
import java.time.OffsetDateTime
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

private enum class GitSection(val label: String) {
    Changes("Changes"), Branches("Branches"), History("History"), Sync("Remote and copies")
}

private data class FileGroup(val title: String, val scope: String, val files: List<GitWorkspaceFile>)

@Composable
fun GitWorkspacePanel(
    workspace: LoroApiClient.Workspace,
    refreshKey: Any?,
    onDiff: (String?, String) -> Unit,
    onOpenWorktree: (String) -> Unit = {},
    /** Lines each file adds and removes, by path (MOV-06). */
    stats: Map<String, Pair<Int, Int>> = emptyMap(),
) {
    var data by remember(workspace) { mutableStateOf<GitWorkspaceStatus?>(null) }
    var error by remember(workspace) { mutableStateOf("") }
    var section by remember { mutableStateOf(GitSection.Changes) }
    var busy by remember(workspace) { mutableStateOf(false) }
    var branchName by remember { mutableStateOf("") }
    val historyFiles = remember(workspace) { mutableStateMapOf<String, List<String>>() }
    val collapsed = remember { mutableStateMapOf<String, Boolean>() }
    var selectedCommit by remember { mutableStateOf<String?>(null) }
    var pendingDiscard by remember(workspace) { mutableStateOf<GitWorkspaceFile?>(null) }
    var pendingBranch by remember(workspace) { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    // Lists grow with the screen so tablets show more rows; a file's diff opens full height.
    val listMaxHeight = (LocalConfiguration.current.screenHeightDp * 0.45f).dp.coerceIn(200.dp, 560.dp)

    suspend fun load() {
        try {
            data = workspace.gitStatus()
            error = ""
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message.orEmpty()
        }
    }

    fun action(block: suspend () -> Unit) {
        if (busy) return
        scope.launch {
            try {
                busy = true
                error = ""
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                error = e.message.orEmpty()
            } finally {
                busy = false
            }
        }
    }

    LaunchedEffect(workspace, refreshKey) { load() }
    val git = data

    Column(Modifier.padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        // One row: changes, the current branch (opens the branch list) and history.
        Row(
            Modifier.horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SectionChip(tr("Changes") + (git?.files?.size?.let { " · $it" } ?: ""), section == GitSection.Changes) {
                section = GitSection.Changes
            }
            SectionChip(git?.branch?.ifBlank { "HEAD separado" } ?: "Branches", section == GitSection.Branches, Icons.Rounded.AccountTree) {
                section = GitSection.Branches
            }
            SectionChip("History", section == GitSection.History) { section = GitSection.History }
            val pending = if ((git?.ahead ?: 0) + (git?.behind ?: 0) > 0) " ↑${git?.ahead} ↓${git?.behind}" else ""
            SectionChip(tr("Remote and copies") + pending, section == GitSection.Sync) { section = GitSection.Sync }
            if (busy) Text("Updating…", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
        if (error.isNotBlank()) Text(error, style = MaterialTheme.typography.labelSmall, color = GeminiError)
        if (git == null) {
            Text("Loading Git status…", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            return@Column
        }
        when (section) {
            GitSection.Sync -> GitSyncSection(
                git, workspace, busy, listMaxHeight,
                run = { block -> action { block(); load(); onDiff(null, "combined") } },
                onOpenWorktree = onOpenWorktree,
            )
            GitSection.Changes -> {
                val groups = listOf(
                    FileGroup("Staged", "index", git.files.filter { it.staged }),
                    FileGroup("Unstaged changes", "worktree", git.files.filter { it.unstaged }),
                    FileGroup("New files", "worktree", git.files.filter { it.untracked }),
                ).filter { it.files.isNotEmpty() }
                if (groups.isEmpty()) {
                    EmptyState("All clean", "No pending changes in this project.")
                } else {
                    LazyColumn(Modifier.fillMaxWidth().heightIn(max = listMaxHeight)) {
                        item(key = "summary") {
                            val unique = groups.flatMap { it.files }.distinctBy { it.path }
                            val known = unique.mapNotNull { stats[it.path] }
                            Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text(
                                    if (unique.size == 1) "1 file" else "${unique.size} files",
                                    style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
                                )
                                if (known.isNotEmpty()) {
                                    Text("+${known.sumOf { it.first }}", color = GeminiSuccess, style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono)
                                    Text("−${known.sumOf { it.second }}", color = GeminiError, style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono)
                                }
                            }
                        }
                        groups.forEach { group ->
                            // Groups start folded so long change lists stay short.
                            val isCollapsed = collapsed[group.title] != false
                            item(key = "h-${group.title}") {
                                GroupHeader(group, isCollapsed, busy,
                                    onToggle = { collapsed[group.title] = !isCollapsed },
                                    onAll = {
                                        action {
                                            group.files.forEach { workspace.stage(it.path, group.scope != "index") }
                                            load()
                                            onDiff(null, "combined")
                                        }
                                    })
                            }
                            if (!isCollapsed) items(group.files, key = { "${group.title}-${it.path}" }) { file ->
                                FileRow(
                                    file = file,
                                    stat = stats[file.path],
                                    staged = group.scope == "index",
                                    busy = busy,
                                    onOpen = { onDiff(file.path, group.scope) },
                                    onStage = {
                                        action {
                                            workspace.stage(file.path, group.scope != "index")
                                            load()
                                            onDiff(null, "combined")
                                        }
                                    },
                                    onDiscard = if (group.scope == "worktree") ({ pendingDiscard = file }) else null,
                                )
                            }
                        }
                    }
                    Text(
                        "Tap a file to see its changes. The commit only includes staged ones.",
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiTextMuted,
                    )
                }
            }
            GitSection.Branches -> LazyColumn(Modifier.fillMaxWidth().heightIn(max = listMaxHeight), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(git.branches, key = { it }) { branch ->
                    val current = branch == git.branch
                    ListCard(onClick = if (current || busy) null else ({ pendingBranch = branch })) {
                        Icon(
                            if (current) Icons.Rounded.Check else Icons.Rounded.AccountTree, null,
                            Modifier.size(18.dp), tint = if (current) GeminiSuccess else GeminiTextMuted,
                        )
                        Spacer(Modifier.width(10.dp))
                        Text(branch, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText,
                            fontWeight = if (current) FontWeight.SemiBold else FontWeight.Normal, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        if (current) Text("Current", Modifier.padding(end = 10.dp), style = MaterialTheme.typography.labelSmall, color = GeminiSuccess)
                    }
                }
                item {
                    Row(Modifier.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        LoroTextField(branchName, { branchName = it }, Modifier.weight(1f), singleLine = true,
                            placeholder = { Text("New branch name") })
                        LoroTextButton(enabled = branchName.isNotBlank() && !busy, style = LoroButtonStyle.Primary, onClick = {
                            val name = branchName.trim()
                            action { workspace.branch(name, true); branchName = ""; load(); onDiff(null, "combined") }
                        }) { Text("Create") }
                    }
                }
            }
            GitSection.History -> if (git.history.isEmpty()) {
                EmptyState("No history", "This repository has no commits yet.")
            } else {
                LazyColumn(Modifier.fillMaxWidth().heightIn(max = listMaxHeight), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(git.history, key = { it.id }) { commit ->
                        CommitCard(commit, expanded = selectedCommit == commit.id, files = historyFiles[commit.id]) {
                            selectedCommit = if (selectedCommit == commit.id) null else commit.id
                            if (selectedCommit != null && !historyFiles.containsKey(commit.id)) {
                                action { historyFiles[commit.id] = workspace.commitFiles(commit.id).paths }
                            }
                        }
                    }
                }
            }
        }
    }

    pendingDiscard?.let { file ->
        LoroAlertDialog(
            onDismissRequest = { pendingDiscard = null },
            title = { Text(if (file.untracked) "Delete ${file.path.substringAfterLast('/')}?" else "Discard the changes?") },
            text = {
                Text(
                    if (file.untracked) "The new file will be deleted from the project. This cannot be undone."
                    else "Unstaged changes in ${file.path} will be lost. This cannot be undone."
                )
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
                    pendingDiscard = null
                    action { workspace.discard(file.path); load(); onDiff(null, "combined") }
                }) { Text(if (file.untracked) "Delete" else "Discard") }
            },
            dismissButton = { LoroTextButton(onClick = { pendingDiscard = null }) { Text("Cancel") } },
        )
    }
    pendingBranch?.let { branch ->
        LoroAlertDialog(
            onDismissRequest = { pendingBranch = null },
            title = { Text("Switch to branch $branch?") },
            text = { Text("Project files switch to that branch's version. Uncommitted changes may stop Git from switching.") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    pendingBranch = null
                    action { workspace.branch(branch, false); load(); onDiff(null, "combined") }
                }) { Text("Switch") }
            },
            dismissButton = { LoroTextButton(onClick = { pendingBranch = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun SectionChip(label: String, selected: Boolean, icon: ImageVector? = null, onClick: () -> Unit) {
    val content = if (selected) GeminiOnPrimaryContainer else GeminiTextMuted
    Surface(
        shape = CircleShape,
        color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            if (icon != null) {
                Icon(icon, null, Modifier.size(14.dp), tint = content)
                Spacer(Modifier.width(5.dp))
            }
            Text(label, style = MaterialTheme.typography.labelMedium, color = content, maxLines = 1)
        }
    }
}

@Composable
private fun GroupHeader(group: FileGroup, collapsed: Boolean, busy: Boolean, onToggle: () -> Unit, onAll: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onToggle).padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(foldIcon(!collapsed), null, Modifier.size(18.dp), tint = GeminiTextMuted)
        Spacer(Modifier.width(6.dp))
        Text(group.title, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = GeminiText)
        Text("${group.files.size}", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        Spacer(Modifier.width(8.dp))
        Text(
            if (group.scope == "index") "Unstage all" else "Stage all",
            Modifier.clickable(role = Role.Button, enabled = !busy, onClick = onAll).padding(horizontal = 8.dp, vertical = 6.dp),
            style = MaterialTheme.typography.labelMedium,
            color = GeminiBlue,
        )
    }
}

private fun statusLetter(file: GitWorkspaceFile): Pair<String, String> = when {
    file.untracked -> "N" to "New"
    file.status.contains('D') -> "D" to "Deleted"
    file.status.contains('A') -> "A" to "Added"
    file.status.contains('R') -> "R" to "Renamed"
    else -> "M" to "Modified"
}

@Composable
private fun statusColor(letter: String): Color = when (letter) {
    "N", "A" -> GeminiSuccess
    "D" -> GeminiError
    "R" -> GeminiViolet
    else -> GeminiWarning
}

@Composable
private fun FileRow(
    file: GitWorkspaceFile,
    stat: Pair<Int, Int>?,
    staged: Boolean,
    busy: Boolean,
    onOpen: () -> Unit,
    onStage: () -> Unit,
    onDiscard: (() -> Unit)?,
) {
    val (letter, label) = statusLetter(file)
    val color = statusColor(letter)
    var menu by remember { mutableStateOf(false) }
    // Compact single-line row: status letter, name and folder; actions live in the ⋮ menu.
    Row(
        Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onOpen).padding(start = 26.dp).heightIn(min = 38.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(letter, Modifier.width(16.dp), color = color, style = MaterialTheme.typography.labelMedium,
            fontFamily = LoroMono, fontWeight = FontWeight.Bold)
        Spacer(Modifier.width(6.dp))
        Text(file.path.substringAfterLast('/'), style = MaterialTheme.typography.bodyMedium, color = GeminiText,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.width(8.dp))
        Text(file.path.substringBeforeLast('/', ""), Modifier.weight(1f), style = MaterialTheme.typography.labelSmall,
            color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (stat != null) {
            Text("+${stat.first}", color = GeminiSuccess, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono)
            Spacer(Modifier.width(4.dp))
            Text("−${stat.second}", color = GeminiError, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono)
        }
        Box {
            NamedIconButton(name = tr("Actions for ${file.path} ($label)"), onClick = { menu = true }, enabled = !busy, modifier = Modifier.size(48.dp)) {
                Icon(Icons.Rounded.MoreVert, contentDescription = tr("Actions for ${file.path} ($label)"),
                    Modifier.size(18.dp), tint = GeminiTextMuted)
            }
            LoroDropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                LoroMenuItem(
                    text = if (staged) "Unstage" else "Stage for commit",
                    icon = if (staged) Icons.Rounded.Remove else Icons.Rounded.Add,
                    onClick = { menu = false; onStage() },
                )
                if (onDiscard != null) {
                    LoroMenuItem(
                        text = if (file.untracked) "Delete file" else "Discard changes",
                        icon = Icons.AutoMirrored.Rounded.Undo,
                        danger = true,
                        onClick = { menu = false; onDiscard() },
                    )
                }
            }
        }
    }
}

@Composable
private fun CommitCard(commit: GitHistoryItem, expanded: Boolean, files: List<String>?, onClick: () -> Unit) {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, if (expanded) GeminiBlue else GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button, onClick = onClick),
    ) {
        Column(Modifier.padding(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(30.dp).background(GeminiPrimaryContainer, CircleShape), contentAlignment = Alignment.Center) {
                    Text(initials(commit.author), style = MaterialTheme.typography.labelMedium, color = GeminiOnPrimaryContainer)
                }
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    androidx.compose.material3.Text(commit.subject, style = MaterialTheme.typography.bodyMedium, color = GeminiText, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text("${commit.author} · ${relativeTime(commit.createdAt)} · ${commit.id.take(7)}",
                        style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            AnimatedVisibility(expanded) {
                Column(Modifier.padding(start = 40.dp, top = 8.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    when {
                        files == null -> Text("Loading files…", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                        files.isEmpty() -> Text("No files", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                        else -> files.forEach { path ->
                            Text(path, style = MaterialTheme.typography.labelSmall, color = GeminiText, fontFamily = LoroMono,
                                maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ListCard(onClick: (() -> Unit)?, content: @Composable RowScope.() -> Unit) {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().then(if (onClick != null) Modifier.clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button, onClick = onClick) else Modifier),
    ) {
        Row(
            Modifier.padding(start = 10.dp, end = 2.dp, top = 6.dp, bottom = 6.dp).heightIn(min = 40.dp),
            verticalAlignment = Alignment.CenterVertically,
            content = content,
        )
    }
}

@Composable
private fun EmptyState(title: String, text: String) {
    Column(Modifier.fillMaxWidth().padding(vertical = 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(Icons.Rounded.Check, null, Modifier.size(28.dp), tint = GeminiSuccess)
        Text(title, style = MaterialTheme.typography.titleSmall, color = GeminiText)
        Text(text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
}

private fun initials(name: String): String =
    name.split(' ', '.', '-', '_').filter { it.isNotBlank() }.take(2).joinToString("") { it.first().uppercase() }.ifBlank { "?" }

private fun relativeTime(iso: String): String = runCatching {
    val minutes = Duration.between(OffsetDateTime.parse(iso), OffsetDateTime.now()).toMinutes()
    when {
        minutes < 1 -> "ahora"
        minutes < 60 -> "hace $minutes min"
        minutes < 60 * 24 -> "hace ${minutes / 60} h"
        minutes < 60 * 24 * 30 -> "hace ${minutes / (60 * 24)} d"
        else -> iso.take(10)
    }
}.getOrDefault(iso.take(10))
