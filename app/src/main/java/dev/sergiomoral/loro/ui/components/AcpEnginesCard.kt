package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.AcpAgent
import dev.sergiomoral.loro.data.AcpCatalog
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** The line under an agent's name: what starts it, whether its program is installed and whether it is added. */
internal fun acpAgentDetail(agent: AcpAgent): String = buildString {
    append(agent.command)
    append(" · ")
    append(tr(if (agent.installed) "Program installed" else "Program not installed"))
    if (agent.added) append(" · ").append(tr("Added"))
}

/** The agents the owner can add: the ones whose name another engine already uses are left out. */
internal fun acpShown(catalog: AcpCatalog): List<AcpAgent> = catalog.agents.filter { !it.taken }

/**
 * «More engines (ACP)» (block 12): the agents of the list Loro carries. Loro never installs them nor runs a
 * command sent from here: it adds one of the list, whose program the owner installed on the server computer.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AcpEnginesCard(api: LoroApiClient.Maintenance, connected: Boolean, onChanged: () -> Unit) {
    var data by remember { mutableStateOf<AcpCatalog?>(null) }
    var message by remember { mutableStateOf("") }
    var failed by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val uri = LocalUriHandler.current

    fun act(id: String, add: Boolean) {
        busy = id
        scope.launch {
            try {
                if (add) api.addAcpEngine(id) else api.removeAcpEngine(id)
                message = tr(if (add) "Engine added: you will find it with the others in the chat." else "Engine removed.")
                failed = false
                onChanged()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                message = e.message.orEmpty()
                failed = true
            }
            data = api.acpCatalog() ?: data  // a network failure must not take the card away
            busy = ""
        }
    }

    LaunchedEffect(connected) { if (connected) data = api.acpCatalog() ?: data }
    val shown = data ?: return  // an older server: no list
    SettingsCard {
        Text("More engines (ACP)", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
        PanelExplanation(tr("Agents that speak ACP (Agent Client Protocol) work in Loro without an adapter of their own. Loro does not install them: install the one you want following its page, then add it here. It asks you before anything sensitive, but Loro only decides about what the agent asks."))
        if (message.isNotEmpty()) {
            Text(message, style = MaterialTheme.typography.bodySmall, color = if (failed) GeminiError else GeminiText)
        }
        acpShown(shown).forEach { agent ->
            HorizontalDivider(color = GeminiOutlineVariant)
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("${agent.name} · ${agent.vendor}", style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                Text(acpAgentDetail(agent), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (agent.site.isNotBlank()) {
                        LoroTextButton(onClick = { runCatching { uri.openUri(agent.site) } }) { Text("How to install it") }
                    }
                    if (agent.added) {
                        LoroTextButton(onClick = { act(agent.id, add = false) }, enabled = busy.isEmpty()) { Text("Remove") }
                    } else {
                        LoroTextButton(
                            onClick = { act(agent.id, add = true) },
                            enabled = agent.installed && busy.isEmpty(),
                            style = LoroButtonStyle.Primary,
                        ) { Text("Add") }
                    }
                }
            }
        }
        SettingsNote(tr("List taken from the official ACP registry on {}.").replace("{}", shown.snapshot))
    }
}
