package dev.sergiomoral.loro.data

import kotlinx.serialization.Serializable

/** The agent repeats the same failure while it edits (`active_run.loop_notice`, or the event `loop_suspected`). */
@Serializable
data class LoopNotice(
    val command: String = "",
    val count: Int = 0,
)
