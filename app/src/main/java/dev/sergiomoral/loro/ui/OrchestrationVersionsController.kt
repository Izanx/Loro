package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/**
 * 67, «Several versions»: the confirmation before it runs (who makes each version and their quota) and the owner's
 * choice afterwards. The run itself is a turn of the orchestrator ([OrchestratorController.askVersions]).
 */
internal class OrchestrationVersionsController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope

    /** First who would make each version and their quota, for the confirmation. */
    fun preview() {
        val st = state.value
        if (st.isStreaming || !vm.isOrchestrating()) return
        if (st.inputText.isBlank()) {
            state.update { it.copy(bannerMessage = tr("First write the task each version has to do.")) }
            return
        }
        scope.launch {
            catchingNonCancellation {
                api.versionsPreview(vm.activeBaseUrl(st.settings), st.settings.apiToken, st.activeWorkdir, st.activeConversationId)
            }.onSuccess { preview ->
                if (preview.versions.size < 2) {
                    state.update { it.copy(bannerMessage = preview.reason.ifBlank { tr("Several versions need two executors of different engines available now.") }) }
                } else {
                    state.update { it.copy(versionsPreview = preview) }
                }
            }.onFailure { err -> state.update { it.copy(bannerMessage = vm.orchestratorError(err, tr("Could not complete"))) } }
        }
    }

    fun dismiss() = state.update { it.copy(versionsPreview = null) }

    /** «Apply this one» ([version] ≥ 1) or «Discard all» ([version] = 0) of the versions of [messageId]. */
    fun resolve(messageId: String, version: Int) {
        val st = state.value
        val id = st.activeConversationId ?: return
        val set = st.messages.firstOrNull { it.id == messageId }?.versions ?: return
        if (!set.waiting) return
        scope.launch {
            catchingNonCancellation { api.resolveVersions(vm.activeBaseUrl(st.settings), st.settings.apiToken, id, set.id, version) }
                .onSuccess { done ->
                    val updated = done.versions ?: return@onSuccess
                    state.update { s -> s.copy(messages = s.messages.map { if (it.id == messageId) it.copy(versions = updated) else it }) }
                }
                .onFailure { err -> state.update { it.copy(bannerMessage = vm.orchestratorError(err, tr("Could not complete"))) } }
        }
    }
}
