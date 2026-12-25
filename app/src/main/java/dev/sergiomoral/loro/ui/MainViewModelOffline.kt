package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.AppSettings
import dev.sergiomoral.loro.data.ChatTurnOutcome
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// UX-8: the encrypted copy of the latest conversations on the phone (what is kept: data/OfflineChatCodec.kt).

/** What decides whether the open chat must be saved again: the finished messages, not each streamed token. */
private data class OfflineKey(
    val nodeId: String,
    val conversationId: String?,
    val saving: Boolean,
    val count: Int,
    val lastId: String?,
    val lastLength: Int,
    val lastOutcome: ChatTurnOutcome?,
    /** Files and cards that arrive after the text, when the turn ends. */
    val lastCards: Int,
)

private const val OFFLINE_SAVE_DELAY_MS = 1500L

/** Saves the open conversation whenever its messages are loaded or finish (not the orchestrator's). */
@OptIn(FlowPreview::class)
internal fun MainViewModel.watchOfflineCopy() {
    viewModelScope.launch {
        _uiState.map { st ->
            val last = st.messages.lastOrNull()
            val finished = last != null && !last.isStreaming
            OfflineKey(
                st.settings.activeNodeId, st.activeConversationId,
                st.settings.client.offlineCopy && st.activeEngine != ORCHESTRATOR && !st.loadingHistory && !st.offlineCopyShown,
                st.messages.size, last?.id.takeIf { finished }, if (finished) last?.text.orEmpty().length else 0,
                last?.turnOutcome.takeIf { finished },
                if (finished) listOf(last?.downloadableFiles, last?.proof, last?.contract).hashCode() else 0,
            )
        }.distinctUntilChanged().debounce { key ->
            if (key.lastOutcome == ChatTurnOutcome.ERROR || key.lastOutcome == ChatTurnOutcome.QUOTA) 0L else OFFLINE_SAVE_DELAY_MS
        }.collect { key ->
            val cid = key.conversationId ?: return@collect
            val st = _uiState.value
            if (!key.saving || st.activeConversationId != cid || st.settings.activeNodeId != key.nodeId) return@collect
            withContext(Dispatchers.IO) { offlineStore.save(key.nodeId, cid, st.messages) }
        }
    }
}

/** Turning the copy off deletes it; a node that is removed or loses its token takes its copy with it. */
internal fun MainViewModel.applyOfflineCopyChanges(prev: AppSettings, now: AppSettings) {
    val gone = prev.nodes.filter { old -> now.nodes.none { it.id == old.id && (it.apiToken.isNotBlank() || old.apiToken.isBlank()) } }
    val turnedOff = prev.client.offlineCopy && !now.client.offlineCopy
    if (!turnedOff && gone.isEmpty()) return
    if (turnedOff) _uiState.update { it.copy(offlineCopyShown = false) }
    viewModelScope.launch(Dispatchers.IO) {
        if (turnedOff) offlineStore.clear() else gone.forEach { offlineStore.deleteNode(it.id) }
    }
}

/** The copy of a conversation put on screen before asking the server; true when there was one. */
internal suspend fun MainViewModel.paintOfflineCopy(conversationId: String): Boolean {
    val st = _uiState.value
    if (!st.settings.client.offlineCopy) return false
    val shown = st.activeConversationId == conversationId && st.messages.isNotEmpty()
    if (shown) return st.offlineCopyShown
    val copy = withContext(Dispatchers.IO) { offlineStore.load(st.settings.activeNodeId, conversationId) } ?: return false
    _uiState.update {
        if (it.settings.activeNodeId != st.settings.activeNodeId) it
        else it.copy(activeConversationId = conversationId, messages = copy, offlineCopyShown = true)
    }
    return true
}

/** No connection to the Mac at start: show the chat this phone had open from its copy. */
internal fun MainViewModel.showLastChatFromCopy() {
    val st = _uiState.value
    if (!st.settings.client.offlineCopy || !st.isBlankChat()) return
    val engine = myChatPrefs.getString("engine", null) ?: return
    val cid = myChatPrefs.getString("conversation", null) ?: return
    if (engine == ORCHESTRATOR) return
    viewModelScope.launch {
        val copy = withContext(Dispatchers.IO) { offlineStore.load(st.settings.activeNodeId, cid) } ?: return@launch
        _uiState.update {
            if (it.messages.isEmpty() && it.activeConversationId == null && !it.isConnected) {
                it.copy(activeEngine = engine, activeConversationId = cid, messages = copy, offlineCopyShown = true)
            } else it
        }
    }
}

/** The copy of a conversation deleted on the server. */
internal fun MainViewModel.forgetOfflineCopy(conversationId: String) {
    val node = _uiState.value.settings.activeNodeId
    viewModelScope.launch(Dispatchers.IO) { offlineStore.delete(node, conversationId) }
}

/** Nothing on screen yet: no messages, no conversation, nothing streaming. */
private fun MainUiState.isBlankChat(): Boolean = messages.isEmpty() && activeConversationId == null && !isStreaming

/** The chat shows nothing or only the local copy: the server's history is still to be fetched. */
internal fun MainUiState.needsHistory(): Boolean = messages.isEmpty() || offlineCopyShown
