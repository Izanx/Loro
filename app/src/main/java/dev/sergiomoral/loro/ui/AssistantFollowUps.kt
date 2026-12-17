package dev.sergiomoral.loro.ui

import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.ui.components.LocalPlanCardHost
import dev.sergiomoral.loro.ui.components.OrchestrationPlanCard

/** What follows the text of an assistant message: the files it edited, suggested replies, its plan and its versions. */
@Composable
internal fun AssistantFollowUps(
    msg: ChatMessage,
    isLastMessage: Boolean,
    onWorkspaceFile: (String) -> Unit,
    onOpenDiff: (String?) -> Unit,
    onUseOutput: (String) -> Unit,
) {
    val editedPaths = remember(msg.editedFiles, msg.steps) {
        (msg.editedFiles + extractEditedPaths(msg.steps)).distinct()
    }
    if (editedPaths.isNotEmpty()) {
        EditedFilesCard(
            editedPaths = editedPaths,
            onWorkspaceFile = onWorkspaceFile,
            onOpenDiff = onOpenDiff,
            isLastMessage = isLastMessage,
        )
    }
    if (isLastMessage && !msg.isStreaming && LocalShowSuggestedReplies.current) {
        val replies = suggestedReplies(msg.text, editedPaths.size, msg.turnOutcome)
        if (replies.isNotEmpty()) SuggestedReplyChips(replies, onPick = onUseOutput)
    }

    msg.plan?.let { plan ->  // 73: the plan, with its buttons while it waits
        val host = LocalPlanCardHost.current
        OrchestrationPlanCard(plan, waiting = isLastMessage && !msg.isStreaming && plan.waiting,
            engineName = host.engineName, onAction = host.onAction)
    }

    msg.versions?.let { set ->  // 67: the versions, compared over the whole screen
        dev.sergiomoral.loro.ui.components.OrchestrationVersionsCard(msg.id, set)
    }
}
