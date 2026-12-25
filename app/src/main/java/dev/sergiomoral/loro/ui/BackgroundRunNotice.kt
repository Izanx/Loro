package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AgentStep

/** The name of the step the server opens when the agent already answered and only background tasks are left. */
internal const val BACKGROUND_WAIT_TOOL = "wait_background_subagents"

/** What the notice of a turn in another conversation says: English keys, shown through the translating [Text]. */
internal data class BackgroundRunNotice(val title: String, val stopLabel: String)

/**
 * The turn of another conversation. When it already answered and only waits for commands it left in the background
 * ([waitingBackground] > 0, a field an older server does not send: 0) the notice says so and its button ends them.
 */
internal fun backgroundRunNotice(waitingBackground: Int): BackgroundRunNotice =
    if (waitingBackground > 0) BackgroundRunNotice("Waiting for background commands in another conversation", "Stop the commands")
    else BackgroundRunNotice("Task running in another conversation", "Stop")

/** Whether the turn on screen only waits for background tasks: its «waiting» step is still open. */
internal fun waitsForBackgroundWork(isStreaming: Boolean, steps: List<AgentStep>): Boolean =
    isStreaming && steps.any { it.toolName == BACKGROUND_WAIT_TOOL && it.phase.equals("RUNNING", ignoreCase = true) }
