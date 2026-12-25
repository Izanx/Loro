package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.util.ModelNames
import dev.sergiomoral.loro.ui.rememberPersistentBoolean
import androidx.compose.ui.semantics.Role

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.widthIn
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.ParticipantQuota
import dev.sergiomoral.loro.data.ParticipantQuotas
import dev.sergiomoral.loro.data.QuotaItem
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** One participant of the orchestrator as it is drawn: its model name and the quota that counts for it. */
internal data class QuotaBarEntry(val label: String, val quota: ParticipantQuota?)

/** The principal first, then every executor of the profile, each with the quota the server gave it. */
internal fun quotaBarEntries(profile: OrchestratorProfile, quotas: ParticipantQuotas?): List<QuotaBarEntry> {
    fun name(engine: String, model: String) = ModelNames.current(model).ifBlank { engine }
    val principal = QuotaBarEntry(name(profile.principal.engine, profile.principal.model), quotas?.principal)
    val executors = profile.executors.map { QuotaBarEntry(name(it.engine, it.model), quotas?.executors?.get(it.id)) }
    return listOf(principal) + executors
}

/** What a screen reader says about one bar. */
internal fun ParticipantQuota?.describe(label: String): String {
    val percent = this?.percent ?: return "$label: ${tr("No quota data")}"
    val reset = QuotaItem(group = "", window = "", resetAt = this?.resetAt.orEmpty()).resetLabel()
    val reserve = if (this?.belowReserve == true) {
        ", ${tr("Below its reserve")}" + (fallsTo?.let { ", " + tr("Its work goes to $it") } ?: "")
    } else ""
    return "$label: $percent%${reset?.let { ", ${tr(it)}" }.orEmpty()}$reserve"
}

/** The participants with the same model and the same quota collapse into one line: four «haiku» at 82 % are one. */
internal fun List<QuotaBarEntry>.distinctByQuota(): List<QuotaBarEntry> =
    distinctBy { listOf(it.label, it.quota?.percent, it.quota?.window, it.quota?.group, it.quota?.resetAt) }

/** What the model pill shows in the orchestrator: the quota of the principal and of each executor, none repeated. */
@Composable
internal fun OrchestratorQuotasSheet(entries: List<QuotaBarEntry>, onConfigure: () -> Unit, onDismiss: () -> Unit) {
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Quota") },
        text = {
            // The same look as the «Usage limits» of a normal conversation: model, then its window, percent, bar and reset.
            androidx.compose.foundation.layout.Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                entries.distinctByQuota().forEach { entry ->
                    val quota = entry.quota
                    androidx.compose.foundation.layout.Column(
                        Modifier.clearAndSetSemantics { contentDescription = quota.describe(entry.label) },
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        // The model name is the user's, shown as it is.
                        androidx.compose.material3.Text(
                            text = entry.label + if (quota?.belowReserve == true) " ⚠" else "",
                            style = MaterialTheme.typography.labelMedium,
                            color = if (quota?.belowReserve == true) GeminiWarning else GeminiTextMuted,
                        )
                        if (quota?.percent == null) Text("No quota data", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                        else androidx.compose.material3.Surface(
                            shape = androidx.compose.foundation.shape.RoundedCornerShape(16.dp),
                            color = dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer,
                            border = androidx.compose.foundation.BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            androidx.compose.foundation.layout.Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                SheetQuotaRow(QuotaItem(quota.group.orEmpty(), quota.window.orEmpty(), quota.percent, quota.resetAt.orEmpty()))
                                if (quota.belowReserve) {
                                    androidx.compose.material3.Text(
                                        tr("Below its reserve") + " (${quota.reserve}%)" + (quota.fallsTo?.let { " · " + tr("Its work goes to $it") } ?: ""),
                                        style = MaterialTheme.typography.bodySmall, color = GeminiWarning,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { LoroTextButton(onClick = onConfigure) { Text("Orchestrator settings") } },
        dismissButton = { LoroTextButton(onClick = onDismiss) { Text("Close") } },
    )
}

/** CAP-28, in the orchestrator settings: bar, window and percent under a member; a tap shows when it resets.
 * Under its reserve it says so and who takes its work. */
@Composable
internal fun ParticipantQuotaLine(quota: ParticipantQuota?, modifier: Modifier = Modifier) {
    quota ?: return
    var showReset by rememberPersistentBoolean("quota_reset_detail", false)
    androidx.compose.foundation.layout.Column(modifier.clickable(role = Role.Button) { showReset = !showReset }) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            val percent = quota.percent
            Box(Modifier.width(48.dp).height(4.dp).clip(CircleShape).background(GeminiOutlineVariant)) {
                if (percent != null) {
                    Box(Modifier.fillMaxHeight().fillMaxWidth(percent.coerceIn(0, 100) / 100f).background(quotaColor(percent)))
                }
            }
            androidx.compose.material3.Text(
                if (percent == null) tr("No quota data")
                else listOfNotNull(QuotaItem(quota.group.orEmpty(), quota.window.orEmpty()).displayLabel().ifBlank { null }, "$percent%")
                    .joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
            )
        }
        if (showReset) QuotaItem(group = "", window = "", resetAt = quota.resetAt.orEmpty()).resetLabel()?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        }
        if (quota.belowReserve) {
            val goesTo = quota.fallsTo
            androidx.compose.material3.Text(
                tr("Below its reserve") + " (${quota.reserve}%)" + (goesTo?.let { " · " + tr("Its work goes to $it") } ?: ""),
                style = MaterialTheme.typography.bodySmall, color = GeminiWarning,
            )
        }
    }
}
