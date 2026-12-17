package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.runtime.mutableStateMapOf
import kotlinx.coroutines.launch
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.pager.HorizontalPager
import dev.sergiomoral.loro.ui.theme.LoroMono
import android.content.Context
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.unit.sp
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Analytics
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Dns
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material.icons.rounded.ZoomIn
import androidx.compose.material.icons.rounded.ZoomOut
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.ui.text.font.FontWeight
import dev.sergiomoral.loro.qr.confirmationFor
import dev.sergiomoral.loro.qr.mergeScannedNode
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.activity.compose.BackHandler
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ProjectSharing
import dev.sergiomoral.loro.data.AppSettings
import dev.sergiomoral.loro.network.isCleartextAllowed
import dev.sergiomoral.loro.network.checkNodeFields
import dev.sergiomoral.loro.network.isVpnActive
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.EngineUsage
import dev.sergiomoral.loro.data.QuotaItem
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.voice.LocalVoiceOption
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOnSuccessContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSuccessContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHighest
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTeal
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.qr.QrScannerBridge
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun SettingsAndStatusScreen(
    startSection: SettingsSection = SettingsSection.Home,
    /** The pages that hold a whole screen of their own (Updates, MCP tools, Storage): what each one draws, if it is one. */
    inlinePage: (SettingsSection) -> (@Composable () -> Unit)? = { null },
    /** A tab came on screen: the screens that load their data when opened do it now. */
    onSectionShown: (SettingsSection) -> Unit = {},
    safeMode: Boolean = false,
    onToggleSafeMode: () -> Unit = {},
    activeProject: String = "",
    speechModels: (() -> dev.sergiomoral.loro.network.LoroApiClient.Speech)? = null,
    currentSettings: AppSettings,
    engines: List<EngineItem>,
    activeEngine: String,
    connectionError: String?,
    isConnected: Boolean,
    serverStatus: StatusResponse?,
    quotas: List<QuotaItem>,
    engineUsage: List<EngineUsage> = emptyList(),
    localVoices: List<LocalVoiceOption>,
    isLoading: Boolean,
    sandboxTurns: Boolean = false,
    onSetSandboxTurns: (Boolean) -> Unit = {},
    copyChangesInBranch: Boolean = false,
    onSetCopyChangesInBranch: (Boolean) -> Unit = {},
    projectSharing: ProjectSharing? = null,
    onSetProjectSharing: (Boolean) -> Unit = {},
    onRefresh: () -> Unit,
    onSelectNode: (String) -> Unit,
    onUpsertNode: (ServerNode, Boolean) -> Unit,
    onDeleteNode: (String) -> Unit,
    onTestVoice: (useNeural: Boolean, neuralId: String, localName: String, rate: Float, pitch: Float) -> Unit,
    onChangeSettings: ((AppSettings) -> AppSettings) -> Unit,
    onBack: () -> Unit,
    serverLogs: dev.sergiomoral.loro.data.ServerLogsResponse? = null,
    serverLogsLoading: Boolean = false,
    onRefreshServerLogs: () -> Unit = {},
    onUpdateServerLogSettings: (dev.sergiomoral.loro.data.ServerLogSettings) -> Unit = {},
    onClearServerLogs: () -> Unit = {},
    onDownloadServerLogs: () -> Unit = {},
    // A page opened from the summary (Updates, MCP tools, Storage): it takes the place of the tabs, under this top bar.
    detailTitle: String = "",
    detailContent: (@Composable () -> Unit)? = null,
    onCloseDetail: () -> Unit = {},
) {
    val pages = SettingsSection.tabs
    val pagerState = rememberPagerState(initialPage = pages.indexOf(startSection).coerceAtLeast(0)) { pages.size }
    val scope = rememberCoroutineScope()
    val section = pages[pagerState.currentPage]
    androidx.compose.runtime.LaunchedEffect(section) { onSectionShown(section) }
    androidx.compose.runtime.LaunchedEffect(section, isConnected) {
        if (section == SettingsSection.Diagnostic && isConnected && serverLogs == null) {
            onRefreshServerLogs()
        }
    }
    // Back returns to the summary first, then leaves settings.
    val back: () -> Unit = {
        if (section == SettingsSection.Home) onBack() else scope.launch { pagerState.animateScrollToPage(0) }
    }
    BackHandler(enabled = detailContent != null || section != SettingsSection.Home) {
        if (detailContent != null) onCloseDetail() else back()
    }
    val requireHttps = currentSettings.requireHttps

    var editingNode by remember { mutableStateOf<ServerNode?>(null) }
    var isNewNode by remember { mutableStateOf(false) }
    var pendingScan by remember { mutableStateOf<ServerNode?>(null) }
    var pendingDeleteNode by remember { mutableStateOf<ServerNode?>(null) }
    var fullScreenLog by remember { mutableStateOf<Pair<String, String>?>(null) }

    val context = LocalContext.current
    val activeNode = currentSettings.activeNode

    Scaffold(
        containerColor = GeminiBg,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(containerColor = GeminiBg),
                navigationIcon = {
                    NamedIconButton(name = tr("Back"), onClick = if (detailContent != null) onCloseDetail else back) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, contentDescription = tr("Back"), tint = GeminiText)
                    }
                },
                title = {
                    Text(if (detailContent != null) detailTitle else "Settings", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge, color = GeminiText)
                },
                actions = {
                    if (detailContent == null && section in listOf(SettingsSection.Home, SettingsSection.Connection, SettingsSection.Usage, SettingsSection.Diagnostic)) {
                    if (isLoading) {
                        CircularProgressIndicator(
                            modifier = Modifier
                                .padding(end = 12.dp)
                                .size(20.dp),
                            strokeWidth = 2.dp,
                            color = GeminiBlue
                        )
                    } else {
                        NamedIconButton(name = tr("Refresh"), onClick = onRefresh) {
                            Icon(Icons.Rounded.Refresh, contentDescription = tr("Refresh"), tint = GeminiText)
                        }
                    }
                    }
                }
            )
        }
    ) { padding ->
        if (detailContent != null) {
            Box(Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp, vertical = 12.dp)) { detailContent() }
        } else Column(Modifier.fillMaxSize().padding(padding)) {
            SettingsSearch(onPick = { target -> scope.launch { pagerState.animateScrollToPage(pages.indexOf(target)) } })
            SettingsTabs(pages, pagerState.currentPage) { index -> scope.launch { pagerState.animateScrollToPage(index) } }
            // One page per section, switched by tapping a tab or swiping, like the web setup.
            HorizontalPager(state = pagerState, modifier = Modifier.fillMaxSize(), beyondViewportPageCount = 1) { page ->
                val section = pages[page]
                val scroll = rememberScrollState()
                val inline = inlinePage(section)
                if (inline != null && section != SettingsSection.Diagnostic && section != SettingsSection.Connection) {
                    // They scroll by themselves: no second scroll around them.
                    Box(Modifier.fillMaxSize().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 12.dp)) { inline() }
                    return@HorizontalPager
                }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .navigationBarsPadding()
                .verticalScroll(scroll)
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            // Diagnostics may contribute a card alongside the built-in status and log cards.
            if (section == SettingsSection.Diagnostic || section == SettingsSection.Connection) inline?.invoke()
            ClientSettingsPage(
                section, currentSettings, activeEngine, engines, isConnected, isLoading,
                connectionError, serverStatus, onChangeSettings, onRefresh,
                safeMode = safeMode,
                onToggleSafeMode = onToggleSafeMode,
                onSection = { target -> scope.launch { pagerState.animateScrollToPage(pages.indexOf(target)) } },
                serverLogs = serverLogs,
                serverLogsLoading = serverLogsLoading,
                onRefreshServerLogs = onRefreshServerLogs,
                onUpdateServerLogSettings = onUpdateServerLogSettings,
                onClearServerLogs = onClearServerLogs,
                onDownloadServerLogs = onDownloadServerLogs,
                onOpenFullScreenLog = { title, text -> fullScreenLog = title to text },
            )
            if (section == SettingsSection.Connection) {
            // 1. Saved Server Nodes (Estancias) Card
            Surface(
                shape = RoundedCornerShape(24.dp),
                color = GeminiSurfaceLow,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(
                            modifier = Modifier
                                .weight(1f)
                                .padding(end = 12.dp)
                        ) {
                            Text("Nodes", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                            Text(
                                "Switch between local or remote servers",
                                style = MaterialTheme.typography.bodySmall,
                                color = GeminiTextMuted
                            )
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Surface(
                                shape = CircleShape,
                                color = GeminiSurfaceContainer,
                                border = BorderStroke(1.dp, GeminiOutlineVariant),
                                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) {
                                    QrScannerBridge.launch(
                                        context = context,
                                        onScanned = { scanned ->
                                            // A QR can come from anywhere: the owner is shown where it leads before anything is sent (ADR-05).
                                            pendingScan = mergeScannedNode(currentSettings.nodes, scanned)
                                        },
                                        onError = { msg ->
                                            Toast.makeText(context, msg, Toast.LENGTH_LONG).show()
                                        }
                                    )
                                }
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                                ) {
                                    Icon(
                                        Icons.Rounded.QrCodeScanner,
                                        contentDescription = tr("Scan QR"),
                                        tint = GeminiBlue,
                                        modifier = Modifier.size(16.dp)
                                    )
                                    Text(
                                        "QR",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = GeminiText,
                                        maxLines = 1
                                    )
                                }
                            }
                            Surface(
                                shape = CircleShape,
                                color = GeminiPrimaryContainer,
                                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) {
                                    isNewNode = true
                                    editingNode = ServerNode(
                                        name = "",
                                        primaryUrl = if (requireHttps) "https://" else "http://",
                                        apiToken = ""
                                    )
                                }
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                                ) {
                                    Icon(
                                        Icons.Rounded.Add,
                                        contentDescription = null,
                                        tint = GeminiOnPrimaryContainer,
                                        modifier = Modifier.size(16.dp)
                                    )
                                    Text(
                                        "Add",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = GeminiOnPrimaryContainer,
                                        maxLines = 1
                                    )
                                }
                            }
                        }
                    }

                    currentSettings.nodes.forEach { node ->
                        val isActive = node.id == activeNode.id
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = if (isActive) GeminiPrimaryContainer.copy(alpha = 0.28f) else GeminiSurfaceContainer,
                            border = BorderStroke(
                                1.dp,
                                if (isActive) GeminiBlue.copy(alpha = 0.55f) else GeminiOutlineVariant
                            ),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(16.dp))
                                .clickable(role = Role.Button) { onSelectNode(node.id) }
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Icon(
                                    imageVector = if (isActive) Icons.Rounded.CheckCircle else Icons.Rounded.Dns,
                                    contentDescription = null,
                                    tint = if (isActive) GeminiBlue else GeminiTextMuted,
                                    modifier = Modifier.size(20.dp)
                                )
                                Spacer(modifier = Modifier.width(10.dp))
                                Column(modifier = Modifier.weight(1f)) {
                                    androidx.compose.material3.Text(
                                        text = node.displayName,
                                        style = MaterialTheme.typography.titleSmall,
                                        color = GeminiText,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                    Text(
                                        text = node.primaryUrl.ifBlank { "(no URL)" },
                                        style = MaterialTheme.typography.labelSmall,
                                        fontFamily = LoroMono,
                                        color = GeminiTextMuted,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                                NamedIconButton(
                                    name = tr("Edit"),
                                    onClick = {
                                        isNewNode = false
                                        editingNode = node
                                    },
                                    modifier = Modifier.size(48.dp)
                                ) {
                                    Icon(Icons.Rounded.Edit, contentDescription = tr("Edit"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                                }
                                if (currentSettings.nodes.size > 1) {
                                    NamedIconButton(
                                        name = tr("Delete"),
                                        onClick = { pendingDeleteNode = node },
                                        modifier = Modifier.size(48.dp)
                                    ) {
                                        Icon(Icons.Rounded.Delete, contentDescription = tr("Delete"), tint = GeminiError, modifier = Modifier.size(18.dp))
                                    }
                                }
                            }
                        }
                    }

                    HorizontalDivider(color = GeminiOutlineVariant)

                    SwitchRow(
                        title = "Require HTTPS",
                        subtitle = "Block unencrypted HTTP",
                        checked = requireHttps,
                        onCheckedChange = { enabled ->
                            onChangeSettings { it.copy(requireHttps = enabled) }
                        }
                    )
                }
            }

            }

            if (section == SettingsSection.Work) {
                Surface(
                    shape = RoundedCornerShape(24.dp),
                    color = GeminiSurfaceLow,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        Text("Projects and work", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    SwitchRow(
                        title = "Transactional sandbox per turn",
                        subtitle = "Runs normal turns in a temporary Git copy to review before applying",
                        checked = sandboxTurns,
                        onCheckedChange = onSetSandboxTurns,
                    )
                    SwitchRow(
                        title = "Leave changes of copies in a Git branch",
                        subtitle = "You review and merge them with Git. Off: you approve them in Loro",
                        checked = copyChangesInBranch,
                        onCheckedChange = onSetCopyChangesInBranch,
                    )
                    if (projectSharing != null && !sandboxTurns) {
                        SwitchRow(
                            title = "Share the folder of ${projectSharing.name}",
                            subtitle = "Its conversations work there at once, without copies; they can overwrite each other",
                            checked = projectSharing.shared,
                            onCheckedChange = onSetProjectSharing,
                        )
                    }
                    }
                }
            }

            if (section == SettingsSection.Usage) {
            // 2. Quota Card: every installed engine (falls back to the active one on older servers)
            val usageGroups = engineUsage.ifEmpty {
                if (quotas.isEmpty()) emptyList() else listOf(EngineUsage(name = "Active engine", quotas = quotas))
            }
            if (usageGroups.isEmpty()) Text("The server has not sent quota data yet.", color = GeminiTextMuted)
            if (usageGroups.isNotEmpty()) {
                Surface(
                    shape = RoundedCornerShape(24.dp),
                    color = GeminiSurfaceLow,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column {
                                Text("Usage limits", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                                Text(
                                    "All server engines",
                                    style = MaterialTheme.typography.labelSmall,
                                    fontFamily = LoroMono,
                                    color = GeminiTextMuted
                                )
                            }
                            Icon(Icons.Rounded.Analytics, contentDescription = null, tint = GeminiBlue)
                        }
                        usageGroups.forEachIndexed { index, engine ->
                            if (index > 0) HorizontalDivider(color = GeminiOutlineVariant)
                            EngineQuotaSection(engine)
                        }
                    }
                }
            }

            }

            if (section == SettingsSection.Diagnostic) {
            // 3. Server Telemetry Card
            Surface(
                shape = RoundedCornerShape(24.dp),
                color = GeminiSurfaceLow,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Box(
                                modifier = Modifier
                                    .size(10.dp)
                                    .background(if (isConnected) GeminiSuccess else GeminiError, CircleShape)
                            )
                            Column {
                                Text("Telemetry ${activeNode.displayName}", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                                Text(
                                    if (isConnected) "Online • loro-api" else "Disconnected",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = GeminiTextMuted
                                )
                            }
                        }
                        Icon(Icons.Rounded.Dns, contentDescription = null, tint = if (isConnected) GeminiSuccess else GeminiError)
                    }

                    if (serverStatus != null) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Surface(
                                shape = RoundedCornerShape(16.dp),
                                color = GeminiSurfaceContainer,
                                modifier = Modifier.weight(1f)
                            ) {
                                Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Text("RAM", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
                                    Text("${serverStatus.ram.usedPercent.toInt()}%", style = MaterialTheme.typography.titleLarge, color = GeminiText)
                                    Text(
                                        "${serverStatus.ram.availableMb} MB free",
                                        style = MaterialTheme.typography.labelSmall,
                                        fontFamily = LoroMono,
                                        color = GeminiTextMuted
                                    )
                                }
                            }
                            Surface(
                                shape = RoundedCornerShape(16.dp),
                                color = GeminiSurfaceContainer,
                                modifier = Modifier.weight(1f)
                            ) {
                                Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Text("CPU load", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
                                    Text("${serverStatus.cpu.percent.toInt()}%", style = MaterialTheme.typography.titleLarge, color = GeminiText)
                                    Text(
                                        "Load ${serverStatus.cpu.load1m}",
                                        style = MaterialTheme.typography.labelSmall,
                                        fontFamily = LoroMono,
                                        color = GeminiTextMuted
                                    )
                                }
                            }
                        }

                        if (serverStatus.docker.isNotEmpty()) {
                            Text("Docker containers", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
                            serverStatus.docker.forEach { c ->
                                Surface(
                                    shape = RoundedCornerShape(12.dp),
                                    color = GeminiSurfaceContainer,
                                    modifier = Modifier.fillMaxWidth()
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 9.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween
                                    ) {
                                        androidx.compose.material3.Text(
                                            text = c.name,
                                            style = MaterialTheme.typography.bodySmall,
                                            fontFamily = LoroMono,
                                            color = GeminiText,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f)
                                        )
                                        Spacer(modifier = Modifier.width(8.dp))
                                        Surface(
                                            shape = CircleShape,
                                            color = GeminiSuccessContainer
                                        ) {
                                            Text(
                                                text = "Active",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = GeminiOnSuccessContainer,
                                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            }

            if (section == SettingsSection.Voice) {
                VoiceSettingsPage(
                    settings = currentSettings,
                    activeProject = activeProject,
                    speech = remember(currentSettings.activeNode, currentSettings.apiToken) { speechModels?.invoke() },
                    localVoices = localVoices,
                    onTestVoice = onTestVoice,
                    change = onChangeSettings
                )
            }

            Spacer(modifier = Modifier.height(16.dp))
        }
            }
        }
    }

    val nodeToDelete = pendingDeleteNode
    if (nodeToDelete != null) {
        LoroAlertDialog(
            onDismissRequest = { pendingDeleteNode = null },
            title = { Text("Remove server?") },
            text = { Text("“${nodeToDelete.name}” will be removed from your server list.") },
            dismissButton = {
                LoroTextButton(onClick = { pendingDeleteNode = null }) {
                    Text("Cancel")
                }
            },
            confirmButton = {
                LoroTextButton(onClick = {
                    onDeleteNode(nodeToDelete.id)
                    pendingDeleteNode = null
                }) {
                    Text("Delete", color = GeminiError)
                }
            }
        )
    }

    pendingScan?.let { candidate ->
        val ask = confirmationFor(currentSettings.nodes, candidate)
        LoroAlertDialog(
            onDismissRequest = { pendingScan = null },
            title = { Text("Pair with this server?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(ask.hostAndPort, fontWeight = FontWeight.Bold)
                    Text(
                        if (ask.usesPin) "It will only be trusted with this certificate fingerprint." else "No certificate fingerprint: it relies on the system's.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                    )
                    if (ask.pinChanged) {
                        Text("The certificate fingerprint is different from the one saved.", style = MaterialTheme.typography.bodySmall, color = GeminiError)
                    }
                    Text("Everything you write afterwards will be sent there. Scan only QR codes you trust.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
            },
            dismissButton = { LoroTextButton(onClick = { pendingScan = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(onClick = {
                    pendingScan = null
                    if ((requireHttps && !candidate.primaryUrl.startsWith("https://", ignoreCase = true)) ||
                        !isCleartextAllowed(candidate.primaryUrl, isVpnActive(context))) {
                        isNewNode = ask.isNew
                        editingNode = candidate
                    } else {
                        onUpsertNode(candidate, true)
                        Toast.makeText(context, tr("Node '${candidate.name}' paired"), Toast.LENGTH_SHORT).show()
                    }
                }) { Text("Pair") }
            },
        )
    }

    val nodeToEdit = editingNode
    if (nodeToEdit != null) {
        NodeEditorDialog(
            initial = nodeToEdit,
            isNew = isNewNode,
            requireHttps = requireHttps,
            onDismiss = { editingNode = null },
            onSave = { saved ->
                onUpsertNode(saved, true)
                editingNode = null
            }
        )
    }

    val openedLog = fullScreenLog
    if (openedLog != null) {
        FullScreenLogViewer(
            title = openedLog.first,
            content = openedLog.second,
            onClose = { fullScreenLog = null }
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun FullScreenLogViewer(
    title: String,
    content: String,
    onClose: () -> Unit
) {
    BackHandler(onBack = onClose)
    val clipboard = loroClipboard()
    var fontSizeSp by remember(title) { mutableStateOf(11.5f) }
    var filterQuery by remember(title) { mutableStateOf("") }
    val displayText = remember(content, filterQuery) {
        if (filterQuery.isBlank()) content
        else {
            val q = filterQuery.trim().lowercase()
            content.lineSequence().filter { it.lowercase().contains(q) }.joinToString("\n")
        }
    }

    Surface(modifier = Modifier.fillMaxSize(), color = GeminiBg) {
        Scaffold(
            containerColor = GeminiBg,
            topBar = {
                TopAppBar(
                    colors = TopAppBarDefaults.topAppBarColors(containerColor = GeminiSurfaceLow),
                    navigationIcon = {
                        NamedIconButton(name = tr("Close"), onClick = onClose) {
                            Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiText)
                        }
                    },
                    title = {
                        Text(title, style = MaterialTheme.typography.titleMedium, color = GeminiText, maxLines = 1)
                    },
                    actions = {
                        NamedIconButton(
                            name = tr("Smaller text"),
                            onClick = { fontSizeSp = stepCodeFontSp(fontSizeSp, -CODE_ZOOM_STEP_SP) },
                            enabled = fontSizeSp > CODE_ZOOM_MIN_SP
                        ) {
                            Icon(Icons.Rounded.ZoomOut, contentDescription = tr("Smaller text"), tint = GeminiTextMuted)
                        }
                        NamedIconButton(
                            name = tr("Bigger text"),
                            onClick = { fontSizeSp = stepCodeFontSp(fontSizeSp, CODE_ZOOM_STEP_SP) },
                            enabled = fontSizeSp < CODE_ZOOM_MAX_SP
                        ) {
                            Icon(Icons.Rounded.ZoomIn, contentDescription = tr("Bigger text"), tint = GeminiTextMuted)
                        }
                        NamedIconButton(name = tr("Copy"), onClick = {
                            clipboard.setText(androidx.compose.ui.text.AnnotatedString(displayText))
                        }) {
                            Icon(Icons.Rounded.ContentCopy, contentDescription = tr("Copy"), tint = GeminiBlue)
                        }
                    }
                )
            }
        ) { innerPadding ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
                    .navigationBarsPadding()
                    .padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                LoroTextField(
                    value = filterQuery,
                    onValueChange = { filterQuery = it },
                    placeholder = { Text("Filter lines…") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .pinchZoomWithoutStealingScroll(title) { zoom ->
                            fontSizeSp = (fontSizeSp * zoom).coerceIn(CODE_ZOOM_MIN_SP, CODE_ZOOM_MAX_SP)
                        }
                        .verticalScroll(rememberScrollState())
                ) {
                    SelectionContainer {
                        Text(
                            text = displayText.ifBlank { "No line matches the filter." },
                            fontFamily = LoroMono,
                            fontSize = fontSizeSp.sp,
                            lineHeight = (fontSizeSp * 1.42f).sp,
                            color = GeminiText
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun NodeEditorDialog(
    initial: ServerNode,
    isNew: Boolean,
    requireHttps: Boolean,
    onDismiss: () -> Unit,
    onSave: (ServerNode) -> Unit
) {
    var name by remember(initial) { mutableStateOf(initial.name) }
    var icon by remember(initial) { mutableStateOf(initial.icon) }
    var primaryUrl by remember(initial) { mutableStateOf(initial.primaryUrl) }
    var apiToken by remember(initial) { mutableStateOf(initial.apiToken) }
    var certSha256 by remember(initial) { mutableStateOf(initial.certSha256) }
    var showToken by remember { mutableStateOf(false) }
    val context = LocalContext.current

    val trimmedUrl = primaryUrl.trim().trimEnd('/')
    val strictViolation = requireHttps && trimmedUrl.isNotBlank() && !trimmedUrl.startsWith("https://", ignoreCase = true)
    // Plain HTTP over the Internet would send the token in clear text.
    val publicHttp = trimmedUrl.isNotBlank() && !isCleartextAllowed(trimmedUrl, isVpnActive(context))
    val httpsViolation = strictViolation || publicHttp
    val fieldCheck = checkNodeFields(trimmedUrl, apiToken)
    val malformedUrl = fieldCheck.malformedUrl

    LoroBottomSheet(
        title = if (isNew) "New node" else tr("Edit ${initial.name}"),
        icon = Icons.Rounded.Dns,
        subtitle = "Set the server connection and token",
        onDismiss = onDismiss
    ) {
        Column(
            modifier = Modifier.fillMaxWidth(), // the sheet already scrolls (ADU-13)
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            FilledTonalButton(
                onClick = {
                    QrScannerBridge.launch(
                        context = context,
                        onScanned = { scanned ->
                            if (scanned.name.isNotBlank()) name = scanned.name
                            if (scanned.primaryUrl.isNotBlank()) primaryUrl = scanned.primaryUrl
                            if (scanned.apiToken.isNotBlank()) apiToken = scanned.apiToken
                            certSha256 = scanned.certSha256
                        },
                        onError = { msg ->
                            Toast.makeText(context, msg, Toast.LENGTH_LONG).show()
                        }
                    )
                },
                shape = CircleShape,
                modifier = Modifier.fillMaxWidth()
            ) {
                Icon(Icons.Rounded.QrCodeScanner, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(modifier = Modifier.width(8.dp))
                Text("Scan the QR from /setup")
            }
            LoroTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("Name (e.g. Home Server, Laptop)") },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier.fillMaxWidth()
            )
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Server icon", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    SERVER_ICON_OPTIONS.forEach { option ->
                        val selected = icon == option.id
                        Surface(
                            shape = CircleShape,
                            color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { icon = option.id }
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 7.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                ServerNodeIcon(
                                    iconId = option.id,
                                    tint = if (selected) GeminiOnPrimaryContainer else GeminiTextMuted,
                                    modifier = Modifier.size(16.dp)
                                )
                                Text(
                                    text = option.label,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (selected) GeminiOnPrimaryContainer else GeminiText
                                )
                            }
                        }
                    }
                }
            }
            LoroTextField(
                value = primaryUrl,
                onValueChange = { primaryUrl = it },
                label = { Text("Node URL") },
                placeholder = { Text(if (requireHttps) "https://loro.example.com" else "https://... o http://192.168.1.10:8765") },
                isError = httpsViolation || malformedUrl,
                supportingText = if (malformedUrl) {
                    { Text(tr("The address is not valid: check for spaces or a missing https://"), color = GeminiError) }
                } else if (httpsViolation) {
                    {
                        Text(
                            if (strictViolation) "HTTPS required is on: it must start with https://"
                            else "HTTP is only accepted on your local network or with an active VPN (Tailscale): elsewhere use https://",
                            color = GeminiError,
                        )
                    }
                } else null,
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier.fillMaxWidth()
            )
            LoroTextField(
                value = apiToken,
                onValueChange = { apiToken = it },
                label = { Text("API Bearer token") },
                isError = fieldCheck.badToken,
                supportingText = { TokenHelp(fieldCheck.badToken) },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                visualTransformation = if (showToken) VisualTransformation.None else PasswordVisualTransformation(),
                trailingIcon = {
                    NamedIconButton(name = tr("Show token"), onClick = { showToken = !showToken }) {
                        Icon(
                            imageVector = if (showToken) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                            contentDescription = tr("Show token"),
                            tint = GeminiTextMuted
                        )
                    }
                },
                modifier = Modifier.fillMaxWidth()
            )
            if (certSha256.isNotBlank()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(GeminiSurfaceHigh, RoundedCornerShape(12.dp))
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Text(
                        text = tr("Pinned TLS: ${certSha256.take(12)}…"),
                        style = MaterialTheme.typography.labelSmall,
                        color = GeminiTextMuted
                    )
                    LoroTextButton(onClick = { certSha256 = "" }) {
                        Text("Remove", color = GeminiError)
                    }
                }
            }
        }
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
                enabled = trimmedUrl.isNotBlank() && !httpsViolation && !fieldCheck.blocksSave,
                onClick = {
                    onSave(
                        initial.copy(
                            name = name.trim().ifBlank { "Node" },
                            icon = icon,
                            primaryUrl = trimmedUrl,
                            apiToken = apiToken.trim(),
                            certSha256 = certSha256.trim().lowercase()
                        )
                    )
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

@Composable
internal fun SwitchRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit
) {
    // The whole row is the control (48 dp, the text works too) and reads as one: «title, subtitle, switch, on».
    Row(
        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            .toggleable(value = checked, role = Role.Switch, onValueChange = onCheckedChange),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Column(modifier = Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        }
        LoroSwitch(checked = checked, onCheckedChange = null)
    }
}


@Composable
private fun EngineQuotaSection(engine: EngineUsage) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        androidx.compose.material3.Text(engine.name.ifBlank { engine.id }, style = MaterialTheme.typography.labelLarge, color = GeminiText)
        when {
            engine.error.isNotBlank() -> Text(
                engine.error,
                style = MaterialTheme.typography.labelSmall,
                color = GeminiError
            )
            engine.quotas.isEmpty() -> Text(
                "No data yet: it appears after using this engine.",
                style = MaterialTheme.typography.labelSmall,
                color = GeminiTextMuted
            )
            else -> engine.quotas.forEach { QuotaRow(it) }
        }
    }
}

@Composable
private fun QuotaRow(q: QuotaItem) {
    val pct = q.remainingPercent.coerceIn(0, 100)
    val barColor = quotaColor(pct)
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Text(q.displayLabel(), style = MaterialTheme.typography.labelMedium, color = GeminiText)
            Text(
                "$pct% left",
                style = MaterialTheme.typography.labelSmall,
                fontFamily = LoroMono,
                color = barColor
            )
        }
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(8.dp)
                .clip(CircleShape)
                .background(GeminiSurfaceHighest)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth(pct / 100f)
                    .fillMaxHeight()
                    .clip(CircleShape)
                    .background(barColor)
            )
        }
        q.resetLabel()?.let { reset ->
            Text(
                reset,
                style = MaterialTheme.typography.labelSmall,
                fontFamily = LoroMono,
                color = GeminiTextMuted
            )
        }
    }
}

/** Scrollable icon + label tabs with an underline, like the web setup page. */
@Composable
private fun SettingsTabs(pages: List<SettingsSection>, selected: Int, onSelect: (Int) -> Unit) {
    val tabScroll = rememberScrollState()
    val tabStarts = remember { mutableStateMapOf<Int, Int>() }
    // Keep the active tab visible when the user swipes between pages.
    androidx.compose.runtime.LaunchedEffect(selected) {
        tabStarts[selected]?.let { tabScroll.animateScrollTo((it - 48).coerceAtLeast(0)) }
    }
    Column {
        Row(
            Modifier
                .fillMaxWidth()
                // Fade the edge where more tabs are hidden, so a cut tab reads as «scroll» and not as a bug.
                .graphicsLayer(compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen)
                .drawWithContent {
                    drawContent()
                    val fade = 28.dp.toPx()
                    if (tabScroll.value > 0) drawRect(
                        androidx.compose.ui.graphics.Brush.horizontalGradient(listOf(Color.Transparent, Color.Black), 0f, fade),
                        size = androidx.compose.ui.geometry.Size(fade, size.height), blendMode = androidx.compose.ui.graphics.BlendMode.DstIn,
                    ).also { }
                    if (tabScroll.value < tabScroll.maxValue) drawRect(
                        androidx.compose.ui.graphics.Brush.horizontalGradient(listOf(Color.Black, Color.Transparent), size.width - fade, size.width),
                        topLeft = androidx.compose.ui.geometry.Offset(size.width - fade, 0f),
                        size = androidx.compose.ui.geometry.Size(fade, size.height), blendMode = androidx.compose.ui.graphics.BlendMode.DstIn,
                    )
                }
                .horizontalScroll(tabScroll)
                .padding(horizontal = 12.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            pages.forEachIndexed { index, page ->
                val active = index == selected
                Surface(
                    shape = CircleShape,
                    color = if (active) GeminiPrimaryContainer else Color.Transparent,
                    modifier = Modifier
                        .onGloballyPositioned { tabStarts[index] = it.positionInParent().x.toInt() }
                        .clip(CircleShape)
                        .clickable(role = Role.Button) { onSelect(index) },
                ) {
                    Row(Modifier.padding(horizontal = 14.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(page.icon, null, Modifier.size(18.dp), tint = if (active) GeminiOnPrimaryContainer else GeminiTextMuted)
                        Spacer(Modifier.width(8.dp))
                        Text(
                            page.tabLabel,
                            style = MaterialTheme.typography.labelLarge,
                            color = if (active) GeminiOnPrimaryContainer else GeminiTextMuted,
                        )
                    }
                }
            }
        }
        // Progress underline: how far along the sections you are.
        Box(Modifier.fillMaxWidth().height(2.dp).background(GeminiOutlineVariant.copy(alpha = 0.5f))) {
            Box(Modifier.fillMaxWidth((selected + 1f) / pages.size).fillMaxHeight().background(GeminiBlue))
        }
    }
}

/** UX-14: a search box over the tabs; a result takes you to the page that holds that setting. */
@Composable
private fun SettingsSearch(onPick: (SettingsSection) -> Unit) {
    var query by remember { mutableStateOf("") }
    val hits = remember(query) { searchSettings(query, ::tr) }
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)) {
        LoroTextField(
            value = query,
            onValueChange = { query = it },
            placeholder = { Text(tr("Search settings")) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        if (query.trim().length >= 2) {
            if (hits.isEmpty()) {
                Text(tr("No results"), Modifier.padding(8.dp), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            hits.forEach { hit ->
                Text(
                    "${tr(hit.title)} · ${tr(hit.section.title)}",
                    Modifier.fillMaxWidth().clickable(role = Role.Button) { query = ""; onPick(hit.section) }.padding(horizontal = 8.dp, vertical = 10.dp),
                    style = MaterialTheme.typography.bodyMedium, color = GeminiText,
                )
            }
        }
    }
}

@Composable
private fun TokenHelp(bad: Boolean) {
    if (bad) Text(tr("The key has characters that cannot be sent (spaces or curly quotes). Copy it again."), color = GeminiError)
    else Text("On the computer: Loro → Settings → Security. Scanning the QR is easier.")
}
