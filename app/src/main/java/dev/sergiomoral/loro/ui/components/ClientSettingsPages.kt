package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.SpeechDetail
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.data.MAX_SEND_COUNTDOWN_SECONDS
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.draw.clip
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.MonitorHeart
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.Storage
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material.icons.rounded.DataUsage
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.Palette
import androidx.compose.material.icons.rounded.Wifi
import androidx.compose.material.icons.rounded.RecordVoiceOver
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.SmartToy
import androidx.compose.material.icons.rounded.Dashboard
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Shield
import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material.icons.rounded.OpenInFull
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationManagerCompat
import dev.sergiomoral.loro.util.StepUp
import dev.sergiomoral.loro.data.ActivityDisplay
import dev.sergiomoral.loro.data.AppSettings
import dev.sergiomoral.loro.data.ChatStartup
import dev.sergiomoral.loro.data.ClientPreferences
import dev.sergiomoral.loro.data.PillDetail
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroBrandIcons
import dev.sergiomoral.loro.ui.theme.LoroColorThemes
import dev.sergiomoral.loro.ui.theme.LoroFontThemes
import dev.sergiomoral.loro.ui.theme.LoroStylePresets
import dev.sergiomoral.loro.ui.theme.voxColorThemeFor
import dev.sergiomoral.loro.ui.theme.voxPaletteFor

internal enum class SettingsSection(val title: String, val subtitle: String = "") {
    Home("Overview", "Loro at a glance"),
    Connection("Nodes and connection"),
    Security("Security", "Risky actions and safe mode"),
    Engines("Engines and models"),
    Work("Projects and work", "Copies, branches and sharing of the folders"),
    Chat("Chat and activity", "Startup, activity, shortcuts and quotas"),
    Voice("Voice and Live", "Dictation, reading and hands-free"),
    Appearance("Appearance"),
    Notifications("Notifications", "Background alerts and privacy"),
    Usage("Usage limits", "Quotas and resets per engine"),
    Diagnostic("Diagnostics", "Version, server status and Docker"),
    Updates("Updates", "Loro and the server agents"),
    Mcp("MCP tools", "What agents use and how your project is tested"),
    Storage("Storage and diagnostics", "Conversations, projects and knowledge are never removed here");

    val tabLabel: String
        get() = when (this) {
            Home -> "Overview"
            Security -> "Security"
            Work -> "Projects"
            Engines -> "Engines"
            Chat -> "Chat"
            Voice -> "Voice"
            Connection -> "Connection"
            Appearance -> "Appearance"
            Notifications -> "Alerts"
            Usage -> "Limits"
            Diagnostic -> "Diagnostics"
            Updates -> "Updates"
            Mcp -> "MCP"
            Storage -> "Storage"
        }

    val icon: androidx.compose.ui.graphics.vector.ImageVector
        get() = when (this) {
            Home -> Icons.Rounded.Dashboard
            Security -> Icons.Rounded.Shield
            Work -> Icons.Rounded.FolderOpen
            Engines -> Icons.Rounded.SmartToy
            Chat -> Icons.Rounded.Forum
            Voice -> Icons.Rounded.RecordVoiceOver
            Connection -> Icons.Rounded.Wifi
            Appearance -> Icons.Rounded.Palette
            Notifications -> Icons.Rounded.Notifications
            Usage -> Icons.Rounded.DataUsage
            Diagnostic -> Icons.Rounded.MonitorHeart
            Updates -> Icons.Rounded.SystemUpdate
            Mcp -> Icons.Rounded.Build
            Storage -> Icons.Rounded.Storage
        }

    companion object {
        /** Order of the tabs, the same as the web setup page (the web has no «Alerts»: it notifies from the browser). */
        val tabs = listOf(Home, Connection, Security, Engines, Work, Chat, Voice, Appearance, Notifications, Usage, Diagnostic, Updates, Mcp, Storage)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ClientSettingsPage(
    section: SettingsSection,
    settings: AppSettings,
    activeEngine: String,
    engines: List<EngineItem>,
    connected: Boolean,
    loading: Boolean,
    connectionError: String?,
    serverStatus: StatusResponse?,
    change: ((AppSettings) -> AppSettings) -> Unit,
    refresh: () -> Unit,
    onSection: (SettingsSection) -> Unit,
    safeMode: Boolean = false,
    onToggleSafeMode: () -> Unit = {},
    serverLogs: dev.sergiomoral.loro.data.ServerLogsResponse? = null,
    serverLogsLoading: Boolean = false,
    onRefreshServerLogs: () -> Unit = {},
    onUpdateServerLogSettings: (dev.sergiomoral.loro.data.ServerLogSettings) -> Unit = {},
    onClearServerLogs: () -> Unit = {},
    onDownloadServerLogs: () -> Unit = {},
    onOpenFullScreenLog: (String, String) -> Unit = { _, _ -> },

) {
    val context = LocalContext.current
    val clip = loroClipboard()
    val client = settings.client
    val node = settings.activeNode
    val nodePrefs = client.node(node.id)
    val update: ((ClientPreferences) -> ClientPreferences) -> Unit = { edit ->
        change { it.copy(client = edit(it.client)) }
    }
    val connectionLabel = when {
        loading -> "Checking connection…"
        connected -> "Online"
        else -> "Offline"
    }
    val activeName = engines.firstOrNull { it.id == activeEngine }?.name ?: activeEngine
    when (section) {
        SettingsSection.Home -> {
            // Dashboard: one tile per section with its live status; tapping a tile opens its page.
            val tiles = listOf(
                Triple(SettingsSection.Connection, "${node.displayName} · ${tr(connectionLabel)}", connected),
                Triple(SettingsSection.Security, if (safeMode) "Safe mode on" else "Safe mode off", true),
                Triple(SettingsSection.Engines, tr("${engines.count { it.id !in nodePrefs.hiddenEngines }} visible · $activeName"), engines.any { it.available }),
                Triple(SettingsSection.Work, "Copies and sharing", true),
                Triple(SettingsSection.Chat, "Startup and activity", true),
                Triple(SettingsSection.Voice, if (settings.useNeuralVoice) "Neural voice" else "System voice", true),
                Triple(SettingsSection.Appearance, "${tr(themeLabel(settings.themeMode))} · ${tr(textScaleLabel(client.textScale))}", true),
                Triple(SettingsSection.Notifications, if (client.notifyCompleted) "Alerts on" else "Alerts off", true),
                Triple(SettingsSection.Usage, "Quotas and resets", true),
                Triple(SettingsSection.Diagnostic, serverStatus?.let { "Server running" } ?: "No data", serverStatus != null),
            )
            Text(
                "Tap a card or swipe between tabs to change each setting.",
                style = MaterialTheme.typography.bodySmall,
                color = GeminiTextMuted,
            )
            tiles.chunked(2).forEach { pair ->
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    pair.forEach { (page, status, ok) ->
                        DashboardTile(page.icon, page.title, status, ok, Modifier.weight(1f)) { onSection(page) }
                    }
                    if (pair.size == 1) androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                DashboardTile(Icons.Rounded.SystemUpdate, "Updates", "Loro and the server agents", true, Modifier.weight(1f)) { onSection(SettingsSection.Updates) }
                DashboardTile(Icons.Rounded.Build, "MCP tools", "What agents use and how your project is tested", true, Modifier.weight(1f)) { onSection(SettingsSection.Mcp) }
            }
            // The last one is alone in its row: it takes both columns.
            DashboardTile(Icons.Rounded.MonitorHeart, "Storage and diagnostics", "Conversations, projects and knowledge are never removed here.", true, Modifier.fillMaxWidth()) { onSection(SettingsSection.Storage) }
        }
        SettingsSection.Engines -> SettingsCard {
            SettingsNote("Preferences are saved on this phone for ${node.displayName}.")
            SettingsNote("If an engine shows as not set up: on the server computer open Loro → Settings → Engines. It explains how to install it and sign in. Then come back and refresh.")
            if (engines.isEmpty()) SettingsNote("Connect the node to see its engines.")
            nodePrefs.orderedEngines(engines).forEachIndexed { index, engine ->
                HorizontalDivider(color = GeminiOutlineVariant)
                val detail = when {
                    engine.id == activeEngine -> "In use"
                    engine.available -> "Available"
                    else -> "Not set up on the server"
                }
                SwitchRow("Show ${engine.name}", detail, engine.id !in nodePrefs.hiddenEngines) { visible ->
                    update { preferences ->
                        preferences.withNode(node.id) {
                            it.copy(hiddenEngines = if (visible) it.hiddenEngines - engine.id else it.hiddenEngines + engine.id)
                        }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Order in the menu", style = MaterialTheme.typography.labelSmall,
                        color = GeminiTextMuted, modifier = Modifier.weight(1f))
                    IconButton(enabled = index > 0, onClick = {
                        update { it.withNode(node.id) { prefs -> prefs.movedEngine(engine.id, -1, engines) } }
                    }) { Icon(Icons.Rounded.KeyboardArrowUp, tr("Move ${engine.name} up")) }
                    IconButton(enabled = index < engines.lastIndex, onClick = {
                        update { it.withNode(node.id) { prefs -> prefs.movedEngine(engine.id, 1, engines) } }
                    }) { Icon(Icons.Rounded.KeyboardArrowDown, "Bajar ${engine.name}") }
                }
            }
            SettingsNote("Mark favourites in the model picker. The last model and mode come back when you switch engine on this phone.")
        }
        SettingsSection.Chat -> SettingsCard {
            SettingsChoice("When Loro opens", listOf(
                ChatStartup.ContinueChat to "Last chat", ChatStartup.Conversations to "Conversations",
                ChatStartup.NewChat to "New chat"
            ), client.startup) { value -> update { it.copy(startup = value) } }
            SettingsChoice("Agent steps", listOf(
                ActivityDisplay.Compact to "Compact", ActivityDisplay.Summary to "Normal",
                ActivityDisplay.Expanded to "Expanded"
            ), client.activityDisplay) { value -> update { it.copy(activityDisplay = value) } }
            HorizontalDivider(color = GeminiOutlineVariant)
            SwitchRow("Tools in the bar", "Access to Files, Diffs and Terminal", client.showTools) { v -> update { it.copy(showTools = v) } }
            SwitchRow("Read-aloud in the bar", "Auto read-aloud button", client.showAudio) { v -> update { it.copy(showAudio = v) } }
            SwitchRow("Token counter", "Shows usage under each answer", client.showTokens) { v -> update { it.copy(showTokens = v) } }
            SwitchRow("Ask before interrupting a long turn", "«Send now» asks first when the turn has been working for over 2 minutes", client.confirmInterrupt) { v -> update { it.copy(confirmInterrupt = v) } }
            SwitchRow("Chat fade at the edges", "The text melts into the bar above and the box below", client.chatFade) { v -> update { it.copy(chatFade = v) } }
            SwitchRow("Strip with the branch and notices", "The line under the top bar", client.topStrip) { v -> update { it.copy(topStrip = v) } }
            SwitchRow("Queue starts folded", "The waiting messages show only their count until you open them", client.queueStartFolded) { v -> update { it.copy(queueStartFolded = v) } }
            SwitchRow("Other engines\' quotas start folded", "In the model sheet, the quotas of the engines you are not using", client.otherQuotasStartFolded) { v -> update { it.copy(otherQuotasStartFolded = v) } }
            SettingsChoice("Statistics open with", listOf(7 to "7 days", 30 to "30 days", 90 to "90 days"), client.statsDays) { value -> update { it.copy(statsDays = value) } }
            SwitchRow("Chart of tokens per day", "In Statistics", client.statsDayChart) { v -> update { it.copy(statsDayChart = v) } }
            SwitchRow("Ranking by model", "In Statistics, under the tokens", client.statsByModel) { v -> update { it.copy(statsByModel = v) } }
            SwitchRow("Time under each message", "The time and how long it worked", client.messageTimes) { v -> update { it.copy(messageTimes = v) } }
            SettingsChoice("Reload the orchestrator when coming back after", listOf(
                0 to "Never", 10 to "10 s", 30 to "30 s", 60 to "1 min"
            ), client.awayReloadSeconds) { value -> update { it.copy(awayReloadSeconds = value) } }
            SwitchRow("Suggested next steps", "Chips under the last answer: run the tests, review the changes, summarize", client.suggestedReplies) { v -> update { it.copy(suggestedReplies = v) } }
            SwitchRow("Notices to compact the conversation", "Suggests shortening it when it gets long and each turn costs more", client.compactNotices) { v -> update { it.copy(compactNotices = v) } }
            SwitchRow("Review images before attaching", "Shows the pictures first so you can draw on them or remove some", client.reviewImages) { v -> update { it.copy(reviewImages = v) } }
            SwitchRow("Quota on the model pill", "The model pill border shows the lowest remaining percentage", client.showQuotaOutline) { v -> update { it.copy(showQuotaOutline = v) } }
            SwitchRow("Offline copy of the latest conversations", "Keeps the last 20 on this phone, encrypted, so they open at once and can be read without the Mac", client.offlineCopy) { v -> update { it.copy(offlineCopy = v) } }
            if (client.offlineCopy) {
                var copyDeleted by remember { mutableStateOf(false) }
                LoroTextButton(onClick = {
                    copyDeleted = true
                    Thread { dev.sergiomoral.loro.data.OfflineChatStore.of(context).clear() }.start()
                }) { Text("Delete local copy") }
                if (copyDeleted) SettingsNote("The local copy was deleted. It fills up again as you open conversations.")
            }
            LoroTextButton(onClick = { update(ClientPreferences::resetChat) }) { Text("Reset chat settings") }
        }
        SettingsSection.Appearance -> SettingsCard {
            val darkNow = when (settings.themeMode) {
                "light" -> false
                "dark" -> true
                else -> isSystemInDarkTheme()
            }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Preset styles", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                LoroStylePresets.chunked(2).forEach { pair ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        pair.forEach { preset ->
                            val selected = settings.themePalette == preset.paletteId && settings.themeFont == preset.fontId
                            val p = voxPaletteFor(preset.paletteId, preset.themeMode == "dark")
                            val font = LoroFontThemes.firstOrNull { it.id == preset.fontId } ?: LoroFontThemes.first()
                            Surface(
                                shape = RoundedCornerShape(14.dp),
                                color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                                border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(14.dp))
                                    .clickable(role = Role.Button) {
                                        change {
                                            it.copy(
                                                themePalette = preset.paletteId,
                                                themeFont = preset.fontId,
                                                themeMode = preset.themeMode,
                                                themeIcon = "auto"
                                            )
                                        }
                                    }
                            ) {
                                Column(
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 9.dp),
                                    verticalArrangement = Arrangement.spacedBy(4.dp)
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                                    ) {
                                        Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                                            listOf(p.bg, p.blue, p.violet).forEach { swatch ->
                                                Box(
                                                    Modifier
                                                        .size(10.dp)
                                                        .background(swatch, CircleShape)
                                                        .border(0.5.dp, GeminiOutlineVariant, CircleShape)
                                                )
                                            }
                                        }
                                        Text(
                                            text = preset.label,
                                            style = MaterialTheme.typography.labelMedium.copy(fontFamily = font.sans),
                                            color = if (selected) GeminiOnPrimaryContainer else GeminiText,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis
                                        )
                                    }
                                    Text(
                                        text = preset.subtitle,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = if (selected) GeminiOnPrimaryContainer.copy(alpha = 0.8f) else GeminiTextMuted,
                                        maxLines = 1
                                    )
                                }
                            }
                        }
                    }
                }
            }
            SettingsChoice("Theme", listOf("dark" to "Dark", "light" to "Light", "system" to "System"), settings.themeMode) { v ->
                change { it.copy(themeMode = v) }
            }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Color palette", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                LoroColorThemes.chunked(2).forEach { pair ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        pair.forEach { theme ->
                            val selected = settings.themePalette == theme.id
                            val p = if (darkNow) theme.dark else theme.light
                            Surface(
                                shape = RoundedCornerShape(14.dp),
                                color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                                border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(14.dp))
                                    .clickable(role = Role.Button) { change { it.copy(themePalette = theme.id) } }
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 9.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                                        listOf(p.bg, p.blue, p.violet).forEach { swatch ->
                                            Box(
                                                Modifier
                                                    .size(11.dp)
                                                    .background(swatch, CircleShape)
                                                    .border(0.5.dp, GeminiOutlineVariant, CircleShape)
                                            )
                                        }
                                    }
                                    Text(
                                        text = theme.label,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = if (selected) GeminiOnPrimaryContainer else GeminiText,
                                        maxLines = 2,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f)
                                    )
                                    Icon(
                                        imageVector = theme.icon,
                                        contentDescription = null,
                                        tint = if (selected) GeminiOnPrimaryContainer else p.blue,
                                        modifier = Modifier.size(15.dp)
                                    )
                                }
                            }
                        }
                    }
                }
            }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Font", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                LoroFontThemes.chunked(2).forEach { pair ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        pair.forEach { font ->
                            val selected = settings.themeFont == font.id
                            Surface(
                                shape = RoundedCornerShape(14.dp),
                                color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                                border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(14.dp))
                                    .clickable(role = Role.Button) { change { it.copy(themeFont = font.id) } }
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 9.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    Text(
                                        text = "Aa",
                                        style = MaterialTheme.typography.titleSmall.copy(fontFamily = font.sans),
                                        color = if (selected) GeminiOnPrimaryContainer else GeminiBlue
                                    )
                                    Column {
                                        Text(
                                            text = font.label,
                                            style = MaterialTheme.typography.labelMedium.copy(fontFamily = font.sans),
                                            color = if (selected) GeminiOnPrimaryContainer else GeminiText,
                                            maxLines = 1
                                        )
                                        Text(
                                            text = font.subtitle,
                                            style = MaterialTheme.typography.labelSmall,
                                            color = if (selected) GeminiOnPrimaryContainer.copy(alpha = 0.8f) else GeminiTextMuted,
                                            maxLines = 1
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Assistant icon", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                val autoSelected = settings.themeIcon == "auto"
                val autoIcon = voxColorThemeFor(settings.themePalette).icon
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = if (autoSelected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, if (autoSelected) GeminiBlue else GeminiOutlineVariant),
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .clickable(role = Role.Button) { change { it.copy(themeIcon = "auto") } }
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Icon(
                            imageVector = autoIcon,
                            contentDescription = null,
                            tint = if (autoSelected) GeminiOnPrimaryContainer else GeminiBlue,
                            modifier = Modifier.size(16.dp)
                        )
                        Text(
                            text = "Follows the color theme",
                            style = MaterialTheme.typography.labelMedium,
                            color = if (autoSelected) GeminiOnPrimaryContainer else GeminiText,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
                LoroBrandIcons.chunked(2).forEach { pair ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        pair.forEach { option ->
                            val selected = settings.themeIcon == option.id
                            Surface(
                                shape = RoundedCornerShape(14.dp),
                                color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                                border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(14.dp))
                                    .clickable(role = Role.Button) { change { it.copy(themeIcon = option.id) } }
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 9.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    Icon(
                                        imageVector = option.icon,
                                        contentDescription = null,
                                        tint = if (selected) GeminiOnPrimaryContainer else GeminiBlue,
                                        modifier = Modifier.size(16.dp)
                                    )
                                    Text(
                                        text = option.label,
                                        style = MaterialTheme.typography.labelMedium,
                                        color = if (selected) GeminiOnPrimaryContainer else GeminiText,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                            }
                        }
                    }
                }
            }
            SettingsChoice("Chat size", listOf(0.9f to "Small", 1f to "Normal", 1.15f to "Large"), client.textScale) { v ->
                update { it.copy(textScale = v) }
            }
            SwitchRow("Compact chat", "Less space between messages", client.compactChat) { v -> update { it.copy(compactChat = v) } }
            Text("Language", style = MaterialTheme.typography.labelLarge, color = GeminiText)
            LoroSegmented(listOf("es" to "Español", "en" to "English", "system" to "System"), client.language, { v -> update { it.copy(language = v) } })
            SwitchRow("Allow rotation", "Off keeps the screen in portrait", client.allowRotation) { v -> update { it.copy(allowRotation = v) } }
            LoroTextButton(onClick = {
                change {
                    val defaults = AppSettings()
                    it.copy(
                        themeMode = defaults.themeMode,
                        themePalette = defaults.themePalette,
                        themeFont = defaults.themeFont,
                        themeIcon = defaults.themeIcon,
                        client = it.client.resetAppearance()
                    )
                }
            }) {
                Text("Reset appearance")
            }
        }
        SettingsSection.Security -> SettingsCard {
            SwitchRow("Safe mode", "Ask for confirmation before sensitive actions", safeMode) { onToggleSafeMode() }
            if (StepUp.available) {
                SwitchRow("Ask for fingerprint on risky actions", "Before allowing the agent something, using auto mode, the terminal or git push", client.confirmRisky) { v ->
                    if (v) update { it.copy(confirmRisky = true) } else StepUp.ask("Stop asking for the fingerprint") { update { it.copy(confirmRisky = false) } }
                }
            }
            SettingsNote("The access key, the paired devices and the remote terminal are managed on the computer: Loro > Settings > Security.")
        }
        SettingsSection.Work -> Unit // its switches need the server state: they are drawn by SettingsAndStatusScreen
        SettingsSection.Notifications -> SettingsCard {
            SwitchRow("Task finished", "Notifies when Loro is in the background", client.notifyCompleted) { v -> update { it.copy(notifyCompleted = v) } }
            SwitchRow("Approval pending", "Notifies when the agent waits for a decision", client.notifyApproval) { v -> update { it.copy(notifyApproval = v) } }
            SwitchRow("Run error", "Notifies when a task fails", client.notifyError) { v -> update { it.copy(notifyError = v) } }
            SwitchRow("Running task on the lock screen", "Shows «Working» and the clock; off hides it until you unlock", client.lockScreenNotice) { v -> update { it.copy(lockScreenNotice = v) } }
            SettingsChoice("Under the pill's state", listOf(
                PillDetail.Step to "Last step", PillDetail.Project to "Project", PillDetail.State to "Nothing"
            ), client.pillDetail) { value -> update { it.copy(pillDetail = value) } }
            SwitchRow("Live pill while working", "Shows the clock of a running task on the status bar (Android 16 and some phones' island)", client.livePill) { v -> update { it.copy(livePill = v) } }
            SwitchRow("Out of quota", "Notifies when an engine runs out of quota", client.notifyQuota) { v -> update { it.copy(notifyQuota = v) } }
            SwitchRow("Private notifications", "Hides conversation details in the notification", client.privateNotifications) { v -> update { it.copy(privateNotifications = v) } }
            SwitchRow("“Waiting for you” counter", "Shows how many things wait for you on the options button", client.inboxBadge) { v -> update { it.copy(inboxBadge = v) } }
            if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) {
                SettingsNote("Android has turned off Loro notifications.")
            }
            LoroTextButton(onClick = {
                context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
            }) { Text("Open Android notifications") }
        }
        SettingsSection.Connection -> SettingsCard {
            androidx.compose.material3.Text(node.displayName, style = MaterialTheme.typography.titleMedium, color = GeminiText)
            SettingsNote(connectionLabel)
            connectionError?.takeIf { it.isNotBlank() }?.let { SettingsNote(it) }
            if (!connected && !loading) {
                SettingsNote("If it does not connect: 1) check Loro is open on the computer; 2) the phone must be on the same Wi-Fi or have your VPN on; 3) if the key changed, pair again with the QR from Loro → Settings → Security.")
            }
            if (node.certSha256.isNotBlank()) SettingsNote("Certificate fingerprint set for HTTPS.")
            LoroTextButton(onClick = refresh, enabled = !loading) { Text("Check connection") }
        }
        SettingsSection.Diagnostic -> {
            SettingsCard {
                val version = runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull()
                val variant = if (context.packageName.endsWith(".foss")) "FOSS" else "Play"
                val facts = listOf(
                    "Loro Android ${version ?: "—"} · $variant",
                    "Connection: $connectionLabel",
                    "Motor: $activeName",
                    tr("Server: ${serverStatus?.serverVersion?.takeIf { it.isNotBlank() } ?: tr("version not reported")}")
                )
                facts.forEach { SettingsNote(it) }
                val localLogs = dev.sergiomoral.loro.util.LocalDiagnostics.dump()
                if (localLogs.isNotEmpty()) {
                    val localText = localLogs.joinToString("\n")
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        SettingsNote("Recent events on the phone (${localLogs.size}):")
                        NamedIconButton(
                            name = tr("Full screen"),
                            onClick = { onOpenFullScreenLog("Phone diagnostics", localText) },
                            modifier = Modifier.size(32.dp)
                        ) {
                            Icon(Icons.Rounded.OpenInFull, contentDescription = tr("Full screen"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                        }
                    }
                    androidx.compose.material3.Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = dev.sergiomoral.loro.ui.theme.GeminiBg,
                        border = BorderStroke(1.dp, GeminiOutlineVariant),
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 140.dp)
                            .clickable(role = Role.Button) { onOpenFullScreenLog("Phone diagnostics", localText) }
                    ) {
                        Box(
                            modifier = Modifier
                                .verticalScroll(rememberScrollState())
                                .padding(10.dp)
                        ) {
                            Text(
                                localText,
                                fontFamily = dev.sergiomoral.loro.ui.theme.LoroMono,
                                style = MaterialTheme.typography.labelSmall,
                                color = GeminiTextMuted
                            )
                        }
                    }
                }
                LoroTextButton(onClick = {
                    val payload = buildString {
                        append(facts.joinToString("\n"))
                        if (localLogs.isNotEmpty()) {
                            append("\n\n--- Phone diagnostics ---\n")
                            append(localLogs.joinToString("\n"))
                        }
                    }
                    clip.setText(AnnotatedString(payload))
                }) {
                    Text("Copy diagnostics")
                }
            }
            SettingsCard {
                Text("Server logs", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                val logData = serverLogs
                if (!connected) {
                    SettingsNote("Connect the server to see and set up its logs.")
                } else {
                    val cfg = logData?.settings ?: dev.sergiomoral.loro.data.ServerLogSettings()
                    val stats = logData?.stats
                    if (stats != null) {
                        val sizeLabel = if (stats.totalBytes < 1024L) "${stats.totalBytes} B"
                        else if (stats.totalBytes < 1024L * 1024L) "${stats.totalBytes / 1024L} KB"
                        else String.format(java.util.Locale.US, "%.2f MB", stats.totalBytes / (1024.0 * 1024.0))
                        SettingsNote("$sizeLabel in ${stats.fileCount} file(s) · ${stats.ringCount} recent lines")
                    }
                    val canManage = logData?.canManage != false
                    if (canManage) {
                        SettingsChoice(
                            "Minimum level",
                            listOf("DEBUG" to "DEBUG", "INFO" to "INFO", "WARNING" to "WARN", "ERROR" to "ERROR"),
                            cfg.level
                        ) { lvl -> onUpdateServerLogSettings(cfg.copy(level = lvl)) }
                        SettingsChoice(
                            "Size per file",
                            listOf(1 to "1 MB", 2 to "2 MB", 5 to "5 MB", 10 to "10 MB"),
                            cfg.maxFileMb
                        ) { mb -> onUpdateServerLogSettings(cfg.copy(maxFileMb = mb)) }
                        SettingsChoice(
                            "Rotated copies",
                            listOf(3 to "3", 5 to "5", 10 to "10"),
                            cfg.backupCount
                        ) { cnt -> onUpdateServerLogSettings(cfg.copy(backupCount = cnt)) }
                        SettingsChoice(
                            "Retention",
                            listOf(3 to "3d", 7 to "7d", 14 to "14d", 30 to "30d", 0 to "No limit"),
                            cfg.retentionDays
                        ) { days -> onUpdateServerLogSettings(cfg.copy(retentionDays = days)) }

                        HorizontalDivider(color = GeminiOutlineVariant)
                        SwitchRow("HTTP requests", "uvicorn / API access", cfg.categories.http) { v ->
                            onUpdateServerLogSettings(cfg.copy(categories = cfg.categories.copy(http = v)))
                        }
                        SwitchRow("Agents", "Runs and adapters", cfg.categories.agents) { v ->
                            onUpdateServerLogSettings(cfg.copy(categories = cfg.categories.copy(agents = v)))
                        }
                        SwitchRow("Orchestrator", "Rounds and delegations", cfg.categories.orchestrator) { v ->
                            onUpdateServerLogSettings(cfg.copy(categories = cfg.categories.copy(orchestrator = v)))
                        }
                        SwitchRow("Web and app errors", "Client reports", cfg.categories.client) { v ->
                            onUpdateServerLogSettings(cfg.copy(categories = cfg.categories.copy(client = v)))
                        }
                        SwitchRow("Hide tokens and prompts", "Privacy in files", cfg.privacyMask) { v ->
                            onUpdateServerLogSettings(cfg.copy(privacyMask = v))
                        }
                        SettingsNote("Turning a category off removes its noise; warnings and errors are always kept.")
                    } else {
                        SettingsNote("From this phone you can view and download logs. Changing or clearing them is done on the computer, in Settings → System.")
                    }

                    var filterQuery by remember { mutableStateOf("") }
                    var confirmClearLogs by remember { mutableStateOf(false) }

                    LoroTextField(
                        value = filterQuery,
                        onValueChange = { filterQuery = it },
                        placeholder = { Text("Filter log lines…") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                    val allLines = logData?.lines.orEmpty()
                    val filteredLines = if (filterQuery.isBlank()) allLines else {
                        val q = filterQuery.trim().lowercase()
                        allLines.filter { it.lowercase().contains(q) }
                    }
                    val serverLogText = filteredLines.joinToString("\n")
                    Box(modifier = Modifier.fillMaxWidth()) {
                        androidx.compose.material3.Surface(
                            shape = RoundedCornerShape(14.dp),
                            color = dev.sergiomoral.loro.ui.theme.GeminiBg,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(max = 200.dp)
                                .clickable(role = Role.Button, enabled = serverLogText.isNotBlank()) {
                                    onOpenFullScreenLog("Server logs", serverLogText)
                                }
                        ) {
                            Box(
                                modifier = Modifier
                                    .verticalScroll(rememberScrollState())
                                    .padding(10.dp)
                                    .padding(end = 28.dp)
                            ) {
                                Text(
                                    text = serverLogText.ifBlank {
                                        if (serverLogsLoading) "Loading…" else "No entries yet."
                                    },
                                    fontFamily = dev.sergiomoral.loro.ui.theme.LoroMono,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = GeminiTextMuted
                                )
                            }
                        }
                        if (serverLogText.isNotBlank()) {
                            NamedIconButton(
                                name = tr("Full screen"),
                                onClick = { onOpenFullScreenLog("Server logs", serverLogText) },
                                modifier = Modifier
                                    .align(Alignment.TopEnd)
                                    .padding(4.dp)
                                    .size(30.dp)
                            ) {
                                Icon(
                                    Icons.Rounded.OpenInFull,
                                    contentDescription = tr("Full screen"),
                                    tint = GeminiTextMuted,
                                    modifier = Modifier.size(16.dp)
                                )
                            }
                        }
                    }

                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        LoroTextButton(onClick = onRefreshServerLogs, enabled = !serverLogsLoading) {
                            Text("Refresh")
                        }
                        LoroTextButton(onClick = onDownloadServerLogs, enabled = !serverLogsLoading) {
                            Text("Download")
                        }
                        if (canManage) {
                            LoroTextButton(
                                onClick = { confirmClearLogs = true },
                                style = LoroButtonStyle.Danger,
                                enabled = !serverLogsLoading
                            ) {
                                Text("Clear")
                            }
                        }
                    }

                    if (confirmClearLogs) {
                        LoroAlertDialog(
                            onDismissRequest = { confirmClearLogs = false },
                            title = { Text("Clear server logs?") },
                            text = { Text("The active file and rotated copies will be deleted.") },
                            confirmButton = {
                                LoroTextButton(
                                    onClick = {
                                        confirmClearLogs = false
                                        onClearServerLogs()
                                    },
                                    style = LoroButtonStyle.Danger
                                ) { Text("Clear") }
                            },
                            dismissButton = {
                                LoroTextButton(onClick = { confirmClearLogs = false }) { Text("Cancel") }
                            }
                        )
                    }
                }
            }
        }
        SettingsSection.Voice -> Unit // its own page: VoiceSettingsPage
        SettingsSection.Usage -> Unit
        SettingsSection.Updates, SettingsSection.Mcp, SettingsSection.Storage -> Unit // drawn by SettingsAndStatusScreen: they scroll by themselves
    }
}

@Composable
internal fun SettingsCard(content: @Composable () -> Unit) {
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant)
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) { content() }
    }
}

@Composable
internal fun SettingsNote(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun <T> SettingsChoice(title: String, options: List<Pair<T, String>>, selected: T, pick: (T) -> Unit) {
    Text(title, style = MaterialTheme.typography.titleSmall, color = GeminiText)
    LoroSegmented(options, selected, pick)
}

private fun themeLabel(theme: String) = when (theme) {
    "light" -> "Light"
    "system" -> "System"
    else -> "Dark"
}

private fun textScaleLabel(scale: Float) = when {
    scale < 1f -> "Small text"
    scale > 1f -> "Large text"
    else -> "Normal text"
}

@Composable
private fun DashboardTile(
    icon: androidx.compose.ui.graphics.vector.ImageVector, title: String, status: String, ok: Boolean,
    modifier: Modifier, onClick: () -> Unit,
) {
    androidx.compose.material3.Surface(
        shape = androidx.compose.foundation.shape.RoundedCornerShape(20.dp),
        color = dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow,
        border = androidx.compose.foundation.BorderStroke(1.dp, if (ok) GeminiOutlineVariant else dev.sergiomoral.loro.ui.theme.GeminiWarning.copy(alpha = 0.6f)),
        modifier = modifier.clickable(role = Role.Button, onClick = onClick),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(icon, null, Modifier.size(22.dp), tint = dev.sergiomoral.loro.ui.theme.GeminiBlue)
                androidx.compose.foundation.layout.Spacer(Modifier.weight(1f))
                Icon(
                    if (ok) Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline, null, Modifier.size(16.dp),
                    tint = if (ok) dev.sergiomoral.loro.ui.theme.GeminiSuccess else dev.sergiomoral.loro.ui.theme.GeminiWarning,
                )
            }
            Text(title, style = MaterialTheme.typography.titleSmall, color = GeminiText, maxLines = 1,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
            // Always two lines: every tile has the same height whatever the font or the text.
            Text(status, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted, minLines = 2, maxLines = 2,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
        }
    }
}
