package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.launch

// What the rest of the chat asks about the orchestrator. Entering it, its conversations and events live in
// OrchestratorController; its settings in OrchestratorConfigController.

internal fun MainViewModel.isOrchestrating(): Boolean = _uiState.value.activeEngine == ORCHESTRATOR

/** Seen as it happened: no mark is left on the conversation on screen. */
internal fun MainViewModel.markSeenOnScreen() {
    val st = _uiState.value
    val cid = st.activeConversationId ?: return
    if (!isInForeground || isOrchestrating()) return
    viewModelScope.launch {
        catchingNonCancellation { api.markConversationSeen(activeBaseUrl(st.settings), st.settings.apiToken, cid) }
    }
}

/** C-48: the principal's context actions an orchestrator turn can carry. */
internal val PRINCIPAL_CONTEXT_KINDS = setOf("compact", "new_conversation")

/** What the notice above the composer says (in English; the screen translates it), like a memory proposal's. */
internal fun ownerNoticeText(notices: List<dev.sergiomoral.loro.data.OwnerNotice>): String? {
    val first = notices.firstOrNull() ?: return null
    return when {
        notices.size > 1 -> "${notices.size} new proposals for the orchestrator"
        first.kind == ORCHESTRATOR_PROFILE_NOTICE -> "The agent proposes an orchestrator profile: “${first.title}”"
        first.kind == CAPABILITY_NOTICE -> "An executor passed a capability test; mark it «Yes»?: “${first.title}”"
        else -> "There is something to review: “${first.title}”"
    }
}

/** How many proposal rows «Waiting for you» lists: one for memories and skills, one for the orchestrator. */
internal fun proposalRows(pending: dev.sergiomoral.loro.data.PendingProposalsInfo?): Int =
    (if ((pending?.memories ?: 0) + (pending?.skills ?: 0) > 0) 1 else 0) + (if ((pending?.orchestrator ?: 0) > 0) 1 else 0)

/** The kinds of [dev.sergiomoral.loro.data.OwnerNotice] the server sends (`owner_notices.py`). */
internal const val ORCHESTRATOR_PROFILE_NOTICE = "orchestrator_profile"
internal const val CAPABILITY_NOTICE = "capability"
