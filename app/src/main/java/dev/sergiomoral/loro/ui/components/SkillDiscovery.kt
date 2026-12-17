package dev.sergiomoral.loro.ui.components

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.McpDetail
import dev.sergiomoral.loro.data.McpSearchResult
import dev.sergiomoral.loro.data.SkillAnalysis
import dev.sergiomoral.loro.data.SkillCandidate
import dev.sergiomoral.loro.data.SkillDetail
import dev.sergiomoral.loro.data.SkillSearchResult
import dev.sergiomoral.loro.util.catchingNonCancellation
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import kotlinx.coroutines.launch

internal val HEALTH_WARNINGS = mapOf(
    "archived" to "The repository is archived: nobody maintains it.",
    "no_license" to "It has no licence: you may not be allowed to use it.",
    "fork" to "It is a copy of another repository.",
    "stale" to "Not updated for more than a year.",
)
private val SOURCE_NAMES = mapOf("claudeskills" to "claudeskills.info", "github" to "GitHub")

/**
 * C-99, «Discover» tab of Knowledge: search skills made by others, read their card and the analysis of their text, and
 * leave one as a proposal. Nothing is installed here: the owner approves it afterwards in Proposals.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun SkillDiscoveryTab(
    onSearch: suspend (String) -> SkillSearchResult,
    onDetail: suspend (SkillCandidate) -> SkillDetail,
    onInstall: suspend (SkillCandidate, String) -> Unit,
    onMcpSearch: suspend (String) -> McpSearchResult = { McpSearchResult() },
    onMcpDetail: suspend (String) -> McpDetail = { McpDetail() },
    mcpInstaller: McpInstaller? = null,
) {
    var kind by remember { mutableStateOf("skills") }
    if (kind == "mcp") {
        McpDiscoveryTab(kind, { kind = it }, onMcpSearch, onMcpDetail, mcpInstaller)
        return
    }
    var query by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<SkillSearchResult?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var card by remember { mutableStateOf<SkillCandidate?>(null) }
    var detail by remember { mutableStateOf<SkillDetail?>(null) }
    var installScope by remember { mutableStateOf("project") }
    val scope = rememberCoroutineScope()

    BackHandler(enabled = card != null) { card = null; detail = null; error = null }

    val open = card
    if (open != null) {
        SkillCard(
            item = open, detail = detail, error = error, installScope = installScope, onScope = { installScope = it },
            onBack = { card = null; detail = null; error = null },
            onInstall = {
                busy = true
                scope.launch {
                    catchingNonCancellation { onInstall(open, installScope) }.onFailure { error = it.message }
                    busy = false
                }
            },
            busy = busy,
        )
        return
    }

    fun search() {
        if (query.trim().length < 2 || busy) return
        busy = true; error = null; result = null
        scope.launch {
            catchingNonCancellation { onSearch(query.trim()) }
                .onSuccess { result = it }
                .onFailure { error = it.message; result = SkillSearchResult() }
            busy = false
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroSegmented(listOf("skills" to "Skills", "mcp" to "MCP servers"), kind, { kind = it })
        DiscoverNote("Search skills made by others. You read their card first; nothing is installed without your approval.", GeminiBlue)
        LoroTextField(
            query, { query = it }, Modifier.fillMaxWidth(), singleLine = true,
            placeholder = { Text("Search skills…") },
        )
        LoroTextButton(onClick = ::search, style = LoroButtonStyle.Primary) { Text(if (busy) "Loading…" else "Search") }
        error?.let { DiscoverNote(it, GeminiError) }
        result?.let { found ->
            if (found.failed.isNotEmpty()) {
                DiscoverNote(tr("These sources did not answer:") + " " + found.failed.joinToString(", ") { SOURCE_NAMES[it] ?: it }, GeminiWarning)
            }
            if (found.items.isEmpty() && error == null) DiscoverNote("Nothing found.", GeminiBlue)
            found.items.forEach { item ->
                Panel {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        androidx.compose.material3.Text(item.name, style = MaterialTheme.typography.titleSmall, color = GeminiText)
                        Pill(SOURCE_NAMES[item.source] ?: item.source, accent = true)
                        if (item.verified) Pill(tr("Verified"))
                        item.stars?.let { Pill("★ ${compactCount(it.toLong())}") }
                    }
                    if (item.description.isNotBlank()) {
                        androidx.compose.material3.Text(item.description, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    }
                    androidx.compose.material3.Text(item.author.ifBlank { tr("No data") }, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                    LoroTextButton(onClick = {
                        card = item; detail = null; error = null
                        scope.launch {
                            catchingNonCancellation { onDetail(item) }.onSuccess { detail = it }.onFailure { error = it.message }
                        }
                    }) { Text("View card") }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SkillCard(
    item: SkillCandidate, detail: SkillDetail?, error: String?, installScope: String, onScope: (String) -> Unit,
    onBack: () -> Unit, onInstall: () -> Unit, busy: Boolean,
) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        LoroTextButton(onClick = onBack) { Text("Back to results") }
        Panel {
            androidx.compose.material3.Text(item.name, style = MaterialTheme.typography.titleMedium, color = GeminiText)
            androidx.compose.material3.Text(item.description, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            DiscoverNote("It is not yours: an agent will follow what it says. Read it before installing.", GeminiWarning)
            val a = detail?.analysis
            Fact("Source", SOURCE_NAMES[item.source] ?: item.source)
            Fact("Author", item.author)
            Fact("Repository", item.url)
            Fact("License", detail?.facts?.license ?: item.license.orEmpty())
            Fact("Stars", (detail?.facts?.stars ?: item.stars?.toLong())?.let(::compactCount).orEmpty())
            Fact("Forks", detail?.facts?.forks?.let(::compactCount).orEmpty())
            Fact("Open issues", detail?.facts?.openIssues?.toString().orEmpty())
            Fact("Created", detail?.facts?.created.orEmpty())
            Fact("Owner", detail?.facts?.ownerType?.takeIf { it.isNotBlank() }?.let { tr(it) }.orEmpty())
            Fact("Last update", detail?.facts?.updated?.ifBlank { null } ?: item.updated?.take(10).orEmpty())
            Fact("Size", a?.let { "${it.lines} ${tr("lines")} · ${it.bytes / 1024} KB" }.orEmpty())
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
            androidx.compose.material3.Text(tr("Analysis of the text"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
            when {
                detail != null -> AnalysisLines(detail.analysis)
                error != null -> DiscoverNote(error, GeminiError)
                else -> Text("Loading…")
            }
        }
        if (detail != null) {
            Panel {
                androidx.compose.material3.Text("SKILL.md", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                androidx.compose.material3.Text(
                    detail.content.take(6000), style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace), color = GeminiText,
                    modifier = Modifier.fillMaxWidth().background(GeminiSurfaceHigh, RoundedCornerShape(12.dp)).padding(10.dp),
                )
            }
            Panel {
                androidx.compose.material3.Text(tr("Where to install it"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
                LoroSegmented(listOf("project" to "This project", "general" to "All projects"), installScope, onScope)
                androidx.compose.material3.Text(
                    tr("It is saved as a proposal. You approve it in Proposals before any agent can use it."),
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
                error?.let { DiscoverNote(it, GeminiError) }
                LoroTextButton(onClick = onInstall, style = LoroButtonStyle.Primary) { Text(if (busy) "Loading…" else "Propose installation") }
            }
        }
    }
}

@Composable
private fun AnalysisLines(a: SkillAnalysis) {
    val warnings = buildList {
        if (a.injection.isNotEmpty()) add(tr("Phrases that try to change the agent’s rules") + ": " + a.injection.joinToString(" · "))
        if (a.shell) add(tr("Mentions shell commands or installers"))
        if (a.deletes) add(tr("Mentions deleting files or resetting changes"))
        if (a.readsSecrets) add(tr("Mentions environment variables, keys or secret folders"))
        if (a.scripts) add(tr("Mentions scripts; only the SKILL.md is installed, not other files"))
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        warnings.forEach { androidx.compose.material3.Text("⚠ $it", style = MaterialTheme.typography.bodySmall, color = GeminiWarning) }
        androidx.compose.material3.Text(
            if (a.hosts.isEmpty()) tr("No external addresses") else tr("Addresses it mentions") + ": " + a.hosts.joinToString(", "),
            style = MaterialTheme.typography.bodySmall, color = GeminiText,
        )
        if (a.allowedTools.isNotBlank()) {
            androidx.compose.material3.Text(tr("Tools it asks for") + ": " + a.allowedTools, style = MaterialTheme.typography.bodySmall, color = GeminiText)
        }
        if (warnings.isEmpty()) {
            androidx.compose.material3.Text(
                tr("Nothing risky found in the text. This only reads the text; it is not a guarantee."),
                style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
            )
        }
    }
}

@Composable
internal fun Fact(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        androidx.compose.material3.Text(tr(label), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        androidx.compose.material3.Text(
            value.ifBlank { tr("No data") }, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText,
            textAlign = androidx.compose.ui.text.style.TextAlign.End,
        )
    }
}

@Composable
internal fun Panel(content: @Composable () -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) { content() }
    }
}

/** 50 183 -> «50.2K». */
internal fun compactCount(n: Long): String = when {
    n >= 1_000_000 -> String.format(java.util.Locale.US, "%.1fM", n / 1_000_000.0)
    n >= 1_000 -> String.format(java.util.Locale.US, "%.1fK", n / 1_000.0)
    else -> n.toString()
}

@Composable
internal fun Pill(text: String, accent: Boolean = false) {
    Surface(shape = CircleShape, color = if (accent) GeminiBlue.copy(alpha = 0.18f) else GeminiSurfaceHigh) {
        androidx.compose.material3.Text(text, Modifier.padding(horizontal = 8.dp, vertical = 2.dp), style = MaterialTheme.typography.labelSmall, color = GeminiText)
    }
}

@Composable
internal fun DiscoverNote(text: String, accent: Color) {
    androidx.compose.material3.Text(
        tr(text),
        Modifier.fillMaxWidth().background(accent.copy(alpha = 0.12f), RoundedCornerShape(12.dp)).padding(horizontal = 12.dp, vertical = 8.dp),
        style = MaterialTheme.typography.bodySmall,
        color = GeminiText,
    )
}
