@file:Suppress("MatchingDeclarationName")  // the versions card, its layer and its confirmation, around one host

package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import dev.sergiomoral.loro.ui.rememberPersistentItemBoolean
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Compare
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.OrchestrationVersion
import dev.sergiomoral.loro.data.OrchestrationVersions
import dev.sergiomoral.loro.data.VersionsPreview
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import kotlinx.coroutines.launch
import androidx.compose.material3.Text as RawText

/** 67: what the chat gives the versions cards: engine names and what «Apply this one» and «Discard all» do. */
internal class VersionsCardHost(
    val engineName: (String) -> String = { it },
    /** (message id, version): 1 or more applies that version, 0 discards them all. */
    val onResolve: (String, Int) -> Unit = { _, _ -> },
)

internal val LocalVersionsCardHost = staticCompositionLocalOf { VersionsCardHost() }

/** The status of a set of versions, already translated. */
internal fun versionsStatusText(set: OrchestrationVersions): String = when (set.status) {
    "applied" -> tr("Version ${set.chosen} applied")
    "discarded" -> tr("All discarded")
    else -> tr("Waiting for your choice")
}

/** What the reviewer recommends, already translated; the decision is always the owner's. */
internal fun versionsRecommendationLine(set: OrchestrationVersions, engineName: (String) -> String): String {
    val best = set.items.firstOrNull { it.n == set.recommended && set.recommended > 0 }
    return if (best != null) tr("The reviewer recommends version ${best.n} (${engineName(best.engine)}). You decide.")
    else tr("The reviewer did not recommend any. You decide.")
}

/** «engine · model · executor», without empty parts. */
internal fun versionWho(item: OrchestrationVersion, engineName: (String) -> String): String =
    listOf(engineName(item.engine), ModelNames.current(item.model), item.executorId).filter { it.isNotBlank() }.joinToString(" · ")

/** The cost said before anything runs: [count] engines, each doing the whole task, plus the reviewer. */
internal fun versionsCostText(preview: VersionsPreview, count: Int, engineName: (String) -> String): String {
    val engines = preview.versions.take(count).joinToString(", ") { v ->
        val quota = v.remainingPercent?.let { tr("$it% of quota left") } ?: tr("quota unknown")
        "${engineName(v.engine)} ($quota)"
    }
    return tr("Each version is the whole task done again by another engine, in its own copy: about $count times the cost of doing it once, plus one turn of the reviewer that compares them. Nothing is applied until you choose. Engines: $engines.")
}

/** The versions that can be offered: those in [VersionsPreview.counts] that the engines available reach. */
internal fun versionCounts(preview: VersionsPreview): List<Int> =
    preview.counts.filter { it <= preview.versions.size }.ifEmpty { listOf(preview.versions.size) }

/** 67: «Several versions» in the orchestrator bar, next to «Committee», and its confirmation once [preview] arrives. */
@Composable
internal fun VersionsButton(
    busy: Boolean, preview: VersionsPreview?, engines: List<dev.sergiomoral.loro.data.EngineItem>,
    onAsk: () -> Unit, onConfirm: (Int, String) -> Unit, onDismiss: () -> Unit,
) {
    OrchestratorIconButton(tr("Several versions"), androidx.compose.material.icons.Icons.Rounded.Compare, onClick = { if (!busy) onAsk() })
    if (preview != null) {
        VersionsConfirmDialog(preview, engineName = { id -> engines.firstOrNull { it.id == id }?.name ?: id },
            onConfirm = onConfirm, onDismiss = onDismiss)
    }
}

/** 67: the confirmation of «Several versions»: who makes each one, their quota and the cost, before it runs. */
@Composable
internal fun VersionsConfirmDialog(
    preview: VersionsPreview, engineName: (String) -> String, onConfirm: (Int, String) -> Unit, onDismiss: () -> Unit,
) {
    val counts = versionCounts(preview)
    var count by rememberSaveable { mutableIntStateOf(preview.default.coerceAtMost(counts.max())) }
    var check by rememberSaveable { mutableStateOf("") }
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Several versions") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                RawText(versionsCostText(preview, count, engineName), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                if (counts.size > 1) {
                    Text("How many versions", style = MaterialTheme.typography.labelLarge)
                    LoroSegmented(counts.map { it to it.toString() }, count, { count = it })
                }
                LoroTextField(
                    value = check, onValueChange = { check = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                    label = { Text("Check to run in each copy (optional)") },
                    placeholder = { Text("For example: npm test") },
                )
            }
        },
        confirmButton = { LoroTextButton(style = LoroButtonStyle.Primary, onClick = { onConfirm(count, check) }) { Text("Make the versions") } },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** 67: the card under the answer; «Compare versions» opens them over the whole screen. */
@Composable
internal fun OrchestrationVersionsCard(messageId: String, set: OrchestrationVersions) {
    if (set.items.isEmpty()) return
    val host = LocalVersionsCardHost.current
    var open by rememberPersistentItemBoolean("versions:${set.id}", false)
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (set.waiting) GeminiBlue else GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.Rounded.Compare, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(18.dp))
                Text("${set.items.size} versions", Modifier.weight(1f), style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.SemiBold, color = GeminiText)
                RawText(versionsStatusText(set), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            }
            RawText(versionsRecommendationLine(set, host.engineName), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            if (set.message.isNotBlank()) RawText(set.message, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            LoroTextButton(style = if (set.waiting) LoroButtonStyle.Primary else LoroButtonStyle.Tonal, onClick = { open = true }) {
                Text("Compare versions")
            }
        }
    }
    if (open) VersionsLayer(set, host.engineName, onResolve = { host.onResolve(messageId, it) }, onDismiss = { open = false })
}

/** 67: one version per page, swiped sideways; the recommendation on top and «Discard all» under the pages. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun VersionsLayer(
    set: OrchestrationVersions, engineName: (String) -> String, onResolve: (Int) -> Unit, onDismiss: () -> Unit,
) {
    val pager = rememberPagerState(initialPage = (set.recommended - 1).coerceIn(0, set.items.size - 1)) { set.items.size }
    val scope = rememberCoroutineScope()
    var asking by remember { mutableIntStateOf(-1) }  // the version to confirm; 0 = discard all
    FullScreenLayer(GeminiBg, onDismiss) {
        Column(Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Several versions", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted)
                }
            }
            Recommendation(set, engineName)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                set.items.forEachIndexed { index, item ->
                    val label = tr("Version ${item.n}") + if (item.n == set.recommended) " ★" else ""
                    LoroTextButton(style = if (pager.currentPage == index) LoroButtonStyle.Primary else LoroButtonStyle.Tonal,
                        onClick = { scope.launch { pager.animateScrollToPage(index) } }) { RawText(label) }
                }
            }
            HorizontalPager(state = pager, modifier = Modifier.weight(1f).fillMaxWidth(), pageSpacing = 12.dp) { page ->
                VersionPage(set, set.items[page], engineName, onApply = { asking = it })
            }
            if (set.waiting) LoroTextButton(style = LoroButtonStyle.Danger, onClick = { asking = 0 }) { Text("Discard all") }
        }
    }
    if (asking >= 0) {
        val n = asking
        LoroAlertDialog(
            onDismissRequest = { asking = -1 },
            title = { RawText(if (n > 0) tr("Apply version $n?") else tr("Discard all the versions?")) },
            text = {
                Text(if (n > 0) "Its changes go into the project. The other versions are kept as patches and every copy is removed."
                else "Nothing goes into the project. Every version is kept as a patch and its copy is removed.")
            },
            confirmButton = {
                LoroTextButton(style = if (n > 0) LoroButtonStyle.Primary else LoroButtonStyle.Danger,
                    onClick = { asking = -1; onResolve(n) }) { Text(if (n > 0) "Apply this one" else "Discard all") }
            },
            dismissButton = { LoroTextButton(onClick = { asking = -1 }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Recommendation(set: OrchestrationVersions, engineName: (String) -> String) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.heightIn(max = 180.dp).verticalScroll(rememberScrollState()).padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)) {
            RawText("${tr("Recommendation")} · ${versionsStatusText(set)}", style = MaterialTheme.typography.labelLarge, color = GeminiText)
            if (set.reviewer.engine.isNotBlank()) {
                RawText(tr("Recommendation of the reviewer (${engineName(set.reviewer.engine)}), who only read the versions. You decide."),
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            // The reviewer's own words: never translated.
            RawText(set.recommendation.ifBlank { tr("Nobody could compare the versions. Look at them and choose one.") },
                style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            if (set.message.isNotBlank()) RawText(set.message, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        }
    }
}

/** One version: who made it, its Git summary, check, tokens, report and diff, and «Apply this one». */
@Composable
private fun VersionPage(set: OrchestrationVersions, item: OrchestrationVersion, engineName: (String) -> String, onApply: (Int) -> Unit) {
    var showReport by remember(item.n) { mutableStateOf(false) }
    var showDiff by remember(item.n) { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            RawText(tr("Version ${item.n}"), style = MaterialTheme.typography.titleSmall, color = GeminiText)
            if (item.n == set.recommended) Text("Recommended", style = MaterialTheme.typography.labelSmall, color = GeminiBlue)
            if (set.status == "applied" && item.n == set.chosen) Text("This one was applied", style = MaterialTheme.typography.labelSmall, color = GeminiBlue)
        }
        RawText(versionWho(item, engineName), style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiTextMuted)
        if (item.failed) RawText(tr("The executor failed: ${item.error}"), style = MaterialTheme.typography.bodySmall, color = GeminiError)
        Section("Git summary") {
            if (item.files.isEmpty()) Text("No file changes.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            else {
                RawText(tr("${item.stat.files} file(s) · +${item.stat.added} −${item.stat.removed}"), style = MaterialTheme.typography.bodySmall)
                Code(item.summary)
            }
        }
        Section("Check") {
            when {
                item.check.isNotBlank() -> Code(item.check)
                set.verification.isNotBlank() -> Text("It did not run.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                else -> Text("No check was asked for.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
        }
        Section("Tokens") {
            val tokens = item.usage?.totalTokens ?: 0L
            RawText(if (tokens > 0) "%,d".format(tokens) else "—", style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono)
        }
        LoroTextButton(onClick = { showReport = !showReport }) { Text(if (showReport) "Hide its report" else "Its report") }
        if (showReport) Code(item.report)
        if (item.files.isNotEmpty()) {
            LoroTextButton(onClick = { showDiff = !showDiff }) { Text(if (showDiff) "Hide its diff" else "Its diff") }
            if (showDiff) {
                Code(item.diff)
                if (item.diffClipped) Text("The diff is cut; the whole one is in its copy until you choose.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
        }
        if (item.patch.isNotBlank()) RawText(tr("Patch kept in ${item.patch}"), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        if (set.waiting) {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = item.files.isNotEmpty(), onClick = { onApply(item.n) }) { Text("Apply this one") }
        }
    }
}

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(title, Modifier.semantics { heading() }, style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        content()
    }
}

/** Text of a tool or a diff: monospace, scrolled sideways, never translated. */
@Composable
private fun Code(text: String) {
    Surface(shape = RoundedCornerShape(10.dp), color = GeminiSurfaceContainer, modifier = Modifier.fillMaxWidth()) {
        RawText(text.ifBlank { "—" }, Modifier.horizontalScroll(rememberScrollState()).padding(8.dp),
            style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiText)
    }
}
