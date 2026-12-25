package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.heightIn
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.layout.fillMaxHeight
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.material.icons.rounded.CleaningServices
import androidx.compose.material.icons.rounded.Diversity3
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.Inbox
import androidx.compose.ui.draw.clip
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.DarkMode
import androidx.compose.material.icons.rounded.Dns
import androidx.compose.material.icons.rounded.Compress
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.LightMode
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Insights
import androidx.compose.material.icons.rounded.Psychology
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.rounded.Shield
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/**
 * A modal sheet has a window of its own, and in it the clock and icons of the status bar take the system's colour:
 * black on a dark theme. Set them from the theme, as the main window does.
 */
@Composable
internal fun SheetStatusBarIcons() {
    val view = androidx.compose.ui.platform.LocalView.current
    val dark = dev.sergiomoral.loro.ui.theme.GeminiBg.luminance() < 0.5f
    androidx.compose.runtime.SideEffect {
        val window = (view.parent as? androidx.compose.ui.window.DialogWindowProvider)?.window ?: return@SideEffect
        androidx.core.view.WindowCompat.getInsetsController(window, view).isAppearanceLightStatusBars = !dark
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LoroBottomSheet(
    title: String,
    icon: ImageVector,
    iconTint: Color = GeminiBlue,
    subtitle: String? = null,
    onDismiss: () -> Unit,
    skipPartiallyExpanded: Boolean = true,
    content: @Composable ColumnScope.() -> Unit
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = skipPartiallyExpanded)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = GeminiSurfaceLow,
        contentColor = GeminiText,
        shape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp)
    ) {
        SheetStatusBarIcons()
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(horizontal = 20.dp)
                .padding(bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Surface(
                    shape = CircleShape,
                    color = iconTint.copy(alpha = 0.16f),
                    modifier = Modifier.size(38.dp)
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(
                            imageVector = icon,
                            contentDescription = null,
                            tint = iconTint,
                            modifier = Modifier.size(20.dp)
                        )
                    }
                }
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = title,
                        style = MaterialTheme.typography.titleMedium,
                        color = GeminiText
                    )
                    if (!subtitle.isNullOrBlank()) {
                        Text(
                            text = subtitle,
                            style = MaterialTheme.typography.bodySmall,
                            color = GeminiTextMuted
                        )
                    }
                }
            }
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                content()
            }
        }
    }
}

@Composable
fun ChatActionsSheet(
    hasMessages: Boolean,
    onOpenFiles: (() -> Unit)? = null,
    onOpenTools: (() -> Unit)? = null,
    onToggleAudio: (() -> Unit)? = null,
    safeMode: Boolean,
    isLightTheme: Boolean,
    onSearchInChat: () -> Unit,
    onExportMarkdown: () -> Unit,
    onToggleSafeMode: () -> Unit,
    onToggleTheme: () -> Unit,
    onOpenSettings: () -> Unit,
    onDismiss: () -> Unit,
    onContinueWithOtherAgent: (() -> Unit)? = null,
    /** Shortens the open conversation; null when the engine cannot or there is nothing to shorten. */
    onCompact: (() -> Unit)? = null,
    onOpenKnowledge: (() -> Unit)? = null,
    pendingKnowledgeCount: Int = 0,
    pendingOrchestratorCount: Int = 0,
    onOpenOrchestrator: (() -> Unit)? = null,
    onOpenMetrics: (() -> Unit)? = null,
    onOpenInbox: (() -> Unit)? = null,
    inboxCount: Int = 0,
    onOpenSchedules: (() -> Unit)? = null,
    onOpenContext: (() -> Unit)? = null,
    onOpenContextDefaults: (() -> Unit)? = null,
) {
    // Short square tiles, three to a row. First what belongs to this chat or project, then what is global.
    val chatTiles = buildList {
        onOpenFiles?.let { action -> add(ActionTile(Icons.Rounded.Folder, "Project files") { onDismiss(); action() }) }
        onOpenTools?.let { action -> add(ActionTile(Icons.Rounded.Code, "Diffs and console") { onDismiss(); action() }) }
        onToggleAudio?.let { action -> add(ActionTile(Icons.Rounded.Mic, "Read aloud") { onDismiss(); action() }) }
        onOpenContext?.let { action -> add(ActionTile(Icons.Rounded.Tune, "Sent to the agent") { onDismiss(); action() }) }
        if (hasMessages) {
            onCompact?.let { action -> add(ActionTile(Icons.Rounded.Compress, "Compact") { onDismiss(); action() }) }
            onContinueWithOtherAgent?.let { action -> add(ActionTile(Icons.Rounded.SwapHoriz, "Another agent") { onDismiss(); action() }) }
            add(ActionTile(Icons.Rounded.Search, "Search chat") { onDismiss(); onSearchInChat() })
            add(ActionTile(Icons.Rounded.Download, "Export .md") { onDismiss(); onExportMarkdown() })
        }
    }
    val generalTiles = buildList {
        onOpenInbox?.let { action -> add(ActionTile(Icons.Rounded.Inbox, "Activity", inboxCount) { onDismiss(); action() }) }
        onOpenKnowledge?.let { action ->
            add(ActionTile(Icons.Rounded.Psychology, "Knowledge", pendingKnowledgeCount) { onDismiss(); action() })
        }
        onOpenSchedules?.let { action -> add(ActionTile(Icons.Rounded.Diversity3, "Bots") { onDismiss(); action() }) }
        onOpenContextDefaults?.let { action -> add(ActionTile(Icons.Rounded.Settings, "Sent by default") { onDismiss(); action() }) }
        if (pendingOrchestratorCount > 0) onOpenOrchestrator?.let { action ->
            add(ActionTile(OrchestratorIcon, "Orchestrator", pendingOrchestratorCount) { onDismiss(); action() })
        }
        onOpenMetrics?.let { action -> add(ActionTile(Icons.Rounded.Insights, "Statistics") { onDismiss(); action() }) }
        add(
            ActionTile(
                if (isLightTheme) Icons.Rounded.DarkMode else Icons.Rounded.LightMode,
                if (isLightTheme) "Dark mode" else "Light mode",
            ) { onDismiss(); onToggleTheme() }
        )
        add(ActionTile(Icons.Rounded.Settings, "Settings") { onDismiss(); onOpenSettings() })
    }
    LoroBottomSheet(
        title = "Options",
        icon = Icons.Rounded.Settings,
        subtitle = null,
        onDismiss = onDismiss
    ) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            color = GeminiSurfaceContainer,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(18.dp))
                .clickable(role = Role.Button) { onToggleSafeMode() }
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Icon(Icons.Rounded.Shield, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(20.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text("Safe mode", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                    Text("Ask before sensitive actions", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                LoroSwitch(checked = safeMode, onCheckedChange = { onToggleSafeMode() }, label = "Safe mode")
            }
        }
        listOf("This chat" to chatTiles, "General" to generalTiles).filter { it.second.isNotEmpty() }.forEach { (heading, tiles) ->
            Text(heading, style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted, modifier = Modifier.padding(start = 4.dp, top = 4.dp))
            // With very large text three to a row would break the words in two.
            val perRow = if (largeText()) 2 else ACTION_TILES_PER_ROW
            tiles.chunked(perRow).forEach { row ->
                Row(Modifier.fillMaxWidth().height(androidx.compose.foundation.layout.IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { tile -> ActionTileView(tile, Modifier.weight(1f).fillMaxHeight()) }
                    repeat(perRow - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

private const val ACTION_TILES_PER_ROW = 3

/** Text so large that a layout made for normal sizes has to give it more room. */
@Composable
internal fun largeText(): Boolean = androidx.compose.ui.platform.LocalDensity.current.fontScale >= 1.6f

private class ActionTile(val icon: ImageVector, val title: String, val badge: Int = 0, val onClick: () -> Unit)

@Composable
private fun ActionTileView(tile: ActionTile, modifier: Modifier = Modifier) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = modifier
            .clip(RoundedCornerShape(18.dp))
            .clickable(role = Role.Button, onClick = tile.onClick)
    ) {
        Box(Modifier.fillMaxWidth().heightIn(min = 76.dp).fillMaxHeight().padding(6.dp), contentAlignment = Alignment.Center) {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Icon(tile.icon, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(22.dp))
                Text(
                    tile.title,
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiText,
                    textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    maxLines = 3,
                    overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                )
            }
            if (tile.badge > 0) {
                Surface(shape = CircleShape, color = GeminiBlue, modifier = Modifier.align(Alignment.TopEnd)) {
                    Text(
                        text = if (tile.badge > 99) "99+" else tile.badge.toString(),
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiOnPrimary,
                        modifier = Modifier.padding(horizontal = 6.dp, vertical = 1.dp)
                    )
                }
            }
        }
    }
}

@Composable
private fun SheetActionCard(
    icon: ImageVector,
    title: String,
    subtitle: String,
    badgeCount: Int = 0,
    /** Something under the subtitle, such as the rows of the tasks working. */
    extra: (@Composable () -> Unit)? = null,
    onClick: () -> Unit
) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .clickable(role = Role.Button, onClick = onClick)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Icon(icon, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(20.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall, color = GeminiText)
                if (subtitle.isNotBlank()) Text(subtitle, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                extra?.invoke()
            }
            if (badgeCount > 0) {
                Surface(
                    shape = CircleShape,
                    color = GeminiBlue,
                ) {
                    Text(
                        text = if (badgeCount > 99) "99+" else badgeCount.toString(),
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiOnPrimary,
                        modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp)
                    )
                }
            }
        }
    }
}

@Composable
fun EditMessageSheet(
    initialText: String,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit
) {
    var editedText by remember(initialText) { mutableStateOf(initialText) }
    LoroBottomSheet(
        title = "Edit and send again",
        icon = Icons.Rounded.Edit,
        subtitle = "The answer is generated again from here",
        onDismiss = onDismiss
    ) {
        OutlinedTextField(
            value = editedText,
            onValueChange = { editedText = it },
            modifier = Modifier.fillMaxWidth(),
            minLines = 3,
            maxLines = 8,
            shape = RoundedCornerShape(16.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = GeminiBlue,
                unfocusedBorderColor = GeminiOutlineVariant,
                focusedContainerColor = GeminiSurfaceContainer,
                unfocusedContainerColor = GeminiSurfaceContainer,
                focusedTextColor = GeminiText,
                unfocusedTextColor = GeminiText
            )
        )
        Spacer(modifier = Modifier.height(4.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            OutlinedButton(
                onClick = onDismiss,
                shape = CircleShape,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.weight(1f)
            ) {
                Text("Cancel", color = GeminiTextMuted)
            }
            Button(
                onClick = { onConfirm(editedText) },
                enabled = editedText.trim().isNotEmpty(),
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = GeminiPrimaryContainer,
                    contentColor = GeminiOnPrimaryContainer
                ),
                modifier = Modifier.weight(1f)
            ) {
                Text("Send")
            }
        }
    }
}

@Composable
fun ServerConnectionSheet(
    nodes: List<ServerNode>,
    activeNodeId: String,
    isConnected: Boolean,
    connectionError: String?,
    serverStatus: StatusResponse?,
    onReconnect: () -> Unit,
    onSelectNode: (String) -> Unit,
    onOpenSettings: () -> Unit,
    onDismiss: () -> Unit
) {
    val activeNode = nodes.firstOrNull { it.id == activeNodeId } ?: nodes.firstOrNull()
    val statusText = when {
        isConnected -> "Connected"
        !connectionError.isNullOrBlank() -> connectionError
        else -> "Offline"
    }
    val statusColor = when {
        isConnected -> GeminiSuccess
        !connectionError.isNullOrBlank() -> GeminiError
        else -> GeminiWarning
    }
    LoroBottomSheet(
        title = activeNode?.displayName ?: "Server",
        icon = serverIconVector(activeNode?.icon ?: "server"),
        iconTint = statusColor,
        subtitle = activeNode?.primaryUrl ?: "No URL set",
        onDismiss = onDismiss
    ) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            color = GeminiSurfaceContainer,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier.fillMaxWidth()
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = statusText,
                        style = MaterialTheme.typography.titleSmall,
                        color = statusColor
                    )
                    if (isConnected && serverStatus != null) {
                        Text(
                            text = "CPU ${serverStatus.cpu.percent.toInt()}% • RAM ${serverStatus.ram.usedPercent.toInt()}%",
                            style = MaterialTheme.typography.bodySmall,
                            color = GeminiTextMuted
                        )
                    }
                }
                Button(
                    onClick = {
                        onReconnect()
                        onDismiss()
                    },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = GeminiPrimaryContainer,
                        contentColor = GeminiOnPrimaryContainer
                    )
                ) {
                    Icon(Icons.Rounded.Refresh, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("Reconnect")
                }
            }
        }

        if (nodes.size > 1) {
            Text(
                text = "Switch server",
                style = MaterialTheme.typography.labelMedium,
                color = GeminiTextMuted
            )
        }
        nodes.forEach { node ->
            val selected = node.id == activeNodeId
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = if (selected) GeminiPrimaryContainer.copy(alpha = 0.35f) else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .clickable(role = Role.Button) {
                        onSelectNode(node.id)
                        onDismiss()
                    }
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        androidx.compose.material3.Text(node.displayName, style = MaterialTheme.typography.titleSmall, color = GeminiText)
                        Text(node.primaryUrl, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    }
                    if (selected) {
                        Icon(Icons.Rounded.CheckCircle, contentDescription = tr("Active"), tint = GeminiBlue, modifier = Modifier.size(18.dp))
                    }
                }
            }
        }

        OutlinedButton(
            onClick = {
                onDismiss()
                onOpenSettings()
            },
            shape = CircleShape,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier.fillMaxWidth()
        ) {
            Icon(Icons.Rounded.Settings, contentDescription = null, modifier = Modifier.size(16.dp), tint = GeminiTextMuted)
            Spacer(modifier = Modifier.width(6.dp))
            Text("Manage servers and settings", color = GeminiText)
        }
    }
}

/** «Actividad»: what waits for the user (UI-01 «Te esperan»), one tap each, and below what has happened. */
@Composable
fun InboxSheet(
    items: List<dev.sergiomoral.loro.data.InboxItem>,
    loading: Boolean,
    onOpen: (dev.sergiomoral.loro.data.InboxItem) -> Unit,
    onDismissItem: (dev.sergiomoral.loro.data.InboxItem) -> Unit,
    onDismiss: () -> Unit,
    onDeliver: (dev.sergiomoral.loro.data.InboxItem) -> Unit = {},
    onDecideAdjustment: (dev.sergiomoral.loro.data.InboxItem, Boolean) -> Unit = { _, _ -> },
    onAnswerTeam: (dev.sergiomoral.loro.data.InboxItem, String) -> Unit = { _, _ -> },
    history: List<dev.sergiomoral.loro.data.ActivityEntry> = emptyList(),
    historyFailed: Boolean = false,
    hasOlder: Boolean = false,
    engineName: (String) -> String = { it },
    onOpenEntry: (dev.sergiomoral.loro.data.ActivityEntry) -> Unit = {},
    onLoadOlder: () -> Unit = {},
) {
    LoroBottomSheet(
        title = "Activity",
        icon = Icons.Rounded.Inbox,
        subtitle = "What waits for you and what has happened",
        onDismiss = onDismiss
    ) {
        if (loading) {
            Text("Checking…", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
            return@LoroBottomSheet
        }
        // CAP-13: the team's question the owner is answering.
        var answering by remember { mutableStateOf<dev.sergiomoral.loro.data.InboxItem?>(null) }
        var decided by remember { mutableStateOf(setOf<dev.sergiomoral.loro.data.InboxAction>()) }
        answering?.let { item ->
            TeamAnswerDialog(item.question ?: item.detail, item.options,
                onSend = { answer -> if (answer.isNotBlank()) onAnswerTeam(item, answer) }, onDismiss = { answering = null })
        }
        ActivitySectionTitle("Waiting for you")
        if (items.isEmpty()) Text("Nothing is waiting for you.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
        items.forEach { item ->
            val label = when (item.kind) {
                "permission" -> "Decide"
                "question", "team_question" -> "Reply"
                "interrupted", "background", "scheduled", "review", "undelivered" -> "Open"
                else -> "Review"
            }
            if (item.kind == "background" && item.team.any { !it.finished }) {
                // One row per task working (executor, title, time) instead of the prompts.
                SheetActionCard(Icons.Rounded.Inbox, item.title, "", extra = { BackgroundTaskRows(item, engineName) }, onClick = { onOpen(item) })
            } else SheetActionCard(
                if (item.kind == "review") Icons.Rounded.Search else Icons.Rounded.Inbox,  // a review of the last change
                item.title,
                item.detail.ifBlank { label },
            ) { onOpen(item) }
            if (item.action != null) {
                // A team adjustment: apply or ignore it here; the orchestrator's settings show it decided too.
                // Once one is sent the row's buttons are off, so Apply and Ignore never cross.
                val sent = decided.contains(item.action)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    LoroTextButton(
                        onClick = { decided = decided + item.action; onDecideAdjustment(item, true) },
                        enabled = !sent, style = LoroButtonStyle.Primary,
                    ) { Text(if (item.action.type == "capability") "Mark «Yes»" else "Apply") }
                    LoroTextButton(onClick = { decided = decided + item.action; onDecideAdjustment(item, false) }, enabled = !sent) { Text("Ignore") }
                }
            } else if (item.kind == "team_question" && item.questionId != null) {
                // CAP-13: a question of the team only the owner can answer: reply now or leave it for later.
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    LoroTextButton(onClick = { answering = item }, style = LoroButtonStyle.Primary) { Text("Reply") }
                    LoroTextButton(onClick = { onDismissItem(item) }) { Text("Leave for later") }
                }
            } else if (item.kind == "undelivered" && item.reportId != null) {
                // A background report that did not reach the principal: deliver it now or discard it.
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    LoroTextButton(onClick = { onDeliver(item) }, style = LoroButtonStyle.Primary) { Text("Deliver now") }
                    LoroTextButton(onClick = { onDismissItem(item) }) { Text("Discard") }
                }
            } else if (item.runId != null) {
                LoroTextButton(onClick = { onDismissItem(item) }) { Text(if (item.kind == "background") "Stop" else "Discard") }
            }
        }
        Spacer(modifier = Modifier.height(8.dp))
        ActivitySectionTitle("What has happened")
        when {
            history.isEmpty() && historyFailed -> Text("Could not load what has happened.", style = MaterialTheme.typography.bodyMedium, color = GeminiError)
            history.isEmpty() -> Text("Nothing has happened yet.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
            else -> history.forEach { entry -> ActivityHistoryCard(entry, engineName) { onOpenEntry(entry) } }
        }
        if (hasOlder) {
            LoroTextButton(onClick = onLoadOlder, modifier = Modifier.align(Alignment.CenterHorizontally)) { Text("Show older") }
        }
    }
}

@Composable
private fun ActivitySectionTitle(text: String) {
    Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.labelLarge, color = GeminiTextMuted)
}

/** One row of a long-press menu: the same actions as the three-dot menu, as a sheet from the bottom (MOV-03). */
class SheetAction(val icon: ImageVector, val label: String, val danger: Boolean = false, val onClick: () -> Unit)

@Composable
fun LoroActionSheet(title: String, icon: ImageVector, actions: List<SheetAction>, onDismiss: () -> Unit) {
    LoroBottomSheet(title = title, icon = icon, onDismiss = onDismiss) {
        actions.forEach { action ->
            val tint = if (action.danger) GeminiError else GeminiBlue
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .clickable(role = Role.Button) { onDismiss(); action.onClick() }
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 16.dp).height(52.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(14.dp)
                ) {
                    Icon(action.icon, contentDescription = null, tint = tint, modifier = Modifier.size(22.dp))
                    Text(tr(action.label), style = MaterialTheme.typography.bodyLarge, color = if (action.danger) GeminiError else GeminiText)
                }
            }
        }
    }
}

/** A fixed height for a scrolling area, never more than [fraction] of the screen: short or landscape screens still fit (ADU-13). */
@Composable
internal fun cappedHeight(maxDp: Int, fraction: Float = 0.55f): androidx.compose.ui.unit.Dp {
    val screen = androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp
    return minOf(maxDp, (screen * fraction).toInt()).coerceAtLeast(120).dp
}
