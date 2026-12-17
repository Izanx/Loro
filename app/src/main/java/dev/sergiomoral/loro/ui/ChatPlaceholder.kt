package dev.sergiomoral.loro.ui

/** What the chat area shows. */
enum class ChatContent { Messages, Loading, Welcome }

/**
 * An empty chat only greets once we know there is nothing to bring: while the app starts, reconnects or
 * opens a conversation, the welcome screen would flash and then be replaced by the history.
 */
fun chatContent(
    hasMessages: Boolean,
    startingUp: Boolean,
    loadingHistory: Boolean,
    refreshingAConversation: Boolean,
): ChatContent = when {
    hasMessages -> ChatContent.Messages
    startingUp || loadingHistory || refreshingAConversation -> ChatContent.Loading
    else -> ChatContent.Welcome
}
