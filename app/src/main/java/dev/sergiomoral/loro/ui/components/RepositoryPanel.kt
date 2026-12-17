package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.rounded.WrapText
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AddCircleOutline
import androidx.compose.material.icons.rounded.Archive
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Cloud
import androidx.compose.material.icons.rounded.CloudDownload
import androidx.compose.material.icons.rounded.CloudUpload
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.EditNote
import androidx.compose.material.icons.rounded.FilterAlt
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Label
import androidx.compose.material.icons.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Remove
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material.icons.rounded.Sync
import androidx.compose.material.icons.rounded.Unarchive
import androidx.compose.material.icons.rounded.Upload
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.GitCommitDetail
import dev.sergiomoral.loro.data.GitCommitFile
import dev.sergiomoral.loro.data.GitGraphCommit
import dev.sergiomoral.loro.data.GitGraphHistory
import dev.sergiomoral.loro.data.GitRef
import dev.sergiomoral.loro.data.GitRepositoryOverview
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.readableError
import dev.sergiomoral.loro.ui.theme.BranchLaneColors
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurface
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTertiaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroMono
import java.time.Duration
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** Lane colours, the same as the web: the server cycles through 8 and a lane keeps its colour. */
private val LANE_COLORS get() = BranchLaneColors
internal fun laneColor(index: Int) = LANE_COLORS[Math.floorMod(index, LANE_COLORS.size)]
private const val PAGE = 200
private val LANE = 14.dp

private enum class RepoSection(val label: String) {
    History("History"), Branches("Branches"), Remotes("Remotes"), Tags("Tags"), Stash("Stash"), Copies("Working copies")
}

/** A dialog the tab is waiting on: a name to type, or a yes/no before something that changes the repository. */
private sealed interface RepoAsk {
    data class Name(val title: String, val onName: suspend (String) -> Unit) : RepoAsk
    data class Confirm(val title: String, val text: String, val ok: String, val danger: Boolean, val onYes: suspend () -> Unit) : RepoAsk
}

/** User content (commit messages, branch names): shown as it is, never through the translator. */
@Composable
private fun Plain(
    text: String, modifier: Modifier = Modifier, color: Color = GeminiText,
    style: androidx.compose.ui.text.TextStyle = MaterialTheme.typography.bodyMedium,
    fontWeight: FontWeight? = null, maxLines: Int = 1, mono: Boolean = false,
) = Text(AnnotatedString(text), modifier, color = color, style = style, fontWeight = fontWeight, maxLines = maxLines,
    overflow = TextOverflow.Ellipsis, fontFamily = if (mono) LoroMono else null)

/**
 * «Repository» tab (REPO-4): a Git client in the style of the desktop ones. The history with its lane graph
 * (worked out by the server, drawn here), the commit in detail and the branches, remotes, tags, stash and copies.
 * On a tablet the history and the commit sit side by side.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RepositoryPanel(
    workspace: LoroApiClient.Workspace,
    onOpenWorktree: (String) -> Unit,
    onOpenChanges: () -> Unit,
    wrap: Boolean,
    onToggleWrap: () -> Unit = {},
) {
    var overview by remember(workspace) { mutableStateOf<GitRepositoryOverview?>(null) }
    var history by remember(workspace) { mutableStateOf<GitGraphHistory?>(null) }
    var limit by remember(workspace) { mutableIntStateOf(PAGE) }
    var everyBranch by remember(workspace) { mutableStateOf(true) }
    var filter by remember(workspace) { mutableStateOf("") }
    var section by remember(workspace) { mutableStateOf(RepoSection.History) }
    var selected by remember(workspace) { mutableStateOf<String?>(null) }
    var detail by remember(workspace) { mutableStateOf<GitCommitDetail?>(null) }
    var openFile by remember(workspace) { mutableStateOf<GitCommitFile?>(null) }
    var fileDiff by remember(workspace) { mutableStateOf<String?>(null) }
    var busy by remember(workspace) { mutableStateOf(false) }
    var note by remember(workspace) { mutableStateOf("") }
    var noteError by remember(workspace) { mutableStateOf(false) }
    var ask by remember(workspace) { mutableStateOf<RepoAsk?>(null) }
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    val clipboard = loroClipboard()

    suspend fun load() {
        try {
            overview = workspace.repository()
            history = workspace.history(limit, everyBranch)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            note = readableError(e.message.orEmpty()); noteError = true
        }
    }

    /** Runs a Git action with the bar disabled, says how it went and reloads. */
    fun run(done: String? = null, block: suspend () -> Unit) {
        if (busy) return
        scope.launch {
            busy = true; note = tr("Working…"); noteError = false
            try {
                block()
                load()
                note = tr(done ?: "Done.")
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                note = readableError(e.message.orEmpty()); noteError = true
            } finally {
                busy = false
            }
        }
    }

    fun select(sha: String?) {
        selected = sha; detail = null; openFile = null; fileDiff = null
        if (sha == null) return
        scope.launch {
            try {
                val loaded = workspace.commit(sha)
                if (selected == sha) detail = loaded
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                note = readableError(e.message.orEmpty()); noteError = true
            }
        }
    }

    fun openDiff(file: GitCommitFile) {
        val sha = selected ?: return
        openFile = file; fileDiff = null
        scope.launch {
            try {
                val text = workspace.commitDiff(sha, file.path)
                if (openFile == file && selected == sha) fileDiff = text  // ADF-06: not the diff of a commit left behind
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                note = readableError(e.message.orEmpty()); noteError = true
            }
        }
    }

    LaunchedEffect(workspace, limit, everyBranch) { load() }
    val repo = overview
    val current = repo?.branches?.firstOrNull { it.current }

    Column(Modifier.fillMaxSize().padding(top = 8.dp)) {
        // The current branch and the actions, as in a desktop client's toolbar.
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Surface(
                shape = CircleShape, color = GeminiPrimaryContainer.copy(alpha = 0.6f), border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.5f)),
                modifier = Modifier.weight(1f).clip(CircleShape).clickable(role = Role.Button) { section = if (section == RepoSection.Branches) RepoSection.History else RepoSection.Branches },
            ) {
                Row(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Icon(Icons.Rounded.AccountTree, null, Modifier.size(16.dp), tint = GeminiOnPrimaryContainer)
                    if (repo == null) Text("Loading…", color = GeminiOnPrimaryContainer, style = MaterialTheme.typography.labelLarge)
                    else Plain(repo.branch.ifBlank { tr("Detached HEAD") }, Modifier.weight(1f, fill = false), GeminiOnPrimaryContainer, MaterialTheme.typography.labelLarge, FontWeight.SemiBold)
                }
            }
            Row {
                ToolbarAction(Icons.Rounded.Sync, "Fetch", busy) { run("Remote checked.") { workspace.remote("fetch") } }
                ToolbarAction(Icons.Rounded.Download, "Pull", busy, current?.behind ?: 0) { run { workspace.remote("pull") } }
                ToolbarAction(Icons.Rounded.Upload, "Push", busy, current?.ahead ?: 0) { run { workspace.push() } }
                ToolbarAction(Icons.Rounded.Archive, "Stash", busy, repo?.stashes?.size ?: 0) { run { workspace.stash("push") } }
                ToolbarAction(Icons.Rounded.Add, "New branch", busy) {
                    ask = RepoAsk.Name(tr("New branch")) { name -> run("Branch created.") { workspace.branch(name, true) } }
                }
                ToolbarAction(Icons.Rounded.Refresh, "Reload", busy) { scope.launch { load() } }
            }
        }
        if (note.isNotBlank()) {
            Text(note, Modifier.padding(top = 4.dp), color = if (noteError) GeminiError else GeminiTextMuted, style = MaterialTheme.typography.labelSmall, maxLines = 3)
        }
        PullRequestCard(workspace)
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            RepoSection.entries.forEach { entry ->
                val count = when (entry) {
                    RepoSection.History -> 0
                    RepoSection.Branches -> repo?.branches?.size ?: 0
                    RepoSection.Remotes -> repo?.remotes?.sumOf { it.branches.size } ?: 0
                    RepoSection.Tags -> repo?.tags?.size ?: 0
                    RepoSection.Stash -> repo?.stashes?.size ?: 0
                    RepoSection.Copies -> repo?.worktrees?.size ?: 0
                }
                val on = section == entry
                Surface(
                    shape = CircleShape, color = if (on) GeminiBlue else GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, if (on) GeminiBlue else GeminiOutlineVariant),
                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { section = entry }.semantics { this.selected = on },
                ) {
                    Text(tr(entry.label) + if (count > 0) " $count" else "", Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                        color = if (on) GeminiOnPrimary else GeminiTextMuted, style = MaterialTheme.typography.labelLarge)
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val wide = maxWidth >= 720.dp
            if (section != RepoSection.History || repo == null) {
                if (repo == null) Text("Loading…", color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
                else SectionList(section, repo, busy,
                    onJump = { name ->
                        val commit = history?.commits?.firstOrNull { c -> c.refs.any { it.name == name } }
                        if (commit == null) { note = tr("That commit is further back in the history. Load more commits."); noteError = false }
                        else { section = RepoSection.History; filter = ""; select(commit.id) }
                    },
                    onSwitch = { name ->
                        if (repo.changes > 0) ask = RepoAsk.Confirm(tr("Switch branch with changes not committed?"),
                            tr("Git keeps them if they do not clash with the other branch; if they do, it refuses and nothing changes."), tr("Switch"), false) {
                            run("Branch switched.") { workspace.branch(name, false) }
                        } else run("Branch switched.") { workspace.branch(name, false) }
                    },
                    onDelete = { name ->
                        ask = RepoAsk.Confirm("${tr("Delete branch")} $name?", tr("Only if it is already merged: Git refuses to lose commits."), tr("Delete"), true) {
                            run("Branch deleted.") { workspace.deleteBranch(name) }
                        }
                    },
                    onWorkOn = { name -> run("Branch switched.") { workspace.branch(name, false) } },
                    onStash = { stash, pop ->
                        if (pop) run { workspace.stash("pop", stash) }
                        else ask = RepoAsk.Confirm(tr("Delete these changes set aside?"), stash.message, tr("Delete"), true) { run { workspace.stash("drop", stash) } }
                    },
                    onSetAside = { run { workspace.stash("push") } },
                    onTreeAdd = { ask = RepoAsk.Name(tr("New copy on a branch")) { name -> run { workspace.worktree("add", branch = name) } } },
                    onTreeOpen = onOpenWorktree,
                    onTreeRemove = { path ->
                        ask = RepoAsk.Confirm(tr("Remove this copy?"), tr("Its folder is deleted. The branch and its commits stay."), tr("Remove"), true) {
                            run { workspace.worktree("remove", path = path) }
                        }
                    },
                )
                return@BoxWithConstraints
            }
            val list: @Composable (Modifier) -> Unit = { modifier ->
                HistoryList(
                    history, repo, filter, { filter = it }, everyBranch, { everyBranch = !everyBranch; history = null },
                    selected, listState, modifier, onOpenChanges,
                    onSelect = { select(it) }, onMore = { limit += PAGE },
                )
            }
            val detailPane: @Composable (Modifier) -> Unit = { modifier ->
                val shown = detail
                val file = openFile
                when {
                    selected == null -> EmptyDetail(modifier)
                    file != null -> FileDiffPane(file, fileDiff, wrap, onToggleWrap, modifier) { openFile = null; fileDiff = null }
                    shown == null || shown.id != selected -> Box(modifier, contentAlignment = Alignment.Center) {
                        Text("Loading…", color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
                    }
                    else -> CommitDetailPane(
                        shown, history?.commits?.firstOrNull { it.id == shown.id }?.color ?: 0, showBack = !wide, modifier = modifier,
                        onBack = { select(null) }, onParent = { select(it) }, onFile = { openDiff(it) },
                        onCopy = { clipboard.setText(AnnotatedString(shown.id)); note = tr("SHA copied."); noteError = false },
                        onBranchHere = {
                            ask = RepoAsk.Name(tr("New branch here")) { name -> run("Branch created.") { workspace.branchAt(name, shown.id, false) } }
                        },
                    )
                }
            }
            if (wide) {
                Row(Modifier.fillMaxSize()) {
                    list(Modifier.weight(0.55f).fillMaxHeight())
                    Box(Modifier.width(1.dp).fillMaxHeight().background(GeminiOutlineVariant))
                    detailPane(Modifier.weight(0.45f).fillMaxHeight().padding(start = 10.dp))
                }
            } else if (selected != null) {
                detailPane(Modifier.fillMaxSize())
            } else {
                list(Modifier.fillMaxSize())
            }
        }
    }

    when (val pending = ask) {
        is RepoAsk.Name -> {
            var value by remember(pending) { mutableStateOf("") }
            LoroAlertDialog(
                onDismissRequest = { ask = null },
                title = { Text(pending.title) },
                text = { LoroTextField(value, { value = it }, singleLine = true, placeholder = { Text("Branch name") }) },
                confirmButton = {
                    LoroTextButton(enabled = value.isNotBlank(), style = LoroButtonStyle.Primary, onClick = {
                        val name = value.trim(); ask = null
                        scope.launch { pending.onName(name) }
                    }) { Text("Create") }
                },
                dismissButton = { LoroTextButton(onClick = { ask = null }) { Text("Cancel") } },
            )
        }
        is RepoAsk.Confirm -> LoroAlertDialog(
            onDismissRequest = { ask = null },
            title = { Text(pending.title) },
            text = { Text(pending.text) },
            confirmButton = {
                LoroTextButton(style = if (pending.danger) LoroButtonStyle.Danger else LoroButtonStyle.Primary, onClick = {
                    ask = null
                    scope.launch { pending.onYes() }
                }) { Text(pending.ok) }
            },
            dismissButton = { LoroTextButton(onClick = { ask = null }) { Text("Cancel") } },
        )
        null -> Unit
    }
}

@Composable
private fun SyncBadge(text: String, color: Color) {
    Text(AnnotatedString(text), Modifier.background(color.copy(alpha = 0.16f), RoundedCornerShape(6.dp)).padding(horizontal = 5.dp, vertical = 1.dp),
        color = color, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono, fontWeight = FontWeight.SemiBold)
}

@Composable
private fun ToolbarAction(icon: ImageVector, label: String, busy: Boolean, badge: Int = 0, onClick: () -> Unit) {
    Box {
        IconButton(onClick = onClick, enabled = !busy, modifier = Modifier.size(40.dp)) {
            Icon(icon, contentDescription = tr(label), tint = if (busy) GeminiTextMuted.copy(alpha = 0.5f) else GeminiTextMuted, modifier = Modifier.size(21.dp))
        }
        if (badge > 0) {
            Text(AnnotatedString(if (badge > 99) "99+" else badge.toString()),
                Modifier.align(Alignment.TopEnd).padding(top = 2.dp).background(GeminiBlue, CircleShape).padding(horizontal = 4.dp),
                color = GeminiOnPrimary, style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
private fun HistoryList(
    history: GitGraphHistory?,
    repo: GitRepositoryOverview,
    filter: String,
    onFilter: (String) -> Unit,
    everyBranch: Boolean,
    onToggleScope: () -> Unit,
    selected: String?,
    listState: androidx.compose.foundation.lazy.LazyListState,
    modifier: Modifier,
    onOpenChanges: () -> Unit,
    onSelect: (String) -> Unit,
    onMore: () -> Unit,
) {
    Column(modifier) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            LoroTextField(
                filter, onFilter, Modifier.weight(1f), singleLine = true,
                placeholder = { Text("Filter by message, author or SHA") },
                leadingIcon = { Icon(Icons.Rounded.Search, null, Modifier.size(18.dp), tint = GeminiTextMuted) },
            )
            Surface(
                shape = CircleShape, color = if (!everyBranch) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, if (!everyBranch) GeminiBlue else GeminiOutlineVariant),
                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onToggleScope).semantics { this.selected = !everyBranch },
            ) {
                Row(Modifier.padding(horizontal = 10.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.FilterAlt, contentDescription = tr("Only this branch"), Modifier.size(18.dp),
                        tint = if (!everyBranch) GeminiOnPrimaryContainer else GeminiTextMuted)
                }
            }
        }
        if (repo.changes > 0) {
            Surface(
                shape = RoundedCornerShape(14.dp), color = GeminiTertiaryContainer.copy(alpha = 0.35f),
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp).clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button, onClick = onOpenChanges),
            ) {
                Row(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Rounded.EditNote, null, Modifier.size(20.dp), tint = GeminiText)
                    Text(if (repo.changes == 1) tr("1 file changed, not committed") else tr("{} files changed, not committed").replace("{}", repo.changes.toString()),
                        Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    Text("See in Diffs", color = GeminiBlue, style = MaterialTheme.typography.labelLarge)
                    Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, Modifier.size(18.dp), tint = GeminiBlue)
                }
            }
        }
        Spacer(Modifier.height(4.dp))
        if (history == null) {
            Text("Loading…", Modifier.padding(12.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
            return@Column
        }
        val wanted = filter.trim().lowercase()
        val commits = if (wanted.isEmpty()) history.commits else history.commits.filter { c ->
            "${c.subject} ${c.author} ${c.id} ${c.refs.joinToString(" ") { it.name }}".lowercase().contains(wanted)
        }
        val headId = history.commits.firstOrNull { c -> c.refs.any { it.kind == "head" } }?.id
        LazyColumn(Modifier.fillMaxSize(), state = listState) {
            items(commits, key = { it.id }) { commit ->
                CommitRow(commit, history.width, graph = wanted.isEmpty(), isHead = commit.id == headId, selected = commit.id == selected) { onSelect(commit.id) }
            }
            if (commits.isEmpty()) item { Text(if (wanted.isEmpty()) "No commits yet." else "No commit matches.", Modifier.padding(16.dp), color = GeminiTextMuted) }
            if (history.more && wanted.isEmpty()) item {
                Box(Modifier.fillMaxWidth().padding(12.dp), contentAlignment = Alignment.Center) {
                    LoroTextButton(onClick = onMore) { Text("Load more commits") }
                }
            }
        }
    }
}

@Composable
private fun CommitRow(commit: GitGraphCommit, width: Int, graph: Boolean, isHead: Boolean, selected: Boolean, onClick: () -> Unit) {
    val height = 58.dp
    val color = laneColor(commit.color)
    val surface = GeminiSurface
    Row(
        Modifier.fillMaxWidth().height(height)
            .background(if (selected) GeminiPrimaryContainer.copy(alpha = 0.5f) else Color.Transparent)
            .clickable(role = Role.Button, onClick = onClick)
            .semantics(mergeDescendants = true) { this.selected = selected },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (graph) {
            val graphWidth = LANE * (width.coerceAtLeast(1) - 1) + 18.dp
            Canvas(Modifier.width(graphWidth).fillMaxHeight()) {
                val lane = LANE.toPx()
                val x = { index: Int -> 9.dp.toPx() + index * lane }
                val mid = size.height / 2
                val stroke = 2.dp.toPx()
                fun segment(from: Int, to: Int, y0: Float, y1: Float, c: Int) {
                    val path = Path().apply {
                        moveTo(x(from), y0)
                        if (from == to) lineTo(x(to), y1)
                        else cubicTo(x(from), (y0 + y1) / 2, x(to), (y0 + y1) / 2, x(to), y1)
                    }
                    drawPath(path, laneColor(c), style = Stroke(stroke, cap = StrokeCap.Round))
                }
                commit.up.forEach { s -> if (s.size == 3) segment(s[0], s[1], 0f, mid, s[2]) }
                commit.down.forEach { s -> if (s.size == 3) segment(s[0], s[1], mid, size.height, s[2]) }
                val center = Offset(x(commit.lane), mid)
                when {
                    isHead -> {
                        drawCircle(surface, 6.5.dp.toPx(), center)
                        drawCircle(color, 6.5.dp.toPx(), center, style = Stroke(2.5.dp.toPx()))
                        drawCircle(color, 2.5.dp.toPx(), center)
                    }
                    commit.parents.size > 1 -> {
                        drawCircle(surface, 5.dp.toPx(), center)
                        drawCircle(color, 5.dp.toPx(), center, style = Stroke(2.dp.toPx()))
                    }
                    else -> drawCircle(color, 5.dp.toPx(), center)
                }
            }
        } else Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f).padding(start = 6.dp, end = 8.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                commit.refs.take(3).forEach { RefChip(it, color) }
                Plain(commit.subject.ifBlank { tr("(no message)") }, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Avatar(commit.author, 16.dp)
                Plain("${commit.author} · ${relative(commit.date)}", Modifier.weight(1f), GeminiTextMuted, MaterialTheme.typography.labelSmall)
                Plain(commit.short, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall, mono = true)
            }
        }
    }
}

@Composable
private fun RefChip(ref: GitRef, lane: Color) {
    val (icon, label) = when (ref.kind) {
        "head" -> Icons.Rounded.CheckCircle to "Current branch"
        "tag" -> Icons.Rounded.Label to "Tag"
        "remote" -> Icons.Rounded.Cloud to "Remote branch"
        else -> Icons.Rounded.AccountTree to "Branch"
    }
    val tint = if (ref.kind == "tag") GeminiWarning else lane
    val filled = ref.kind == "head"
    Row(
        Modifier.widthIn(max = 150.dp)
            .background(if (filled) tint else tint.copy(alpha = 0.14f), CircleShape)
            .border(1.dp, tint, CircleShape)
            .padding(start = 4.dp, end = 7.dp, top = 1.dp, bottom = 1.dp)
            .semantics(mergeDescendants = true) { contentDescription = "${tr(label)}: ${ref.name}" },
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Icon(icon, null, Modifier.size(12.dp), tint = if (filled) Color.White else tint)
        Plain(ref.name, color = if (filled) Color.White else tint, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun Avatar(name: String, size: Dp) {
    val color = LANE_COLORS[Math.floorMod(name.fold(0) { acc, ch -> acc * 31 + ch.code }, LANE_COLORS.size)]
    val letters = name.trim().split(Regex("\\s+")).filter { it.isNotBlank() }.let { words ->
        ((words.firstOrNull()?.take(1) ?: "?") + (if (words.size > 1) words.last().take(1) else "")).uppercase()
    }
    Box(Modifier.size(size).background(color, CircleShape), contentAlignment = Alignment.Center) {
        Text(AnnotatedString(letters), color = Color.White, fontWeight = FontWeight.Bold,
            style = if (size > 24.dp) MaterialTheme.typography.titleSmall else MaterialTheme.typography.labelSmall.copy(fontSize = MaterialTheme.typography.labelSmall.fontSize * 0.75f))
    }
}

@Composable
private fun EmptyDetail(modifier: Modifier) {
    Column(modifier, verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(Icons.Rounded.AccountTree, null, Modifier.size(40.dp), tint = GeminiTextMuted.copy(alpha = 0.6f))
        Text("Choose a commit to see its changes.", Modifier.padding(16.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CommitDetailPane(
    detail: GitCommitDetail, laneIndex: Int, showBack: Boolean, modifier: Modifier,
    onBack: () -> Unit, onParent: (String) -> Unit, onFile: (GitCommitFile) -> Unit, onCopy: () -> Unit, onBranchHere: () -> Unit,
) {
    Column(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (showBack) IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, tr("Back to history"), tint = GeminiText) }
            Text("Commit", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Spacer(Modifier.width(6.dp))
            Plain(detail.short, Modifier.weight(1f), GeminiBlue, MaterialTheme.typography.titleSmall, mono = true)
            IconButton(onClick = onBranchHere) { Icon(Icons.Rounded.AddCircleOutline, tr("New branch here"), tint = GeminiTextMuted) }
            IconButton(onClick = onCopy) { Icon(Icons.Rounded.ContentCopy, tr("Copy SHA"), tint = GeminiTextMuted) }
        }
        LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            item(key = "card") {
                Surface(shape = RoundedCornerShape(18.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant), modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Avatar(detail.author, 40.dp)
                            Column {
                                Plain(detail.author, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                                Plain(longDate(detail.date), color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                                if (detail.committer.isNotBlank() && detail.committer != detail.author) {
                                    Plain("${tr("Committed by")} ${detail.committer}", color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                                }
                            }
                        }
                        Plain(detail.subject.ifBlank { tr("(no message)") }, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, maxLines = 6)
                        if (detail.body.isNotBlank()) Plain(detail.body, color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall, maxLines = 40, mono = true)
                        if (detail.refs.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            detail.refs.forEach { RefChip(it, laneColor(laneIndex)) }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("SHA", color = GeminiTextMuted, style = MaterialTheme.typography.labelMedium)
                            Plain(detail.id, color = GeminiText, style = MaterialTheme.typography.labelMedium, maxLines = 2, mono = true)
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(if (detail.parents.size > 1) "Parents" else "Parent", color = GeminiTextMuted, style = MaterialTheme.typography.labelMedium)
                            if (detail.parents.isEmpty()) Text("None (first commit)", color = GeminiTextMuted, style = MaterialTheme.typography.labelMedium)
                            detail.parents.forEach { parent ->
                                Plain(parent.take(7), Modifier.clip(RoundedCornerShape(6.dp)).clickable(role = Role.Button) { onParent(parent) }.padding(4.dp),
                                    GeminiBlue, MaterialTheme.typography.labelMedium, mono = true)
                            }
                        }
                    }
                }
            }
            item(key = "files-head") {
                val added = detail.files.sumOf { it.additions ?: 0 }
                val removed = detail.files.sumOf { it.deletions ?: 0 }
                Row(Modifier.padding(top = 6.dp, start = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(if (detail.files.size == 1) tr("1 file") else tr("{} files").replace("{}", detail.files.size.toString()),
                        color = GeminiTextMuted, style = MaterialTheme.typography.labelLarge)
                    StatText(added, removed)
                }
            }
            items(detail.files, key = { "f-${it.path}" }) { file -> CommitFileRow(file) { onFile(file) } }
        }
    }
}

@Composable
private fun CommitFileRow(file: GitCommitFile, onClick: () -> Unit) {
    val (icon, tint, label) = when (file.status) {
        "A" -> Triple(Icons.Rounded.Add, GeminiSuccess, "Added")
        "D" -> Triple(Icons.Rounded.Remove, GeminiError, "Deleted")
        "R", "C" -> Triple(Icons.Rounded.SwapHoriz, GeminiBlue, "Renamed")
        else -> Triple(Icons.Rounded.Edit, GeminiWarning, "Modified")
    }
    Surface(
        shape = RoundedCornerShape(14.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(Modifier.padding(horizontal = 12.dp).heightIn(min = 52.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.size(24.dp).background(tint.copy(alpha = 0.16f), RoundedCornerShape(7.dp)), contentAlignment = Alignment.Center) {
                Icon(icon, tr(label), Modifier.size(15.dp), tint = tint)
            }
            Column(Modifier.weight(1f)) {
                Plain(file.path.substringAfterLast('/'), style = MaterialTheme.typography.bodyMedium)
                val folder = (if (file.previousPath.isNotBlank()) "${file.previousPath} → " else "") + file.path.substringBeforeLast('/', "")
                if (folder.isNotBlank()) StartEllipsisText(folder, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
            }
            if (file.additions != null) StatText(file.additions, file.deletions ?: 0)
            else Text("binary", color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
            Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, Modifier.size(18.dp), tint = GeminiTextMuted)
        }
    }
}

@Composable
private fun FileDiffPane(file: GitCommitFile, diff: String?, wrap: Boolean, onToggleWrap: () -> Unit, modifier: Modifier, onBack: () -> Unit) {
    Column(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, tr("Back to the commit"), tint = GeminiText) }
            Plain(file.path.substringAfterLast('/'), Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
            if (file.additions != null) StatText(file.additions, file.deletions ?: 0)
            WrapToggle(wrap, onToggleWrap)
        }
        when {
            diff == null -> Text("Loading…", Modifier.padding(12.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
            diff.isBlank() -> Text("No text changes.", Modifier.padding(12.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
            else -> UnifiedDiffView(diff, Modifier.fillMaxSize(), wrap = wrap)
        }
    }
}

@Composable
private fun SectionList(
    section: RepoSection,
    repo: GitRepositoryOverview,
    busy: Boolean,
    onJump: (String) -> Unit,
    onSwitch: (String) -> Unit,
    onDelete: (String) -> Unit,
    onWorkOn: (String) -> Unit,
    onStash: (dev.sergiomoral.loro.data.GitStash, Boolean) -> Unit,
    onSetAside: () -> Unit,
    onTreeAdd: () -> Unit,
    onTreeOpen: (String) -> Unit,
    onTreeRemove: (String) -> Unit,
) {
    LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        when (section) {
            RepoSection.Branches -> {
                items(repo.branches, key = { "b-${it.name}" }) { b ->
                    BranchCard(
                        if (b.current) Icons.Rounded.CheckCircle else Icons.Rounded.AccountTree, b.name, b.current,
                        b.subject, b.author, b.date, b.commit, onClick = { onJump(b.name) },
                        badges = {
                            if (b.current) Text("Current", color = GeminiBlue, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold)
                            if (b.ahead > 0) SyncBadge("↑${b.ahead}", GeminiSuccess)
                            if (b.behind > 0) SyncBadge("↓${b.behind}", GeminiWarning)
                            if (b.upstream.isNotBlank()) Plain(b.upstream, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                        },
                        actions = if (b.current) emptyList() else listOf(
                            Triple(Icons.Rounded.SwapHoriz, "${tr("Switch to")} ${b.name}", false) to { onSwitch(b.name) },
                            Triple(Icons.Rounded.Delete, "${tr("Delete branch")} ${b.name}", true) to { onDelete(b.name) },
                        ), busy = busy)
                }
                if (repo.branches.isEmpty()) item { EmptyLine("No branches yet.") }
            }
            RepoSection.Remotes -> {
                repo.remotes.forEach { remote ->
                    item(key = "r-${remote.name}") {
                        // The remote itself: where it lives and when it was last checked.
                        Surface(shape = RoundedCornerShape(18.dp), color = GeminiPrimaryContainer.copy(alpha = 0.35f),
                            border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.35f)), modifier = Modifier.fillMaxWidth().padding(top = 6.dp, bottom = 4.dp)) {
                            Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                Box(Modifier.size(40.dp).background(GeminiBlue.copy(alpha = 0.18f), CircleShape), contentAlignment = Alignment.Center) {
                                    Icon(Icons.Rounded.Cloud, null, Modifier.size(22.dp), tint = GeminiBlue)
                                }
                                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        Plain(remote.name, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                                        Text(if (remote.branches.size == 1) tr("1 branch") else tr("{} branches").replace("{}", remote.branches.size.toString()),
                                            color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                                    }
                                    if (remote.url.isNotBlank()) StartEllipsisText(remote.url, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                                    Text(if (repo.fetchedAt.isBlank()) tr("Never checked from here") else "${tr("Checked")} ${relative(repo.fetchedAt)}",
                                        color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                                }
                            }
                        }
                    }
                    val rows = remote.details.ifEmpty { remote.branches.map { dev.sergiomoral.loro.data.GitRemoteBranch(it) } }
                    items(rows, key = { "rb-${remote.name}/${it.name}" }) { rb ->
                        BranchCard(Icons.Rounded.AccountTree, rb.name, false, rb.subject, rb.author, rb.date, rb.commit,
                            onClick = { onJump("${remote.name}/${rb.name}") },
                            badges = {
                                if (rb.local) {
                                    if (rb.ahead == 0 && rb.behind == 0) Text("Up to date", color = GeminiSuccess, style = MaterialTheme.typography.labelSmall)
                                    if (rb.ahead > 0) SyncBadge("↑${rb.ahead}", GeminiSuccess)
                                    if (rb.behind > 0) SyncBadge("↓${rb.behind}", GeminiWarning)
                                } else Text("Remote only", color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                            },
                            actions = if (rb.local) emptyList()
                            else listOf(Triple(Icons.Rounded.CloudDownload, "${tr("Work on")} ${rb.name}", false) to { onWorkOn(rb.name) }), busy = busy)
                    }
                }
                if (repo.remotes.isEmpty()) item { EmptyLine("No remote repository.") }
            }
            RepoSection.Tags -> {
                items(repo.tags, key = { "t-${it.name}" }) { tag ->
                    RepoItem(Icons.Rounded.Label, tag.name, false, onClick = { onJump(tag.name) },
                        extra = { Plain(tag.commit, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall, mono = true) }, busy = busy)
                }
                if (repo.tags.isEmpty()) item { EmptyLine("No tags.") }
            }
            RepoSection.Stash -> {
                items(repo.stashes, key = { "s-${it.id}" }) { stash ->
                    RepoItem(Icons.Rounded.Archive, stash.message, false, onClick = null, actions = listOf(
                        Triple(Icons.Rounded.Unarchive, tr("Bring back"), false) to { onStash(stash, true) },
                        Triple(Icons.Rounded.Delete, tr("Delete"), true) to { onStash(stash, false) },
                    ), busy = busy)
                }
                if (repo.stashes.isEmpty()) item { EmptyLine("Nothing set aside.") }
                item { LoroTextButton(onClick = onSetAside, enabled = !busy, modifier = Modifier.padding(top = 8.dp)) { Text("Set current changes aside") } }
            }
            RepoSection.Copies -> {
                items(repo.worktrees, key = { "w-${it.path}" }) { tree ->
                    RepoItem(if (tree.current) Icons.Rounded.FolderOpen else Icons.Rounded.Folder, tree.branch.ifBlank { "HEAD" }, tree.current, onClick = null,
                        subtitle = tree.path,
                        extra = {
                            if (tree.current) Text("Current", color = GeminiSuccess, style = MaterialTheme.typography.labelSmall)
                            if (tree.managed) Text("Loro copy", color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
                        },
                        actions = buildList {
                            if (!tree.current && !tree.managed) add(Triple(Icons.Rounded.OpenInNew, tr("Open"), false) to { onTreeOpen(tree.path) })
                            if (!tree.current && !tree.managed && !tree.main) add(Triple(Icons.Rounded.Delete, tr("Remove"), true) to { onTreeRemove(tree.path) })
                        }, busy = busy)
                }
                item { LoroTextButton(onClick = onTreeAdd, enabled = !busy, modifier = Modifier.padding(top = 8.dp)) { Text("New copy on a branch") } }
            }
            RepoSection.History -> Unit
        }
    }
}

@Composable
private fun EmptyLine(text: String) = Text(text, Modifier.padding(16.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)

@Composable
private fun RepoItem(
    icon: ImageVector, name: String, current: Boolean, onClick: (() -> Unit)?,
    subtitle: String = "",
    extra: @Composable () -> Unit = {},
    actions: List<Pair<Triple<ImageVector, String, Boolean>, () -> Unit>> = emptyList(),
    busy: Boolean, indent: Boolean = false,
) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
            .padding(start = if (indent) 22.dp else 8.dp).heightIn(min = 48.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(icon, null, Modifier.size(18.dp), tint = if (current) GeminiBlue else GeminiTextMuted)
        Column(Modifier.weight(1f)) {
            Plain(name, style = MaterialTheme.typography.bodyMedium, fontWeight = if (current) FontWeight.Bold else null)
            if (subtitle.isNotBlank()) StartEllipsisText(subtitle, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
        }
        extra()
        actions.forEach { (spec, action) ->
            val (glyph, label, danger) = spec
            IconButton(onClick = action, enabled = !busy) {
                Icon(glyph, label, Modifier.size(20.dp), tint = if (danger) GeminiError.copy(alpha = 0.85f) else GeminiTextMuted)
            }
        }
    }
}

internal fun relative(iso: String): String = runCatching {
    val minutes = Duration.between(OffsetDateTime.parse(iso), OffsetDateTime.now()).toMinutes()
    when {
        minutes < 1 -> tr("just now")
        minutes < 60 -> tr("$minutes min ago")
        minutes < 60 * 24 -> tr("${minutes / 60} h ago")
        minutes < 60 * 24 * 7 -> tr("${minutes / (60 * 24)} d ago")
        else -> OffsetDateTime.parse(iso).format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale))
    }
}.getOrDefault(iso.take(10))

private fun longDate(iso: String): String = runCatching {
    OffsetDateTime.parse(iso).format(DateTimeFormatter.ofLocalizedDateTime(FormatStyle.LONG, FormatStyle.SHORT).withLocale(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale))
}.getOrDefault(iso)

@Composable
internal fun WrapToggle(wrap: Boolean, onToggle: () -> Unit) {
    IconButton(onClick = onToggle, modifier = Modifier.size(40.dp)) {
        Icon(
            Icons.AutoMirrored.Rounded.WrapText,
            contentDescription = tr(if (wrap) "Do not wrap long lines" else "Wrap long lines"),
            tint = if (wrap) GeminiBlue else GeminiTextMuted, modifier = Modifier.size(20.dp),
        )
    }
}

/** A branch as a card: its name and state, and its last commit (message, author, when, SHA). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BranchCard(
    icon: ImageVector, name: String, current: Boolean,
    subject: String, author: String, date: String, commit: String,
    onClick: () -> Unit,
    badges: @Composable () -> Unit = {},
    actions: List<Pair<Triple<ImageVector, String, Boolean>, () -> Unit>> = emptyList(),
    busy: Boolean,
) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = if (current) GeminiPrimaryContainer.copy(alpha = 0.3f) else GeminiSurfaceLow,
        border = BorderStroke(1.dp, if (current) GeminiBlue.copy(alpha = 0.5f) else GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp).clip(RoundedCornerShape(16.dp)).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(Modifier.padding(start = 12.dp, top = 10.dp, bottom = 10.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, null, Modifier.size(20.dp), tint = if (current) GeminiBlue else GeminiTextMuted)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Plain(name, style = MaterialTheme.typography.bodyMedium, fontWeight = if (current) FontWeight.Bold else FontWeight.SemiBold)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) { badges() }
                if (subject.isNotBlank()) Plain(subject, color = GeminiText.copy(alpha = 0.85f), style = MaterialTheme.typography.bodySmall)
                if (author.isNotBlank() || date.isNotBlank()) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                        if (author.isNotBlank()) Avatar(author, 16.dp)
                        Plain(listOf(author, relative(date)).filter { it.isNotBlank() }.joinToString(" · "), Modifier.weight(1f),
                            GeminiTextMuted, MaterialTheme.typography.labelSmall)
                        if (commit.isNotBlank()) Plain(commit, color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall, mono = true)
                    }
                }
            }
            actions.forEach { (spec, action) ->
                val (glyph, label, danger) = spec
                IconButton(onClick = action, enabled = !busy) {
                    Icon(glyph, label, Modifier.size(20.dp), tint = if (danger) GeminiError.copy(alpha = 0.85f) else GeminiTextMuted)
                }
            }
        }
    }
}
