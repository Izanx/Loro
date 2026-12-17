package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.foldIcon
import dev.sergiomoral.loro.ui.rememberPersistentBoolean

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ContextPartial
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.EngineUsage
import dev.sergiomoral.loro.data.OrchestratorExecutor
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.OrchestratorSettings
import dev.sergiomoral.loro.data.OrchestratorSimpleSettings
import dev.sergiomoral.loro.data.OrchestratorTemplate
import dev.sergiomoral.loro.ui.OrchestratorSimpleSetup
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/* CAP-29: the parts of the simple orchestrator settings: templates, «How it works», the folded «Advanced» and
   each executor's own advanced settings. They edit one [OrchestratorProfile] draft. */

internal val EFFORT_CHOICES = listOf("" to "Auto", "low" to "Low", "medium" to "Medium", "high" to "High", "xhigh" to "Very high")
internal val ROLE_CHOICES = listOf("simple" to "For simple tasks", "all" to "For everything", "complex" to "For complex tasks")
private val RESERVE_CHOICES = listOf("none" to "Nothing", "some" to "A little", "plenty" to "Plenty")

/** The effort choices, plus the current value when it is one the list does not know (it is kept). */
@Composable
internal fun EffortChoices(effort: String, onSelect: (String) -> Unit) {
    val options = if (EFFORT_CHOICES.any { it.first == effort }) EFFORT_CHOICES else EFFORT_CHOICES + (effort to effort)
    LoroSegmented(options, effort, onSelect)
}

/** A section title that folds what is under it; closed by default. */
@Composable
internal fun FoldHeader(title: String, open: Boolean, onToggle: () -> Unit) {
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable(role = Role.Button, onClick = onToggle)
        .padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, color = GeminiText)
        Icon(foldIcon(open), contentDescription = null, tint = GeminiTextMuted)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun TemplateChoices(templates: List<OrchestratorTemplate>, onPick: (OrchestratorTemplate) -> Unit) {
    if (templates.isEmpty()) return
    Text("Start from a template", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        templates.forEach { template ->
            Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier.clip(RoundedCornerShape(16.dp)).clickable(role = Role.Button) { onPick(template) }) {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp).width(150.dp)) {
                    androidx.compose.material3.Text(template.name, style = MaterialTheme.typography.labelLarge, color = GeminiText)
                    androidx.compose.material3.Text(template.summary, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
            }
        }
    }
    Text("A template replaces what is on screen; nothing is saved until you press Save. You can also ask an agent in the chat to propose a profile.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

/** Switches, priority and «Keep quota for me». */
@Composable
internal fun HowItWorksSection(draft: OrchestratorProfile, simple: OrchestratorSimpleSettings, onChange: (OrchestratorProfile) -> Unit) {
    Text("How it works", style = MaterialTheme.typography.titleSmall, color = GeminiText)
    if (draft.executors.isNotEmpty()) {
        SwitchRow("Work in parallel", tr("Independent tasks run at once, each in its own Git copy; Loro merges the changes at the end and never forces a conflict."),
            draft.maxParallel > 1) { on -> onChange(draft.copy(maxParallel = if (on) simple.parallelWhenOn else 1)) }
        if (draft.maxParallel > 1) {
            Text("Tasks at once", style = MaterialTheme.typography.labelLarge, color = GeminiText)
            LoroSegmented((2..simple.maxParallel).map { it to it.toString() }, draft.maxParallel, { onChange(draft.copy(maxParallel = it)) })
        }
        SwitchRow("Review at the end", tr("When a task changed files, a read-only reviewer (from another engine if the team has one) reads the change before the final answer. It costs one more round."),
            draft.finalReview) { on -> onChange(draft.copy(finalReview = on)) }
        SwitchRow("In the background", tr("The principal hands the work over and answers you right away; it reports when the executors finish. Needs Git."),
            draft.background) { on -> onChange(draft.copy(background = on)) }
        SwitchRow("Show the plan before delegating", tr("The principal first reads, without changing anything, and shows you the plan: the tasks, the engine of each, the order and the estimated rounds. Nothing is delegated until you say Go ahead. It costs one more turn."),
            draft.planFirst) { on -> onChange(draft.copy(planFirst = on)) }
        SwitchRow("Choose by skills", tr("Loro scores each executor by skill, cost and quota and may give a task to another one than the principal asked for. Off: the principal picks the executor (else the default one) and Loro only checks that it is available and has quota."),
            draft.routeBySkill) { on -> onChange(draft.copy(routeBySkill = on)) }
        SwitchRow("Check permissions", tr("Loro rules out the executors without the capabilities a task needs and tests the unconfirmed ones first. Off: the executor just tries; installing and publishing stay protected and the engine's own permission requests still reach you."),
            draft.checkCapabilities) { on -> onChange(draft.copy(checkCapabilities = on)) }
    }
    Text("Priority", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    LoroSegmented(listOf("quality" to "Quality", "balanced" to "Balance", "economy" to "Savings"), draft.decisionMode,
        { onChange(draft.copy(decisionMode = it)) })
    Text("Quality ignores cost; Balance weighs skill, cost and quota; Savings prefers light models.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    Text("Keep quota for me", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    LoroSegmented(RESERVE_CHOICES, draft.quotaReserve, { onChange(draft.copy(quotaReserve = it)) })
    val percent = simple.quotaReserves[draft.quotaReserve] ?: 0
    Text(if (draft.quotaReserve.isNotBlank())
        "Nobody uses an engine below $percent% of its quota, so it is left for you. Without quota data it never blocks."
        else "Custom: the principal keeps ${draft.minPrincipalRemainingPercent}% and executors ${draft.minExecutorRemainingPercent}%. Choose one to replace it.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

/** «Advanced», folded: permissions, rounds, quota policy and backups, custom reserves, compaction, context, copies. */
@Composable
internal fun OrchestratorAdvancedSection(
    draft: OrchestratorProfile,
    settings: OrchestratorSettings?,
    engines: List<EngineItem>,
    usage: List<EngineUsage>,
    onChange: (OrchestratorProfile) -> Unit,
    onRestoreVersion: (String) -> Unit,
) {
    var open by rememberPersistentBoolean("orchestrator_advanced_open", false)
    FoldHeader(tr("Advanced"), open) { open = !open }
    if (!open) return
    val available = settings?.availableEngines.orEmpty()
    val name = { id: String -> engines.firstOrNull { it.id == id }?.name ?: id }
    val team = draft.executors.isNotEmpty()
    Text("Principal permissions", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    LoroSegmented(listOf("auto" to "Can edit and run", "plan" to "Read only"), draft.principal.mode,
        { onChange(draft.copy(principal = draft.principal.copy(mode = it))) })
    if (team) {
        Text("Highest team permission", style = MaterialTheme.typography.labelLarge, color = GeminiText)
        LoroSegmented(listOf("plan" to "Read only", "principal" to "Like the principal", "auto" to "Each executor"),
            draft.maxExecutorMode, { onChange(draft.copy(maxExecutorMode = it)) })
        if (draft.maxExecutorMode == "auto" && draft.principal.mode == "plan") {
            Text("The principal is read only, but its executors can edit.", style = MaterialTheme.typography.bodySmall, color = GeminiError)
        }
        Text("Maximum rounds", style = MaterialTheme.typography.labelLarge, color = GeminiText)
        LoroSegmented((1..6).map { it to it.toString() }, draft.maxRounds, { onChange(draft.copy(maxRounds = it)) })
    }
    QuotaPolicyBlock(draft, settings?.autoFallbacks.orEmpty(), available, name, onChange)
    if (team) QuotaCaps(draft, onChange)
    if (draft.quotaReserve.isBlank()) CustomReserves(draft, onChange)
    Text("Compact only at the end of each batch", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    LoroSegmented(listOf(false to "Off", true to "On"), draft.compactAfterBatch, { onChange(draft.copy(compactAfterBatch = it)) })
    Text("When the principal ends a turn with nothing working in the background and its conversation is long, its next turn starts a new conversation with a summary. Off: you are only told.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    ContextChoices(draft, onChange)
    Text("Available quotas", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    available.forEach { id ->
        val items = usage.firstOrNull { it.id == id }?.quotas.orEmpty()
        Text("${name(id)} · " + (items.takeIf { it.isNotEmpty() }?.joinToString(" · ") { "${it.window}: ${it.remainingPercent}%" } ?: tr("No data")),
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
    settings?.versions.orEmpty().takeIf { it.isNotEmpty() }?.let { versions ->
        Text("Previous copies (${versions.size})", style = MaterialTheme.typography.labelLarge, color = GeminiText)
        versions.take(5).forEach { version ->
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("${version.timestamp.take(16).replace('T', ' ')} · ${version.reason.ifBlank { tr("copy") }}", Modifier.weight(1f),
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted, maxLines = 1)
                LoroTextButton(onClick = { onRestoreVersion(version.id) }) { Text("Restore") }
            }
        }
    }
}

private fun simple(settings: OrchestratorSettings?) = settings?.simple ?: OrchestratorSimpleSettings()

@Composable
private fun QuotaPolicyBlock(
    draft: OrchestratorProfile, autoFallbacks: List<String>, available: List<String>, name: (String) -> String,
    onChange: (OrchestratorProfile) -> Unit,
) {
    Text("If an agent runs out of quota", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    LoroSegmented(listOf("offer" to "Tell me", "auto" to "Use a backup"), draft.quotaPolicy, { onChange(draft.copy(quotaPolicy = it)) })
    if (draft.quotaPolicy != "auto") return
    Text("Backup engines", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    val auto = draft.fallbackAuto ?: draft.fallbackEngines.isEmpty()
    LoroSegmented(listOf(true to "Automatic", false to "Chosen by me"), auto, { onChange(draft.copy(fallbackAuto = it)) })
    if (auto) {
        Text("The installed engines with quota, cheapest first.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        if (autoFallbacks.isNotEmpty()) Text("Now: ${autoFallbacks.joinToString(", ") { name(it) }}",
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        return
    }
    Text("In the order you mark them.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    available.forEach { id ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            LoroCheckbox(checked = id in draft.fallbackEngines, onCheckedChange = { on ->
                onChange(draft.copy(fallbackEngines = if (on) draft.fallbackEngines + id else draft.fallbackEngines - id))
            })
            Spacer(Modifier.width(8.dp))
            androidx.compose.material3.Text(name(id), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
        }
    }
    Text("The substitute starts a new conversation, gets what happened and checks the real state; it never repeats blindly.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

/** 71: the two quota caps (0 = off), kept as typed until they are a valid percentage. */
@Composable
private fun QuotaCaps(draft: OrchestratorProfile, onChange: (OrchestratorProfile) -> Unit) {
    var task by remember(draft.maxTaskQuotaPercent) { mutableStateOf(draft.maxTaskQuotaPercent.toString()) }
    var orchestration by remember(draft.maxOrchestrationQuotaPercent) { mutableStateOf(draft.maxOrchestrationQuotaPercent.toString()) }
    QuotaCapFields(task, { text ->
        task = text
        text.toIntOrNull()?.takeIf { it in 0..100 }?.let { onChange(draft.copy(maxTaskQuotaPercent = it)) }
    }, orchestration, { text ->
        orchestration = text
        text.toIntOrNull()?.takeIf { it in 0..100 }?.let { onChange(draft.copy(maxOrchestrationQuotaPercent = it)) }
    })
}

/** The reserve numbers of a profile from before CAP-29, editable until one level is chosen. */
@Composable
private fun CustomReserves(draft: OrchestratorProfile, onChange: (OrchestratorProfile) -> Unit) {
    var principal by remember(draft.minPrincipalRemainingPercent) { mutableStateOf(draft.minPrincipalRemainingPercent.toString()) }
    var executors by remember(draft.minExecutorRemainingPercent) { mutableStateOf(draft.minExecutorRemainingPercent.toString()) }
    Text("Keep for the principal below this quota (%)", style = MaterialTheme.typography.bodySmall, color = GeminiText)
    LoroTextField(principal, { text ->
        principal = text.filter(Char::isDigit).take(3)
        principal.toIntOrNull()?.takeIf { it in 0..100 }?.let { onChange(draft.copy(minPrincipalRemainingPercent = it)) }
    }, modifier = Modifier.fillMaxWidth())
    if (draft.executors.isEmpty()) return
    Text("Do not delegate below this remaining quota (%)", style = MaterialTheme.typography.bodySmall, color = GeminiText)
    LoroTextField(executors, { text ->
        executors = text.filter(Char::isDigit).take(3)
        executors.toIntOrNull()?.takeIf { it in 0..100 }?.let { onChange(draft.copy(minExecutorRemainingPercent = it)) }
    }, modifier = Modifier.fillMaxWidth())
}

@Composable
private fun ContextChoices(draft: OrchestratorProfile, onChange: (OrchestratorProfile) -> Unit) {
    Text("What each agent receives", style = MaterialTheme.typography.labelLarge, color = GeminiText)
    for ((principal, label, partial) in listOf(Triple(true, "Principal", draft.principalContext), Triple(false, "Executors", draft.executorContext))) {
        if (!principal && draft.executors.isEmpty()) continue
        val set = { next: ContextPartial -> onChange(if (principal) draft.copy(principalContext = next) else draft.copy(executorContext = next)) }
        Text(label, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        LoroSegmented(
            listOf("all" to "Memories and skills", "memories" to "Only memories", "titles" to "Only titles", "none" to "Nothing"),
            partial.knowledge ?: "all", { pick -> set(partial.copy(knowledge = if (pick == "all") null else pick)) },
        )
        LoroSegmented(
            listOf("all" to "All of them", "read" to "Only the ones that read", "none" to "None"),
            partial.tools ?: "all", { pick -> set(partial.copy(tools = if (pick == "all") null else pick)) },
        )
    }
    if (draft.executors.isNotEmpty()) LoroSegmented(listOf(true to "Team detail on", false to "Team detail off"), draft.teamDetail,
        { onChange(draft.copy(teamDetail = it)) })
    Text("First row: memory and skills; second row: Loro tools. Team detail is what the principal reads about each executor: skills and notes.",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
}

/** One executor's «Advanced», folded: notes, labels, skills, capabilities and this project's exceptions. */
@Composable
internal fun WorkerAdvanced(
    worker: OrchestratorExecutor,
    areas: List<String>,
    capabilities: List<String>,
    simple: OrchestratorSimpleSettings,
    workdir: String,
    onChange: (OrchestratorExecutor) -> Unit,
) {
    var open by remember(worker.id) { mutableStateOf(false) }
    var tagsDraft by remember(worker.id, worker.engine) { mutableStateOf(worker.tags.joinToString(", ")) }
    FoldHeader(tr("Advanced"), open) { open = !open }
    if (!open) return
    Text("Cost", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    LoroSegmented(listOf("low" to "Cheap", "normal" to "Normal", "high" to "Expensive"), worker.cost,
        { onChange(worker.copy(cost = it)) })
    Text("Notes for the principal", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    LoroTextField(worker.notes, { onChange(worker.copy(notes = it.take(300))) },
        placeholder = { Text("For example: very good at Android interfaces") }, modifier = Modifier.fillMaxWidth())
    Text("Labels, separated by commas", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    LoroTextField(tagsDraft, {
        tagsDraft = it
        onChange(worker.copy(tags = tagsDraft.split(',').map(String::trim).filter(String::isNotBlank)))
    }, modifier = Modifier.fillMaxWidth())
    Text("Skills · filled in from the role and adjusted with the task ratings (1 little experience, 3 normal, 5 specialty)",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    areas.forEach { area ->
        Text(AREA_NAMES[area] ?: area, style = MaterialTheme.typography.bodySmall, color = GeminiText)
        LoroSegmented((1..5).map { it.toString() to it.toString() }, (worker.aptitudes[area] ?: 3).toString(), {
            onChange(worker.copy(aptitudes = worker.aptitudes + (area to it.toInt())))
        })
    }
    Text("Can do · deduced from the engine and whether it only reads; what is not known is tested before the first task that needs it",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    capabilities.forEach { capability ->
        Text(CAPABILITY_NAMES[capability] ?: capability, style = MaterialTheme.typography.bodySmall, color = GeminiText)
        LoroSegmented(listOf("unknown" to OrchestratorSimpleSetup.deducedLabel(simple, worker.mode, capability), "yes" to "Yes", "no" to "No"),
            worker.capabilities[capability]?.status ?: "unknown", {
                onChange(worker.copy(capabilities = worker.capabilities +
                    (capability to dev.sergiomoral.loro.data.OrchestratorCapabilitySetting(it, worker.capabilities[capability]?.reason.orEmpty()))))
            })
    }
    if (workdir.startsWith('/')) ProjectExceptions(worker, capabilities, simple, workdir, onChange)
}

@Composable
private fun ProjectExceptions(
    worker: OrchestratorExecutor, capabilities: List<String>, simple: OrchestratorSimpleSettings, workdir: String,
    onChange: (OrchestratorExecutor) -> Unit,
) {
    Text("Exceptions in ${workdir.substringAfterLast('/')}", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    Text("They only affect this project. General uses the setting above.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    val projectRules = worker.projectCapabilities[workdir].orEmpty()
    capabilities.forEach { capability ->
        Text(CAPABILITY_NAMES[capability] ?: capability, style = MaterialTheme.typography.bodySmall, color = GeminiText)
        LoroSegmented(listOf("inherit" to "General", "unknown" to OrchestratorSimpleSetup.deducedLabel(simple, worker.mode, capability),
            "yes" to "Yes", "no" to "No"),
            projectRules[capability]?.status ?: "inherit", { selected ->
                val changed = if (selected == "inherit") projectRules - capability
                    else projectRules + (capability to dev.sergiomoral.loro.data.OrchestratorCapabilitySetting(selected))
                val projects = if (changed.isEmpty()) worker.projectCapabilities - workdir else worker.projectCapabilities + (workdir to changed)
                onChange(worker.copy(projectCapabilities = projects))
            })
    }
}

internal val AREA_NAMES = mapOf(
    "interfaz" to "Interfaces", "codigo-complejo" to "Complex code", "codigo-sencillo" to "Simple code",
    "comandos" to "Commands", "revision" to "Review", "pruebas" to "Testing",
    "documentacion" to "Documentation", "investigacion" to "Research", "refactor" to "Refactoring",
)

internal val CAPABILITY_NAMES = mapOf(
    "run_commands" to "Run commands", "build_and_test" to "Build and test",
    "use_local_tools" to "Local tools", "use_browser" to "Browser", "network_access" to "Network access",
    "install_and_deploy" to "Install and deploy", "publish_changes" to "Publish changes",
)
