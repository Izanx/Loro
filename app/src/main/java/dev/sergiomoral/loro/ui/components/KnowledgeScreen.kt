package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.launch
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.runtime.rememberCoroutineScope
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.background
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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Psychology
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineNames
import dev.sergiomoral.loro.data.MemoryBudget
import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.data.SkillInfo
import dev.sergiomoral.loro.data.SkillProposal
import dev.sergiomoral.loro.ui.SkillEditorState
import dev.sergiomoral.loro.ui.KnowledgeState
import dev.sergiomoral.loro.ui.KnowledgeTab
import dev.sergiomoral.loro.data.SkillCandidate
import dev.sergiomoral.loro.data.SkillDetail
import dev.sergiomoral.loro.data.SkillSearchResult
import dev.sergiomoral.loro.ui.LocalMemoryConfirm
import dev.sergiomoral.loro.ui.MEMORY_CATEGORIES
import dev.sergiomoral.loro.ui.changedFilesText
import dev.sergiomoral.loro.ui.memoryCategoryLabel
import dev.sergiomoral.loro.ui.MemoryEditorState
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.LoroMono

private fun originLabel(e: MemoryEntry) = when {
    e.origin == "learned" -> "From your corrections"
    e.origin.startsWith("agent:") -> "Proposed by ${EngineNames.of(e.origin.removePrefix("agent:"))}"
    else -> "Added by you"
}

/**
 * "Knowledge": what every agent knows about the user and their projects (design doc §4.6).
 * Full-screen layer (not a Dialog: Android 15 edge-to-edge gives dialogs no navigation-bar insets).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun KnowledgeScreen(
    state: KnowledgeState,
    onTab: (KnowledgeTab) -> Unit,
    onNew: () -> Unit,
    onEdit: (MemoryEntry) -> Unit,
    onApprove: (String) -> Unit,
    onDiscard: (String) -> Unit,
    onToggleSkill: (String, Boolean) -> Unit,
    onViewSkill: (String) -> Unit,
    onCloseSkill: () -> Unit,
    onClose: () -> Unit,
    onToSkill: (MemoryEntry) -> Unit = {},
    onKeepBoth: (String) -> Unit = {},
    onReviewSkill: (SkillProposal) -> Unit = {},
    onDiscardSkill: (String) -> Unit = {},
    onGroup: (List<MemoryEntry>, Boolean) -> Unit = { _, _ -> },
    onExport: suspend () -> String = { "" },
    onImport: (String) -> Unit = {},
    onDiscoverSearch: suspend (String) -> SkillSearchResult = { SkillSearchResult() },
    onDiscoverDetail: suspend (SkillCandidate) -> SkillDetail = { SkillDetail() },
    onDiscoverInstall: suspend (SkillCandidate, String) -> Unit = { _, _ -> },
    onMcpSearch: suspend (String) -> dev.sergiomoral.loro.data.McpSearchResult = { dev.sergiomoral.loro.data.McpSearchResult() },
    onMcpDetail: suspend (String) -> dev.sergiomoral.loro.data.McpDetail = { dev.sergiomoral.loro.data.McpDetail() },
    mcpInstaller: McpInstaller? = null,
) {
    var filter by remember { mutableStateOf("") }
    var scopeFilter by remember { mutableStateOf("") }
    // «To review»: only the memories that may be outdated (it starts on when «Waiting for you» opened it).
    var reviewOnly by remember { mutableStateOf(state.reviewOnly) }
    val confirmMemory = LocalMemoryConfirm.current
    var picked by remember { mutableStateOf(emptySet<String>()) }
    var grouping by remember { mutableStateOf(emptyList<MemoryEntry>()) }
    var importing by remember { mutableStateOf<String?>(null) }
    val context = LocalContext.current
    val coroutines = rememberCoroutineScope()
    val exportTo = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        if (uri != null) coroutines.launch {
            catchingNonCancellation {
                val file = onExport()
                context.contentResolver.openOutputStream(uri)?.use { it.write(file.toByteArray()) }
            }
        }
    }
    val importFrom = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) coroutines.launch {
            // ADF-05: read off the main thread and no more than 2 MB: an export of memories and skills is far smaller.
            importing = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                runCatching {
                    context.contentResolver.openInputStream(uri)?.use { input ->
                        val out = java.io.ByteArrayOutputStream()
                        val buffer = ByteArray(8192)
                        var total = 0
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            total += n
                            if (total > 2_000_000) return@use null
                            out.write(buffer, 0, n)
                        }
                        out.toByteArray().decodeToString()
                    }
                }.getOrNull()
            }
            // AND84-10: a file that is too big or cannot be read said nothing before.
            if (importing == null) {
                android.widget.Toast.makeText(context, tr("The file could not be read or is over 2 MB."), android.widget.Toast.LENGTH_LONG).show()
            }
        }
    }
    BackHandler(onBack = { if (state.skill != null) onCloseSkill() else onClose() })
    var confirmDelete by remember { mutableStateOf<MemoryEntry?>(null) }
    val data = state.data
    Surface(modifier = Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Psychology, null, Modifier.size(24.dp), tint = GeminiBlue)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text("Knowledge", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    Text("What every agent knows about you and your projects", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Spacer(Modifier.size(12.dp))
            val counts = { n: Int -> if (n > 0) " $n" else "" }
            LoroSegmented(
                listOf(
                    KnowledgeTab.Memories to "Memorias${counts(data?.memories?.size ?: 0)}",
                    KnowledgeTab.Proposals to "Propuestas${counts((data?.proposals?.size ?: 0) + (data?.skillProposals?.size ?: 0))}",
                    KnowledgeTab.Skills to "Skills${counts(data?.skills?.size ?: 0)}",
                    KnowledgeTab.Discover to tr("Discover"),
                ),
                state.tab, onTab,
            )
            Spacer(Modifier.size(12.dp))
            state.error?.let { PanelNote(it, GeminiError); Spacer(Modifier.size(8.dp)) }
            if (data == null) {
                Text("Loading…", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                return@Column
            }
            LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                when (state.tab) {
                    KnowledgeTab.Memories -> {
                        item(key = "hint-ask") {
                            PanelNote("You can also ask any agent: “update the memory about the build” or “turn the deployment memories into a skill”. What it proposes waits for your approval.", GeminiBlue)
                        }
                        item(key = "hint-memories") {
                            PanelNote("Memories: short notes (1500 characters in total) agents get when a conversation starts (and when they change). For long procedures use Skills; if a memory grows, tap “Turn into skill”.", GeminiBlue)
                        }
                        data.memoryBudget?.takeIf { it.left.isNotEmpty() }?.let { budget ->
                            item(key = "budget") { MemoryBudgetNotice(budget) }
                        }
                        item(key = "new") {
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                LoroTextButton(onClick = onNew, style = LoroButtonStyle.Primary) { Text("New memory") }
                                LoroTextButton(onClick = { exportTo.launch("loro-conocimiento.json") }) { Text("Export") }
                                LoroTextButton(onClick = { importFrom.launch(arrayOf("application/json", "*/*")) }) { Text("Import") }
                                if (picked.size > 1) LoroTextButton(
                                    onClick = { grouping = data.memories.filter { it.id in picked } },
                                    style = LoroButtonStyle.Primary,
                                ) { Text("Group into a skill") }
                            }
                        }
                        item(key = "filter") {
                            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                LoroTextField(filter, { filter = it }, Modifier.fillMaxWidth(), singleLine = true,
                                    placeholder = { Text("Search…") })
                                LoroSegmented(listOf("" to "All", "project" to "Project", "general" to "General"),
                                    scopeFilter, { scopeFilter = it })
                                LoroSegmented(listOf(false to "Everything", true to "To review"), reviewOnly, { reviewOnly = it })
                            }
                        }
                        if (data.memories.isEmpty()) item(key = "empty") {
                            PanelNote("No memories yet. Save how things are done here, traps that were hard to find or your preferences: every agent gets them.", GeminiBlue)
                        }
                        val shown = data.memories.filter {
                            (scopeFilter.isEmpty() || it.scope == scopeFilter) && (!reviewOnly || it.stale) &&
                                (filter.isEmpty() || "${it.title} ${it.text}".contains(filter, ignoreCase = true))
                        }
                        if (reviewOnly && data.memories.none { it.stale }) item(key = "nothing-to-review") {
                            PanelNote("Nothing to review.", GeminiBlue)
                        }
                        items(shown, key = { it.id }) { e ->
                            EntryCard(e) {
                                LoroCheckbox(e.id in picked, onCheckedChange = { on ->
                                    picked = if (on) picked + e.id else picked - e.id
                                })
                                if (e.stale) LoroTextButton(onClick = { confirmMemory(e.id) }, style = LoroButtonStyle.Primary) { Text("Still valid") }
                                LoroTextButton(onClick = { onEdit(e) }) { Text("Edit") }
                                LoroTextButton(onClick = { onToSkill(e) }) { Text("Turn into skill") }
                                LoroTextButton(onClick = { confirmDelete = e }, style = LoroButtonStyle.Danger) { Text(if (e.stale) "Retire" else "Delete") }
                            }
                        }
                    }
                    KnowledgeTab.Proposals -> {
                        if (data.proposals.isEmpty() && data.skillProposals.isEmpty()) item(key = "empty") {
                            PanelNote("No pending proposals. When an agent finds something useful it shows up here for you to decide.", GeminiBlue)
                        }
                        items(data.proposals, key = { it.id }) { e ->
                            val replaces = e.replacesId?.let { id -> data.memories.firstOrNull { it.id == id } }
                            EntryCard(e, highlighted = true, replaces = replaces) {
                                LoroTextButton(onClick = { onApprove(e.id) }, style = LoroButtonStyle.Primary) {
                                    Text(if (replaces != null) "Update the existing one" else "Save")
                                }
                                if (replaces != null) LoroTextButton(onClick = { onKeepBoth(e.id) }) { Text("Keep both") }
                                LoroTextButton(onClick = { onEdit(e) }) { Text("Edit") }
                                LoroTextButton(onClick = { onDiscard(e.id) }) { Text("Discard") }
                            }
                        }
                    }
                    else -> Unit
                }
                if (state.tab == KnowledgeTab.Proposals) {
                    items(data.skillProposals, key = { "skill-" + it.id }) { p -> SkillProposalCard(p, onReviewSkill, onDiscardSkill) }
                }
                when (state.tab) {
                    KnowledgeTab.Discover -> item(key = "discover") {
                        SkillDiscoveryTab(onDiscoverSearch, onDiscoverDetail, onDiscoverInstall, onMcpSearch, onMcpDetail, mcpInstaller)
                    }
                    KnowledgeTab.Skills -> {
                        item(key = "hint-skills") {
                            PanelNote("Skills: guides and long procedures. The agent only gets the name and reads them when a task needs them, without using memory space.", GeminiBlue)
                        }
                        if (data.skills.isEmpty()) item(key = "empty") {
                            PanelNote("No skills. Project ones are read from .agents/skills and .claude/skills; general ones from the Loro folder or those you add on the web.", GeminiBlue)
                        }
                        items(data.skills, key = { it.id }) { s -> SkillCard(s, onToggleSkill, onViewSkill) }
                    }
                    else -> Unit
                }
            }
        }
    }
    state.skill?.let { SkillViewer(it, onCloseSkill) }
    if (grouping.isNotEmpty()) {
        val chosen = grouping
        fun group(keep: Boolean) {
            grouping = emptyList()
            picked = emptySet()
            onGroup(chosen, keep)
        }
        LoroAlertDialog(
            onDismissRequest = { grouping = emptyList() },
            title = { Text("Retire these memories?") },
            text = { Text("Their content is now in the skill.") },
            confirmButton = { LoroTextButton(onClick = { group(false) }, style = LoroButtonStyle.Primary) { Text("Retire") } },
            dismissButton = { LoroTextButton(onClick = { group(true) }) { Text("Keep") } },
        )
    }
    importing?.let { file ->
        LoroAlertDialog(
            onDismissRequest = { importing = null },
            title = { Text("Import") },
            text = { Text("Agents read all of this: import only files you trust.") },
            confirmButton = {
                LoroTextButton(onClick = { onImport(file); importing = null }, style = LoroButtonStyle.Primary) { Text("Import") }
            },
            dismissButton = { LoroTextButton(onClick = { importing = null }) { Text("Cancel") } },
        )
    }
    confirmDelete?.let { e ->
        LoroAlertDialog(
            onDismissRequest = { confirmDelete = null },
            title = { Text("Delete memory") },
            text = { Text("Agents will stop receiving it.") },
            confirmButton = { LoroTextButton(onClick = { onDiscard(e.id); confirmDelete = null }, style = LoroButtonStyle.Danger) { Text("Delete") } },
            dismissButton = { LoroTextButton(onClick = { confirmDelete = null }) { Text("Cancel") } },
        )
    }
}

/** Prompt the user can hand to any agent to move the memories into skills (English key; Spanish in loro_es.txt). */
private const val REVIEW_PROMPT = "Review all the memories of this project and the skills we already have. Move each memory into the skill where it fits (without repeating what is already there) and propose the updated skill with the memories it retires. Tell me which ones were duplicated and which do not fit any skill."

/** Over the shared memory budget (C-45): what the memories take, what fits, who is left out and three ways out. */
@Composable
private fun MemoryBudgetNotice(budget: MemoryBudget) {
    val clipboard = loroClipboard()
    var copied by remember { mutableStateOf(false) }
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiWarning.copy(alpha = 0.6f)),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("The memories are over the limit", style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Text(
                "Memories take ${budget.total} characters. Only ${budget.budget} characters fit at the start of each conversation.",
                style = MaterialTheme.typography.bodyMedium, color = GeminiText,
            )
            Text("These are left out, so no agent receives them:", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            budget.left.forEach { e ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    androidx.compose.material3.Text(e.title, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text("${e.chars} characters", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
            }
            Text("You have three ways out:", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            Row {
                Text("•", style = MaterialTheme.typography.bodySmall, color = GeminiText)
                Spacer(Modifier.width(6.dp))
                Text("Group several into a skill: select them below and tap “Group into a skill”.", Modifier.weight(1f),
                    style = MaterialTheme.typography.bodySmall, color = GeminiText)
            }
            Row {
                Text("•", style = MaterialTheme.typography.bodySmall, color = GeminiText)
                Spacer(Modifier.width(6.dp))
                Text("Edit the skill that fits by hand and delete the memories afterwards.", Modifier.weight(1f),
                    style = MaterialTheme.typography.bodySmall, color = GeminiText)
            }
            Row {
                Text("•", style = MaterialTheme.typography.bodySmall, color = GeminiText)
                Spacer(Modifier.width(6.dp))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Ask any agent. It can read memories and skills and propose a skill that retires the memories when you approve it:",
                        style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    Text(REVIEW_PROMPT, Modifier.fillMaxWidth().background(GeminiSurfaceLow, RoundedCornerShape(12.dp)).padding(10.dp),
                        style = MaterialTheme.typography.bodySmall, color = GeminiText, fontFamily = LoroMono)
                    LoroTextButton(onClick = {
                        clipboard.setText(AnnotatedString(tr(REVIEW_PROMPT)))
                        copied = true
                    }) { Text(if (copied) "Copied" else "Copy prompt") }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun EntryCard(
    e: MemoryEntry,
    highlighted: Boolean = false,
    replaces: MemoryEntry? = null,
    actions: @Composable () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (highlighted) GeminiBlue.copy(alpha = 0.5f) else GeminiOutlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(e.text, style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Chip(if (e.scope == "project") "Project" else "General", accent = e.scope == "project")
                Chip(memoryCategoryLabel(e.category), warn = e.category == "descartado")
                if (e.stale) Chip("May be outdated", warn = true)
                Text(
                    originLabel(e) + (if (e.version > 1) " · v${e.version}" else ""),
                    style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                    modifier = Modifier.align(Alignment.CenterVertically),
                )
            }
            if (e.stale) PanelNote("Changed since: ${changedFilesText(e.stalePaths)}", GeminiWarning)  // the translation is a pattern: `{}` is the list
            if (e.origin == "learned" && e.learnedFrom.isNotEmpty()) LearnedFrom(e)
            replaces?.let {
                PanelNote("It resembles or contradicts this memory (${originLabel(it)}): “${it.text}”. You decide: update it, keep both or discard the proposal.", GeminiWarning)
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) { actions() }
        }
    }
}

@Composable
private fun SkillProposalCard(p: SkillProposal, onReview: (SkillProposal) -> Unit, onDiscard: (String) -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.5f))) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Skill proposal · ${if (p.origin.startsWith("agent:")) EngineNames.of(p.origin.removePrefix("agent:")) else tr("you")}",
                style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            androidx.compose.material3.Text(p.name, style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Text(p.description, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            Text(p.content.take(600), Modifier.fillMaxWidth().background(GeminiSurfaceLow, RoundedCornerShape(12.dp)).padding(10.dp),
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = LoroMono), color = GeminiText, maxLines = 10, overflow = TextOverflow.Ellipsis)
            if (p.overwrite != 0) {
                Text("It replaces the skill with this name; a copy of the previous one is kept.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiWarning)
            }
            if (p.retireIds.isNotEmpty()) {
                Text("Creating it retires these memories: ${p.retireIds.split(',').size}",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                LoroTextButton(onClick = { onReview(p) }, style = LoroButtonStyle.Primary) { Text("Review and create") }
                LoroTextButton(onClick = { onDiscard(p.id) }) { Text("Discard") }
            }
        }
    }
}

/** Review a skill before it is written: name, description, procedure and scope. */
@Composable
fun SkillEditorLayer(
    editor: SkillEditorState,
    onSave: (name: String, description: String, content: String, scope: String) -> Unit,
    onClose: () -> Unit,
) {
    BackHandler(onBack = onClose)
    var name by remember(editor.title, editor.proposalId, editor.memoryIds) { mutableStateOf(editor.name) }
    var description by remember(editor.title, editor.proposalId, editor.memoryIds) { mutableStateOf(editor.description) }
    var content by remember(editor.title, editor.proposalId, editor.memoryIds) { mutableStateOf(editor.content) }
    var scope by remember(editor.title, editor.proposalId, editor.memoryIds) { mutableStateOf(editor.scope) }
    val validName = Regex("^[a-z0-9][a-z0-9-]{1,63}$").matches(name)
    Surface(modifier = Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(editor.title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                LoroTextField(name, { name = it.lowercase().take(64) }, Modifier.fillMaxWidth(), singleLine = true,
                    label = { Text("Name (lowercase and hyphens)") }, textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = LoroMono))
                LoroTextField(description, { description = it.take(500) }, Modifier.fillMaxWidth(), label = { Text("When to use it") }, maxLines = 3)
                LoroTextField(content, { content = it }, Modifier.fillMaxWidth().heightIn(min = 220.dp), label = { Text("Procedure (Markdown)") },
                    textStyle = MaterialTheme.typography.bodySmall.copy(fontFamily = LoroMono))
                Text("For", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                LoroSegmented(listOf("project" to "This project", "general" to "All projects"), scope, { scope = it })
                Text(if (scope == "project") "It will be written to .agents/skills/$name/SKILL.md in the repository." else "It will be written to the Loro skills folder.",
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                if (editor.overwrite) {
                    Text("Nothing is written until you tap Replace. The skill with this name is replaced; a copy of the previous one is kept.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiWarning)
                } else {
                    Text("Nothing is written until you tap Create. An existing skill is never overwritten.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                editor.error?.let { PanelNote(it, GeminiError) }
                LoroTextButton(
                    onClick = { onSave(name.trim(), description.trim(), content, scope) },
                    style = LoroButtonStyle.Primary,
                    enabled = !editor.saving && validName && description.isNotBlank() && content.isNotBlank(),
                ) { Text(if (editor.saving) "Creating…" else if (editor.overwrite) "Replace skill" else "Create skill") }
            }
        }
    }
}

@Composable
private fun SkillCard(s: SkillInfo, onToggle: (String, Boolean) -> Unit, onView: (String) -> Unit) {
    Surface(shape = RoundedCornerShape(16.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Row(Modifier.fillMaxWidth().padding(14.dp), verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                androidx.compose.material3.Text(s.name, style = MaterialTheme.typography.titleSmall, color = if (s.enabled) GeminiText else GeminiTextMuted)
                if (s.description.isNotBlank()) {
                    Text(s.description, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted, maxLines = 4, overflow = TextOverflow.Ellipsis)
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Chip(if (s.scope == "project") "Project" else "General", accent = s.scope == "project")
                    Spacer(Modifier.width(8.dp))
                    LoroTextButton(onClick = { onView(s.id) }) { Text("View") }
                }
            }
            Spacer(Modifier.width(10.dp))
            LoroSwitch(checked = s.enabled, onCheckedChange = { onToggle(s.id, it) }, label = s.name)
        }
    }
}

@Composable
private fun SkillViewer(skill: SkillInfo, onClose: () -> Unit) {
    Surface(modifier = Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    androidx.compose.material3.Text(skill.name, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    androidx.compose.material3.Text(skill.path, style = MaterialTheme.typography.labelSmall.copy(fontFamily = LoroMono), color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Spacer(Modifier.size(10.dp))
            Text(
                skill.content.orEmpty(),
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())
                    .background(GeminiSurfaceContainer, RoundedCornerShape(14.dp)).padding(12.dp),
                style = MaterialTheme.typography.bodySmall.copy(fontFamily = LoroMono), color = GeminiText,
            )
        }
    }
}

/** New / edit / review memory. Shown over the chat or over the Knowledge screen. */
@Composable
fun MemoryEditorLayer(
    editor: MemoryEditorState,
    projectLabel: String?,
    onSave: (text: String, scope: String, category: String, force: Boolean, updateExisting: Boolean) -> Unit,
    onClose: () -> Unit,
) {
    BackHandler(onBack = onClose)
    var text by remember(editor.id, editor.title) { mutableStateOf(editor.text) }
    var scope by remember(editor.id, editor.title) { mutableStateOf(if (projectLabel == null && editor.project == null) "general" else editor.scope) }
    var category by remember(editor.id, editor.title) { mutableStateOf(editor.category) }
    Surface(modifier = Modifier.fillMaxSize(), color = GeminiSurfaceLow) {
        Column(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(editor.title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                NamedIconButton(name = tr("Close"), onClick = onClose) { Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted) }
            }
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                LoroTextField(text, { text = it.take(2000) }, Modifier.fillMaxWidth().heightIn(min = 140.dp), label = { Text("What to remember") })
                Text("Never save passwords or keys: only where they are.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                Text("For", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                LoroSegmented(listOf("project" to "This project", "general" to "All projects"), scope, { scope = it })
                if (scope == "project") {
                    Text(editor.project ?: projectLabel ?: "Choose a working folder first", style = MaterialTheme.typography.labelSmall.copy(fontFamily = LoroMono), color = GeminiTextMuted)
                }
                Text("Type", style = MaterialTheme.typography.labelLarge, color = GeminiText)
                LoroSegmented(MEMORY_CATEGORIES.take(3), category.takeIf { c -> MEMORY_CATEGORIES.take(3).any { it.first == c } } ?: "", { category = it })
                LoroSegmented(MEMORY_CATEGORIES.drop(3), category.takeIf { c -> MEMORY_CATEGORIES.drop(3).any { it.first == c } } ?: "", { category = it })
                if (category == "descartado") {
                    Text("What was tried · Why it failed · What to do instead", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                editor.similar?.let { similar ->
                    PanelNote("There is a similar memory: “${similar.text}”. Update that one or keep both?", GeminiWarning)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        LoroTextButton(onClick = { onSave(text.trim(), scope, category, false, true) }, style = LoroButtonStyle.Primary, enabled = !editor.saving) { Text("Update the existing one") }
                        LoroTextButton(onClick = { onSave(text.trim(), scope, category, true, false) }, enabled = !editor.saving) { Text("Keep both") }
                    }
                }
                editor.error?.let { PanelNote(it, GeminiError) }
                if (editor.similar == null) {
                    LoroTextButton(
                        onClick = { onSave(text.trim(), scope, category, false, false) },
                        style = LoroButtonStyle.Primary,
                        enabled = !editor.saving && text.isNotBlank() && (scope == "general" || projectLabel != null || editor.project != null),
                    ) { Text(if (editor.saving) "Saving…" else "Save") }
                }
            }
        }
    }
}

@Composable
private fun Chip(text: String, accent: Boolean = false, warn: Boolean = false) {
    // A soft warning colour for a dead end or an outdated memory: it is a notice, not an error.
    Text(
        text,
        Modifier.background(if (warn) GeminiWarning.copy(alpha = 0.15f) else if (accent) GeminiPrimaryContainer else GeminiSurfaceLow, RoundedCornerShape(50))
            .padding(horizontal = 8.dp, vertical = 2.dp),
        style = MaterialTheme.typography.labelSmall,
        color = if (warn) GeminiWarning else if (accent) GeminiBlue else GeminiTextMuted,
    )
}

/** «Proposed from N of your corrections», folded: the reasons the rule was made from, with their dates. */
@Composable
private fun LearnedFrom(e: MemoryEntry) {
    var open by androidx.compose.runtime.saveable.rememberSaveable(e.id) { mutableStateOf(false) }
    Text(
        "Proposed from ${e.learnedFrom.size} of your corrections",  // the translation is a pattern: `{}` is the number
        style = MaterialTheme.typography.labelMedium, color = GeminiBlue,
        modifier = Modifier.clickable(role = androidx.compose.ui.semantics.Role.Button) { open = !open }.padding(vertical = 4.dp),
    )
    if (open) e.learnedFrom.forEach { item ->
        androidx.compose.material3.Text(  // the owner's own words: never translated
            "• ${item.reason} · ${item.at.take(10)}", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
        )
    }
}
