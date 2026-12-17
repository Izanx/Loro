package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.ServerQueueItem
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

/**
 * C-105: the server started a message queued for this orchestration (maybe from another client): show it and
 * follow its turn by the orchestration's own events, as after a drop.
 */
internal fun MainViewModel.followQueuedOrchestration(item: ServerQueueItem) {
    val st = _uiState.value
    if (st.activeConversationId != item.conversationId || st.isStreaming || orchestrator.orchestrationJob?.isActive == true) return
    val base = activeBaseUrl(st.settings).trim().trimEnd('/')
    _uiState.update {
        it.copy(messages = it.messages + ChatMessage(
            id = UUID.randomUUID().toString(), role = MessageRole.USER, text = item.prompt,
            imageNames = item.attachments.filterNot { a -> a.isImage }.map { a -> a.filename },
            remoteImageUrls = item.attachments.filter { a -> a.isImage }.map { a -> "$base/files/${a.id}" to a.filename },
        ))
    }
    activeTurnStartMs = System.currentTimeMillis()
    orchestrator.orchestrationJob = viewModelScope.launch { orchestrator.followOrchestration(item.conversationId, null, reattach = true) }
}
