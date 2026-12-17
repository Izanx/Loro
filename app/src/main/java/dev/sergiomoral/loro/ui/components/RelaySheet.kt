package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.draw.clip
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.ui.RelayPhase
import dev.sergiomoral.loro.ui.RelaySheetState
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroMono

private val PROVIDERS = mapOf(
    "agy" to "Google (Antigravity)",
    "codex" to "OpenAI (Codex)",
    "claude" to "Anthropic (Claude Code)",
    "opencode" to "the provider set up in OpenCode",
    "orchestrator" to "the providers of the orchestrator's principal and executor",
)

/**
 * "Continue with another agent". Full-screen layer (not a Dialog: Android 15 edge-to-edge gives
 * dialogs no navigation-bar insets). Phases come from [RelaySheetState].
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RelaySheet(
    state: RelaySheetState,
    engines: List<EngineItem>,
    onConfirmStop: () -> Unit,
    onStart: (target: String, goal: String, packet: String, workdir: String, model: String) -> Unit,
    onClose: () -> Unit,
    onLoadModels: (String) -> Unit = {},
    onContinueInCopy: () -> Unit = {},
) {
    BackHandler(onBack = onClose)
    val name = { id: String ->
        if (id == "orchestrator") "Orchestrator" else engines.firstOrNull { it.id == id }?.name ?: id
    }
    Surface(modifier = Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.SwapHoriz, null, Modifier.size(24.dp), tint = GeminiBlue)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Continue with another agent", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    if (state.sourceEngine.isNotBlank()) {
                        Text("From ${name(state.sourceEngine)}", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    }
                }
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                state.reason?.let { Note(it, GeminiWarning) }
                when (state.phase) {
                    RelayPhase.ConfirmStop -> if (state.stopsOrchestration) {
                        // An orchestration is not stopped without asking, and need not be: the handover can go in a copy (C-32).
                        Text("This will stop the orchestration", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                        Text(
                            "To continue with another agent the orchestration working in this project would stop halfway. The handover can go in a copy instead, without stopping it.",
                            style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted,
                        )
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            LoroTextButton(style = LoroButtonStyle.Primary, onClick = onContinueInCopy) { Text("Continue in a copy") }
                            LoroTextButton(style = LoroButtonStyle.Danger, onClick = onConfirmStop) { Text("Stop and continue") }
                            LoroTextButton(onClick = onClose) { Text("Cancel") }
                        }
                    } else {
                        Text("The agent is still working", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                        Text(
                            "To continue with another agent the running task must stop. What it did so far is kept and included in the handover.",
                            style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted,
                        )
                        LoroTextButton(style = LoroButtonStyle.Danger, onClick = onConfirmStop) { Text("Stop and continue") }
                    }
                    RelayPhase.Loading -> Progress(state.progress.ifBlank { "Preparing the conversation summary…" })
                    RelayPhase.Form -> RelayForm(state, engines, name, onStart, onLoadModels)
                    RelayPhase.Running -> {
                        Progress(state.progress.ifBlank { "Starting…" })
                        Text(
                            "You can close this screen: the handover keeps running on the computer and takes you to the new conversation when done.",
                            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                        )
                        if (state.streamedText.isNotBlank()) {
                            Surface(shape = RoundedCornerShape(14.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
                                Text(state.streamedText.takeLast(1500), Modifier.padding(12.dp), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                            }
                        }
                    }
                    RelayPhase.Failed -> Note(state.error ?: "The handover did not finish.", GeminiError)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RelayForm(
    state: RelaySheetState,
    engines: List<EngineItem>,
    name: (String) -> String,
    onStart: (String, String, String, String, String) -> Unit,
    onLoadModels: (String) -> Unit,
) {
    val preview = state.preview
    val targets = engines.filter { it.available && it.id != state.sourceEngine } +
        (if (state.orchestratorAvailable) listOf(EngineItem("orchestrator", "Orchestrator", true)) else emptyList())
    var target by remember { mutableStateOf(state.targetEngine ?: targets.firstOrNull()?.id.orEmpty()) }
    var workdir by remember { mutableStateOf(state.workdir) }
    var goal by remember { mutableStateOf(preview?.goal.orEmpty()) }
    var packet by remember { mutableStateOf(preview?.packet.orEmpty()) }
    if (targets.isEmpty()) {
        Note("No other engine available. Install or sign in to one in Settings.", GeminiWarning)
        return
    }
    var model by remember(target) { mutableStateOf("") }
    androidx.compose.runtime.LaunchedEffect(target) { onLoadModels(target) }
    Text("Continue with", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    FlowRow(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        targets.forEach { item ->
            val selected = item.id == target
            Surface(
                shape = CircleShape,
                color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { target = item.id },
            ) {
                androidx.compose.material3.Text(
                    text = item.name,
                    style = MaterialTheme.typography.labelLarge,
                    color = if (selected) GeminiOnPrimaryContainer else GeminiText,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                )
            }
        }
    }
    val models = state.models[target].orEmpty()
    if (target != "orchestrator" && models.isNotEmpty()) {
        Text("Model of the new agent", style = MaterialTheme.typography.labelLarge, color = GeminiText)
        androidx.compose.foundation.lazy.LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(listOf(dev.sergiomoral.loro.data.ModelItem("", "Default")) + models, key = { it.id }) { item ->
                val selected = item.id == model
                Surface(
                    shape = CircleShape,
                    color = if (selected) GeminiPrimaryContainer else GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, if (selected) GeminiBlue else GeminiOutlineVariant),
                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { model = item.id },
                ) {
                    androidx.compose.material3.Text(item.name, Modifier.padding(horizontal = 12.dp, vertical = 7.dp), style = MaterialTheme.typography.labelMedium,
                        color = if (selected) GeminiOnPrimaryContainer else GeminiText)
                }
            }
        }
    }
    LoroTextField(workdir, { workdir = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("Working folder") },
        textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = LoroMono))
    LoroTextField(goal, { goal = it.take(4000) }, Modifier.fillMaxWidth(), label = { Text("Goal") }, maxLines = 4)
    Text("What the new agent receives (you can edit it or remove what you do not want to send)",
        style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
    LoroTextField(packet, { packet = it }, Modifier.fillMaxWidth().heightIn(min = 220.dp),
        textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = LoroMono))
    val warnings = preview?.warnings.orEmpty() +
        (preview?.redactedCount?.takeIf { it > 0 }?.let { listOf("$it possible secrets were hidden.") } ?: emptyList())
    warnings.forEach { Note(it, GeminiWarning) }
    Text("The text will be sent to ${PROVIDERS[target] ?: name(target)}. Check it has nothing you do not want to share.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    state.error?.let { Note(it, GeminiError) }
    LoroTextButton(
        style = LoroButtonStyle.Primary,
        enabled = target.isNotBlank() && goal.isNotBlank() && packet.isNotBlank() && workdir.isNotBlank(),
        onClick = { onStart(target, goal.trim(), packet.trim(), workdir.trim(), model) },
    ) { Text("Continue with ${name(target)}") }
}

@Composable
private fun Progress(text: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(color = GeminiBlue, strokeWidth = 2.dp, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(10.dp))
        Text(text, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
    }
}

@Composable
private fun Note(text: String, accent: Color) {
    Text(
        text,
        Modifier.fillMaxWidth().background(accent.copy(alpha = 0.12f), RoundedCornerShape(12.dp)).padding(horizontal = 12.dp, vertical = 8.dp),
        style = MaterialTheme.typography.bodySmall,
        color = GeminiText,
    )
}
