package dev.sergiomoral.loro.ui.components

import androidx.activity.compose.BackHandler
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.McpInstalled
import dev.sergiomoral.loro.data.McpDetail
import dev.sergiomoral.loro.data.McpItem
import dev.sergiomoral.loro.data.McpSearchResult
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.launch

/** What the installer of MCP servers needs from the server, as one parameter (C-100). `project` is the folder where «This project» switches on. */
class McpInstaller(
    val project: String,
    val list: suspend () -> List<McpInstalled>,
    val install: suspend (ref: String, packageIndex: Int, remoteIndex: Int?, values: Map<String, String>) -> Unit,
    val enable: suspend (id: String, on: Boolean, everywhere: Boolean) -> List<McpInstalled>,
    val remove: suspend (id: String) -> List<McpInstalled>,
)

private val KIND_NAMES = mapOf("npm" to "npm", "pypi" to "PyPI", "oci" to "Docker", "nuget" to "NuGet", "mcpb" to "MCPB", "remote" to "Remote")

/**
 * C-100, MCP servers inside «Discover»: search the official registry, read a card with what the server would run and which
 * keys it asks for, and install it **switched off**. The owner turns it on for a project or for all of them.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun McpDiscoveryTab(
    kind: String,
    onKind: (String) -> Unit,
    onSearch: suspend (String) -> McpSearchResult,
    onDetail: suspend (String) -> McpDetail,
    installer: McpInstaller? = null,
) {
    var query by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<McpSearchResult?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var card by remember { mutableStateOf<McpItem?>(null) }
    var detail by remember { mutableStateOf<McpDetail?>(null) }
    var installed by remember { mutableStateOf<List<McpInstalled>>(emptyList()) }
    var notice by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(installer) {
        if (installer != null) catchingNonCancellation { installer.list() }.onSuccess { installed = it }
    }

    BackHandler(enabled = card != null) { card = null; detail = null; error = null }
    val open = card
    if (open != null) {
        McpCard(open, detail, error, installer, onBack = { card = null; detail = null; error = null }) {
            card = null; detail = null; error = null
            notice = "Installed, switched off. Turn it on below."
            scope.launch { catchingNonCancellation { installer?.list().orEmpty() }.onSuccess { installed = it } }
        }
        return
    }

    fun search() {
        if (query.trim().length < 2 || busy) return
        busy = true; error = null; result = null
        scope.launch {
            catchingNonCancellation { onSearch(query.trim()) }
                .onSuccess { result = it }
                .onFailure { error = it.message; result = McpSearchResult() }
            busy = false
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroSegmented(listOf("skills" to "Skills", "mcp" to "MCP servers"), kind, onKind)
        DiscoverNote("Search MCP servers of the official registry. A server runs code on your computer: read its card first; nothing is installed without your confirmation.", GeminiBlue)
        notice?.let { DiscoverNote(it, GeminiSuccess) }
        LoroTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true, placeholder = { Text("Search MCP servers…") })
        LoroTextButton(onClick = ::search, style = LoroButtonStyle.Primary) { Text(if (busy) "Loading…" else "Search") }
        error?.let { DiscoverNote(it, GeminiError) }
        result?.let { found ->
            if (found.items.isEmpty() && error == null) DiscoverNote("Nothing found.", GeminiBlue)
            found.items.forEach { item ->
                Panel {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        androidx.compose.material3.Text(item.title.ifBlank { item.name }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
                        item.kinds.forEach { Pill(KIND_NAMES[it] ?: it, accent = true) }
                    }
                    if (item.title.isNotBlank()) {
                        androidx.compose.material3.Text(item.name, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                    }
                    if (item.description.isNotBlank()) {
                        androidx.compose.material3.Text(item.description, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    }
                    LoroTextButton(onClick = {
                        card = item; detail = null; error = null
                        scope.launch {
                            catchingNonCancellation { onDetail(item.ref) }.onSuccess { detail = it }.onFailure { error = it.message }
                        }
                    }) { Text("View card") }
                }
            }
        }
        if (installer != null && installed.isNotEmpty()) {
            androidx.compose.material3.Text(tr("Installed MCP servers"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
            installed.forEach { server ->
                McpInstalledRow(server, installer.project, onToggle = { everywhere ->
                    scope.launch {
                        val on = if (everywhere) !server.all else installer.project !in server.projects
                        catchingNonCancellation { installer.enable(server.id, on, everywhere) }
                            .onSuccess { installed = it }.onFailure { error = it.message }
                    }
                }, onRemove = {
                    scope.launch { catchingNonCancellation { installer.remove(server.id) }.onSuccess { installed = it }.onFailure { error = it.message } }
                })
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun McpInstalledRow(server: McpInstalled, project: String, onToggle: (everywhere: Boolean) -> Unit, onRemove: () -> Unit) {
    Panel {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            androidx.compose.material3.Text(server.title.ifBlank { server.name }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Pill(if (server.kind == "remote") tr("Remote service") else tr("Local"), accent = true)
            if (server.version.isNotBlank()) Pill(server.version)
        }
        androidx.compose.material3.Text(server.name, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        val missing = server.keys.filter { it.required && !it.set }.map { it.name }
        if (missing.isNotEmpty()) {
            McpWarning(tr("Missing keys, so it is not given to any turn:") + " " + missing.joinToString(", "))
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            val onHere = project.isNotBlank() && project in server.projects
            LoroTextButton(onClick = { onToggle(false) }, style = if (onHere) LoroButtonStyle.Primary else LoroButtonStyle.Tonal, enabled = project.isNotBlank()) { Text("This project") }
            LoroTextButton(onClick = { onToggle(true) }, style = if (server.all) LoroButtonStyle.Primary else LoroButtonStyle.Tonal) { Text("All projects") }
            LoroTextButton(onClick = onRemove, style = LoroButtonStyle.Danger) { Text("Remove") }
        }
    }
}

@Composable
private fun McpCard(item: McpItem, detail: McpDetail?, error: String?, installer: McpInstaller?, onBack: () -> Unit, onInstalled: () -> Unit) {
    val clipboard = loroClipboard()
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroTextButton(onClick = onBack) { Text("Back to results") }
        Panel {
            androidx.compose.material3.Text(item.title.ifBlank { item.name }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
            androidx.compose.material3.Text(item.name, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            androidx.compose.material3.Text(item.description, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            val facts = detail?.facts
            Fact("Source", tr("Official MCP registry"))
            Fact("Version", item.version)
            Fact("Repository", detail?.repositoryUrl?.ifBlank { null } ?: item.url)
            Fact("License", facts?.license.orEmpty())
            Fact("Stars", facts?.stars?.let(::compactCount).orEmpty())
            Fact("Forks", facts?.forks?.let(::compactCount).orEmpty())
            Fact("Open issues", facts?.openIssues?.toString().orEmpty())
            Fact("Last update", facts?.updated.orEmpty())
        }
        if (detail != null) {
            Panel {
                androidx.compose.material3.Text(tr("Repository health"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
                val warnings = detail.facts.warnings
                when {
                    warnings == null -> DiscoverNote("GitHub did not give the repository data. Read the analysis below.", GeminiBlue)
                    warnings.isEmpty() -> DiscoverNote("No warnings in the repository data. This is not a guarantee.", GeminiSuccess)
                    else -> warnings.forEach { DiscoverNote(HEALTH_WARNINGS[it] ?: it, GeminiWarning) }
                }
            }
        }
        Panel {
            androidx.compose.material3.Text(tr("What it would do on your computer"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
            when {
                detail != null -> McpAnalysisLines(detail)
                error != null -> DiscoverNote(error, GeminiError)
                else -> Text("Loading…")
            }
        }
        val command = detail?.analysis?.packages?.firstOrNull { it.command.isNotBlank() }?.command
        if (detail != null) {
            if (installer != null) McpInstallForm(item, detail, installer, onInstalled)
            if (command != null) LoroTextButton(onClick = { clipboard.setText(AnnotatedString(command)) }) { Text("Copy command") }
        }
    }
}

@Composable
private fun McpAnalysisLines(detail: McpDetail) {
    val a = detail.analysis
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (a.runsCode) McpWarning("It runs code on your computer with your permissions: it can read your files and use the network.")
        if (a.remote) McpWarning("It is a service on someone else’s computer: what the agent sends to it leaves your machine.")
        if (a.asksSecrets) McpWarning("It asks for keys or tokens: give it only the ones it needs.")
        if (!a.repository) McpWarning("It has no public repository to read the code.")
        a.packages.forEach { pack ->
            androidx.compose.material3.Text(
                "${KIND_NAMES[pack.type] ?: pack.type} · ${pack.identifier} ${pack.version}", style = MaterialTheme.typography.labelLarge, color = GeminiText,
            )
            if (pack.command.isNotBlank()) {
                androidx.compose.material3.Text(
                    pack.command, style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace), color = GeminiText,
                    modifier = Modifier.fillMaxWidth().background(GeminiSurfaceHigh, RoundedCornerShape(12.dp)).padding(10.dp),
                )
            }
            pack.env.forEach { v ->
                val tags = listOfNotNull(if (v.required) tr("required") else null, if (v.secret) tr("secret") else null).joinToString(" · ")
                androidx.compose.material3.Text(
                    listOf(v.name, tags, v.description).filter { it.isNotBlank() }.joinToString(" · "),
                    style = MaterialTheme.typography.bodySmall, color = if (v.secret) GeminiWarning else GeminiTextMuted,
                )
            }
        }
        a.remotes.forEach { r ->
            androidx.compose.material3.Text("${tr("Remote service")} · ${r.type}", style = MaterialTheme.typography.labelLarge, color = GeminiText)
            androidx.compose.material3.Text(r.url, style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace), color = GeminiText)
            if (r.headers.isNotEmpty()) {
                androidx.compose.material3.Text(tr("Headers it sends") + ": " + r.headers.joinToString(", "), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
        }
    }
}

@Composable
private fun McpWarning(text: String) {
    androidx.compose.material3.Text("⚠ " + tr(text), style = MaterialTheme.typography.bodySmall, color = GeminiWarning)
}


/** The ways to run an entry: its packages first, then its remote services (the same order the server counts them in). */
private class McpWay(val label: String, val packageIndex: Int, val remoteIndex: Int?, val keys: List<Triple<String, Boolean, Boolean>>)

@Composable
private fun McpInstallForm(item: McpItem, detail: McpDetail, installer: McpInstaller, onInstalled: () -> Unit) {
    val a = detail.analysis
    val ways = a.packages.mapIndexed { i, p ->
        McpWay("${KIND_NAMES[p.type] ?: p.type} · ${p.identifier}", i, null, p.env.map { Triple(it.name, it.required, it.secret) })
    } + a.remotes.mapIndexed { i, r ->
        McpWay("${tr("Remote service")} · ${r.type}", 0, i, r.headers.map { Triple(it, false, true) })
    }
    if (ways.isEmpty()) return
    var chosen by remember { mutableStateOf(0) }
    var ack by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val values = remember { mutableStateMapOf<String, String>() }
    val scope = rememberCoroutineScope()
    val way = ways[chosen.coerceIn(0, ways.lastIndex)]
    Panel {
        androidx.compose.material3.Text(tr("Install in Loro"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
        androidx.compose.material3.Text(
            tr("It is installed switched off. You turn it on for one project or for all of them, and only then do Claude, Codex and OpenCode get it. A turn that only reads never gets it. Antigravity cannot use it."),
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
        )
        if (ways.size > 1) LoroSegmented(ways.mapIndexed { i, w -> i to w.label }, chosen, { chosen = it; values.clear() })
        way.keys.forEach { (name, required, secret) ->
            LoroTextField(
                values[name].orEmpty(), { values[name] = it }, Modifier.fillMaxWidth(), singleLine = true,
                label = { androidx.compose.material3.Text(name + if (required) " · " + tr("required") else "") },
                visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            LoroCheckbox(ack, { ack = it })
            androidx.compose.material3.Text(
                tr("I understand that this server runs code on my computer with my permissions."),
                style = MaterialTheme.typography.bodySmall, color = GeminiText, modifier = Modifier.weight(1f),
            )
        }
        failure?.let { DiscoverNote(it, GeminiError) }
        LoroTextButton(
            onClick = {
                busy = true; failure = null
                scope.launch {
                    catchingNonCancellation { installer.install(item.ref, way.packageIndex, way.remoteIndex, values.filterValues { it.isNotBlank() }) }
                        .onSuccess { onInstalled() }.onFailure { failure = it.message }
                    busy = false
                }
            },
            style = LoroButtonStyle.Primary, enabled = ack && !busy,
        ) { Text(if (busy) "Loading…" else "Install (switched off)") }
    }
}
