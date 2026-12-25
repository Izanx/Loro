package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineUpdateOutcome
import dev.sergiomoral.loro.data.EngineVersion
import dev.sergiomoral.loro.data.UpdatesInfo
import dev.sergiomoral.loro.data.SpeechUpdate
import dev.sergiomoral.loro.data.isNewerVersion
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** "Updates": this app, the server and the agent CLIs installed on it. */
@Composable
fun UpdatesScreen(
    data: UpdatesInfo?,
    message: String?,
    busy: Boolean,
    onRefresh: () -> Unit,
    onSaveRepository: (String) -> Unit,
    onUpdateEngine: (String) -> Unit,
    onUpdateSpeech: (String) -> Unit,
    onAutoUpdate: (Boolean) -> Unit = {},
    updatingEngine: String? = null,
    engineUpdates: Map<String, EngineUpdateOutcome> = emptyMap(),
) {
    val context = LocalContext.current
    val appVersion = remember {
        runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull().orEmpty()
    }
    var pending by remember { mutableStateOf<EngineVersion?>(null) }
    // Lives inside the Ajustes page (its top bar gives the title and the back arrow), not as a layer of its own.
    Column(Modifier.fillMaxSize().imePadding()) {
            message?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = GeminiBlue) }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (data == null) {
                    if (message == null) Text("Checking versions…", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                } else {
                    LoroCard(data, appVersion, onSaveRepository, onAutoUpdate)
                    UpdatesCard("Engines") {
                        data.engines.forEach { engine ->
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                if (engine.id == updatingEngine) {
                                    // It is being installed: say so where the button was, so the screen does not look stuck.
                                    VersionLine(engine.name, tr("Updating to ${engine.latest}… It may take a few minutes."), Modifier.weight(1f), GeminiBlue)
                                    androidx.compose.material3.CircularProgressIndicator(color = GeminiBlue, strokeWidth = 2.dp, modifier = Modifier.size(20.dp))
                                } else {
                                    VersionLine(engine.name, engineDetail(engine), Modifier.weight(1f))
                                    if (engine.updateAvailable && !engine.blocked) {
                                        LoroTextButton(onClick = { pending = engine }, enabled = !busy, style = LoroButtonStyle.Primary) { Text("Update") }
                                    }
                                }
                            }
                            engineUpdates[engine.id]?.let { EngineOutcome(it, engine.installed) }
                            HelpBox("How to install it", engine.help)
                        }
                    }
                }
                data?.takeIf { it.speech.isNotEmpty() }?.let { info ->
                    UpdatesCard("Speech and dictation models") {
                        info.speech.forEach { model ->
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                VersionLine(model.name, speechDetail(model), Modifier.weight(1f))
                                if (info.speechAvailable && !model.installed && !model.downloading) {
                                    LoroTextButton(onClick = { onUpdateSpeech(model.id) }, enabled = !busy, style = LoroButtonStyle.Primary) {
                                        Text(if (model.outdated) "Update" else "Download")
                                    }
                                }
                            }
                        }
                    }
                }
                LoroTextButton(onClick = onRefresh, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Check again") }
            }
        }
    pending?.let { engine ->
        LoroAlertDialog(
            onDismissRequest = { pending = null },
            title = { Text("Update ${engine.name}") },
            text = { Text("Version ${engine.latest} will be installed on the server computer. You cannot start tasks meanwhile.") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = { pending = null; onUpdateEngine(engine.id) }) { Text("Update") }
            },
            dismissButton = { LoroTextButton(onClick = { pending = null }) { Text("Cancel") } },
        )
    }
}

private fun speechDetail(model: SpeechUpdate): String {
    val mb = model.size / 1_000_000
    val state = when {
        model.downloading -> tr("Downloading… ${(model.received * 100 / model.size.coerceAtLeast(1)).coerceAtMost(99)} %")
        model.installed -> tr("Downloaded · $mb MB")
        model.outdated -> tr("A new version is ready: update to get it")
        else -> tr("Not downloaded · $mb MB")
    }
    val failed = if (!model.downloading && model.error.isNotBlank()) tr("The download failed: ${model.error}") else ""
    val newer = if (model.newer.isNotBlank()) tr("A newer version is published (${model.newer}); it will be offered in a Loro update") else ""
    return listOf(state, failed, newer).filter { it.isNotBlank() }.joinToString(" · ")
}

private fun engineDetail(engine: EngineVersion): String {
    if (!engine.available) return tr("Not installed")
    val latest = if (engine.latest.isBlank()) "" else tr(" · latest ${engine.latest}")
    val state = when {
        engine.blocked -> tr(" · blocked: Loro has not tested that major version yet")
        engine.updateAvailable -> tr(" · update available")
        engine.latest.isNotBlank() -> tr(" · up to date")
        else -> ""
    }
    return tr("Installed ${engine.installed.ifBlank { "?" }}") + latest + state
}

@Composable
private fun LoroCard(data: UpdatesInfo, appVersion: String, onSaveRepository: (String) -> Unit, onAutoUpdate: (Boolean) -> Unit) {
    var repository by remember(data.repository) { mutableStateOf(data.repository) }
    val published = data.app.latest
    val appState = when {
        published.isBlank() -> "Installed $appVersion · no published version"
        isNewerVersion(published, appVersion) -> "Installed $appVersion · a new one: $published"
        else -> "Installed $appVersion · up to date"
    }
    val server = data.server
    val serverState = when {
        server.latest.isBlank() -> tr("Installed ${server.version}")
        server.updateAvailable -> "Installed ${server.version} · a new one: ${server.latest}"
        else -> "Installed ${server.version} · up to date"
    }
    UpdatesCard("Loro") {
        VersionLine("Android app", appState)
        VersionLine("${tr("Server")} (${if (server.platform == "Darwin") "macOS" else server.platform})", serverState)
        // Only a server that can install itself offers it; off, it just tells you when a new version is out.
        if (server.canSelfUpdate) {
            SwitchRow(
                title = "Update by itself when the server is idle",
                subtitle = "Off by default. It downloads and installs the new version from the project repository and restarts the server.",
                checked = server.autoUpdate,
                onCheckedChange = onAutoUpdate,
            )
        }
        Text("To find new versions, the server reads the tags of the project's git repository.",
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        if (data.repositoryError.isNotBlank()) {
            Text(data.repositoryError, style = MaterialTheme.typography.bodySmall, color = GeminiWarning)
        }
        HelpBox("How to fix it", data.repositoryHelp, startOpen = true)
        LoroTextField(
            value = repository,
            onValueChange = { repository = it },
            label = { Text("Project repository") },
            placeholder = { Text("https://…/Loro.git") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        if (repository.trim() != data.repository) {
            LoroTextButton(onClick = { onSaveRepository(repository.trim()) }) { Text("Save") }
        }
    }
}

@Composable
private fun VersionLine(title: String, detail: String, modifier: Modifier = Modifier, detailColor: androidx.compose.ui.graphics.Color = GeminiTextMuted) {
    Column(modifier) {
        Text(title, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
        Text(detail, style = MaterialTheme.typography.bodySmall, color = detailColor)
    }
}

/** Under the engine: how its update went, with what the CLI printed behind «Details» (open when it failed). */
@Composable
private fun EngineOutcome(outcome: EngineUpdateOutcome, installed: String) {
    var open by remember(outcome) { mutableStateOf(!outcome.ok) }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(if (outcome.ok) tr("Updated to $installed.") else tr("The update failed."),
            style = MaterialTheme.typography.bodySmall, color = if (outcome.ok) GeminiBlue else GeminiWarning)
        if (outcome.output.isNotBlank()) {
            LoroTextButton(onClick = { open = !open }) { Text(if (open) "Hide details" else "Details") }
            if (open) {
                androidx.compose.material3.Text(outcome.output, color = GeminiTextMuted,
                    style = MaterialTheme.typography.bodySmall.copy(fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace))
            }
        }
    }
}

@Composable
private fun UpdatesCard(title: String, content: @Composable ColumnScope.() -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = GeminiText)
            content()
        }
    }
}
