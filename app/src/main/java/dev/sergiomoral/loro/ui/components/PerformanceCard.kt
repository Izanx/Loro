package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.EngineProcess
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.data.formatPerformanceMemory
import dev.sergiomoral.loro.data.formatPerformanceNumber
import dev.sergiomoral.loro.data.formatPerformanceUptime
import dev.sergiomoral.loro.ui.PerformanceState
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import java.util.Locale

@Composable
internal fun PerformanceCard(
    node: ServerNode,
    connected: Boolean,
    state: PerformanceState,
    refresh: (EngineProcess?) -> Unit,
) {
    val data = state.snapshot.takeIf { state.node == node && connected }
    val busy = state.loading && state.node == node
    var pending by remember(node, connected) { mutableStateOf<EngineProcess?>(null) }
    val locale = AppLanguage.locale
    LaunchedEffect(node, connected) { if (connected) refresh(null) }
    SettingsCard {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Performance", style = MaterialTheme.typography.titleSmall)
            LoroTextButton(onClick = { refresh(null) }, enabled = connected && !busy) { Text("Refresh") }
        }
        if (data == null) {
            SettingsNote(if (connected && !(state.node == node && state.failed)) "Checking…" else "Could not load performance data.")
        } else {
            SettingsNote(processMetrics(data.server.rssBytes, data.server.cpuPercent, locale))
            if (data.memoryWarning) {
                val limit = formatPerformanceMemory(data.memoryWarningBytes, locale)
                Text("Server memory is above $limit.", color = GeminiError, style = MaterialTheme.typography.bodySmall)
            }
            if (data.engines.isEmpty()) SettingsNote("No engine processes detected.")
            data.engines.forEach { engine ->
                HorizontalDivider()
                PerformanceEngineRow(engine, locale, busy) { pending = engine }
            }
        }
    }
    pending?.let { engine ->
        LoroAlertDialog(
            onDismissRequest = { pending = null },
            title = { Text("Restart this engine?") },
            text = { Text("The idle process will stop. Loro starts the engine again when needed.") },
            dismissButton = { LoroTextButton(onClick = { pending = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(
                    onClick = {
                        pending = null
                        refresh(engine)
                    },
                    style = LoroButtonStyle.Danger,
                    enabled = !busy,
                ) { Text("Restart") }
            },
        )
    }
}

@Composable
private fun PerformanceEngineRow(engine: EngineProcess, locale: Locale, busy: Boolean, restart: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        androidx.compose.material3.Text("${engine.engine} · PID ${engine.pid}", style = MaterialTheme.typography.titleSmall)
        val turn = when (engine.inTurn) {
            true -> tr("In progress")
            false -> tr("Idle")
            null -> tr("Turn status unknown")
        }
        val metrics = processMetrics(engine.rssBytes, engine.cpuPercent, locale)
        SettingsNote("$metrics · ${formatPerformanceUptime(engine.uptimeSeconds)} · $turn")
        engine.conversationId?.let { SettingsNote("Conversation $it") }
        if (engine.restartAllowed) {
            LoroTextButton(onClick = restart, enabled = !busy, style = LoroButtonStyle.Danger) { Text("Restart") }
        }
    }
}

private fun processMetrics(rss: Long, cpu: Double, locale: Locale): String =
    "${formatPerformanceMemory(rss, locale)} · CPU ${formatPerformanceNumber(cpu, locale)} %"
