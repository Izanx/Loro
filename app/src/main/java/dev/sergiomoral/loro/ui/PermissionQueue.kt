package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.PermissionRequestInfo

/**
 * 72: several delegated executors may ask the owner at once. The message shows one request and keeps the rest
 * behind it, in the order their tasks started; when the shown one is answered (here, elsewhere or by nobody in
 * time) or withdrawn, the next one takes its place.
 */
internal object PermissionQueue {
    /** The message with [asked] shown or queued; null when it already has it (a replay brings it back). */
    fun asked(msg: ChatMessage, asked: PermissionRequestInfo): ChatMessage? {
        val shown = msg.permissionRequest
        if (shown?.requestId == asked.requestId || msg.permissionQueue.any { it.requestId == asked.requestId }) return null
        if (shown != null && shown.resolved == null) {
            return msg.copy(permissionQueue = (msg.permissionQueue + asked).sortedBy { it.order })
        }
        return msg.copy(permissionRequest = asked)
    }

    /** [requestId] was answered: it shows how, unless another request waits to take the card. */
    fun resolved(msg: ChatMessage, requestId: String, approved: Boolean, unanswered: Boolean): ChatMessage {
        val queue = msg.permissionQueue.filterNot { it.requestId == requestId }
        val shown = msg.permissionRequest
        if (shown == null || shown.requestId != requestId) return msg.copy(permissionQueue = queue)
        if (queue.isNotEmpty()) return msg.copy(permissionRequest = queue.first(), permissionQueue = queue.drop(1))
        return msg.copy(
            permissionRequest = shown.copy(resolved = approved, sending = false, unanswered = unanswered && !approved),
            permissionQueue = queue,
        )
    }

    /** Nobody waits for [requestId] any more: the next request, if any, takes the card. */
    fun withdrawn(msg: ChatMessage, requestId: String): ChatMessage {
        val queue = msg.permissionQueue.filterNot { it.requestId == requestId }
        if (msg.permissionRequest?.requestId != requestId) return msg.copy(permissionQueue = queue)
        return msg.copy(permissionRequest = queue.firstOrNull(), permissionQueue = queue.drop(1))
    }
}
