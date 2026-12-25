package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ContractCriterion
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** The task contract before the message goes out: the request, the criteria the owner edits, and where they came from. */
data class ContractEditor(
    val request: String,
    val criteria: List<ContractCriterion> = emptyList(),
    /** «model»: the conversation's engine proposed them; «project»: the project's own checks. */
    val source: String = "",
    val loading: Boolean = true,
    val error: String? = null,
)

internal const val CONTRACT_MAX_CRITERIA = 6

/** What the owner left in the editor: blank rows dropped; null when a row has only half (it says so instead). */
internal fun completeCriteria(rows: List<ContractCriterion>): List<ContractCriterion>? {
    val kept = rows.map { ContractCriterion(it.text.trim(), it.command.trim()) }.filter { it.text.isNotEmpty() || it.command.isNotEmpty() }
    return kept.takeIf { it.isNotEmpty() && it.all { row -> row.text.isNotEmpty() && row.command.isNotEmpty() } }
}

/** «With a contract»: the text in the composer is the request; Loro proposes criteria for the owner to edit. */
internal fun MainViewModel.openContract() {
    val state = _uiState.value
    val request = state.inputText.trim()
    val refusal = when {
        request.isEmpty() -> "Write first what you want done."
        isOrchestrating() -> "The contract is for a conversation with one engine."
        state.activeWorkdir.isBlank() -> "Open a project first."
        state.isStreaming -> "Wait for the answer to finish."
        else -> null
    }
    if (refusal != null) {
        _uiState.update { it.copy(bannerMessage = tr(refusal)) }
        return
    }
    _uiState.update { it.copy(contractEditor = ContractEditor(request), bannerMessage = tr("Preparing the criteria…")) }
    viewModelScope.launch {
        catchingNonCancellation {
            api.draftContract(activeBaseUrl(state.settings), state.settings.apiToken, request, state.activeWorkdir, state.activeEngine)
        }.onSuccess { draft ->
            _uiState.update { ui ->
                ui.copy(contractEditor = ui.contractEditor?.copy(
                    criteria = draft.criteria.ifEmpty { listOf(ContractCriterion()) }, source = draft.source, loading = false))
            }
        }.onFailure { error ->
            _uiState.update { it.copy(contractEditor = null,
                bannerMessage = refusalDetail(error.localizedMessage) ?: tr("Could not prepare the contract.")) }
        }
    }
}

internal fun MainViewModel.closeContract() = _uiState.update { it.copy(contractEditor = null) }

/** «Start with this contract»: approved on the server, then the message goes out carrying it. */
internal fun MainViewModel.startContract(rows: List<ContractCriterion>) {
    val criteria = completeCriteria(rows)
    if (criteria == null) {
        _uiState.update { ui ->
            ui.copy(contractEditor = ui.contractEditor?.copy(error = tr("Each criterion needs what has to be true and the command that proves it.")))
        }
        return
    }
    val state = _uiState.value
    viewModelScope.launch {
        catchingNonCancellation {
            api.createContract(activeBaseUrl(state.settings), state.settings.apiToken, criteria, state.activeWorkdir,
                state.activeEngine, state.activeConversationId.orEmpty())
        }.onSuccess { id ->
            pendingContract = PendingContract(id, state.activeWorkdir, state.activeConversationId.orEmpty())
            _uiState.update { it.copy(contractEditor = null) }
            sendCurrentMessage()
        }.onFailure { error ->
            _uiState.update { ui ->
                ui.copy(contractEditor = ui.contractEditor?.copy(error = refusalDetail(error.localizedMessage) ?: tr("Could not prepare the contract.")))
            }
        }
    }
}
