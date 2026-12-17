package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.data.ConversationItem

/** CAP-1: the groups of the conversation list, in the order they are shown. */
internal enum class ConversationBucket { NEEDS, WORKING, REVIEW, PINNED, REST }

/** The server's state of a conversation: from the activity board, or what its own flags say. */
internal fun conversationState(conv: ConversationItem, activity: List<ActivityItem>): String =
    activity.firstOrNull { it.conversationId == conv.id }?.state
        ?: if (conv.running) "running" else if (conv.hasUnread) "done" else ""

/** What needs the user comes first, then what works, what waits for a review, the pinned ones and the rest. */
internal fun conversationBucket(state: String, pinned: Boolean): ConversationBucket = when {
    state == "waiting" || state == "failed" -> ConversationBucket.NEEDS
    state == "running" -> ConversationBucket.WORKING
    state == "changes" || state == "done" -> ConversationBucket.REVIEW
    pinned -> ConversationBucket.PINNED
    else -> ConversationBucket.REST
}
