package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.PlaylistAddCheck
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.OrchestrationPlan
import dev.sergiomoral.loro.data.OrchestrationPlanItem
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import androidx.compose.material3.Text as RawText

/** 73: what the user does with a plan waiting for an answer. */
enum class PlanAction { Approve, Change, Cancel }

/** What the chat gives the plan cards of its messages: engine names and what each button does. */
internal class PlanCardHost(val engineName: (String) -> String = { it }, val onAction: (PlanAction) -> Unit = {})

internal val LocalPlanCardHost = staticCompositionLocalOf { PlanCardHost() }

/** The status line of a plan, in English (the caller translates it). */
internal fun planStatusText(plan: OrchestrationPlan): String = when (plan.status) {
    "approved" -> "Plan approved"
    "cancelled" -> "Plan cancelled"
    "replaced" -> "Plan changed"
    else -> "Waiting for your answer"
}

/**
 * 73: any message other than «Go ahead» replaces the plan waiting for an answer (the server marks it «replaced»),
 * so its card says «Plan changed» right away, not only after reopening the conversation. [except] keeps one message.
 */
internal fun withWaitingPlansReplaced(messages: List<ChatMessage>, except: String? = null): List<ChatMessage> =
    if (messages.none { it.id != except && it.plan?.waiting == true }) messages
    else messages.map { m -> if (m.id != except && m.plan?.waiting == true) m.copy(plan = m.plan.copy(status = "replaced")) else m }

/** The tasks of a plan grouped by step, in order: tasks of the same step may run at the same time. */
internal fun planSteps(plan: OrchestrationPlan): List<Pair<Int, List<OrchestrationPlanItem>>> =
    plan.items.groupBy { it.step }.toList()

/** «executor · engine · model», without empty parts; null when nobody can take the task now. */
internal fun planWho(item: OrchestrationPlanItem, engineName: (String) -> String): String? =
    listOf(item.executorId, item.engine.takeIf { it.isNotBlank() }?.let(engineName).orEmpty(), ModelNames.current(item.model))
        .filter { it.isNotBlank() }.joinToString(" · ").ifBlank { null }

/**
 * 73: the plan as a card under the principal's answer: its tasks by step, the engine of each and the estimated
 * rounds. While it waits ([waiting]), «Go ahead», «Change» and «Cancel».
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun OrchestrationPlanCard(
    plan: OrchestrationPlan,
    waiting: Boolean,
    engineName: (String) -> String,
    onAction: (PlanAction) -> Unit,
) {
    if (plan.items.isEmpty()) return
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (waiting) GeminiBlue.copy(alpha = 0.5f) else GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(Icons.AutoMirrored.Rounded.PlaylistAddCheck, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(18.dp))
                Text("Plan", Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = GeminiText, fontWeight = FontWeight.SemiBold)
                Text(planStatusText(plan), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            }
            planSteps(plan).forEach { (step, items) ->
                val together = if (items.size > 1) " · " + tr("at the same time") else ""
                RawText(tr("Step $step") + together, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                items.forEach { item -> PlanItemRow(item, engineName) }
            }
            Text("Estimated rounds: ${plan.rounds} of ${plan.maxRounds}", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            if (waiting) {
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    LoroTextButton(onClick = { onAction(PlanAction.Approve) }, style = LoroButtonStyle.Primary) { Text("Go ahead") }
                    LoroTextButton(onClick = { onAction(PlanAction.Change) }) { Text("Change") }
                    LoroTextButton(onClick = { onAction(PlanAction.Cancel) }, style = LoroButtonStyle.Danger) { Text("Cancel") }
                }
            }
        }
    }
}

@Composable
private fun PlanItemRow(item: OrchestrationPlanItem, engineName: (String) -> String) {
    Surface(shape = RoundedCornerShape(10.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant.copy(alpha = 0.6f)),
        modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            RawText(item.n.toString(), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
            Column(Modifier.weight(1f)) {
                // The principal's own words: never translated.
                RawText(item.title, style = MaterialTheme.typography.bodySmall, color = GeminiText)
                val who = planWho(item, engineName)
                if (who != null) {
                    RawText(who, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                } else {
                    Text("No executor available now", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
                item.after.orEmpty().takeIf { it.isNotEmpty() }?.let { numbers ->  // 74: the tasks it waits for
                    RawText(tr("Waits for: ${numbers.joinToString(", ")}"), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                }
                if (item.unavailable.isNotBlank()) {
                    RawText(item.unavailable, style = MaterialTheme.typography.labelSmall, color = GeminiWarning)
                }
            }
        }
    }
}
