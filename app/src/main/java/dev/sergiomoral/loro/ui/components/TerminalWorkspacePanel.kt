package dev.sergiomoral.loro.ui.components

import androidx.lifecycle.repeatOnLifecycle
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.draw.clip
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.BookmarkAdd
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Language
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material.icons.rounded.TextDecrease
import androidx.compose.material.icons.rounded.TextIncrease
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.sp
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
import dev.sergiomoral.loro.data.NamedTerminal
import dev.sergiomoral.loro.data.TerminalProfile
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import dev.sergiomoral.loro.ui.i18n.Text
import android.content.Context
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextLayoutResult
import dev.sergiomoral.loro.ui.theme.GeminiWarning

@Composable
fun TerminalWorkspacePanel(
    workspace: LoroApiClient.Workspace,
    onSendToChat: (String) -> Unit,
    /** Opens a «file:line» of the project in the editor. */
    onOpenFile: (String) -> Unit = {},
    fallback: @Composable () -> Unit,
) {
    var supported by remember(workspace) { mutableStateOf<Boolean?>(null) }
    var sessions by remember(workspace) { mutableStateOf(emptyList<NamedTerminal>()) }
    var selected by remember(workspace) { mutableStateOf<String?>(null) }
    var profiles by remember(workspace) { mutableStateOf(emptyList<TerminalProfile>()) }
    var rendered by remember(workspace, selected) { mutableStateOf(AnnotatedString("")) }
    val screen = remember(workspace, selected) { TerminalScreen() }
    var text by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var create by remember { mutableStateOf(false) }
    var close by remember { mutableStateOf(false) }
    var previewing by remember { mutableStateOf<Pair<Int?, String>?>(null) }
    var profileConfirm by remember { mutableStateOf(false) }
    var confirmAction by remember { mutableStateOf<TerminalProfile?>(null) }
    var manageProfilesDialog by remember { mutableStateOf(false) }
    val uriHandler = LocalUriHandler.current
    var profileDialog by remember { mutableStateOf(false) }
    var name by remember { mutableStateOf("") }
    var profileCommand by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val scroll = rememberScrollState()
    var menuOpen by remember { mutableStateOf(false) }
    var fontSize by remember { mutableFloatStateOf(12f) }
    val context = LocalContext.current
    val clipboard = loroClipboard()
    val preferences = remember { context.getSharedPreferences("terminal", Context.MODE_PRIVATE) }
    var wrap by remember { mutableStateOf(preferences.getBoolean("wrap", false)) }
    var highlight by remember { mutableStateOf(preferences.getBoolean("highlight", true)) }
    var searching by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    var match by remember(selected, query) { mutableIntStateOf(0) }
    var layout by remember { mutableStateOf<TextLayoutResult?>(null) }
    var ctrl by remember(selected) { mutableStateOf(false) }
    var fullScreen by remember { mutableStateOf(false) }
    var showHistory by remember { mutableStateOf(false) }
    var openUrl by remember { mutableStateOf<String?>(null) }
    var restart by remember { mutableStateOf(false) }
    // Where each terminal was cleared: its output before that is not shown again.
    val cleared = remember(workspace) { mutableMapOf<String, Int>() }
    var cursor by remember(workspace, selected) { mutableIntStateOf(0) }
    val theme = terminalTheme(GeminiSurfaceLow, GeminiText, GeminiSurfaceLow.luminance() > 0.5f)

    val currentTheme by rememberUpdatedState(theme)

    // The shell is told how many characters fit in the box, so its lines are made for this screen and are not cut.
    var boxSize by remember { mutableStateOf(androidx.compose.ui.unit.IntSize.Zero) }
    val measurer = androidx.compose.ui.text.rememberTextMeasurer()
    val mono = LoroMono
    val density = androidx.compose.ui.platform.LocalDensity.current
    val charWidthPx = remember(fontSize, mono) {
        measurer.measure("W", androidx.compose.ui.text.TextStyle(fontFamily = mono, fontSize = fontSize.sp)).size.width.coerceAtLeast(1)
    }
    val padPx = with(density) { 20.dp.toPx() }
    val terminalColumns = ((boxSize.width - padPx) / charWidthPx).toInt().coerceIn(20, 500)
    val terminalRows = ((boxSize.height - padPx) / with(density) { (fontSize * 1.4f).sp.toPx() }).toInt().coerceIn(8, 300)
    androidx.compose.runtime.LaunchedEffect(selected, terminalColumns, terminalRows, boxSize != androidx.compose.ui.unit.IntSize.Zero) {
        val id = selected
        if (id != null && boxSize.width > 0) {
            delay(400)  // a pinch to zoom changes it many times: only the last size is sent
            catchingNonCancellation { workspace.terminalResize(id, terminalRows, terminalColumns) }
        }
    }

    fun history(): List<String> =
        preferences.getString("history:${workspace.project}", "").orEmpty().split('\n').filter { it.isNotEmpty() }

    fun remember(command: String) {
        preferences.edit().putString("history:${workspace.project}", commandHistory(history(), command).joinToString("\n")).apply()
    }

    fun action(block: suspend () -> Unit) {
        scope.launch {
            try {
                status = ""
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = e.message.orEmpty()
            }
        }
    }

    LaunchedEffect(workspace) {
        try {
            val inventory = workspace.terminals()
            supported = inventory.supported
            sessions = inventory.sessions
            selected = sessions.firstOrNull()?.id
            if (inventory.supported) profiles = workspace.terminalProfiles().profiles
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            supported = false
            status = e.message.orEmpty()
        }
    }

    // AND84-07: polling only while the app is on screen, and slower after each failure.
    val pollLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current
    LaunchedEffect(workspace, selected) {
        val id = selected ?: return@LaunchedEffect
        cursor = cleared[id] ?: 0
        pollLifecycle.lifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) {
        var failures = 0
        while (true) {
            try {
                val result = workspace.terminalOutput(id, cursor)
                cursor = result.cursor
                if (result.text.isNotEmpty() || result.reset) {
                    val follow = scroll.maxValue - scroll.value < 60
                    if (result.reset) screen.clear()
                    screen.write(result.text)
                    rendered = screen.render(currentTheme)
                    if (follow) scroll.scrollTo(scroll.maxValue)
                }
                failures = 0
                if (!result.running) {
                    status = tr("Process finished (${result.returncode ?: "—"}).")
                    sessions = sessions.map { if (it.id == id) it.copy(running = false) else it }
                    break
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = e.message.orEmpty()
                failures++
            }
            delay(minOf(400L shl minOf(failures, 4), 5_000L))
        }
        }
    }

    LaunchedEffect(theme) { rendered = screen.render(theme) }

    // Which terminals are busy, and a notice when a long command ends.
    LaunchedEffect(workspace, supported) {
        while (supported == true) {
            delay(2000)
            val latest = catchingNonCancellation { workspace.terminals().sessions }.getOrNull() ?: continue
            latest.filter { now -> sessions.any { it.id == now.id && now.finished > it.finished } }.forEach {
                Toast.makeText(context, tr("A command has finished in the terminal") + " «${it.name}»", Toast.LENGTH_LONG).show()
            }
            sessions = latest
        }
    }

    val attach = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) action {
            val path = workspace.uploadForTerminal(context, uri, displayName(context, uri))
            val quoted = "'" + path.replace("'", "'\\''") + "' "
            text = listOf(text.trimEnd(), quoted).filter { it.isNotEmpty() }.joinToString(" ")
        }
    }

    if (supported != true) {
        if (supported == null) LinearProgressIndicator(Modifier.fillMaxWidth(), color = GeminiBlue) else fallback()
        return
    }

    fun send(value: String) {
        val id = selected ?: return
        action { workspace.terminalInput(id, value) }
    }

    val matches = if (searching) findInOutput(rendered.text, query) else emptyList()

    fun showMatch(step: Int) {
        if (matches.isEmpty()) return
        match = (match + step + matches.size) % matches.size
        val shown = layout ?: return
        val line = shown.getLineForOffset(matches[match].coerceAtMost(shown.layoutInput.text.length))
        scope.launch { scroll.animateScrollTo((shown.getLineTop(line) - 80).toInt().coerceAtLeast(0)) }
    }

    fun tool(chosen: TerminalTool) {
        when (chosen) {
            TerminalTool.Search -> { searching = !searching; query = "" }
            TerminalTool.Wrap -> { wrap = !wrap; preferences.edit().putBoolean("wrap", wrap).apply() }
            TerminalTool.Highlight -> { highlight = !highlight; preferences.edit().putBoolean("highlight", highlight).apply() }
            TerminalTool.End -> scope.launch { scroll.animateScrollTo(scroll.maxValue) }
            TerminalTool.History -> showHistory = true
            TerminalTool.Attach -> attach.launch("*/*")
            TerminalTool.Clear -> {
                selected?.let { cleared[it] = cursor }
                screen.clear()
                rendered = AnnotatedString("")
            }
            TerminalTool.Restart -> restart = true
            TerminalTool.FullScreen -> fullScreen = !fullScreen
        }
    }

    fun onLink(link: TerminalLink) {
        if (link.url) openUrl = link.target else {
            fullScreen = false
            onOpenFile(link.target)
        }
    }

    fun key(code: String) {
        when (code) {
            CTRL_KEY -> ctrl = !ctrl
            PASTE_KEY -> clipboard.getText()?.text?.trimEnd('\n')?.replace(Regex("\r?\n"), "\r")
                ?.takeIf { it.isNotEmpty() }?.let(::send)
            else -> send(code)
        }
    }

    val panel: @Composable () -> Unit = {
    Column(
        Modifier.fillMaxSize().padding(if (fullScreen) 10.dp else 0.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        // Sessions as tabs, secondary actions in an overflow menu.
        Row(verticalAlignment = Alignment.CenterVertically) {
            Row(Modifier.weight(1f).horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                sessions.forEach { session ->
                    TerminalTab(
                        label = session.name,
                        running = session.running,
                        busy = session.busy,
                        selected = selected == session.id,
                        onClick = { selected = session.id; status = "" },
                    )
                }
            }
            NamedIconButton(name = tr("New terminal"), onClick = { name = "Console"; create = true }) {
                Icon(Icons.Rounded.Add, contentDescription = tr("New terminal"), tint = GeminiBlue)
            }
            Box {
                NamedIconButton(name = tr("More options"), onClick = { menuOpen = true }) {
                    Icon(Icons.Rounded.MoreVert, contentDescription = tr("More options"), tint = GeminiTextMuted)
                }
                DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }, containerColor = GeminiSurfaceLow) {
                    MenuItem(Icons.Rounded.BookmarkAdd, "Save a command") { menuOpen = false; name = ""; profileCommand = ""; profileConfirm = false; profileDialog = true }
                    if (profiles.any { it.source == "saved" }) {
                        MenuItem(Icons.Rounded.DeleteOutline, "Delete saved commands") { menuOpen = false; manageProfilesDialog = true }
                    }
                    MenuItem(Icons.Rounded.Language, "Web preview") { menuOpen = false; previewing = null to "" }
                    MenuItem(Icons.Rounded.TextIncrease, "Bigger text") { menuOpen = false; fontSize = (fontSize + 1).coerceAtMost(22f) }
                    MenuItem(Icons.Rounded.TextDecrease, "Smaller text") { menuOpen = false; fontSize = (fontSize - 1).coerceAtLeast(9f) }
                    if (rendered.isNotBlank()) {
                        MenuItem(Icons.AutoMirrored.Rounded.Send, "Send output to chat") { menuOpen = false; onSendToChat(rendered.text.trim().takeLast(6000)) }
                    }
                    if (selected != null) {
                        MenuItem(Icons.Rounded.Close, "Close this terminal", danger = true) { menuOpen = false; close = true }
                    }
                }
            }
        }
        if (profiles.isNotEmpty()) {
            val runProfile: (TerminalProfile) -> Unit = { profile ->
                action {
                    val id = selected ?: workspace.startTerminal(profile.name).also {
                        sessions = sessions + it
                        selected = it.id
                    }.id
                    workspace.terminalInput(id, profile.command + "\r")
                }
            }
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                profiles.forEach { profile ->
                    val label = if (profile.confirm) "⚠ ${profile.name}" else "▶ ${profile.name}"
                    KeyChip(label) {
                        if (profile.confirm) confirmAction = profile else runProfile(profile)
                    }
                }
            }
            confirmAction?.let { target ->
                LoroAlertDialog(
                    onDismissRequest = { confirmAction = null },
                    title = { Text("Run “${target.name}”") },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("This command will run in the project folder:", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                            androidx.compose.material3.Text(target.command, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiText)
                        }
                    },
                    dismissButton = { LoroTextButton(onClick = { confirmAction = null }) { Text("Cancel") } },
                    confirmButton = {
                        LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
                            confirmAction = null
                            runProfile(target)
                        }) { Text("Run") }
                    }
                )
            }
        }
        if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        if (selected != null) {
            val active = setOfNotNull(
                TerminalTool.Search.takeIf { searching }, TerminalTool.Wrap.takeIf { wrap },
                TerminalTool.Highlight.takeIf { highlight }, TerminalTool.FullScreen.takeIf { fullScreen },
            )
            TerminalToolbar(active, ::tool)
            if (searching) TerminalSearchBar(query, match, matches.size, { query = it }, ::showMatch)
        }
        Surface(
            modifier = Modifier.weight(1f).fillMaxWidth().onSizeChanged { boxSize = it },
            shape = RoundedCornerShape(16.dp),
            color = theme.background,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
        ) {
            if (selected == null) {
                Column(
                    Modifier.fillMaxSize().padding(24.dp),
                    verticalArrangement = Arrangement.Center,
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Icon(Icons.Rounded.Terminal, null, Modifier.size(36.dp), tint = GeminiTextMuted)
                    Spacer(Modifier.height(8.dp))
                    Text("No terminals open", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                    Text(
                        "Open a console in the project folder to run commands on your computer.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted, textAlign = TextAlign.Center,
                    )
                    Spacer(Modifier.height(12.dp))
                    LoroTextButton(style = LoroButtonStyle.Primary, onClick = { name = "Console"; create = true }) { Text("Open terminal") }
                }
            } else {
                val shown = remember(rendered, theme, highlight, query, match, searching) {
                    val decoration = TerminalDecoration(highlight, if (searching) query else "", match)
                    decorateTerminal(rendered, screen.colouredLines(), theme, decoration, ::onLink)
                }
                val sideways = rememberScrollState()
                SelectionContainer(
                    Modifier.fillMaxSize()
                        .pinchZoomWithoutStealingScroll { zoom -> fontSize = (fontSize * zoom).coerceIn(9f, 22f) }
                        .verticalScroll(scroll)
                        .then(if (wrap) Modifier else Modifier.horizontalScroll(sideways))
                        .padding(10.dp)
                ) {
                    androidx.compose.material3.Text(
                        shown,
                        fontFamily = LoroMono,
                        fontSize = fontSize.sp,
                        lineHeight = (fontSize * 1.4f).sp,
                        color = theme.foreground,
                        softWrap = wrap,
                        onTextLayout = { layout = it },
                    )
                }
            }
        }
        if (selected != null) {
            TerminalKeys(ctrl, ::key)
            val submit = {
                val typed = text
                text = ""
                selected?.let { id -> action { if (workspace.terminalInput(id, typed + "\r")) remember(typed) } }
                Unit
            }
            LoroTextField(
                text, { new ->
                    val control = if (ctrl) typedChar(text, new)?.let(::controlChar) else null
                    if (control == null) text = new else { ctrl = false; send(control) }
                }, Modifier.fillMaxWidth(),
                textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = LoroMono),
                placeholder = { Text("Type a command…") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send, autoCorrectEnabled = false),
                keyboardActions = KeyboardActions(onSend = { submit() }),
                trailingIcon = {
                    NamedIconButton(name = tr("Send"), onClick = submit) {
                        Icon(Icons.AutoMirrored.Rounded.Send, contentDescription = tr("Send"), tint = GeminiBlue)
                    }
                },
                shape = RoundedCornerShape(24.dp),
            )
        }
    }
    }

    if (fullScreen) FullScreenLayer(color = GeminiSurfaceContainer, onDismiss = { fullScreen = false }) { panel() }
    else panel()

    if (showHistory) LoroAlertDialog(
        onDismissRequest = { showHistory = false },
        title = { Text("Recent commands") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                val recent = history().take(12)
                if (recent.isEmpty()) Text("No commands yet.")
                recent.forEach { command ->
                    androidx.compose.material3.Text(
                        command,
                        Modifier.fillMaxWidth().clickable(role = Role.Button) { text = command; showHistory = false }.padding(vertical = 10.dp),
                        fontFamily = LoroMono, style = MaterialTheme.typography.bodySmall, color = GeminiText,
                    )
                }
            }
        },
        confirmButton = { LoroTextButton(onClick = { showHistory = false }) { Text("Close") } },
    )
    openUrl?.let { url ->
        val address = android.net.Uri.parse(url)
        val local = address.host in setOf("localhost", "127.0.0.1", "0.0.0.0", "::1")
        LoroAlertDialog(
            onDismissRequest = { openUrl = null },
            title = { Text("Link") },
            text = { androidx.compose.material3.Text(url, color = GeminiText) },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    openUrl = null
                    // A «localhost» page lives on the computer: the phone reaches it through the preview.
                    action {
                        val rest = address.encodedPath.orEmpty().removePrefix("/") +
                            address.encodedQuery?.let { "?$it" }.orEmpty()
                        if (local) {
                            fullScreen = false
                            previewing = (address.port.takeIf { it > 0 } ?: 80) to rest
                        } else uriHandler.openUri(url)
                    }
                }) { Text(if (local) "Preview" else "Open") }
            },
            dismissButton = {
                LoroTextButton(onClick = { clipboard.setText(AnnotatedString(url)); openUrl = null }) { Text("Copy") }
            },
        )
    }
    if (restart) ConfirmGitDialog(
        "Restart this terminal?", "The session processes will stop.", "Restart", onDismiss = { restart = false },
    ) {
        restart = false
        val current = sessions.firstOrNull { it.id == selected }
        if (current != null) action {
            workspace.closeTerminal(current.id)
            val session = workspace.startTerminal(current.name)
            sessions = sessions.filterNot { it.id == current.id } + session
            selected = session.id
        }
    }

    if (create || profileDialog) LoroAlertDialog(
        onDismissRequest = { create = false; profileDialog = false },
        title = { Text(if (create) "New terminal" else "Save command") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                LoroTextField(name, { name = it }, singleLine = true, label = { Text("Name") })
                if (profileDialog) {
                    LoroTextField(profileCommand, { profileCommand = it }, label = { Text("Project command") })
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                            Text("Ask for confirmation", style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                            Text("Handy for deploys or sensitive commands", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                        }
                        LoroSwitch(checked = profileConfirm, onCheckedChange = { profileConfirm = it }, label = "Ask for confirmation")
                    }
                }
            }
        },
        dismissButton = { LoroTextButton(onClick = { create = false; profileDialog = false }) { Text("Cancel") } },
        confirmButton = {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = name.isNotBlank() && (create || profileCommand.isNotBlank()), onClick = {
                val terminal = create
                val label = name.trim()
                val command = profileCommand.trim()
                val askConfirm = profileConfirm
                create = false
                profileDialog = false
                action {
                    if (terminal) {
                        val session = workspace.startTerminal(label)
                        sessions = sessions + session
                        selected = session.id
                    } else {
                        workspace.saveTerminalProfile(label, command, askConfirm)
                        profiles = workspace.terminalProfiles().profiles
                    }
                }
            }) { Text(if (create) "Open" else "Save") }
        }
    )
    if (manageProfilesDialog) LoroAlertDialog(
        onDismissRequest = { manageProfilesDialog = false },
        title = { Text("Saved commands") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                profiles.filter { it.source == "saved" }.forEach { item ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            androidx.compose.material3.Text(item.name, style = MaterialTheme.typography.labelLarge, color = GeminiText)
                            androidx.compose.material3.Text(item.command, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
                            action {
                                workspace.deleteTerminalProfile(item.name)
                                profiles = workspace.terminalProfiles().profiles
                                if (profiles.none { it.source == "saved" }) manageProfilesDialog = false
                            }
                        }) { Text("Delete") }
                    }
                }
            }
        },
        confirmButton = { LoroTextButton(onClick = { manageProfilesDialog = false }) { Text("Close") } }
    )
    previewing?.let { (port, path) -> WebPreviewScreen(workspace, port, path) { previewing = null } }

    if (close) LoroAlertDialog(
        onDismissRequest = { close = false },
        title = { Text("Close this terminal?") },
        text = { Text("The session processes will stop.") },
        dismissButton = { LoroTextButton(onClick = { close = false }) { Text("Cancel") } },
        confirmButton = { LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
            val id = selected
            close = false
            if (id != null) action {
                workspace.closeTerminal(id)
                sessions = sessions.filterNot { it.id == id }
                selected = sessions.firstOrNull()?.id
            }
        }) { Text("Close") } },
    )
}

@Composable
private fun TerminalTab(label: String, running: Boolean, busy: Boolean, selected: Boolean, onClick: () -> Unit) {
    Surface(
        shape = CircleShape,
        color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            // Pulses while a command is running.
            val pulse = if (busy) rememberInfiniteTransition(label = "busy").animateFloat(
                1f, 0.25f, infiniteRepeatable(tween(700), RepeatMode.Reverse), label = "busy",
            ).value else 1f
            val dot = if (!running) GeminiTextMuted else if (busy) GeminiWarning else GeminiSuccess
            Box(Modifier.size(7.dp).background(dot.copy(alpha = pulse), CircleShape))
            Spacer(Modifier.width(6.dp))
            Text(
                label + if (running) "" else " · " + tr("finished"),
                style = MaterialTheme.typography.labelMedium,
                color = if (selected) GeminiOnPrimaryContainer else GeminiText,
            )
        }
    }
}

@Composable
private fun KeyChip(label: String, onClick: () -> Unit) {
    Surface(
        shape = RoundedCornerShape(10.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable(role = Role.Button, onClick = onClick),
    ) {
        Text(
            label,
            Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
            style = MaterialTheme.typography.labelMedium,
            fontFamily = LoroMono,
            color = GeminiText,
        )
    }
}

@Composable
private fun MenuItem(icon: ImageVector, label: String, danger: Boolean = false, onClick: () -> Unit) {
    DropdownMenuItem(
        text = { Text(label, color = if (danger) GeminiError else GeminiText) },
        leadingIcon = { Icon(icon, null, tint = if (danger) GeminiError else GeminiTextMuted) },
        onClick = onClick,
    )
}
