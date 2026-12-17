package dev.sergiomoral.loro.ui

import android.os.SystemClock
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.vector.ImageVector
import kotlinx.coroutines.delay
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.ui.theme.LoroParrotBrandIcon

/** C-73: the poses of branding/loro-estados.html, the same as the web's `data-state` of the chat's parrot. */
internal enum class ParrotState {
    IDLE, THINKING, WORKING, WAITING, DOUBT, LISTENING, TALKING, DONE, QUOTA, ERROR
}

/** The parrot goes bare and takes poses; another icon chosen in Options keeps its bubble, without poses. */
internal fun avatarHasBubble(icon: ImageVector): Boolean = icon != LoroParrotBrandIcon

/** Only the message in progress and the last one loop; the others keep the still posture of how they ended. */
internal fun parrotLoops(message: ChatMessage, isLast: Boolean): Boolean = message.isStreaming || isLast

/** «Done» hops once when the turn ends on screen; one read from the history keeps the pose without hopping. */
internal fun parrotMoves(message: ChatMessage, isLast: Boolean, state: ParrotState): Boolean =
    parrotLoops(message, isLast) &&
        !(state == ParrotState.DONE && (message.restoredFromHistory || message.turnOutcome != ChatTurnOutcome.DONE))

private val stoppedMessageMarks = setOf(
    "(cancelled)", "(cancelado)", "(interrumpido)", "(interrupted)", "interrupted", "[request interrupted by user]",
)

private const val INTERRUPTED_BY_USER = "[request interrupted by user]"

private fun stopMark(line: String) = line.trim().removePrefix("⚠️").trim().lowercase()

/** The turn was stopped: its last line is a stop mark («(Cancelled)», «interrupted»…). */
internal fun isStoppedMessage(text: String): Boolean {
    val lastLine = stopMark(text.trim().substringAfterLast('\n'))
    return lastLine in stoppedMessageMarks || lastLine.endsWith(INTERRUPTED_BY_USER)
}

/** What the agent wrote before the stop mark of a [isStoppedMessage] text. */
internal fun withoutStopMark(text: String): String {
    val trimmed = text.trim()
    return if (stopMark(trimmed.substringAfterLast('\n')) in stoppedMessageMarks) {
        trimmed.substringBeforeLast('\n', "").trim()
    } else {
        trimmed.dropLast(INTERRUPTED_BY_USER.length.coerceAtMost(trimmed.length)).trim()
    }
}

internal fun messageParrotState(message: ChatMessage, isLast: Boolean): ParrotState {
    val text = message.text.trim()
    // The text marks only stand in for an outcome that is not known (history); a live «done» wins over a ⚠️ line.
    val fromHistory = !message.isStreaming && message.turnOutcome == null
    return when {
        message.turnOutcome == ChatTurnOutcome.CANCELLED || (fromHistory && isStoppedMessage(text)) -> ParrotState.IDLE
        message.turnOutcome == ChatTurnOutcome.QUOTA -> ParrotState.QUOTA
        message.turnOutcome == ChatTurnOutcome.ERROR || (fromHistory && hasWarningMark(text)) -> ParrotState.ERROR
        message.waitsForOwner(isLast) -> ParrotState.WAITING
        !message.isStreaming -> if (isLast) ParrotState.DONE else ParrotState.IDLE  // the last answer stays «done»
        message.hasParrotWork(text) -> ParrotState.WORKING
        message.isBetweenSteps() -> if (message.steps.lastOrNull()?.kind == "tool") ParrotState.WORKING else ParrotState.THINKING
        text.isNotEmpty() -> ParrotState.TALKING
        else -> ParrotState.THINKING
    }
}

/**
 * The status pill («Editing x.kt») is showing: a step has arrived and no text since (the text clears it). The agent is
 * still busy even if that step already ended, so the parrot must not fall back to «talking» while the pill says it works.
 */
private fun ChatMessage.isBetweenSteps(): Boolean = !statusHint.isNullOrBlank() && steps.isNotEmpty()

private fun hasWarningMark(text: String): Boolean =
    text.startsWith("⚠️") || text.substringAfterLast('\n').trimStart().startsWith("⚠️")

private fun ChatMessage.waitsForOwner(isLast: Boolean): Boolean =
    plan?.waiting == true || versions?.waiting == true || sandbox?.let { it.needsApproval && it.state == null } == true ||
        (isLast && questions.isNotEmpty()) ||
        (isStreaming && (pendingPermissionId != null || permissionRequest?.let { it.resolved == null } == true))

private fun ChatMessage.hasParrotWork(text: String): Boolean {
    val lastStep = steps.lastOrNull()
    val hasWork = steps.any { step ->
        step.kind == "tool" && (text.isEmpty() || step.phase == "RUNNING" ||
            (step === lastStep && statusHint != null && step.phase.isEmpty()))
    }
    val assigned = (statusHint != null || text.isEmpty()) && lastStep?.kind == "event" && lastStep.toolName == "orch_delegation"
    return hasWork || assigned || subagents.any { !it.done } || checklist.any { it.status.equals("in_progress", ignoreCase = true) }
}

private const val POSE_HOLD_MS = 1500L
private val liveParrotPoses = setOf(ParrotState.THINKING, ParrotState.WORKING, ParrotState.TALKING)

/**
 * While the agent works, its pose can flip between thinking, working and talking many times a second (short tools
 * one after another) and the gear blinks. A live pose stays at least [POSE_HOLD_MS] before the next live one;
 * an end or waiting pose is shown at once.
 */
@Composable
internal fun rememberSteadyParrot(target: ParrotState): ParrotState {
    var shown by remember { mutableStateOf(target) }
    var since by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(target) {
        if (target == shown) return@LaunchedEffect
        if (shown in liveParrotPoses && target in liveParrotPoses) {
            val left = POSE_HOLD_MS - (SystemClock.elapsedRealtime() - since)
            if (left > 0) delay(left)
        }
        shown = target
        since = SystemClock.elapsedRealtime()
    }
    return if (target in liveParrotPoses && shown in liveParrotPoses) shown else target
}
