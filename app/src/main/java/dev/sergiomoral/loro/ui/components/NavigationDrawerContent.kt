@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import dev.sergiomoral.loro.ui.ORCHESTRATOR
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.draw.clip
import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.data.EngineNames
import androidx.compose.material.icons.rounded.Extension
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material.icons.rounded.AddComment
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material.icons.rounded.Report
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.Compress
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Dns
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Archive
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Unarchive
import androidx.compose.material.icons.rounded.PushPin
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.RateReview
import androidx.compose.material.icons.rounded.Autorenew
import androidx.compose.material.icons.rounded.PanTool
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import dev.sergiomoral.loro.data.ConversationChild
import dev.sergiomoral.loro.data.ConversationItem
import dev.sergiomoral.loro.data.ProjectChanges
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.ProjectItem
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnSecondaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSecondaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHighest
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** The official mark of each engine in the picker; engines added by a connector get a generic icon. */
private fun engineMark(id: String): Int? = when (id) {
    "agy" -> dev.sergiomoral.loro.R.drawable.ic_engine_agy
    "codex" -> dev.sergiomoral.loro.R.drawable.ic_engine_codex
    "claude" -> dev.sergiomoral.loro.R.drawable.ic_engine_claude
    "opencode" -> dev.sergiomoral.loro.R.drawable.ic_engine_opencode
    else -> null
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun NavigationDrawerContent(
    isConnected: Boolean,
    checkingConnection: Boolean = false,
    nodes: List<ServerNode>,
    activeNode: ServerNode,
    engines: List<EngineItem>,
    activity: List<ActivityItem> = emptyList(),
    hiddenEngines: Set<String> = emptySet(),
    activeEngine: String,
    isSwitchingEngine: Boolean,
    /** The first load, a refresh or an engine switch is under way: an empty list is «still coming», not «nothing». */
    loadingLists: Boolean = false,
    projects: List<ProjectItem>,
    activeWorkdir: String,
    conversations: List<ConversationItem>,
    searchResults: List<ConversationItem>? = null,
    activeConversationId: String?,
    serverStatus: StatusResponse?,
    /** The percent that counts for the active engine's model, decided by the server; null when unknown. */
    quotaPercent: Int?,
    onNewChat: () -> Unit,
    onSearchConversations: (String) -> Unit = {},
    onSelectNode: (String) -> Unit,
    onSelectEngine: (String) -> Unit,
    onOpenOrchestrator: () -> Unit = {},
    orchestratorOpen: Boolean = false,
    onSelectProject: (String) -> Unit,
    onSelectConversation: (id: String, engine: String) -> Unit,
    /** CAP-2: a task nested under its orchestration was tapped. */
    onSelectChild: (orchestrationId: String, delegationId: String) -> Unit = { _, _ -> },
    onRenameConversation: (String, String) -> Unit,
    onTogglePinConversation: (String, Boolean) -> Unit,
    onArchiveConversation: (String, Boolean) -> Unit,
    onCompactConversation: (String) -> Unit,
    onConversationNotes: (String) -> Unit = {},
    onDeleteConversation: (String) -> Unit,
    onImportDesktop: () -> Unit,
    onOpenServerAndSettings: () -> Unit
) {
    var searchQuery by remember(activeEngine) { mutableStateOf("") }
    val sortContext = androidx.compose.ui.platform.LocalContext.current
    var enginesExpanded by remember { mutableStateOf(SortPrefs.loadFlag(sortContext, "engines_expanded", true)) }
    var projectsExpanded by remember { mutableStateOf(SortPrefs.loadFlag(sortContext, "projects_expanded", true)) }
    var renamingConv by remember { mutableStateOf<ConversationItem?>(null) }
    var pendingDeleteConversation by remember { mutableStateOf<ConversationItem?>(null) }

    var projectSort by remember { mutableStateOf(SortPrefs.load(sortContext, "projects")) }
    var conversationSort by remember { mutableStateOf(SortPrefs.load(sortContext, "conversations")) }
    val filteredProjects = remember(projects, searchQuery, projectSort) {
        val found = if (searchQuery.isBlank()) projects
        else projects.filter {
            it.label.contains(searchQuery, ignoreCase = true) ||
                it.path.contains(searchQuery, ignoreCase = true)
        }
        sortedBy(found, projectSort, { it.label }, { it.lastUsed })
    }
    var showArchived by remember { mutableStateOf(false) }
    // MOV-07: the conversations of every project, one folding section per project.
    var groupByProject by remember { mutableStateOf(SortPrefs.loadFlag(sortContext, "group_by_project", false)) }
    var collapsedGroups by remember { mutableStateOf(SortPrefs.loadSet(sortContext, "collapsed_groups")) }
    val archivedCount = remember(conversations) { conversations.count { it.archived } }
    val filteredConversations = remember(conversations, searchResults, searchQuery, showArchived, conversationSort) {
        val matching = if (searchQuery.isBlank()) conversations
        else if (searchQuery.trim().length >= 2 && searchResults != null) searchResults
        else conversations.filter { it.title.contains(searchQuery, ignoreCase = true) }
        val found = sortedBy(matching, conversationSort, { it.title }, { it.lastUsed }, { it.pinned })
        // Archived chats stay out of the way until asked for, and come last.
        found.filter { !it.archived } + if (showArchived) found.filter { it.archived } else emptyList()
    }

    // CAP-2: the tasks still working always show under their orchestration; the finished ones unfold per parent.
    var openChildren by remember { mutableStateOf(SortPrefs.loadSet(sortContext, "open_children")) }
    val noProject = tr("No project")
    val drawerRows = remember(filteredConversations, groupByProject, collapsedGroups, searchQuery, projects, noProject, openChildren, activity) {
        val withChildren = { conv: ConversationItem ->
            listOf<DrawerRow>(DrawerRow.Conv(conv)) +
                conv.children.filter { it.live || it.state == "queued" || conv.id in openChildren }.map { DrawerRow.Child(conv.id, it) }
        }
        val bucketOf = { conv: ConversationItem -> conversationBucket(conversationState(conv, activity), conv.pinned) }
        val stateHeader = { bucket: ConversationBucket, count: Int ->
            DrawerRow.StateHeader(bucket, count, "state:${bucket.name.lowercase()}" in collapsedGroups)
        }
        if (!groupByProject || searchQuery.trim().length >= 2) {
            // CAP-1: with something to tell, the list is grouped by state; without, it stays one list.
            if (searchQuery.trim().length < 2 && filteredConversations.any { bucketOf(it) != ConversationBucket.REST }) {
                ConversationBucket.entries.flatMap { bucket ->
                    val list = filteredConversations.filter { bucketOf(it) == bucket }
                    if (list.isEmpty()) emptyList() else {
                        val header = stateHeader(bucket, list.size)
                        listOf<DrawerRow>(header) + if (header.folded) emptyList() else list.flatMap(withChildren)
                    }
                }
            } else filteredConversations.flatMap(withChildren)
        } else {
            // One group on top with what needs the user in every project; each project keeps its rows by state.
            val needs = filteredConversations.filter { bucketOf(it) == ConversationBucket.NEEDS }
            val needsHeader = stateHeader(ConversationBucket.NEEDS, needs.size)
            val top = if (needs.isEmpty()) emptyList() else
                listOf<DrawerRow>(needsHeader) + if (needsHeader.folded) emptyList() else needs.flatMap(withChildren)
            val newest = { list: List<ConversationItem> -> list.maxOfOrNull { it.lastUsed } ?: 0L }
            // A chat that works in a subfolder (`server/loro_api/web`) belongs to the project that holds it.
            val projectOf = { folder: String -> projectPathOf(folder, projects) }
            top + filteredConversations.filter { bucketOf(it) != ConversationBucket.NEEDS }.groupBy { projectOf(it.workdir) }.entries
                .sortedByDescending { newest(it.value) }
                .flatMap { (path, list) ->
                    val label = if (path.isBlank()) noProject
                    else projects.firstOrNull { it.path == path }?.label ?: path.trimEnd('/').substringAfterLast('/').ifBlank { path }
                    val folded = path in collapsedGroups
                    val ordered = list.sortedBy { bucketOf(it).ordinal }  // stable: the order inside a state stays
                    listOf<DrawerRow>(DrawerRow.Header(path, label, list, folded)) + if (folded) emptyList() else ordered.flatMap(withChildren)
                }
        }
    }

    // Landscape: too short to share the height between the header, the list and the footer; the whole drawer scrolls.
    val shortScreen = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp < 500
    ModalDrawerSheet(
        drawerContainerColor = GeminiSurfaceLow,
        modifier = Modifier.width(328.dp)
    ) {
        Column(
            modifier = Modifier
                .fillMaxHeight()
                .then(if (shortScreen) Modifier.verticalScroll(rememberScrollState()) else Modifier)
                .statusBarsPadding()
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            // 1. The brand, like the top of the web sidebar: the parrot and the name. New chats start from «Conversations».
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                dev.sergiomoral.loro.ui.components.ColorParrot(
                    state = dev.sergiomoral.loro.ui.ParrotState.IDLE, animated = false, modifier = Modifier.size(34.dp),
                )
                androidx.compose.material3.Text(
                    text = "Loro",
                    style = MaterialTheme.typography.headlineSmall,
                    fontFamily = dev.sergiomoral.loro.ui.theme.LoroNameFont,
                    fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold,
                    letterSpacing = (-0.01).em,
                    color = GeminiText,
                )
            }

            // 2. Search Input
            Surface(
                shape = CircleShape,
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Icon(
                        Icons.Rounded.Search,
                        contentDescription = null,
                        tint = GeminiTextMuted,
                        modifier = Modifier.size(18.dp)
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Box(modifier = Modifier.weight(1f)) {
                        if (searchQuery.isEmpty()) {
                            Text(
                                text = "Search chats, messages or projects…",
                                style = MaterialTheme.typography.bodyMedium,
                                color = GeminiTextMuted
                            )
                        }
                        BasicTextField(
                            value = searchQuery,
                            onValueChange = {
                                searchQuery = it
                                onSearchConversations(it)
                            },
                            singleLine = true,
                            textStyle = MaterialTheme.typography.bodyMedium.copy(color = GeminiText),
                            cursorBrush = SolidColor(GeminiBlue),
                            modifier = Modifier.fillMaxWidth()
                        )
                    }
                }
            }

            // 3. Server Nodes (Estancias) Switcher
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                nodes.forEach { node ->
                    val isSelected = node.id == activeNode.id
                    Surface(
                        shape = CircleShape,
                        color = if (isSelected) GeminiSecondaryContainer else GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, if (isSelected) GeminiBlue.copy(alpha = 0.45f) else GeminiOutlineVariant),
                        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onSelectNode(node.id) }
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 11.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(5.dp)
                        ) {
                            Icon(
                                Icons.Rounded.Dns,
                                contentDescription = null,
                                tint = if (isSelected) GeminiOnSecondaryContainer else GeminiTextMuted,
                                modifier = Modifier.size(13.dp)
                            )
                            androidx.compose.material3.Text(
                                text = node.displayName,
                                style = MaterialTheme.typography.labelMedium,
                                color = if (isSelected) GeminiOnSecondaryContainer else GeminiTextMuted,
                                maxLines = 1
                            )
                        }
                    }
                }
                Surface(
                    shape = CircleShape,
                    color = GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onOpenServerAndSettings() }
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 9.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Icon(
                            Icons.Rounded.Add,
                            contentDescription = tr("Manage nodes"),
                            tint = GeminiBlue,
                            modifier = Modifier.size(15.dp)
                        )
                    }
                }
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .clickable(role = Role.Button) {
                        enginesExpanded = !enginesExpanded
                        SortPrefs.saveFlag(sortContext, "engines_expanded", enginesExpanded)
                    }
                    .padding(vertical = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text(
                    text = "Server engine",
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted
                )
                Icon(
                    imageVector = foldIcon(enginesExpanded),
                    contentDescription = null,
                    tint = GeminiTextMuted,
                    modifier = Modifier.size(18.dp),
                )
            }
            val visibleEngines = engines.filterNot { it.id in hiddenEngines }
            val engineNotice = when {
                engines.isEmpty() -> "Engines appear once connected to the server."
                visibleEngines.isEmpty() -> "All hidden. Manage them in Settings."
                // The orchestrator card below already says it is in use; no raw engine id for it.
                activeEngine != ORCHESTRATOR && visibleEngines.none { it.id == activeEngine } ->
                    "In use: ${engines.firstOrNull { it.id == activeEngine }?.name ?: activeEngine}"
                visibleEngines.none { it.available } -> "Set up engines from Settings."
                else -> null
            }
            if (enginesExpanded) {
                // Two engines per row, each with its icon and its short name.
                androidx.compose.foundation.layout.FlowRow(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                    maxItemsInEachRow = 2,
                ) {
                    visibleEngines.forEach { eng ->
                        val isSelected = eng.id == activeEngine
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = if (isSelected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                            modifier = Modifier.weight(1f).clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button, enabled = eng.available && !isSwitchingEngine) {
                                onSelectEngine(eng.id)
                            }
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                val mark = engineMark(eng.id)
                                if (mark != null) {
                                    Icon(
                                        painter = androidx.compose.ui.res.painterResource(mark),
                                        contentDescription = null,
                                        // Claude keeps its brand colour; the other marks take the text colour.
                                        tint = if (eng.id == "claude") androidx.compose.ui.graphics.Color.Unspecified
                                        else if (isSelected) GeminiOnPrimaryContainer else GeminiTextMuted,
                                        modifier = Modifier.size(18.dp),
                                    )
                                } else {
                                    Icon(
                                        imageVector = Icons.Rounded.Extension,
                                        contentDescription = null,
                                        tint = if (isSelected) GeminiOnPrimaryContainer else GeminiTextMuted,
                                        modifier = Modifier.size(16.dp),
                                    )
                                }
                                androidx.compose.material3.Text(
                                    text = EngineNames.of(eng.id).takeIf { eng.id in setOf("agy", "codex", "claude", "opencode") } ?: eng.name,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = when {
                                        isSelected -> GeminiOnPrimaryContainer
                                        eng.available -> GeminiText
                                        else -> GeminiTextMuted.copy(alpha = 0.55f)
                                    },
                                    maxLines = 1
                                )
                                StatusMark(engineState(activity, eng.id))
                            }
                        }
                    }
                }

                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = if (orchestratorOpen) GeminiPrimaryContainer else GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, if (orchestratorOpen) GeminiBlue else GeminiOutlineVariant),
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .clickable(role = Role.Button, enabled = !isSwitchingEngine) {
                            if (orchestratorOpen) {
                                engines.firstOrNull { it.available }?.let { onSelectEngine(it.id) }
                            } else {
                                onOpenOrchestrator()
                            }
                        }
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Icon(
                            imageVector = OrchestratorIcon,
                            contentDescription = null,
                            tint = if (orchestratorOpen) GeminiOnPrimaryContainer else GeminiBlue,
                            modifier = Modifier.size(18.dp)
                        )
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "Orchestrator",
                                style = MaterialTheme.typography.labelLarge,
                                color = if (orchestratorOpen) GeminiOnPrimaryContainer else GeminiText
                            )
                            Text(
                                text = if (orchestratorOpen) "Active · Principal and team" else "Principal + executors",
                                style = MaterialTheme.typography.bodySmall,
                                color = if (orchestratorOpen) GeminiOnPrimaryContainer.copy(alpha = 0.8f) else GeminiTextMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        StatusMark(engineState(activity, "orchestrator"), Modifier.padding(end = 8.dp))
                    }
                }

                if (engineNotice != null) {
                    Text(
                        text = engineNotice,
                        style = MaterialTheme.typography.bodySmall,
                        color = GeminiTextMuted
                    )
                }
            }

            // 4. Scrollable Projects & Conversations
            LazyColumn(
                modifier = if (shortScreen) Modifier.height(280.dp) else Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                item {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 0.dp, vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Row(
                            modifier = Modifier
                                .weight(1f)
                                .clickable(role = Role.Button) { projectsExpanded = !projectsExpanded; SortPrefs.saveFlag(sortContext, "projects_expanded", projectsExpanded) }
                                .padding(vertical = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            Text(
                                text = "Projects on ${activeNode.displayName}",
                                style = MaterialTheme.typography.labelMedium,
                                color = GeminiTextMuted
                            )
                            Icon(
                                imageVector = foldIcon(projectsExpanded),
                                contentDescription = null,
                                tint = GeminiTextMuted,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                        SortButton(projectSort, { projectSort = it; SortPrefs.save(sortContext, "projects", it) })
                    }
                }

                if (projectsExpanded) {
                    items(filteredProjects, key = { "proj_${it.path}" }) { proj ->
                        val isActive = proj.path == activeWorkdir
                        Surface(
                            shape = CircleShape,
                            color = if (isActive) GeminiSurfaceHigh else GeminiSurfaceLow,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(CircleShape)
                                .clickable(role = Role.Button) { onSelectProject(proj.path) }
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Icon(
                                    imageVector = if (isActive) Icons.Rounded.FolderOpen else Icons.Rounded.Folder,
                                    contentDescription = null,
                                    tint = if (isActive) GeminiBlue else GeminiTextMuted,
                                    modifier = Modifier.size(18.dp)
                                )
                                Spacer(modifier = Modifier.width(10.dp))
                                Text(
                                    text = proj.label,
                                    style = if (isActive) MaterialTheme.typography.labelLarge else MaterialTheme.typography.bodyMedium,
                                    color = if (isActive) GeminiText else GeminiTextMuted,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f)
                                )
                                if (proj.lastUsed > 0) {
                                    Text(
                                        text = lastUseLabel(proj.lastUsed),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiTextMuted,
                                        modifier = Modifier.padding(start = 6.dp)
                                    )
                                }
                                if (isActive) {
                                    Box(
                                        modifier = Modifier
                                            .padding(start = 6.dp)
                                            .size(8.dp)
                                            .background(GeminiBlue, CircleShape)
                                    )
                                }
                            }
                        }
                    }
                }

                item {
                    Spacer(modifier = Modifier.height(8.dp))
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 0.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(
                                text = "Recent conversations",
                                style = MaterialTheme.typography.labelMedium,
                                color = GeminiTextMuted
                            )
                        }
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            if (activeEngine == "agy") {
                                Surface(
                                    shape = CircleShape,
                                    color = GeminiSurfaceHigh,
                                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onImportDesktop() }
                                ) {
                                    Text(
                                        text = "Import",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiBlue,
                                        modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
                                    )
                                }
                            }
    SortButton(
                                conversationSort,
                                { conversationSort = it; SortPrefs.save(sortContext, "conversations", it) },
                                groupByProject = groupByProject,
                                onToggleGroup = {
                                    groupByProject = !groupByProject
                                    SortPrefs.saveFlag(sortContext, "group_by_project", groupByProject)
                                },
                            )
                            NamedIconButton(name = tr("New conversation"), onClick = onNewChat, modifier = Modifier.size(28.dp)) {
                                Icon(Icons.Rounded.AddComment, contentDescription = tr("New conversation"), tint = GeminiBlue, modifier = Modifier.size(18.dp))
                            }
                        }
                    }
                }

                if (isSwitchingEngine) {
                    item {
                        LinearProgressIndicator(
                            modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp)
                        )
                    }
                }

                if (filteredConversations.isEmpty() && (isSwitchingEngine || loadingLists)) {
                    item(key = "conv_loading") { ListSkeleton(rows = 5) }
                }

                if (filteredConversations.isEmpty() && !isSwitchingEngine && !loadingLists) {
                    item(key = "conv_empty") {
                        Column(
                            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Text(
                                text = if (searchQuery.isBlank()) tr("No conversations yet in this project.") else tr("No conversations"),
                                style = MaterialTheme.typography.bodySmall,
                                color = GeminiTextMuted
                            )
                            if (searchQuery.isBlank()) {
                                Surface(
                                    shape = CircleShape,
                                    color = GeminiSurfaceHigh,
                                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onNewChat() }
                                ) {
                                    Text(
                                        text = tr("Start one"),
                                        style = MaterialTheme.typography.labelMedium,
                                        color = GeminiBlue,
                                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp)
                                    )
                                }
                            }
                        }
                    }
                }

                items(drawerRows, key = { it.key }) { row ->
                    if (row is DrawerRow.StateHeader) {
                        StateGroupHeader(row) {
                            val key = "state:${row.bucket.name.lowercase()}"
                            collapsedGroups = if (key in collapsedGroups) collapsedGroups - key else collapsedGroups + key
                            SortPrefs.saveSet(sortContext, "collapsed_groups", collapsedGroups)
                        }
                        return@items
                    }
                    if (row is DrawerRow.Header) {
                        ConversationGroupHeader(row, activity) {
                            collapsedGroups = if (row.path in collapsedGroups) collapsedGroups - row.path else collapsedGroups + row.path
                            SortPrefs.saveSet(sortContext, "collapsed_groups", collapsedGroups)
                        }
                        return@items
                    }
                    if (row is DrawerRow.Child) {
                        ConversationChildRow(row.child, enabled = !isSwitchingEngine) { onSelectChild(row.parentId, row.child.delegationId) }
                        return@items
                    }
                    val conv = (row as DrawerRow.Conv).conv
                    val isActive = conv.id == activeConversationId
                    var menuOpen by remember { mutableStateOf(false) }
                    var sheetOpen by remember { mutableStateOf(false) }
                    val haptic = androidx.compose.ui.platform.LocalHapticFeedback.current
                    if (sheetOpen) {
                        LoroActionSheet(
                            title = conv.title.ifBlank { tr("(untitled)") },
                            icon = Icons.Rounded.Forum,
                            actions = listOf(
                                SheetAction(Icons.Rounded.PushPin, if (conv.pinned) "Unpin" else "Pin") { onTogglePinConversation(conv.id, !conv.pinned) },
                                SheetAction(Icons.Rounded.Edit, "Rename") { renamingConv = conv },
                                SheetAction(if (conv.archived) Icons.Rounded.Unarchive else Icons.Rounded.Archive, if (conv.archived) "Unarchive" else "Archive") {
                                    onArchiveConversation(conv.id, !conv.archived)
                                },
                                SheetAction(Icons.Rounded.Compress, "Compact") { onCompactConversation(conv.id) },
                                SheetAction(Icons.Rounded.Edit, "Notes and summary") { onConversationNotes(conv.id) },
                                SheetAction(Icons.Rounded.Delete, "Delete", danger = true) { pendingDeleteConversation = conv },
                            ),
                            onDismiss = { sheetOpen = false },
                        )
                    }

                    Surface(
                        shape = CircleShape,
                        color = if (isActive) GeminiSurfaceContainer else GeminiSurfaceLow,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(CircleShape)
                            .combinedClickable(
                                enabled = !isSwitchingEngine,
                                onLongClickLabel = tr("Conversation options"),
                                onLongClick = {
                                    haptic.performHapticFeedback(androidx.compose.ui.hapticfeedback.HapticFeedbackType.LongPress)
                                    sheetOpen = true
                                },
                                onClick = { onSelectConversation(conv.id, conv.engine) },
                            )
                    ) {
                        Row(
                            modifier = Modifier.padding(start = 12.dp, end = 4.dp, top = 3.dp, bottom = 3.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            val state = activity.firstOrNull { it.conversationId == conv.id }?.state
                                ?: if (conv.running) "running" else if (conv.hasUnread) "done" else ""
                            if (state.isNotEmpty()) StatusMark(state, Modifier.padding(end = 6.dp))
                            if (conv.pinned) {
                                Icon(
                                    Icons.Rounded.PushPin,
                                    contentDescription = tr("Pinned chats"),
                                    tint = GeminiBlue,
                                    modifier = Modifier
                                        .padding(end = 6.dp)
                                        .size(14.dp)
                                )
                            }
                            Column(modifier = Modifier.weight(1f)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    androidx.compose.material3.Text(
                                        text = conv.title.ifBlank { tr("(untitled)") },
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = if (isActive) GeminiText else GeminiTextMuted,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f)
                                    )
                                    if (conv.lastUsed > 0) {
                                        androidx.compose.material3.Text(
                                            text = lastUseLabel(conv.lastUsed),
                                            style = MaterialTheme.typography.labelSmall,
                                            color = GeminiTextMuted,
                                            textAlign = androidx.compose.ui.text.style.TextAlign.End,
                                            modifier = Modifier.padding(start = 6.dp).width(36.dp)
                                        )
                                    }
                                }
                                if (searchQuery.trim().length >= 2 && conv.engine.isNotBlank()) {
                                    Text(
                                        text = EngineNames.of(conv.engine),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiBlue,
                                        maxLines = 1
                                    )
                                }
                                // UX-11: what the conversation waits for, in words, when it needs the user.
                                stateWords(state)?.let {
                                    Text(tr(it), style = MaterialTheme.typography.labelSmall, color = GeminiWarning, maxLines = 1)
                                }
                                conv.changes?.takeIf { !it.isEmpty }?.let { ChangesLine(it) }
                                if (searchQuery.trim().length >= 2 && conv.matchSnippet.isNotBlank()) {
                                    Text(
                                        text = conv.matchSnippet,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiTextMuted,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                            }
                            if (conv.children.isNotEmpty()) {
                                val open = conv.id in openChildren
                                ChildrenToggle(open, conv.children.size) {
                                    openChildren = if (open) openChildren - conv.id else openChildren + conv.id
                                    SortPrefs.saveSet(sortContext, "open_children", openChildren)
                                }
                            }
                            Box {
                                NamedIconButton(
                                    name = tr("Options"),
                                    onClick = { menuOpen = true },
                                    modifier = Modifier.size(32.dp)
                                ) {
                                    Icon(
                                        Icons.Rounded.MoreVert,
                                        contentDescription = tr("Options"),
                                        tint = GeminiTextMuted,
                                        modifier = Modifier.size(18.dp)
                                    )
                                }
                                LoroDropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                                    LoroMenuItem(
                                        text = if (conv.pinned) "Unpin" else "Pin",
                                        icon = Icons.Rounded.PushPin,
                                        accent = true,
                                        onClick = {
                                            menuOpen = false
                                            onTogglePinConversation(conv.id, !conv.pinned)
                                        }
                                    )
                                    LoroMenuItem("Rename", Icons.Rounded.Edit, onClick = {
                                        menuOpen = false
                                        renamingConv = conv
                                    })
                                    LoroMenuItem(
                                        if (conv.archived) "Unarchive" else "Archive",
                                        if (conv.archived) Icons.Rounded.Unarchive else Icons.Rounded.Archive,
                                        onClick = {
                                            menuOpen = false
                                            onArchiveConversation(conv.id, !conv.archived)
                                        }
                                    )
                                    LoroMenuItem("Compact", Icons.Rounded.Compress, onClick = {
                                        menuOpen = false
                                        onCompactConversation(conv.id)
                                    })
                                    LoroMenuItem("Notes and summary", Icons.Rounded.Edit, onClick = {
                                        menuOpen = false
                                        onConversationNotes(conv.id)
                                    })
                                    LoroMenuItem("Delete", Icons.Rounded.Delete, danger = true, onClick = {
                                        menuOpen = false
                                        pendingDeleteConversation = conv
                                    })
                                }
                            }
                        }
                    }
                }
                if (archivedCount > 0 && searchQuery.isBlank()) {
                    item(key = "conv_archived_toggle") {
                        Text(
                            text = if (showArchived) tr("Hide archived") else "${tr("Archived")} ($archivedCount)",
                            style = MaterialTheme.typography.labelMedium,
                            color = GeminiTextMuted,
                            modifier = Modifier
                                .padding(horizontal = 8.dp)
                                .clip(CircleShape)
                                .clickable(role = Role.Button) { showArchived = !showArchived }
                                .padding(horizontal = 12.dp, vertical = 10.dp)
                        )
                    }
                }
            }

            // Server status and settings entry point.
            HorizontalDivider(color = GeminiOutlineVariant)

            val ramPct = serverStatus?.ram?.usedPercent?.toInt()
            val quotaPct = quotaPercent
            val summaryText = buildString {
                if (ramPct != null) append("RAM $ramPct%")
                if (ramPct != null && quotaPct != null) append(" • ")
                if (quotaPct != null) append("${tr("Quota")} $quotaPct%")
                if (isEmpty()) append("Server and settings")
            }

            Surface(
                shape = RoundedCornerShape(20.dp),
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(20.dp))
                    .clickable(role = Role.Button, onClickLabel = tr("Open server and settings"), onClick = onOpenServerAndSettings)
            ) {
                Row(
                    modifier = Modifier.padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Box(
                                modifier = Modifier
                                    .size(8.dp)
                                    .background(
                                        if (isConnected) GeminiSuccess else if (checkingConnection) GeminiTextMuted else GeminiError,
                                        CircleShape
                                    )
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text(
                                text = when {
                                    isConnected -> "${activeNode.displayName} • Online"
                                    checkingConnection -> activeNode.displayName
                                    else -> "${activeNode.displayName} • Offline"
                                },
                                style = MaterialTheme.typography.titleSmall,
                                color = GeminiText,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                        Text(
                            text = summaryText,
                            style = MaterialTheme.typography.labelSmall,
                            fontFamily = LoroMono,
                            color = GeminiTextMuted
                        )
                    }
                    Icon(
                        Icons.Rounded.ChevronRight,
                        contentDescription = null,
                        tint = GeminiBlue
                    )
                }
            }
        }
    }

    val convToDelete = pendingDeleteConversation
    if (convToDelete != null) {
        LoroAlertDialog(
            onDismissRequest = { pendingDeleteConversation = null },
            title = { Text("Delete this conversation?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("“${convToDelete.title.ifBlank { tr("Untitled") }}” will be deleted from this project.")
                    if (activity.any { it.conversationId == convToDelete.id && it.state == "changes" }) {
                        Text("It has changes waiting for your approval: they will not reach the project.", color = GeminiWarning)
                    }
                }
            },
            dismissButton = {
                LoroTextButton(onClick = { pendingDeleteConversation = null }) {
                    Text("Cancel")
                }
            },
            confirmButton = {
                LoroTextButton(onClick = {
                    onDeleteConversation(convToDelete.id)
                    pendingDeleteConversation = null
                }) {
                    Text("Delete", color = GeminiError)
                }
            }
        )
    }

    val convToRename = renamingConv
    if (convToRename != null) {
        var newTitle by remember(convToRename) { mutableStateOf(convToRename.title) }
        LoroBottomSheet(
            title = "Rename conversation",
            icon = Icons.Rounded.Edit,
            subtitle = "Changes the title in your history",
            onDismiss = { renamingConv = null }
        ) {
            OutlinedTextField(
                value = newTitle,
                onValueChange = { newTitle = it },
                label = { Text("Title") },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = GeminiBlue,
                    unfocusedBorderColor = GeminiOutlineVariant,
                    focusedContainerColor = GeminiSurfaceContainer,
                    unfocusedContainerColor = GeminiSurfaceContainer,
                    focusedTextColor = GeminiText,
                    unfocusedTextColor = GeminiText
                ),
                modifier = Modifier.fillMaxWidth()
            )
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                OutlinedButton(
                    onClick = { renamingConv = null },
                    shape = CircleShape,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Cancel", color = GeminiTextMuted)
                }
                Button(
                    onClick = {
                        onRenameConversation(convToRename.id, newTitle)
                        renamingConv = null
                    },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GeminiPrimaryContainer,
                        contentColor = GeminiOnPrimaryContainer
                    ),
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Save")
                }
            }
        }
    }
}


/** A row of the conversation list: a conversation or, when grouped by project, the header of a project's section. */
private sealed interface DrawerRow {
    val key: String
    class Conv(val conv: ConversationItem) : DrawerRow { override val key = "conv_${conv.id}" }
    class Child(val parentId: String, val child: ConversationChild) : DrawerRow {
        override val key = "child_${parentId}_${child.delegationId}"
    }
    class Header(val path: String, val label: String, val conversations: List<ConversationItem>, val folded: Boolean) : DrawerRow {
        override val key = "group_$path"
    }
    /** CAP-1: the header of a state group («They need you», «Working»…). */
    class StateHeader(val bucket: ConversationBucket, val count: Int, val folded: Boolean) : DrawerRow {
        override val key = "state_${bucket.name}"
    }
}

@Composable
private fun StateGroupHeader(row: DrawerRow.StateHeader, onToggle: () -> Unit) {
    val (icon, label) = when (row.bucket) {
        ConversationBucket.NEEDS -> Icons.Rounded.PanTool to tr("Need you")
        ConversationBucket.WORKING -> Icons.Rounded.Autorenew to tr("Working now")
        ConversationBucket.REVIEW -> Icons.Rounded.RateReview to tr("To review")
        ConversationBucket.PINNED -> Icons.Rounded.PushPin to tr("Pinned chats")
        ConversationBucket.REST -> Icons.Rounded.History to tr("Recent")
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(CircleShape)
            .clickable(role = Role.Button, onClickLabel = if (row.folded) tr("Show the conversations") else tr("Hide the conversations"), onClick = onToggle)
            .padding(horizontal = 8.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Icon(
            if (row.folded) Icons.Rounded.ChevronRight else Icons.Rounded.ExpandMore,
            contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(18.dp),
        )
        Icon(icon, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text("${row.count}", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
    }
}

@Composable
private fun ConversationGroupHeader(row: DrawerRow.Header, activity: List<ActivityItem>, onToggle: () -> Unit) {
    val states = row.conversations.map { conv ->
        activity.firstOrNull { it.conversationId == conv.id }?.state ?: if (conv.running) "running" else if (conv.hasUnread) "done" else ""
    }
    val best = listOf("waiting", "changes", "failed", "running", "done").firstOrNull { it in states }.orEmpty()
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(CircleShape)
            .clickable(role = Role.Button, onClickLabel = if (row.folded) tr("Show the conversations") else tr("Hide the conversations"), onClick = onToggle)
            .padding(horizontal = 8.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Icon(
            if (row.folded) Icons.Rounded.ChevronRight else Icons.Rounded.ExpandMore,
            contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(18.dp),
        )
        Icon(Icons.Rounded.Folder, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
        Text(row.label, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (best.isNotEmpty()) StatusMark(best)
        Text("${row.conversations.size}", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
    }
}

/** CAP-2: unfolds or folds the finished tasks of an orchestration; the number says how many it has. */
@Composable
private fun ChildrenToggle(open: Boolean, count: Int, onToggle: () -> Unit) {
    Row(
        modifier = Modifier
            .clip(CircleShape)
            .clickable(role = Role.Button, onClickLabel = if (open) tr("Hide the tasks") else tr("Show the tasks"), onClick = onToggle)
            .heightIn(min = 32.dp)
            .padding(horizontal = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(foldIcon(open), contentDescription = null,
            tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
        androidx.compose.material3.Text("$count", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
    }
}

/** CAP-2: one task of an orchestration under its row: how it goes, its engine, what it does and how long it took. */
@Composable
private fun ConversationChildRow(child: ConversationChild, enabled: Boolean, onClick: () -> Unit) {
    val name = EngineNames.of(child.engine).ifBlank { child.executorId }
    val title = if (child.review) tr("Final review") else child.title.ifBlank { child.executorId }
    val start = dev.sergiomoral.loro.ui.parseIsoMs(child.startedAt) / 1000
    val end = if (child.live) System.currentTimeMillis() / 1000 else dev.sergiomoral.loro.ui.parseIsoMs(child.endedAt.orEmpty()) / 1000
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(CircleShape)
            .clickable(role = Role.Button, enabled = enabled, onClickLabel = tr("Open the task"), onClick = onClick)
            .heightIn(min = 38.dp)
            .padding(start = 22.dp, end = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        androidx.compose.material3.Text("↳", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        ChildStateMark(child.state)
        androidx.compose.material3.Text(
            "$name · $title", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall,
            color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis,
        )
        if (start > 0 && end >= start) {
            androidx.compose.material3.Text(lastUseLabel(start, end), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
    }
}

@Composable
private fun ChildStateMark(state: String) {
    val sized = Modifier.size(13.dp)
    when (state) {
        "stopped" -> Icon(Icons.Rounded.StopCircle, tr("Stopped"), sized, tint = GeminiTextMuted)
        "queued" -> Icon(Icons.Rounded.Schedule, tr("Queued"), sized, tint = GeminiTextMuted)
        "done_with_problems" -> Icon(Icons.Rounded.Report, tr("Done with problems"), sized, tint = GeminiWarning)
        "not_done" -> Icon(Icons.Rounded.Cancel, tr("Not done"), sized, tint = GeminiError)
        else -> StatusMark(state)
    }
}

/** CAP-3: «branch · 3 files +10 −2» under a conversation's title. */
@Composable
private fun ChangesLine(changes: ProjectChanges) {
    val text = buildAnnotatedString {
        if (changes.branch.isNotBlank()) append("${changes.branch} · ")
        append(tr("{} files").replace("{}", changes.files.toString()) + " ")
        withStyle(SpanStyle(color = GeminiBlue)) { append("+${changes.additions}") }
        append(" ")
        withStyle(SpanStyle(color = MaterialTheme.colorScheme.error)) { append("−${changes.deletions}") }
    }
    Text(text = text, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
}

/** The words for a state that needs the user (English key); null for the others. */
internal fun stateWords(state: String): String? = when (state) {
    "waiting" -> "Waiting for you"
    "changes" -> "Changes waiting for your approval"
    "failed" -> "Ended with a problem"
    else -> null
}

/** The project a folder belongs to: the longest known project path that holds it, or the folder itself when none does. */
internal fun projectPathOf(folder: String, projects: List<ProjectItem>): String =
    projects.filter { folder == it.path || folder.startsWith(it.path.trimEnd('/') + "/") }
        .maxByOrNull { it.path.length }?.path ?: folder
