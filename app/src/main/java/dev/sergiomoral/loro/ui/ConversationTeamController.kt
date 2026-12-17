package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.ui.i18n.tr
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * SUB-1: the «Team» view of the subagents of the conversation on screen. It reads `GET /conversations/{id}/team` (the
 * orchestrator's live view in another mode) when it opens and again when a `subagent` event arrives or the turn ends,
 * at most every [DEBOUNCE_MS]; it never polls. The state is an [OrchestrationLiveState], so the same screen shows it.
 * Owned by [MainViewModel].
 */
internal class ConversationTeamController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope
    private var loadJob: Job? = null
    private var debounceJob: Job? = null

    /** Opens the full view for the conversation on screen, on the card of [taskId] when given. */
    fun open(taskId: String = "") {
        val id = state.value.activeConversationId.orEmpty()
        if (id.isBlank()) return
        state.update { st ->
            val current = st.conversationTeam
            val base = if (current.orchestrationId == id) current else OrchestrationLiveState(orchestrationId = id)
            st.copy(conversationTeam = base.copy(open = true, pendingTask = taskId))
        }
        refresh()
    }

    fun close() {
        loadJob?.cancel()
        debounceJob?.cancel()
        state.update { it.copy(conversationTeam = it.conversationTeam.copy(open = false, loading = false, pendingTask = "")) }
    }

    fun taskShown() = state.update { it.copy(conversationTeam = it.conversationTeam.copy(pendingTask = "")) }

    /** Reads the view again; an answer for a conversation no longer shown is dropped. */
    fun refresh() {
        val id = state.value.conversationTeam.orchestrationId
        if (id.isBlank()) return
        val s = state.value.settings
        val engine = state.value.activeEngine
        loadJob?.cancel()
        state.update { it.copy(conversationTeam = it.conversationTeam.copy(loading = true)) }
        loadJob = scope.launch {
            try {
                val data = api.conversationTeam(vm.activeBaseUrl(s), s.apiToken, id, engine)
                update(id) { it.copy(data = data, loading = false, error = null) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val message = vm.orchestratorError(e, tr("Could not load the team."))
                update(id) { it.copy(loading = false, error = message) }
            }
        }
    }

    /** Reads the actions of a finished subagent once, for «Activity» of its card. */
    fun loadActivity(taskId: String) {
        val live = state.value.conversationTeam
        val id = live.orchestrationId
        if (id.isBlank() || taskId in live.activities) return
        val s = state.value.settings
        val engine = state.value.activeEngine
        scope.launch {
            try {
                val answer = api.conversationTeamActivity(vm.activeBaseUrl(s), s.apiToken, id, taskId, engine)
                update(id) { it.copy(activities = it.activities + (taskId to answer.activity)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                update(id) { it.copy(activities = it.activities + (taskId to emptyList())) }
            }
        }
    }

    /** A `subagent` event or the end of a turn: read again what is on screen, once the burst calms down. */
    fun onSocket() {
        if (!state.value.conversationTeam.open) return
        debounceJob?.cancel()
        debounceJob = scope.launch {
            delay(DEBOUNCE_MS)
            if (state.value.conversationTeam.open) refresh()
        }
    }

    private fun update(id: String, change: (OrchestrationLiveState) -> OrchestrationLiveState) =
        state.update { st -> if (st.conversationTeam.orchestrationId != id) st else st.copy(conversationTeam = change(st.conversationTeam)) }

    private companion object {
        const val DEBOUNCE_MS = 400L
    }
}
