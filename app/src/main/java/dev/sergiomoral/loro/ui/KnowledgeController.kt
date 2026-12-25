package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.network.approveMemory
import dev.sergiomoral.loro.network.approveSkill
import dev.sergiomoral.loro.network.confirmMemory
import dev.sergiomoral.loro.network.createMemory
import dev.sergiomoral.loro.network.discardMemory
import dev.sergiomoral.loro.network.discardSkillProposal
import dev.sergiomoral.loro.network.discoverDetail
import dev.sergiomoral.loro.network.discoverMcp
import dev.sergiomoral.loro.network.discoverMcpDetail
import dev.sergiomoral.loro.network.discoverSkills
import dev.sergiomoral.loro.network.exportKnowledge
import dev.sergiomoral.loro.network.importKnowledge
import dev.sergiomoral.loro.network.installDiscovered
import dev.sergiomoral.loro.network.knowledge
import dev.sergiomoral.loro.network.mcpEnable
import dev.sergiomoral.loro.network.mcpInstall
import dev.sergiomoral.loro.network.mcpInstalled
import dev.sergiomoral.loro.network.mcpRemove
import dev.sergiomoral.loro.network.proposeSkill
import dev.sergiomoral.loro.network.readSkill
import dev.sergiomoral.loro.network.setSkillEnabled
import dev.sergiomoral.loro.network.updateMemory
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.KnowledgeOverview
import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.data.SkillProposal
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * C-79: the project whose knowledge the window lists, or null for the general one. With the orchestrator,
 * the folder of the orchestration on screen ([openOrchestration] = id to workdir) wins over [activeWorkdir],
 * which a late answer about the direct session may have moved to another folder.
 */
internal fun knowledgeProjectFor(
    engine: String,
    conversationId: String?,
    activeWorkdir: String,
    openOrchestration: Pair<String, String>?,
): String? {
    val orchestrationDir = openOrchestration
        ?.takeIf { engine == ORCHESTRATOR && conversationId != null && it.first == conversationId }
        ?.second?.takeIf { it.isNotBlank() }
    return (orchestrationDir ?: activeWorkdir).takeIf { it.isNotBlank() && it != "~" }
}

/**
 * C-79: the folder to show after an answer about the direct session (`/projects`, `/status`). The
 * orchestrator works in its own folder, so it keeps the one it has; the server's is only a fallback.
 */
internal fun workdirFromSession(engine: String, current: String, fromServer: String): String =
    if (engine == ORCHESTRATOR && current.isNotBlank() && current != "~") current else fromServer.ifBlank { current }

/** What to do with a Knowledge answer when it arrives. */
internal enum class KnowledgeAnswer { Show, Drop, AskAgain }

/**
 * A Knowledge load asked for [asked]; the window now wants [current] and the last load started asked for
 * [inFlight]. An answer about another project (the orchestration's folder arrived meanwhile) is never shown:
 * it is dropped if a load for the current project is already on its way, or asked again otherwise.
 */
internal fun knowledgeAnswerFate(asked: String?, current: String?, inFlight: String?, open: Boolean): KnowledgeAnswer = when {
    !open -> KnowledgeAnswer.Drop
    asked == current -> KnowledgeAnswer.Show
    inFlight == current -> KnowledgeAnswer.Drop
    else -> KnowledgeAnswer.AskAgain
}

/**
 * The project the window's actions use: the one the server resolved for what is on screen ([shown], which
 * may be the default project when the asked folder is gone), so nothing is shown from one project and written
 * to another. [fallback] only before anything was loaded.
 */
internal fun knowledgeWriteProject(shown: KnowledgeOverview?, fallback: String?): String? =
    shown?.project?.takeIf { it.isNotBlank() } ?: fallback

/**
 * C-79: the folder of a new orchestration as soon as its id arrives: the one the server says ([fromServer]),
 * else the one already known for that id, else the one the turn was sent with ([sent]). Without any, [current]
 * is kept.
 */
internal fun orchestrationWorkdirOnStart(
    id: String,
    fromServer: String,
    sent: String?,
    current: Pair<String, String>?,
): Pair<String, String>? {
    fun String?.usable() = this?.takeIf { it.isNotBlank() && it != "~" }
    val dir = fromServer.usable() ?: current?.takeIf { it.first == id }?.second.usable() ?: sent.usable()
    return if (id.isNotBlank() && dir != null) id to dir else current
}

/**
 * Knowledge (REV-075): the collective memory and the skills, their proposals and their editors
 * (docs/design/tareas-relevo-memoria.md §4). Owned by [MainViewModel].
 */
internal class KnowledgeController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope

    /** The project the knowledge belongs to, or null for the general one. */
    private fun knowledgeProject(): String? = state.value.let {
        knowledgeProjectFor(it.activeEngine, it.activeConversationId, it.activeWorkdir, it.openOrchestrationWorkdir)
    }

    fun openKnowledge(tab: KnowledgeTab = KnowledgeTab.Memories, reviewOnly: Boolean = false) {
        state.update { it.copy(knowledge = KnowledgeState(tab = tab, reviewOnly = reviewOnly), proposalHint = emptyList(), skillProposalHint = null) }
        reloadKnowledge()
    }

    fun closeKnowledge() = state.update { it.copy(knowledge = null) }

    fun setKnowledgeTab(tab: KnowledgeTab) = state.update { st -> st.copy(knowledge = st.knowledge?.copy(tab = tab)) }

    /** The project the window's actions write to (see [knowledgeWriteProject]). */
    private fun writeProject(): String? = knowledgeWriteProject(state.value.knowledge?.data, knowledgeProject())

    /** With the window open, reloads it if the project it should list changed (the orchestration's folder arrived). */
    fun refreshIfMoved() {
        val open = state.value.knowledge ?: return
        if (open.requestedProject != knowledgeProject()) reloadKnowledge()
    }

    fun reloadKnowledge() {
        val s = state.value.settings
        val asked = knowledgeProject()
        state.update { st -> st.copy(knowledge = st.knowledge?.copy(requestedProject = asked)) }
        scope.launch {
            val result = catchingNonCancellation { api.knowledge(vm.activeBaseUrl(s), s.apiToken, asked) }
            val now = state.value.knowledge
            when (knowledgeAnswerFate(asked, knowledgeProject(), now?.requestedProject, now != null)) {
                KnowledgeAnswer.Show -> Unit
                KnowledgeAnswer.Drop -> return@launch
                KnowledgeAnswer.AskAgain -> { reloadKnowledge(); return@launch }
            }
            state.update { st ->
                val loaded = result.getOrNull()
                val updatedStatus = if (loaded != null && st.serverStatus != null) {
                    val mem = loaded.proposals.size
                    val skl = loaded.skillProposals.size
                    val orch = st.serverStatus.pendingProposals.orchestrator
                    st.serverStatus.copy(
                        pendingProposals = st.serverStatus.pendingProposals.copy(
                            memories = mem,
                            skills = skl,
                            total = mem + skl + orch
                        )
                    )
                } else {
                    st.serverStatus
                }
                st.copy(
                    serverStatus = updatedStatus,
                    knowledge = st.knowledge?.copy(
                        data = loaded ?: st.knowledge.data,
                        error = result.exceptionOrNull()?.let { e -> tr("Could not load: ${vm.serverError(e)}") },
                    )
                )
            }
        }
    }

    private fun knowledgeAction(block: suspend (String, String) -> Unit) {
        val s = state.value.settings
        scope.launch {
            catchingNonCancellation { block(vm.activeBaseUrl(s), s.apiToken) }
                .onFailure { e -> state.update { st -> st.copy(knowledge = st.knowledge?.copy(error = vm.serverError(e))) } }
            reloadKnowledge()
        }
    }

    /** C-99: the «Discover» tab. Search, card and install run in the screen's own scope; here they only reach the server. */
    suspend fun discoverSearch(query: String): dev.sergiomoral.loro.data.SkillSearchResult {
        val s = state.value.settings
        return api.discoverSkills(vm.activeBaseUrl(s), s.apiToken, query)
    }

    suspend fun discoverDetail(candidate: dev.sergiomoral.loro.data.SkillCandidate): dev.sergiomoral.loro.data.SkillDetail {
        val s = state.value.settings
        return api.discoverDetail(vm.activeBaseUrl(s), s.apiToken, candidate)
    }

    suspend fun mcpSearch(query: String): dev.sergiomoral.loro.data.McpSearchResult {
        val s = state.value.settings
        return api.discoverMcp(vm.activeBaseUrl(s), s.apiToken, query)
    }

    suspend fun mcpDetail(ref: String): dev.sergiomoral.loro.data.McpDetail {
        val s = state.value.settings
        return api.discoverMcpDetail(vm.activeBaseUrl(s), s.apiToken, ref)
    }

    /** C-100: what the installer screen of MCP servers needs, bundled so it travels as one parameter. */
    fun mcpInstaller(): dev.sergiomoral.loro.ui.components.McpInstaller {
        val s = state.value.settings
        val base = vm.activeBaseUrl(s)
        return dev.sergiomoral.loro.ui.components.McpInstaller(
            project = writeProject().orEmpty(),
            list = { api.mcpInstalled(base, s.apiToken) },
            install = { ref, pack, remote, values -> api.mcpInstall(base, s.apiToken, ref, pack, remote, values) },
            enable = { id, on, everywhere -> api.mcpEnable(base, s.apiToken, id, on, everywhere, if (everywhere) null else writeProject()) },
            remove = { id -> api.mcpRemove(base, s.apiToken, id) },
        )
    }

    suspend fun discoverInstall(candidate: dev.sergiomoral.loro.data.SkillCandidate, scope: String) {
        val s = state.value.settings
        api.installDiscovered(vm.activeBaseUrl(s), s.apiToken, candidate, scope, writeProject())
        state.update { st -> st.copy(knowledge = st.knowledge?.copy(tab = KnowledgeTab.Proposals)) }
        reloadKnowledge()
    }

    fun approveProposal(id: String) = knowledgeAction { base, token -> api.approveMemory(base, token, id) }

    /** «Still valid»: the memory is compared with the project as it is now from here on. */
    fun confirmMemory(id: String) = knowledgeAction { base, token -> api.confirmMemory(base, token, id) }

    fun discardMemory(id: String) = knowledgeAction { base, token -> api.discardMemory(base, token, id) }

    fun setSkillEnabled(id: String, enabled: Boolean) = knowledgeAction { base, token -> api.setSkillEnabled(base, token, id, enabled) }

    fun viewSkill(id: String) {
        val s = state.value.settings
        scope.launch {
            catchingNonCancellation { api.readSkill(vm.activeBaseUrl(s), s.apiToken, id, writeProject()) }
                .onSuccess { skill -> state.update { st -> st.copy(knowledge = st.knowledge?.copy(skill = skill)) } }
                .onFailure { e -> state.update { st -> st.copy(knowledge = st.knowledge?.copy(error = vm.serverError(e))) } }
        }
    }

    fun closeSkill() = state.update { st -> st.copy(knowledge = st.knowledge?.copy(skill = null)) }

    /** New memory, optionally prefilled with a chat message (tr("Save as memory")). */
    fun newMemory(text: String = "") {
        state.update {
            it.copy(memoryEditor = MemoryEditorState(
                title = if (text.isBlank()) tr("New memory") else tr("Save as memory"),
                text = text.take(2000),
                scope = if (writeProject() != null) "project" else "general",
            ))
        }
    }

    fun editMemory(entry: MemoryEntry) {
        val proposal = entry.status == "pending"
        state.update {
            it.copy(memoryEditor = MemoryEditorState(
                title = if (proposal) tr("Review proposal") else tr("Edit memory"),
                text = entry.text, scope = entry.scope, category = entry.category,
                id = entry.id, isProposal = proposal, project = entry.project,
            ))
        }
    }

    fun closeMemoryEditor() = state.update { it.copy(memoryEditor = null) }

    /**
     * Saves the editor. For a new memory the server may answer with a similar one: then the editor
     * shows it and the user picks [updateExisting] (edit that one) or [force] (keep both).
     */
    fun saveMemory(text: String, scope: String, category: String, force: Boolean = false, updateExisting: Boolean = false) {
        val editor = state.value.memoryEditor ?: return
        val s = state.value.settings
        val project = editor.project ?: writeProject()
        state.update { it.copy(memoryEditor = editor.copy(text = text, scope = scope, category = category, saving = true, error = null)) }
        this.scope.launch {
            val base = vm.activeBaseUrl(s)
            val outcome = catchingNonCancellation {
                val similar = editor.similar
                when {
                    updateExisting && similar != null -> { api.updateMemory(base, s.apiToken, similar.id, text, category = category); null }
                    editor.isProposal && editor.id != null -> { api.approveMemory(base, s.apiToken, editor.id, text, scope, project, category); null }
                    editor.id != null -> { api.updateMemory(base, s.apiToken, editor.id, text, scope, project, category); null }
                    else -> api.createMemory(base, s.apiToken, text, scope, project, category, force).takeIf { !it.created }?.similar?.firstOrNull()
                }
            }
            outcome.onSuccess { similar ->
                if (similar != null) {
                    state.update { st -> st.copy(memoryEditor = st.memoryEditor?.copy(saving = false, similar = similar)) }
                } else {
                    state.update { st -> st.copy(memoryEditor = null, bannerMessage = if (st.knowledge == null) tr("Saved. Every agent will get it.") else st.bannerMessage) }
                    if (state.value.knowledge != null) reloadKnowledge()
                }
            }.onFailure { e ->
                state.update { st -> st.copy(memoryEditor = st.memoryEditor?.copy(saving = false, error = vm.serverError(e))) }
            }
        }
    }

    fun dismissProposalHint() = state.update { it.copy(proposalHint = emptyList(), skillProposalHint = null) }

    /** The user decided a proposal and the memory it resembles are both valid. */
    fun keepBothProposal(id: String) = knowledgeAction { base, token -> api.approveMemory(base, token, id, keepBoth = true) }

    fun discardSkillProposal(id: String) = knowledgeAction { base, token -> api.discardSkillProposal(base, token, id) }

    private fun skillSlug(text: String): String =
        java.text.Normalizer.normalize(text, java.text.Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "")
            .lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-').take(48).ifBlank { "skill" }

    fun convertToSkill(entry: MemoryEntry) = state.update {
        it.copy(skillEditor = SkillEditorState(tr("Turn into skill"), skillSlug(entry.title), entry.title, entry.text,
            entry.scope, entry.project, memoryIds = listOf(entry.id), keepMemories = true))
    }

    /** Several memories as one skill. */
    fun groupIntoSkill(entries: List<MemoryEntry>, keepMemories: Boolean) = state.update {
        val first = entries.first()
        it.copy(skillEditor = SkillEditorState(
            tr("Group into a skill"), skillSlug(first.title), first.title,
            entries.joinToString("\n") { entry -> "- ${entry.text}" },
            if (entries.all { entry -> entry.scope == "general" }) "general" else "project",
            memoryIds = entries.map { entry -> entry.id }, keepMemories = keepMemories,
        ))
    }

    suspend fun exportKnowledge(): String {
        val s = state.value.settings
        return api.exportKnowledge(vm.activeBaseUrl(s), s.apiToken, writeProject())
    }

    fun importKnowledge(file: String) = knowledgeAction { base, token ->
        val done = api.importKnowledge(base, token, file, writeProject())
        state.update {
            it.copy(bannerMessage = tr("Imported — memories: ${done.memories}, skills to review: ${done.skills}, left out: ${done.skipped}"))
        }
    }

    fun reviewSkillProposal(p: SkillProposal) = state.update {
        it.copy(skillEditor = SkillEditorState(tr("Review skill proposal"), p.name, p.description, p.content, p.scope, p.project, proposalId = p.id, overwrite = p.overwrite != 0))
    }

    fun closeSkillEditor() = state.update { it.copy(skillEditor = null) }

    /** Writes the reviewed skill (nothing is written before this; never overwrites). */
    fun saveSkill(name: String, description: String, content: String, scope: String) {
        val editor = state.value.skillEditor ?: return
        val s = state.value.settings
        val project = editor.project ?: writeProject()
        state.update { it.copy(skillEditor = editor.copy(saving = true, error = null)) }
        this.scope.launch {
            catchingNonCancellation {
                val base = vm.activeBaseUrl(s)
                val id = editor.proposalId
                    ?: api.proposeSkill(base, s.apiToken, name, description, content, scope, project, editor.memoryIds).id
                api.approveSkill(base, s.apiToken, id, name, description, content, scope, project, editor.keepMemories)
            }.onSuccess { done ->
                state.update { it.copy(skillEditor = null, bannerMessage = "Skill created in ${done.path.orEmpty()}") }
                reloadKnowledge()
            }.onFailure { e ->
                state.update { st -> st.copy(skillEditor = st.skillEditor?.copy(saving = false, error = vm.serverError(e))) }
            }
        }
    }
}
