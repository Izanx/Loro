package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ConversationNotes
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update

// 54: a conversation's notes, its summary and a new title. Functions of MainViewModel.

internal suspend fun MainViewModel.loadNotes(conversationId: String): Result<ConversationNotes> {
    val s = uiState.value.settings
    return catchingNonCancellation { api.conversationNotes(activeBaseUrl(s), s.apiToken, conversationId) }
}

internal suspend fun MainViewModel.saveNotes(conversationId: String, notes: String, includeNotes: Boolean): Result<ConversationNotes> {
    val s = uiState.value.settings
    return catchingNonCancellation { api.saveConversationNotes(activeBaseUrl(s), s.apiToken, conversationId, notes, includeNotes) }
}

/** [useModel]: a small turn of the engine; otherwise a local summary that costs nothing. */
internal suspend fun MainViewModel.summarize(conversationId: String, useModel: Boolean): Result<ConversationNotes> {
    val s = uiState.value.settings
    return catchingNonCancellation { api.summarizeConversation(activeBaseUrl(s), s.apiToken, conversationId, useModel) }
}

internal suspend fun MainViewModel.regenerateTitle(conversationId: String, useModel: Boolean): Result<String> {
    val s = uiState.value.settings
    return catchingNonCancellation { api.regenerateConversationTitle(activeBaseUrl(s), s.apiToken, conversationId, useModel).title }
        .onSuccess { title ->
            _uiState.update { st -> st.copy(conversations = st.conversations.map { if (it.id == conversationId) it.copy(title = title) else it }) }
        }
}
