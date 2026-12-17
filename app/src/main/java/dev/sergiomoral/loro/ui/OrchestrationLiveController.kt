package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.DelegationDetail
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.ui.components.SortPrefs
import dev.sergiomoral.loro.ui.i18n.tr
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** ORQ-VISTA: the «Live view» of the orchestration on screen, and the small team card over the chat (CAP-12). */
data class OrchestrationLiveState(
    /** The full-screen view is open. */
    val open: Boolean = false,
    /** CAP-12: the team pill is expanded. */
    val teamOpen: Boolean = false,
    /** The orchestration the data belongs to. */
    val orchestrationId: String = "",
    val data: OrchestrationLiveView? = null,
    val loading: Boolean = false,
    val error: String? = null,
    /** 58: a report or diagram is being downloaded. */
    val exporting: Boolean = false,
    /** C-62: a task asked from the chat, shown with its card once the view has it. */
    val pendingTask: String = "",
    /** C-65: the conversation of each finished task whose card was opened (it no longer changes). */
    val taskDetails: Map<String, DelegationDetail> = emptyMap(),
    /** C-67: the whole text of team lines the view clipped, read for «Show more» (`msg:<seq>` → text). */
    val fullTexts: Map<String, String> = emptyMap(),
    /** SUB-1: the actions of each finished subagent whose card was opened (`GET /conversations/{id}/team/tasks/…`). */
    val activities: Map<String, List<dev.sergiomoral.loro.data.LiveAction>> = emptyMap(),
) {
    /** Reading `/live` is only needed while someone looks at it. */
    val watching: Boolean get() = open || teamOpen
}

/**
 * ORQ-VISTA-2: the badge of the «Worktree» button and of the team pill: what waits for the owner in the orchestration
 * on screen plus the orchestrator's suggestions to review (the same count as its icon).
 */
internal fun liveBadgeCount(live: OrchestrationLiveState, activeId: String?, suggestions: Int): Int =
    (if (!activeId.isNullOrBlank() && live.orchestrationId == activeId) liveAttention(live.data) else 0) + suggestions

/**
 * Loads `GET /orchestrations/{id}/live` for the orchestration on screen when the view or the team card opens, and
 * again when the socket says something moved for it (`team`, `orchestration_live`, `orchestration_update`),
 * at most every [DEBOUNCE_MS]. Never polls. Owned by [MainViewModel].
 */
internal class OrchestrationLiveController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope
    private var loadJob: Job? = null
    private var debounceJob: Job? = null

    private fun activeOrchestration(): String? =
        state.value.activeConversationId?.takeIf { vm.isOrchestrating() && it.isNotBlank() }

    /** Opens the full view for the orchestration on screen (an empty view says how to start one). */
    fun open(fromTeam: Boolean = false) {
        if (fromTeam) SortPrefs.saveFlag(vm.getApplication(), TEAM_PILL_OPEN, false)
        val id = activeOrchestration().orEmpty()
        state.update { st -> st.copy(orchestrationLive = target(st.orchestrationLive, id).copy(open = true, teamOpen = false)) }
        refresh()
    }

    fun close() {
        val id = activeOrchestration()
        val teamOpen = id != null && SortPrefs.loadFlag(vm.getApplication(), TEAM_PILL_OPEN, false)
        state.update { st ->
            val live = target(st.orchestrationLive, id.orEmpty())
            st.copy(orchestrationLive = live.copy(open = false, pendingTask = "", teamOpen = teamOpen))
        }
        if (teamOpen && state.value.orchestrationLive.data == null) refresh()
    }

    /** C-62: «View task» in the chat opens the view with that task's card. */
    fun openTask(taskId: String) {
        val id = activeOrchestration().orEmpty()
        state.update { st ->
            st.copy(orchestrationLive = target(st.orchestrationLive, id).copy(open = true, teamOpen = false, pendingTask = taskId))
        }
        refresh()
    }

    /** The task asked from the chat is on screen. */
    fun taskShown() = state.update { it.copy(orchestrationLive = it.orchestrationLive.copy(pendingTask = "")) }

    /** C-65: reads a finished task's conversation once, for its card's «Activity». */
    fun loadTaskDetail(taskId: String) {
        val live = state.value.orchestrationLive
        val id = live.orchestrationId
        if (id.isBlank() || taskId in live.taskDetails) return
        val s = state.value.settings
        scope.launch {
            try {
                val detail = api.delegationDetail(vm.activeBaseUrl(s), s.apiToken, id, taskId)
                state.update { st ->
                    if (st.orchestrationLive.orchestrationId != id) st
                    else st.copy(orchestrationLive = st.orchestrationLive.copy(taskDetails = st.orchestrationLive.taskDetails + (taskId to detail)))
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val message = vm.orchestratorError(e, tr("Could not load its conversation."))
                state.update { it.copy(bannerMessage = message) }
            }
        }
    }

    /**
     * C-67: «Show more» of a text the server clipped: a report comes with its task's conversation, a line of the
     * team conversation is read by its `seq` (`GET /orchestrations/{id}/messages/{seq}`). Each one once.
     */
    fun loadFullText(key: String) {
        if (key.startsWith("report:")) { loadTaskDetail(key.removePrefix("report:")); return }
        val seq = key.removePrefix("msg:").toIntOrNull()?.takeIf { key.startsWith("msg:") } ?: return
        val live = state.value.orchestrationLive
        val id = live.orchestrationId
        if (id.isBlank() || key in live.fullTexts) return
        val s = state.value.settings
        scope.launch {
            try {
                val text = api.orchestrationMessage(vm.activeBaseUrl(s), s.apiToken, id, seq)
                state.update { st ->
                    if (st.orchestrationLive.orchestrationId != id) st
                    else st.copy(orchestrationLive = st.orchestrationLive.copy(fullTexts = st.orchestrationLive.fullTexts + (key to text)))
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state.update { it.copy(bannerMessage = vm.orchestratorError(e, tr("Could not load the whole text."))) }
            }
        }
    }

    /**
     * C-64: stops ONE running task of [orchestrationId] (the one on screen by default) with the owner's [reason]
     * ("" without one); only that executor stops and the principal is told why.
     */
    fun stopTask(taskId: String, reason: String, orchestrationId: String = state.value.orchestrationLive.orchestrationId.ifBlank {
        activeOrchestration().orEmpty() }) {
        if (orchestrationId.isBlank() || taskId.isBlank()) return
        val s = state.value.settings
        scope.launch {
            try {
                api.stopTask(vm.activeBaseUrl(s), s.apiToken, orchestrationId, taskId, reason.trim())
                state.update { it.copy(bannerMessage = tr("Task stopped. The principal will decide what to do.")) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e.message.orEmpty().startsWith("HTTP 409")) {
                    // C-77: it ended already (a cap or another client cut it): its row goes, no error.
                    state.update { st ->
                        st.copy(orchestratorTeam = st.orchestratorTeam.filter { it.delegationId != taskId },
                            bannerMessage = tr("This task already ended."))
                    }
                } else {
                    val message = vm.orchestratorError(e, tr("Could not stop the task. Try again."))
                    state.update { it.copy(bannerMessage = message) }
                }
            }
            if (state.value.orchestrationLive.watching) refresh()
        }
    }

    /** CAP-12: expands or folds the team card over the chat. */
    fun toggleTeam() {
        val id = activeOrchestration() ?: return
        val live = state.value.orchestrationLive
        val opening = live.orchestrationId != id || !live.teamOpen
        SortPrefs.saveFlag(vm.getApplication(), TEAM_PILL_OPEN, opening)
        state.update { st -> st.copy(orchestrationLive = target(st.orchestrationLive, id).copy(teamOpen = opening)) }
        if (opening) refresh()
    }

    /** Data of another orchestration is dropped, so nothing from the previous one shows for a moment. */
    private fun target(current: OrchestrationLiveState, id: String): OrchestrationLiveState =
        if (current.orchestrationId == id) current else OrchestrationLiveState(orchestrationId = id)

    /** Reads the view again; an answer for an orchestration no longer shown is dropped. */
    fun refresh() {
        val id = state.value.orchestrationLive.orchestrationId
        if (id.isBlank()) return
        val s = state.value.settings
        loadJob?.cancel()
        state.update { it.copy(orchestrationLive = it.orchestrationLive.copy(loading = true)) }
        loadJob = scope.launch {
            try {
                val data = api.orchestrationLive(vm.activeBaseUrl(s), s.apiToken, id)
                state.update { st ->
                    if (st.orchestrationLive.orchestrationId != id) st
                    else st.copy(orchestrationLive = st.orchestrationLive.copy(data = data, loading = false, error = null))
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val message = vm.orchestratorError(e, tr("Could not load the live view."))
                state.update { st ->
                    if (st.orchestrationLive.orchestrationId != id) st
                    else st.copy(orchestrationLive = st.orchestrationLive.copy(loading = false, error = message))
                }
            }
        }
    }

    /**
     * 58: the orchestration on screen as a self-contained HTML report ([format] `html`, printable to PDF) or its
     * execution diagram (`svg`), handed to [onReady] to be saved with the system «save as» flow.
     */
    fun export(format: String, onReady: (name: String, bytes: ByteArray) -> Unit) {
        val live = state.value.orchestrationLive
        val id = live.orchestrationId
        if (id.isBlank() || live.exporting) return
        val s = state.value.settings
        state.update { it.copy(orchestrationLive = it.orchestrationLive.copy(exporting = true)) }
        scope.launch {
            try {
                val bytes = api.exportOrchestration(vm.activeBaseUrl(s), s.apiToken, id, format)
                onReady(orchestrationExportName(state.value.orchestrationLive.data?.title.orEmpty(), format), bytes)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val fallback = if (format == "svg") tr("Could not download the diagram") else tr("Could not export the report")
                state.update { it.copy(bannerMessage = "$fallback. ${vm.orchestratorError(e, fallback)}") }
            } finally {
                state.update { it.copy(orchestrationLive = it.orchestrationLive.copy(exporting = false)) }
            }
        }
    }

    /**
     * A socket event about [orchestrationId]: read again what is on screen, once the burst calms down. The
     * orchestration open in the chat is read too while nobody looks, so its badge (ORQ-VISTA-2) stays right.
     */
    fun onSocket(orchestrationId: String?) {
        val live = state.value.orchestrationLive
        if (orchestrationId.isNullOrBlank()) return
        val shown = orchestrationId == live.orchestrationId && live.watching
        if (!shown && orchestrationId != activeOrchestration()) return
        debounceJob?.cancel()
        debounceJob = scope.launch {
            delay(DEBOUNCE_MS)
            if (state.value.orchestrationLive.watching) refresh() else loadForBadge()
        }
    }

    /** Keep the pill's preference when switching chats, and load only the new orchestration's data. */
    fun conversationChanged() {
        val id = activeOrchestration()
        val live = state.value.orchestrationLive
        if (live.open) return
        if (id == null) {
            state.update { it.copy(orchestrationLive = OrchestrationLiveState()) }
            return
        }
        val teamOpen = SortPrefs.loadFlag(vm.getApplication(), TEAM_PILL_OPEN, false)
        state.update { st -> st.copy(orchestrationLive = target(st.orchestrationLive, id).copy(teamOpen = teamOpen)) }
        if (live.orchestrationId != id || !live.watching) refresh()
    }

    /** ORQ-VISTA-2: reads the view of the orchestration open in the chat for its badge, without opening anything. */
    private fun loadForBadge() {
        val id = activeOrchestration() ?: return
        state.update { st -> st.copy(orchestrationLive = target(st.orchestrationLive, id)) }
        refresh()
    }

    private companion object {
        const val DEBOUNCE_MS = 400L
        const val TEAM_PILL_OPEN = "orch_team_pill_open"
    }
}

/** 58: the file name of an export, the same the server gives (`orchestration_export.slug`). */
internal fun orchestrationExportName(title: String, format: String): String {
    val slug = title.lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-').take(50).trim('-').ifBlank { "orchestration" }
    return "loro-$slug.${if (format == "svg") "svg" else "html"}"
}
