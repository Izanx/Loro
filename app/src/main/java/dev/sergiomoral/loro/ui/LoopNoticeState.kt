package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** The event `loop_suspected`: the card goes under the steps of the answer at work, and the phone tells if the app is not on screen. */
internal fun MainViewModel.handleLoopSuspected(ev: WsEvent, msgId: String?) {
    val notice = loopNoticeOf(ev.command, ev.count) ?: return
    _uiState.update { st ->
        st.copy(messages = st.messages.map { if (it.id == msgId) it.copy(loopNotice = notice, loopSent = null) else it })
    }
    // The same way a permission request tells: the «approval» switch and the same background notice.
    notifyBackground(tr("Loro may be going in circles"), tr("The agent keeps failing the same way. Open Loro to choose what to do."),
        _uiState.value.settings.client.notifyApproval)
}

/** The owner's answer to the card: «continue», «redirect» (with their words) or «stop». */
internal fun MainViewModel.answerLoop(action: String, text: String = "") {
    val settings = _uiState.value.settings
    val conversation = _uiState.value.activeConversationId.orEmpty()
    viewModelScope.launch {
        catchingNonCancellation { api.answerLoop(activeBaseUrl(settings), settings.apiToken, conversation, action, text) }
            .onSuccess { delivered ->
                _uiState.update { st ->
                    st.copy(messages = st.messages.map {
                        if (it.loopNotice == null) it
                        else if (action == "redirect") it.copy(loopSent = loopSentText(delivered))
                        else it.copy(loopNotice = null, loopSent = null)
                    })
                }
            }
            .onFailure { error -> _uiState.update { it.copy(bannerMessage = error.localizedMessage ?: tr("Could not answer the notice")) } }
    }
}
