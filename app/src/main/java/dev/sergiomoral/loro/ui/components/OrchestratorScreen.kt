package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import dev.sergiomoral.loro.ui.theme.LoroMono
import dev.sergiomoral.loro.ui.rememberPersistentItemBoolean
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.Role

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.draw.clip
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Insights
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
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.EngineUsage
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.data.OrchestratorExecutor
import dev.sergiomoral.loro.data.OrchestratorModelPreset
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.OrchestratorNamedProfile
import dev.sergiomoral.loro.data.OrchestratorSimpleSettings
import dev.sergiomoral.loro.ui.OrchestratorSimpleSetup
import dev.sergiomoral.loro.ui.OrchestratorUiState
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** Orchestrator settings; the orchestrator itself lives in the chat. CAP-29: one simple screen, «Advanced» folded. */
@Composable
fun OrchestratorConfigScreen(
    state: OrchestratorUiState,
    engines: List<EngineItem>,
    usage: List<EngineUsage>,
    workdir: String,
    onClose: () -> Unit,
    onSave: (OrchestratorProfile) -> Unit,
    onApplyAptitude: (executorId: String, area: String, value: Int) -> Unit = { _, _, _ -> },
    onDismissAptitude: (executorId: String, area: String) -> Unit = { _, _ -> },
    onDecideCapability: (sug: dev.sergiomoral.loro.data.CapabilitySuggestion, apply: Boolean) -> Unit = { _, _ -> },
    onCreateProfile: (name: String, profile: OrchestratorProfile) -> Unit = { _, _ -> },
    onRenameProfile: (id: String, name: String) -> Unit = { _, _ -> },
    onActivateProfile: (id: String) -> Unit = {},
    onDeleteProfile: (id: String) -> Unit = {},
    onRestoreVersion: (id: String) -> Unit = {},
    onAckExternalChange: () -> Unit = {},
    onAcceptProposal: (id: String) -> Unit = {},
    onDismissProposal: (id: String) -> Unit = {},
    /** ORQ-VISTA: opens the «Worktree» view of the open orchestration; null when none is open. */
    onOpenLive: (() -> Unit)? = null,
    /** ORQ-VISTA-2: what waits for the owner there (and the orchestrator's suggestions), on its button. */
    liveBadge: Int = 0,
) {
    val available = state.settings?.availableEngines.orEmpty()
    val existing = state.settings?.profile
    val simple = state.settings?.simple ?: OrchestratorSimpleSettings()
    var draft by remember(existing) { mutableStateOf(OrchestratorSimpleSetup.initialDraft(existing, available)) }
    var selectedWorker by remember(existing) { mutableStateOf(draft.executors.firstOrNull()?.id.orEmpty()) }
    var validationError by remember(existing) { mutableStateOf("") }
    var profileDialog by remember { mutableStateOf<String?>(null) }
    var dialogName by remember { mutableStateOf("") }
    val namedProfiles = state.settings?.profiles.orEmpty()
    val activeProfileId = state.settings?.activeProfileId.orEmpty()
    /** The profile as edited on screen, or null (and a message) when the principal is missing. */
    fun currentProfile(name: String = draft.name.trim().ifBlank { "Default" }): OrchestratorProfile? {
        if (draft.principal.engine.isBlank()) {
            validationError = "Choose the principal agent."
            return null
        }
        validationError = ""
        return OrchestratorSimpleSetup.forSave(draft, name)
    }
    BackHandler(onBack = onClose)
    profileDialog?.let { kind ->
        val title = when (kind) { "new" -> "New profile"; "dup" -> "Duplicate profile"; "rename" -> "Rename profile"; else -> "Delete profile" }
        LoroAlertDialog(
            onDismissRequest = { profileDialog = null },
            title = { Text(title) },
            text = {
                if (kind == "delete") Text("“${draft.name}” will be deleted. Conversations already started do not change.")
                else LoroTextField(dialogName, { dialogName = it }, placeholder = { Text("Profile name") }, modifier = Modifier.fillMaxWidth())
            },
            dismissButton = { LoroTextButton(onClick = { profileDialog = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(
                    onClick = {
                        val name = dialogName.trim()
                        when (kind) {
                            "delete" -> onDeleteProfile(activeProfileId)
                            "rename" -> if (name.isNotEmpty()) onRenameProfile(activeProfileId, name)
                            else -> if (name.isNotEmpty()) currentProfile(name)?.let { onCreateProfile(name, it) }
                        }
                        profileDialog = null
                    },
                    style = if (kind == "delete") LoroButtonStyle.Danger else LoroButtonStyle.Primary,
                ) { Text(if (kind == "delete") "Delete" else "OK") }
            },
        )
    }
    Surface(Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Set up orchestrator", Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                onOpenLive?.let { open ->
                    LoroTextButton(onClick = open, autoIcon = false) {
                        Icon(Icons.Rounded.Insights, contentDescription = null, modifier = Modifier.size(16.dp))
                        Text("Worktree", Modifier.padding(start = 6.dp), maxLines = 1)
                        LiveCountBadge(liveBadge, Modifier.padding(start = 6.dp))
                    }
                }
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("The principal answers; each executor gets specific tasks. Empty models use the default.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                state.settings?.externalChange?.let { change ->
                    ExternalChangeCard(change, state.settings.versions.firstOrNull()?.id, onAckExternalChange, onRestoreVersion)
                }
                state.settings?.pendingProposals.orEmpty().takeIf { it.isNotEmpty() }?.let { proposals ->
                    ProposalCards(proposals, onAcceptProposal, onDismissProposal)
                }
                Text("Profile", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                if (namedProfiles.isNotEmpty()) ProfileChips(namedProfiles, activeProfileId, onActivateProfile)
                Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    LoroTextButton(onClick = { dialogName = tr("New profile"); profileDialog = "new" }) { Text("New") }
                    if (namedProfiles.isNotEmpty()) {
                        LoroTextButton(onClick = { dialogName = "${draft.name.trim()} (copia)"; profileDialog = "dup" }) { Text("Duplicate") }
                        if (namedProfiles.size > 1) LoroTextButton(onClick = { profileDialog = "delete" }, style = LoroButtonStyle.Danger) { Text("Delete") }
                    }
                }
                LoroTextField(draft.name, { draft = draft.copy(name = it.take(60)) }, placeholder = { Text("Profile name") }, modifier = Modifier.fillMaxWidth())
                TemplateChoices(simple.templates) { template ->
                    draft = OrchestratorSimpleSetup.fromTemplate(template, simple, draft.name)
                    selectedWorker = draft.executors.firstOrNull()?.id.orEmpty()
                }
                Text("Principal", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                ParticipantQuotaLine(state.settings?.participantQuotas?.principal)  // CAP-28
                EngineChoices(available, engines, draft.principal.engine) { draft = draft.copy(principal = draft.principal.copy(engine = it, model = "", effort = "")) }
                ModelChoices(state.modelCatalog[draft.principal.engine].orEmpty(), draft.principal.model) {
                    draft = draft.copy(principal = draft.principal.copy(model = it, effort = if ('@' in it) "" else draft.principal.effort))
                }
                LoroTextField(draft.principal.model, { draft = draft.copy(principal = draft.principal.copy(model = it.trim())) },
                    placeholder = { Text("Default model") }, modifier = Modifier.fillMaxWidth())
                Text("Effort", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                EffortChoices(draft.principal.effort) { draft = draft.copy(principal = draft.principal.copy(effort = it)) }
                TeamSection(state, engines, workdir, draft, existing, selectedWorker, { selectedWorker = it }, { draft = it },
                    onApplyAptitude, onDismissAptitude, onDecideCapability)
                HowItWorksSection(draft, simple) { draft = it }
                OrchestratorAdvancedSection(draft, state.settings, engines, usage, { draft = it }, onRestoreVersion)
            }
            (state.error?.takeIf { it.isNotBlank() } ?: validationError.takeIf { it.isNotBlank() })?.let { error ->
                Text(error, Modifier.fillMaxWidth().padding(top = 8.dp), style = MaterialTheme.typography.bodySmall, color = GeminiError)
            }
            Row(Modifier.fillMaxWidth().padding(top = 10.dp), horizontalArrangement = Arrangement.End) {
                LoroTextButton(onClick = onClose) { Text("Cancel") }
                Spacer(Modifier.width(8.dp))
                LoroTextButton(onClick = { currentProfile()?.let(onSave) }, style = LoroButtonStyle.Primary) { Text("Save") }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ExternalChangeCard(
    change: dev.sergiomoral.loro.data.OrchestratorExternalChange, previousVersion: String?,
    onAck: () -> Unit, onRestoreVersion: (String) -> Unit,
) {
    var showDiff by rememberPersistentItemBoolean("external_change:${change.previousTimestamp}", false)
    Surface(shape = RoundedCornerShape(14.dp), color = GeminiError.copy(alpha = 0.12f), border = BorderStroke(1.dp, GeminiError.copy(alpha = 0.4f))) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("The profile was changed outside Loro", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            if (change.previousTimestamp.isNotBlank()) {
                Text("Last Loro save: ${shortTime(change.previousTimestamp)}", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            if (change.diff.isNotBlank()) {
                LoroTextButton(onClick = { showDiff = !showDiff }) { Text(if (showDiff) "Hide difference" else "View difference") }
                if (showDiff) Text(change.diff, Modifier.horizontalScroll(rememberScrollState()),
                    style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiTextMuted)
            }
            // CAP-29: with large text the second button drops to its own line instead of leaving the card.
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                LoroTextButton(onClick = onAck) { Text("Keep current file") }
                previousVersion?.let { id -> LoroTextButton(onClick = { onRestoreVersion(id) }) { Text("Back to the previous copy") } }
            }
        }
    }
}

@Composable
private fun ProposalCards(
    proposals: List<dev.sergiomoral.loro.data.OrchestratorProposal>, onAccept: (String) -> Unit, onDismiss: (String) -> Unit,
) {
    Text("Pending profile proposals", style = MaterialTheme.typography.titleSmall, color = GeminiText)
    proposals.forEach { proposal ->
        Surface(shape = RoundedCornerShape(14.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                androidx.compose.material3.Text(proposal.name, style = MaterialTheme.typography.titleSmall, color = GeminiText)
                Text(proposal.source, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                if (proposal.summary.isNotBlank()) Text(proposal.summary, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    LoroTextButton(onClick = { onAccept(proposal.id) }, style = LoroButtonStyle.Primary) { Text("Save as new profile") }
                    LoroTextButton(onClick = { onDismiss(proposal.id) }) { Text("Discard") }
                }
            }
        }
    }
}

@Composable
private fun ProfileChips(profiles: List<OrchestratorNamedProfile>, activeId: String, onActivate: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        profiles.forEach { item ->
            Surface(shape = CircleShape, color = if (item.id == activeId) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { if (item.id != activeId) onActivate(item.id) }) {
                androidx.compose.material3.Text(item.name.ifBlank { item.id }, Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                    style = MaterialTheme.typography.labelMedium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    color = if (item.id == activeId) GeminiOnPrimaryContainer else GeminiText)
            }
        }
    }
}

/** The team: one chip per executor (the first is the default one) and the chosen one's settings. */
@Composable
private fun TeamSection(
    state: OrchestratorUiState,
    engines: List<EngineItem>,
    workdir: String,
    draft: OrchestratorProfile,
    existing: OrchestratorProfile?,
    selectedWorker: String,
    onSelect: (String) -> Unit,
    onChange: (OrchestratorProfile) -> Unit,
    onApplyAptitude: (executorId: String, area: String, value: Int) -> Unit,
    onDismissAptitude: (executorId: String, area: String) -> Unit,
    onDecideCapability: (sug: dev.sergiomoral.loro.data.CapabilitySuggestion, apply: Boolean) -> Unit,
) {
    val available = state.settings?.availableEngines.orEmpty()
    val simple = state.settings?.simple ?: OrchestratorSimpleSettings()
    val team = draft.executors
    fun changeWorker(id: String, edit: (OrchestratorExecutor) -> OrchestratorExecutor) =
        onChange(draft.copy(executors = team.map { if (it.id == id) edit(it) else it }))
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text("Team", Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, color = GeminiText)
        if (team.size < 6 && available.isNotEmpty()) LoroTextButton(onClick = {
            val worker = OrchestratorSimpleSetup.newExecutor(team, available.first(), simple)
            onChange(draft.copy(executors = team + worker))
            onSelect(worker.id)
        }) { Text("Add executor") }
    }
    if (state.advice.suggestions.isNotEmpty()) Text(
        "Adjustment suggestions based on how tasks went: ${state.advice.suggestions.size}.",
        style = MaterialTheme.typography.bodySmall, color = dev.sergiomoral.loro.ui.theme.GeminiWarning)
    if (team.isEmpty()) Text("No executors: the principal does all the work.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    team.forEachIndexed { index, worker ->
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Surface(shape = CircleShape, color = if (selectedWorker == worker.id) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant), modifier = Modifier.weight(1f).clip(CircleShape).clickable(role = Role.Button) { onSelect(worker.id) }) {
                val engine = engines.firstOrNull { it.id == worker.engine }?.name ?: worker.engine
                Text(if (index == 0) "$engine · ${tr("Default")}" else engine,
                    Modifier.padding(horizontal = 12.dp, vertical = 9.dp), style = MaterialTheme.typography.labelMedium,
                    color = if (selectedWorker == worker.id) GeminiOnPrimaryContainer else GeminiText,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Spacer(Modifier.width(6.dp))
            LoroTextButton(onClick = {
                val remaining = OrchestratorSimpleSetup.defaultFirst(team.filterNot { it.id == worker.id }.mapIndexed { i, item -> item.copy(default = i == 0) })
                onChange(draft.copy(executors = remaining))
                if (selectedWorker == worker.id) onSelect(remaining.firstOrNull()?.id.orEmpty())
            }) { Text("Remove") }
        }
    }
    val worker = team.firstOrNull { it.id == selectedWorker } ?: return
    SelectedWorker(state, engines, workdir, worker, team, existing, onSelect, ::changeWorker,
        onApplyAptitude, onDismissAptitude, onDecideCapability)
}

/** The chosen executor: its state, quota, history, suggestions and settings. */
@Composable
private fun SelectedWorker(
    state: OrchestratorUiState,
    engines: List<EngineItem>,
    workdir: String,
    worker: OrchestratorExecutor,
    team: List<OrchestratorExecutor>,
    existing: OrchestratorProfile?,
    onSelect: (String) -> Unit,
    changeWorker: (String, (OrchestratorExecutor) -> OrchestratorExecutor) -> Unit,
    onApplyAptitude: (executorId: String, area: String, value: Int) -> Unit,
    onDismissAptitude: (executorId: String, area: String) -> Unit,
    onDecideCapability: (sug: dev.sergiomoral.loro.data.CapabilitySuggestion, apply: Boolean) -> Unit,
) {
    val available = state.settings?.availableEngines.orEmpty()
    val simple = state.settings?.simple ?: OrchestratorSimpleSettings()
    val status = state.settings?.preflight?.get(worker.id)
        ?.takeIf { existing?.executors?.firstOrNull { old -> old.id == worker.id }?.engine == worker.engine }
    Text(when {
        status == null -> "Status not checked"
        !status.available -> "Engine unavailable"
        !status.recentFailure.isNullOrBlank() -> status.recentFailure.orEmpty()
        else -> "Engine available"  // the quota is the bar below, per model (CAP-28)
    }, style = MaterialTheme.typography.bodySmall,
        color = if (status?.available == false || !status?.recentFailure.isNullOrBlank()) GeminiError else GeminiTextMuted)
    ParticipantQuotaLine(state.settings?.participantQuotas?.executors?.get(worker.id))  // CAP-28
    state.advice.performance[worker.id]?.takeIf { it.rated > 0 }?.let { perf ->
        // Worded by the server in the phone's language (task 70).
        androidx.compose.material3.Text(perf.summary.ifBlank { "${perf.goodPercent ?: 0} %" },
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
    state.advice.suggestions.filter { it.executorId == worker.id && it.model == worker.model }.forEach { sug ->
        AptitudeSuggestionCard(sug, onApply = {
            changeWorker(worker.id) { it.copy(aptitudes = it.aptitudes + (sug.area to sug.proposed)) }
            onApplyAptitude(sug.executorId, sug.area, sug.proposed)
        }, onDismiss = { onDismissAptitude(sug.executorId, sug.area) })
    }
    state.advice.capabilities.filter { it.executorId == worker.id && it.model == worker.model }.forEach { sug ->
        CapabilitySuggestionCard(sug, onApply = {
            val yes = dev.sergiomoral.loro.data.OrchestratorCapabilitySetting("yes", "passed Loro's test")
            changeWorker(worker.id) {
                if (sug.capability == "build_and_test" && sug.project.isNotBlank()) {
                    it.copy(projectCapabilities = it.projectCapabilities +
                        (sug.project to (it.projectCapabilities[sug.project].orEmpty() + (sug.capability to yes))))
                } else it.copy(capabilities = it.capabilities + (sug.capability to yes))
            }
            onDecideCapability(sug, true)
        }, onDismiss = { onDecideCapability(sug, false) })
    }
    WorkerEditor(worker, available, engines, state.modelCatalog[worker.engine].orEmpty(), state.settings?.modelPresets.orEmpty(), simple) { edited ->
        // A not yet saved executor takes the new engine's name (a saved one keeps its id: history).
        val renamed = if (edited.engine != worker.engine && existing?.executors?.none { it.id == worker.id } != false) {
            val n = generateSequence(1) { it + 1 }.first { c -> team.none { it.id != worker.id && it.id == "${edited.engine}-$c" } }
            edited.copy(id = "${edited.engine}-$n")
        } else edited
        changeWorker(worker.id) { renamed }
        onSelect(renamed.id)
    }
    WorkerAdvanced(worker, state.settings?.areas.orEmpty(), state.settings?.capabilities.orEmpty(), simple, workdir) { edited ->
        changeWorker(worker.id) { edited }
    }
}

private fun shortTime(iso: String): String = iso.take(16).replace('T', ' ')

private fun applyModelPreset(
    worker: OrchestratorExecutor,
    presets: Map<String, OrchestratorModelPreset>,
    simple: OrchestratorSimpleSettings,
): OrchestratorExecutor {
    val preset = presets["${worker.engine}:${worker.model}"]
    return if (preset != null) {
        worker.copy(
            cost = preset.cost,
            aptitudes = preset.aptitudes,
            capabilities = preset.capabilities,
            notes = preset.notes,
            minRemainingPercent = preset.minRemainingPercent,
        )
    } else {
        worker.copy(
            cost = simple.roleCosts[worker.role] ?: "normal",
            // CAP-29: with no past results for this model, the role's starting skills.
            aptitudes = simple.roleAptitudes[worker.role].orEmpty(),
            capabilities = emptyMap(),
            notes = "",
            minRemainingPercent = null,
        )
    }
}

/** What an executor shows at first sight: engine, model, effort, role and whether it changes files (CAP-29). */
@Composable
private fun WorkerEditor(
    worker: OrchestratorExecutor,
    available: List<String>,
    engines: List<EngineItem>,
    models: List<ModelItem>,
    modelPresets: Map<String, OrchestratorModelPreset>,
    simple: OrchestratorSimpleSettings,
    onChange: (OrchestratorExecutor) -> Unit,
) {
    Column(Modifier.fillMaxWidth().padding(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Engine", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        EngineChoices((available + worker.engine).distinct(), engines, worker.engine) { engine ->
            if (engine != worker.engine) onChange(applyModelPreset(
                worker.copy(engine = engine, model = "", effort = "", projectCapabilities = emptyMap(), tags = emptyList()),
                modelPresets, simple,
            ))
        }
        ModelChoices(models, worker.model) {
            val updated = worker.copy(model = it, effort = if ('@' in it) "" else worker.effort)
            onChange(if (it != worker.model) applyModelPreset(updated, modelPresets, simple) else updated)
        }
        LoroTextField(worker.model, {
            val updated = worker.copy(model = it)
            onChange(if (it != worker.model) applyModelPreset(updated, modelPresets, simple) else updated)
        }, placeholder = { Text("Default model") }, modifier = Modifier.fillMaxWidth())
        Text("Effort", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        EffortChoices(worker.effort) { onChange(worker.copy(effort = it)) }
        Text("Role", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        LoroSegmented(ROLE_CHOICES, worker.role, { onChange(OrchestratorSimpleSetup.withRole(worker, it, simple)) })
        if (worker.role.isBlank()) Text("Skills set by hand. Choose a role to start from its table; the task ratings adjust it.",
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        Text("Files", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        LoroSegmented(listOf("auto" to "Changes files", "plan" to "Only reads"), worker.mode, { onChange(worker.copy(mode = it)) })
    }
}

private val RATING_LABEL = mapOf("bien" to "good", "regular" to "fair", "mal" to "poor")
private val SOURCE_LABEL = mapOf("usuario" to "you", "principal" to "the principal", "fallo" to "failed", "arreglo" to "needed a fix")

@Composable
private fun AptitudeSuggestionCard(
    sug: dev.sergiomoral.loro.data.AptitudeSuggestion,
    onApply: () -> Unit,
    onDismiss: () -> Unit,
) {
    var showRecent by rememberPersistentItemBoolean("aptitude:${sug.executorId}:${sug.area}", false)
    Surface(shape = RoundedCornerShape(14.dp), color = dev.sergiomoral.loro.ui.theme.GeminiWarning.copy(alpha = 0.12f)) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("${sug.area} ${sug.current} → ${sug.proposed} suggested — ${(sug.success * 100).toInt()} % success in ${sug.rated} rated tasks",
                style = MaterialTheme.typography.bodySmall, color = GeminiText)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                LoroTextButton(onClick = onApply, style = LoroButtonStyle.Primary) { Text("Apply") }
                LoroTextButton(onClick = onDismiss) { Text("Ignore") }
                LoroTextButton(onClick = { showRecent = !showRecent }) { Text(if (showRecent) "Hide" else "View tasks") }
            }
            if (showRecent) sug.recent.forEach { o ->
                Text("${tr(RATING_LABEL[o.rating] ?: o.rating)} (${tr(SOURCE_LABEL[o.source] ?: o.source)}, ${tr("difficulty")} ${o.difficulty})" +
                    (if (o.reason.isNotBlank()) " — ${o.reason}" else ""), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
        }
    }
}

@Composable
private fun CapabilitySuggestionCard(
    sug: dev.sergiomoral.loro.data.CapabilitySuggestion,
    onApply: () -> Unit,
    onDismiss: () -> Unit,
) {
    Surface(shape = RoundedCornerShape(14.dp), color = dev.sergiomoral.loro.ui.theme.GeminiWarning.copy(alpha = 0.12f)) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("«${sug.label}» passed Loro's test. Mark it «Yes»?" +
                if (sug.capability == "build_and_test") " Only in this project." else "",
                style = MaterialTheme.typography.bodySmall, color = GeminiText)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                LoroTextButton(onClick = onApply, style = LoroButtonStyle.Primary) { Text("Mark «Yes»") }
                LoroTextButton(onClick = onDismiss) { Text("Ignore") }
            }
        }
    }
}

@Composable
private fun EngineChoices(ids: List<String>, engines: List<EngineItem>, selected: String, onSelect: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        ids.forEach { id ->
            Surface(shape = CircleShape, color = if (selected == id) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant), modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onSelect(id) }) {
                Text(if (id.isEmpty()) "No delegation" else engines.firstOrNull { it.id == id }?.name ?: id,
                    Modifier.padding(horizontal = 12.dp, vertical = 7.dp), style = MaterialTheme.typography.labelMedium,
                    color = if (selected == id) GeminiOnPrimaryContainer else GeminiText)
            }
        }
    }
}

@Composable
private fun ModelChoices(models: List<ModelItem>, selected: String, onSelect: (String) -> Unit) {
    if (models.isEmpty()) return
    val chosen = ModelNames.pinned(models, selected)  // saved with an alias («opus»): the model it is today
    Text("Available models", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    LazyRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        items(listOf(ModelItem("", "Default")) + models) { model ->
            Surface(shape = CircleShape, color = if (chosen == model.id) GeminiPrimaryContainer else GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant), modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onSelect(model.id) }) {
                androidx.compose.material3.Text(model.name, Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                    style = MaterialTheme.typography.labelMedium,
                    color = if (chosen == model.id) GeminiOnPrimaryContainer else GeminiText)
            }
        }
    }
}

/** 71: the budget by quota, two caps under the quota reserves (0 = off). */
@Composable
internal fun QuotaCapFields(
    taskCap: String,
    onTaskCap: (String) -> Unit,
    orchestrationCap: String,
    onOrchestrationCap: (String) -> Unit,
) {
    Text("Cap per task (% of quota)", style = MaterialTheme.typography.bodySmall, color = GeminiText)
    LoroTextField(taskCap, { onTaskCap(it.filter(Char::isDigit).take(3)) }, modifier = Modifier.fillMaxWidth())
    Text("A task that uses this much of its quota is stopped. 0 = no cap.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    Text("Cap per orchestration (% of quota)", style = MaterialTheme.typography.bodySmall, color = GeminiText)
    LoroTextField(orchestrationCap, { onOrchestrationCap(it.filter(Char::isDigit).take(3)) }, modifier = Modifier.fillMaxWidth())
    Text("Once a conversation uses this much of an engine, no new task goes to it. 0 = no cap.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}
