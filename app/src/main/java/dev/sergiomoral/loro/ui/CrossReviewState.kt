package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.crossReviewBanner
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** «Ask another engine to try to break it» on the last change of this chat; the result arrives in Activity. */
internal fun MainViewModel.askCrossReview() {
    val state = _uiState.value
    val settings = state.settings
    val conversation = state.activeConversationId ?: return
    viewModelScope.launch {
        catchingNonCancellation {
            api.askCrossReview(activeBaseUrl(settings), settings.apiToken, conversation, state.activeEngine, state.activeModel)
        }
            .onSuccess { start ->
                val (said, maker) = crossReviewBanner(start)
                _uiState.update { it.copy(bannerMessage = tr(said).replace("{}", maker)) }
            }
            .onFailure { error ->
                _uiState.update { it.copy(bannerMessage = refusalDetail(error.message) ?: tr("Could not start the cross review.")) }
            }
    }
}
