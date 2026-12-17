package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.DataUsage
import androidx.compose.material.icons.rounded.Savings
import androidx.compose.material.icons.rounded.Toll
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.OrchestrationCost
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.QuotaSpent
import dev.sergiomoral.loro.ui.LIVE_QUOTA_APPROXIMATE
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.liveQuotaWords
import dev.sergiomoral.loro.ui.liveTokenWords
import dev.sergiomoral.loro.ui.liveTokens
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import androidx.compose.material3.Text as RawText

/*
 * 71: what an orchestration cost, in tokens and (approximately) in quota, in the «Live view»: the whole block under
 * the summary, and the part of a task or a participant in its card. The same as the web (orchestrator-live.js).
 */

internal fun quotaText(quota: List<QuotaSpent>, engines: List<EngineItem>): String =
    quota.joinToString(" · ") { liveQuotaWords(it, engineNameOf(engines, it.engine)) }

/** The orchestration's cost (its «Cost» header folds it): tokens, approximate quota, each participant's part and the caps of the budget. */
@Composable
internal fun LiveCostBlock(cost: OrchestrationCost, data: OrchestrationLiveView, engines: List<EngineItem>) {
    val lanes = data.participants.associate { it.id to it.lane }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {  // under its folding «Cost» header
        CostLine(Icons.Rounded.Toll, liveTokenWords(cost.tokens, cost.inputTokens, cost.outputTokens))
        if (cost.quota.isNotEmpty()) {
            CostLine(Icons.Rounded.DataUsage, quotaText(cost.quota, engines))
            RawText(tr(LIVE_QUOTA_APPROXIMATE), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        }
        if (cost.principal.tokens > 0) {
            CostPerson(tr("Principal"), 0, liveTokenWords(cost.principal.tokens, cost.principal.inputTokens, cost.principal.outputTokens))
        }
        cost.executors.forEach { row ->
            val words = listOf(tr("${liveTokens(row.tokens)} tokens in ${row.tasks} task(s)")) +
                row.quota.map { liveQuotaWords(it, engineNameOf(engines, it.engine)) }
            CostPerson(row.id.orEmpty(), lanes[row.id] ?: 0, words.joinToString(" · "))
        }
        if (cost.otherTokens > 0) CostPerson(tr("Final review"), -1, tr("${liveTokens(cost.otherTokens)} tokens"))
        val caps = listOfNotNull(
            cost.budget.taskCapPercent.takeIf { it > 0 }?.let { tr("Cap per task: $it%") },
            cost.budget.orchestrationCapPercent.takeIf { it > 0 }?.let { tr("Cap per orchestration: $it%") },
        )
        if (caps.isNotEmpty()) CostLine(Icons.Rounded.Savings, caps.joinToString(" · "), muted = true)
        cost.budget.reached.forEach {
            RawText(tr("Cap reached for ${engineNameOf(engines, it.engine)}: no new tasks go to it"),
                style = MaterialTheme.typography.bodySmall, color = GeminiError)
        }
    }
}

@Composable
private fun CostLine(icon: ImageVector, text: String, muted: Boolean = false) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(icon, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
        RawText(text, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = if (muted) GeminiTextMuted else GeminiText)
    }
}

/** One participant's part: its name in its lane's colour (no lane: muted) and what it used. */
@Composable
private fun CostPerson(name: String, lane: Int, text: String) {
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (lane >= 0) LiveWhoTag(name, lane, Modifier.widthIn(max = 120.dp))
        else RawText(name, style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        RawText(text, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText)
    }
}

/** The cost lines of a card (a task or a participant); the caller puts them under its «Cost» title. */
@Composable
internal fun CostCardLines(tokens: Long, input: Long, output: Long, quota: List<QuotaSpent>, engines: List<EngineItem>,
                           stopped: Boolean = false) {
    if (tokens > 0) RawText(liveTokenWords(tokens, input, output), style = MaterialTheme.typography.bodySmall, color = GeminiText)
    if (quota.isNotEmpty()) {
        RawText(quotaText(quota, engines), style = MaterialTheme.typography.bodySmall, color = GeminiText)
        RawText(tr(LIVE_QUOTA_APPROXIMATE), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
    }
    if (stopped) RawText(tr("Stopped by the quota budget."), style = MaterialTheme.typography.bodySmall, color = GeminiError)
}

/** Whether a card has any cost to show. */
internal fun hasCost(tokens: Long, quota: List<QuotaSpent>, stopped: Boolean = false): Boolean =
    tokens > 0 || quota.isNotEmpty() || stopped
