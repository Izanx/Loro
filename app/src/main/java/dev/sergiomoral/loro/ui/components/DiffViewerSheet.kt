package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import dev.sergiomoral.loro.ui.rememberPersistentBoolean
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.rememberPersistentItemBoolean

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.draw.clip
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.runtime.key
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.Check
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.selected
import dev.sergiomoral.loro.ui.theme.GeminiSecondaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnSecondaryContainer
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.layout.heightIn
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.material.icons.rounded.WrapText
import androidx.compose.ui.Modifier
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sergiomoral.loro.data.DiffResponse
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

enum class WorkspaceToolTab(val label: String) {
    Files("Files"), Diffs("Diffs"), Repository("Repository"), Terminal("Terminal"), Artifacts("Artifacts")
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun DiffViewerSheet(
    diffData: DiffResponse?,
    selectedPath: String?,
    isLoading: Boolean,
    onSelectFile: (String?) -> Unit,
    onRefresh: () -> Unit,
    onDismiss: () -> Unit,
    activeWorkdir: String = "",
    terminalOutput: List<Pair<String, String>> = emptyList(),
    terminalRunning: Boolean = false,
    onRunCommand: (String) -> Unit = {},
    onCancelTerminal: () -> Unit = {},
    onClearTerminal: () -> Unit = {},
    gitCommitTitle: String = "",
    gitCommitDescription: String = "",
    gitGeneratingCommit: Boolean = false,
    gitBusy: Boolean = false,
    gitStatusMessage: String? = null,
    onCommitTitleChange: (String) -> Unit = {},
    onCommitDescChange: (String) -> Unit = {},
    onGenerateAiCommit: () -> Unit = {},
    onCommit: (Boolean) -> Unit = {},
    onPush: () -> Unit = {},
    onRevert: (String) -> Unit = {},
    onSelectDiffSource: (String) -> Unit = {},
    onAcceptSessionDiff: (String?) -> Unit = {},
    onRejectSessionDiff: (String) -> Unit = {},
    /** Review comments on a diff, as one message for the agent (COD-01). */
    onSendReview: ((String) -> Unit)? = null,
    workspace: dev.sergiomoral.loro.network.LoroApiClient.Workspace? = null,
    gitScope: String = "combined",
    onGitDiff: (String?, String) -> Unit = { _, _ -> },
    onOpenWorktree: (String) -> Unit = {},
    onOpenFile: (String) -> Unit = {},
    onSendTerminalOutput: (String) -> Unit = {},
    activeTab: WorkspaceToolTab = WorkspaceToolTab.Diffs,
    onSelectTab: (WorkspaceToolTab) -> Unit = {},
    filesContent: @Composable (Boolean) -> Unit = {},
    /** CAP-23: the body of the «Artifacts» tab. */
    artifactsContent: @Composable () -> Unit = {},
    reviewCommit: Boolean = false,
    /** REPO-1: the AI session shows the last turn with changes ("last") or the whole conversation ("all"). */
    sessionScope: String = "all",
    onSessionScope: (String) -> Unit = {},
) {
    var cmdInput by remember { mutableStateOf("") }
    var commitBoxOpen by rememberPersistentBoolean("diff_commit_box_open", false)
    // Opened to review a commit: the box shows whatever the owner left last time.
    LaunchedEffect(reviewCommit) { if (reviewCommit) commitBoxOpen = true }
    // MOV-06: lines added/removed per file (kept when a response covers one file only), long lines wrapped, list before diff.
    val context = androidx.compose.ui.platform.LocalContext.current
    var wrap by remember { mutableStateOf(SortPrefs.loadFlag(context, "diff_wrap", true)) }
    val seenStats = remember(diffData?.workdir, diffData?.diffSource) { mutableStateMapOf<String, Pair<Int, Int>>() }
    LaunchedEffect(diffData) {
        diffData?.files?.forEach { f -> if (f.additions != null) seenStats[f.path] = f.additions to (f.deletions ?: 0) }
    }
    var showingAll by rememberPersistentItemBoolean("diff_all:${diffData?.workdir}:${diffData?.diffSource}", false)
    // Wrapping long lines only matters while a diff is on screen: the switch lives beside it, not in the header.
    val toggleWrap = { wrap = !wrap; SortPrefs.saveFlag(context, "diff_wrap", wrap) }

    val content: @Composable () -> Unit = {
        Column(
            modifier = Modifier.fillMaxWidth().fillMaxHeight().safeDrawingPadding()
                .padding(start = 16.dp, end = 16.dp, top = 10.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.weight(1f)
                ) {
                    Surface(
                        shape = CircleShape,
                        color = GeminiBlue.copy(alpha = 0.16f),
                        modifier = Modifier.size(48.dp)
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(Icons.Rounded.Code, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(19.dp))
                        }
                    }
                    Column {
                        Text(
                            text = "Project tools",
                            style = MaterialTheme.typography.titleMedium,
                            color = GeminiText
                        )
                        val workdirLabel = activeWorkdir.substringAfterLast('/').ifBlank { activeWorkdir }
                        if (workdirLabel.isNotBlank()) {
                            Text(
                                text = workdirLabel,
                                style = MaterialTheme.typography.labelSmall,
                                fontFamily = LoroMono,
                                color = GeminiTextMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Surface(
                        shape = CircleShape,
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier.size(48.dp).clip(CircleShape).clickable(role = Role.Button, onClick = onDismiss)
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted, modifier = Modifier.size(17.dp))
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))
            val activeSrc = diffData?.diffSource ?: if (diffData?.isGit == true) "git" else "session"
            // Tool tabs on the left, the Diffs source switch on the right; it wraps below when space runs out.
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Surface(
                    shape = CircleShape,
                    color = GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.horizontalScroll(androidx.compose.foundation.rememberScrollState()).padding(3.dp),
                        horizontalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        WorkspaceToolTab.entries.forEach { tab ->
                            val sel = activeTab == tab
                            Surface(
                                shape = CircleShape,
                                color = if (sel) GeminiPrimaryContainer else Color.Transparent,
                                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onSelectTab(tab) }
                            ) {
                                Text(
                                    text = tab.label,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (sel) GeminiOnPrimaryContainer else GeminiTextMuted,
                                    maxLines = 1,
                                    softWrap = false,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp)
                                )
                            }
                        }
                    }
                }
            if (activeTab == WorkspaceToolTab.Diffs && diffData != null && diffData.isGit) {
                val sessCount = diffData.sessionFiles.count { !it.approved }
                Surface(
                    shape = CircleShape,
                    color = GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, GeminiOutlineVariant)
                ) {
                    Row(modifier = Modifier.padding(3.dp), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                        listOf(
                            "session" to (if (sessCount > 0) "Session ($sessCount)" else "Session"),
                            "git" to "Git"
                        ).forEach { (srcKey, label) ->
                            val sel = activeSrc == srcKey
                            Surface(
                                shape = CircleShape,
                                color = if (sel) GeminiPrimaryContainer else Color.Transparent,
                                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onSelectDiffSource(srcKey) }
                            ) {
                                Text(
                                    text = label,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (sel) GeminiOnPrimaryContainer else GeminiTextMuted,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp)
                                )
                            }
                        }
                    }
                }
            }
            }
            Spacer(modifier = Modifier.height(4.dp))
            // The active tool only gets the space left under the header, so nothing runs off-screen.
            Column(Modifier.weight(1f).fillMaxWidth().padding(bottom = 8.dp)) {

            filesContent(activeTab == WorkspaceToolTab.Files)
            if (activeTab == WorkspaceToolTab.Files) return@Column

            if (activeTab == WorkspaceToolTab.Artifacts) {
                artifactsContent()
                return@Column
            }

            if (activeTab == WorkspaceToolTab.Repository) {
                if (workspace == null) {
                    Text("Open a project to see its repository.", Modifier.padding(16.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
                } else {
                    RepositoryPanel(workspace, onOpenWorktree, onOpenChanges = { onSelectDiffSource("git") }, wrap = wrap, onToggleWrap = toggleWrap)
                }
                return@Column
            }

            if (activeTab == WorkspaceToolTab.Terminal) {
                val console: @Composable () -> Unit = {
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = activeWorkdir.ifBlank { "—" },
                    style = MaterialTheme.typography.labelSmall,
                    fontFamily = LoroMono,
                    color = GeminiTextMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Spacer(modifier = Modifier.height(6.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("git status -sb", "ls -la").forEach { quick ->
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onRunCommand(quick) }
                        ) {
                            Text(
                                text = quick,
                                fontFamily = LoroMono,
                                style = MaterialTheme.typography.labelSmall,
                                color = GeminiText,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp)
                            )
                        }
                    }
                }
                Spacer(modifier = Modifier.height(8.dp))
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.weight(1f).fillMaxWidth()
                ) {
                    LazyColumn(
                        modifier = Modifier.fillMaxSize().padding(12.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        items(terminalOutput.size) { idx ->
                            val (cmd, out) = terminalOutput[idx]
                            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(
                                    text = "$ $cmd",
                                    fontFamily = LoroMono,
                                    color = GeminiBlue,
                                    style = MaterialTheme.typography.labelMedium
                                )
                                Text(
                                    text = out,
                                    fontFamily = LoroMono,
                                    color = GeminiText,
                                    style = MaterialTheme.typography.bodySmall
                                )
                            }
                        }
                    }
                }
                Spacer(modifier = Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    LoroTextField(
                        value = cmdInput,
                        onValueChange = { cmdInput = it },
                        placeholder = { Text("Command…") },
                        singleLine = true,
                        shape = RoundedCornerShape(16.dp),
                        modifier = Modifier.weight(1f)
                    )
                    if (terminalRunning) {
                        Button(onClick = onCancelTerminal, shape = CircleShape) {
                            Text("Stop")
                        }
                    } else {
                        Button(
                            onClick = {
                                if (cmdInput.isNotBlank()) {
                                    onRunCommand(cmdInput)
                                    cmdInput = ""
                                }
                            },
                            enabled = cmdInput.isNotBlank(),
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = GeminiPrimaryContainer,
                                contentColor = GeminiOnPrimaryContainer
                            )
                        ) {
                            Text("Run")
                        }
                    }
                }
                }
                if (workspace == null) console()
                else TerminalWorkspacePanel(workspace, onSendTerminalOutput, onOpenFile, console)
                return@Column
            }

            if (activeSrc == "git" && workspace != null) {
                if (selectedPath == null) {
                    GitWorkspacePanel(workspace, diffData, onGitDiff, onOpenWorktree, stats = seenStats)
                } else {
                    // A single file's diff gets the whole sheet; the change list comes back on "Back".
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        LoroTextButton(onClick = { onGitDiff(null, "combined") }) {
                            Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("All changes")
                        }
                        Text(
                            selectedPath.substringAfterLast('/'),
                            modifier = Modifier.weight(1f),
                            style = MaterialTheme.typography.titleSmall,
                            color = GeminiText,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                        WrapToggle(wrap, toggleWrap)
                    }
                }
            }

            if (diffData != null && activeSrc == "session") {
                Spacer(modifier = Modifier.height(8.dp))
                Surface(shape = CircleShape, color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
                    Row(modifier = Modifier.padding(3.dp), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                        listOf("last" to if (diffData.turnRunning) "Current turn" else "Last turn", "all" to "Whole conversation").forEach { (key, label) ->
                            val on = sessionScope == key
                            Surface(
                                shape = CircleShape,
                                color = if (on) GeminiSecondaryContainer else Color.Transparent,
                                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onSessionScope(key) }.semantics { selected = on },
                            ) {
                                Text(label, style = MaterialTheme.typography.labelMedium,
                                    color = if (on) GeminiOnSecondaryContainer else GeminiTextMuted,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp))
                            }
                        }
                    }
                }
            }
            val fileList = diffData != null && diffData.files.isNotEmpty() && (activeSrc != "git" || workspace == null)
            val listMode = fileList && selectedPath == null && !showingAll
            if (fileList && diffData != null) {
                Spacer(modifier = Modifier.height(8.dp))
                if (listMode) {
                    ChangedFileList(
                        Modifier.weight(1f),  // the list takes what the sheet has left; the buttons stay at the bottom
                        files = diffData.files, stats = seenStats,
                        onOpen = { onSelectFile(it) },
                        onAll = { showingAll = true; onSelectFile(null) },
                    )
                } else {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        LoroTextButton(onClick = { showingAll = false; onSelectFile(null) }) {
                            Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("All changes")
                        }
                        val chosen = diffData.files.firstOrNull { it.path == selectedPath }
                        Text(
                            chosen?.let { (it.displayPath.ifBlank { it.path }).substringAfterLast('/') } ?: tr("All changes"),
                            Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, color = GeminiText,
                            maxLines = 1, overflow = TextOverflow.Ellipsis,
                        )
                        chosen?.let { f -> seenStats[f.path]?.let { (added, removed) -> StatText(added, removed) } }
                        WrapToggle(wrap, toggleWrap)
                    }
                }
            }

            if (diffData != null && activeSrc == "session" && diffData.files.isNotEmpty()) {
                Spacer(modifier = Modifier.height(8.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Surface(
                        shape = CircleShape,
                        color = GeminiPrimaryContainer,
                        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = !gitBusy) { onAcceptSessionDiff(selectedPath) }
                    ) {
                        Text(
                            text = if (selectedPath != null) "Approve" else "Approve all",
                            style = MaterialTheme.typography.labelSmall,
                            color = GeminiOnPrimaryContainer,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                        )
                    }
                    val sel = selectedPath
                    if (!sel.isNullOrBlank() && diffData.files.any { it.path == sel && it.canReject }) {
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiError.copy(alpha = 0.5f)),
                            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = !gitBusy) { onRejectSessionDiff(sel) }
                        ) {
                            Text(
                                text = "Discard",
                                style = MaterialTheme.typography.labelSmall,
                                color = GeminiError,
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                            )
                        }
                    }
                }
            }

            if (diffData != null && activeSrc == "git" && diffData.isGit) {
                Spacer(modifier = Modifier.height(8.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Surface(
                        shape = CircleShape,
                        color = if (commitBoxOpen) GeminiPrimaryContainer else GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, if (commitBoxOpen) GeminiBlue else GeminiOutlineVariant),
                        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = !gitBusy) {
                            commitBoxOpen = !commitBoxOpen
                            if (commitBoxOpen && gitCommitTitle.isBlank() && !gitGeneratingCommit) {
                                onGenerateAiCommit()
                            }
                        }
                    ) {
                        Text(
                            text = if (gitGeneratingCommit) "Generating…" else "AI commit",
                            style = MaterialTheme.typography.labelSmall,
                            color = if (commitBoxOpen) GeminiOnPrimaryContainer else GeminiText,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                        )
                    }
                    Surface(
                        shape = CircleShape,
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = !gitBusy) { onPush() }
                    ) {
                        Text(
                            text = "Push",
                            style = MaterialTheme.typography.labelSmall,
                            color = GeminiText,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                        )
                    }
                    val sel = selectedPath
                    if (!sel.isNullOrBlank() && gitScope != "index") {
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiError.copy(alpha = 0.5f)),
                            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = !gitBusy) { onRevert(sel) }
                        ) {
                            Text(
                                text = "Revert",
                                style = MaterialTheme.typography.labelSmall,
                                color = GeminiError,
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                            )
                        }
                    }
                }
                if (!gitStatusMessage.isNullOrBlank()) {
                    Text(
                        text = gitStatusMessage,
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiTextMuted,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(top = 4.dp)
                    )
                }
                if (commitBoxOpen) {
                    Spacer(modifier = Modifier.height(8.dp))
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = "Commit message (AI)",
                                    style = MaterialTheme.typography.labelMedium,
                                    color = GeminiBlue
                                )
                                Surface(
                                    shape = CircleShape,
                                    color = GeminiSurfaceHigh,
                                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = !gitGeneratingCommit && !gitBusy) { onGenerateAiCommit() }
                                ) {
                                    Text(
                                        text = "Regenerate",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiText,
                                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                                    )
                                }
                            }
                            LoroTextField(
                                value = gitCommitTitle,
                                onValueChange = onCommitTitleChange,
                                label = { Text("Title") },
                                singleLine = true,
                                shape = RoundedCornerShape(16.dp),
                                modifier = Modifier.fillMaxWidth()
                            )
                            LoroTextField(
                                value = gitCommitDescription,
                                onValueChange = onCommitDescChange,
                                label = { Text("Description") },
                                minLines = 2,
                                maxLines = 4,
                                shape = RoundedCornerShape(16.dp),
                                modifier = Modifier.fillMaxWidth()
                            )
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Surface(
                                    shape = CircleShape,
                                    color = GeminiSurfaceHigh,
                                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { commitBoxOpen = false }
                                ) {
                                    Text(
                                        text = "Close",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiTextMuted,
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp)
                                    )
                                }
                                Button(
                                    onClick = { onCommit(false) },
                                    enabled = !gitBusy && !gitGeneratingCommit && gitCommitTitle.isNotBlank(),
                                    shape = CircleShape
                                ) {
                                    Text("Commit")
                                }
                                Button(
                                    onClick = { onCommit(true) },
                                    enabled = !gitBusy && !gitGeneratingCommit && gitCommitTitle.isNotBlank(),
                                    shape = CircleShape
                                ) {
                                    Text("Commit + Push")
                                }
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))
            if (!listMode) {
                HorizontalDivider(color = GeminiOutlineVariant)
                Spacer(modifier = Modifier.height(8.dp))
            }

            if (activeSrc == "git" && diffData?.isGit == true) {
                LoroSegmented(
                    listOf("combined" to "All", "index" to "Staged", "worktree" to "Unstaged"),
                    gitScope, { onGitDiff(selectedPath, it) }, Modifier.padding(bottom = 8.dp),
                )
            }

            if (!listMode) when {
                isLoading -> {
                    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = GeminiBlue, modifier = Modifier.size(30.dp))
                    }
                }
                diffData == null -> {
                    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Text(
                            text = "No pending changes.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = GeminiTextMuted
                        )
                    }
                }
                diffData.diff.isBlank() -> {
                    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Text(
                            text = if (activeSrc == "session" && sessionScope == "last" && diffData.turnRunning) "The current turn has not changed files yet."
                            else if (activeSrc == "session") "No changes left to review in this conversation."
                            else if (diffData.files.isEmpty()) "No pending changes in Git."
                            else if (selectedPath == null) "Tap a file to see its changes."
                            else "No text diff for this file.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = GeminiTextMuted
                        )
                    }
                }
                else -> {
                    // Re-created per file so the list starts at the top of the newly selected diff.
                    key(selectedPath, diffData.diff.length) {
                        // Single blocks can be acted on in the staged and unstaged views of a tracked file.
                        val file = diffData.files.firstOrNull { it.path == selectedPath }
                        val blocks = workspace != null && activeSrc == "git" && gitScope != "combined" &&
                            file != null && !file.untracked
                        GitHunkDiff(
                            diffData.diff, workspace.takeIf { blocks }, selectedPath.orEmpty(), gitScope,
                            onChanged = { onGitDiff(selectedPath, gitScope) }, onSendReview = onSendReview, wrap = wrap,
                        )
                    }
                }
            }
            }
        }
    }

    // Drawn as a full-screen layer of the main screen rather than a Dialog: with Android 15
    // edge-to-edge, Dialog windows draw under the navigation bar without receiving its insets,
    // which cut off the bottom of every tool. The activity window does get them, so the
    // content's safeDrawingPadding (system bars + keyboard) now works.
    BackHandler(onBack = onDismiss)
    Surface(
        modifier = Modifier.fillMaxSize(),
        color = GeminiSurfaceLow,
    ) {
        content()
    }
}


@Composable
internal fun StatText(added: Int, removed: Int) {
    Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        Text("+$added", color = GeminiSuccess, style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono)
        Text("−$removed", color = GeminiError, style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono)
    }
}

/** The changed files with how much each changed; a tap opens that file's diff on the whole screen. */
@Composable
private fun ChangedFileList(
    modifier: Modifier,
    files: List<dev.sergiomoral.loro.data.DiffFileItem>,
    stats: Map<String, Pair<Int, Int>>,
    onOpen: (String) -> Unit,
    onAll: () -> Unit,
) {
    val known = files.filter { !it.approved }.mapNotNull { stats[it.path] }
    var showApproved by rememberPersistentBoolean("diff_show_approved", false)
    val folderStates = folderGroups(files.filter { !it.approved }, stats).associate { it.folder to rememberPersistentBoolean("diff_folder_${it.folder}", false) }
    LazyColumn(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item(key = "all") {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiPrimaryContainer.copy(alpha = 0.35f),
                border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.5f)),
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).clickable(role = Role.Button, onClick = onAll),
            ) {
                Row(Modifier.padding(horizontal = 14.dp).heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        files.count { !it.approved }.let { n -> if (n == 1) "1 file" else "$n files" },
                        Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, color = GeminiText,
                    )
                    if (known.isNotEmpty()) StatText(known.sumOf { it.first }, known.sumOf { it.second })
                    Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                }
            }
        }
        val pending = files.filter { !it.approved }
        val approved = files.filter { it.approved }
        if (pending.isEmpty() && approved.isNotEmpty()) item(key = "all-approved") {
            Text("Everything is approved.", Modifier.padding(8.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall)
        }
        // CAP-14: with files in several folders, each folder shows its totals and folds its files away.
        val groups = folderGroups(pending, stats)
        if (groups.isEmpty()) {
            items(pending, key = { it.path }) { f -> ChangedFileCard(f, stats, onOpen) }
        } else groups.forEach { group ->
            item(key = "folder-${group.folder}") {
                val folded = folderStates[group.folder]?.value == true
                Row(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable(role = Role.Button) { folderStates[group.folder]?.let { it.value = !it.value } }.padding(horizontal = 8.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Icon(foldIcon(!folded), null, Modifier.size(18.dp), tint = GeminiTextMuted)
                    Text(group.folder.ifBlank { tr("Project root") }, Modifier.weight(1f), color = GeminiTextMuted, style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text("${group.files.size}", color = GeminiTextMuted, style = MaterialTheme.typography.labelMedium)
                    if (group.measured) StatText(group.added, group.removed)
                }
            }
            if (folderStates[group.folder]?.value != true) items(group.files, key = { it.path }) { f -> ChangedFileCard(f, stats, onOpen) }
        }
        // Approved files leave the list (folded at the end): only what still needs a look stays in sight.
        if (approved.isNotEmpty()) {
            item(key = "approved-head") {
                Row(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable(role = Role.Button) { showApproved = !showApproved }.padding(horizontal = 8.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Icon(foldIcon(showApproved), null, Modifier.size(18.dp), tint = GeminiTextMuted)
                    Text("${tr("Approved files")} · ${approved.size}", color = GeminiTextMuted, style = MaterialTheme.typography.labelLarge)
                }
            }
            if (showApproved) items(approved, key = { "ok-${it.path}" }) { f -> ChangedFileCard(f, stats, onOpen) }
        }
    }
}

@Composable
private fun ChangedFileCard(
    f: dev.sergiomoral.loro.data.DiffFileItem,
    stats: Map<String, Pair<Int, Int>>,
    onOpen: (String) -> Unit,
) {
    run {
            val name = f.displayPath.ifBlank { f.path }
            val letter = when (f.status) { "A", "N", "?" -> "A"; "D" -> "D"; else -> "M" }
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).clickable(role = Role.Button) { onOpen(f.path) },
            ) {
                Row(Modifier.padding(horizontal = 14.dp).heightIn(min = 52.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        letter, Modifier.width(16.dp), style = MaterialTheme.typography.labelMedium, fontFamily = LoroMono, fontWeight = FontWeight.Bold,
                        color = when (letter) { "A" -> GeminiSuccess; "D" -> GeminiError; else -> GeminiTeal },
                    )
                    Column(Modifier.weight(1f)) {
                        Text(
                            name.substringAfterLast('/'), style = MaterialTheme.typography.bodyMedium,
                            color = if (f.approved) GeminiTextMuted else GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        )
                        val folder = name.substringBeforeLast('/', "")
                        if (folder.isNotBlank()) {
                            Text(folder, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    if (f.approved) Icon(Icons.Rounded.Check, contentDescription = tr("Approved"), tint = GeminiSuccess, modifier = Modifier.size(16.dp))
                    stats[f.path]?.let { (added, removed) -> StatText(added, removed) }
                }
            }
        }
    }
