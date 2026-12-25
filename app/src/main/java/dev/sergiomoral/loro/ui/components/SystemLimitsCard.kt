package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.padding
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.SystemLimits
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** The modes, in the order shown: (value, label). */
internal val limitsModes = listOf("team" to "Only the posts in Bots", "all" to "Every turn", "off" to "Nobody")

/** «1 time», «3 times». */
internal fun timesText(count: Int): String = if (count == 1) tr("1 time") else tr("{} times").replace("{}", count.toString())

/** The line under the title: whether the system can hold engines on the server computer, and why not. */
internal fun limitsStatus(data: SystemLimits): String {
    val where = mapOf("macos" to "macOS", "linux" to "Linux", "windows" to "Windows")[data.platform] ?: data.platform
    return if (data.available) tr("Available on the server computer ({}).").replace("{}", where)
    else "${tr("Not available on the server computer")}: ${data.reason}"
}

/**
 * «System limits» (block 13): the operating system holds the engines (folders, secrets and, on macOS, the network).
 * Tightening works from the phone; loosening only from the server computer (the server says so).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun SystemLimitsCard(api: LoroApiClient.Maintenance, connected: Boolean) {
    var data by remember { mutableStateOf<SystemLimits?>(null) }
    var message by remember { mutableStateOf("") }
    var host by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()

    fun change(key: String, value: JsonPrimitive) {
        scope.launch {
            try {
                data = api.changeSystemLimits(buildJsonObject { put(key, value) })
                message = ""
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                message = e.message.orEmpty()
                data = api.systemLimits() ?: data  // a network error must not make the card vanish (REV10-B9)
            }
        }
    }

    LaunchedEffect(connected) { if (connected) data = api.systemLimits() ?: data }
    val shown = data ?: return  // an older server
    SettingsCard {
        Text("System limits", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
        PanelExplanation(tr("The operating system itself holds the engines: they write only in the folder of their turn (or its copy), cannot read your keys, other engines' logins or Loro's data, and cannot change their own settings. After a turn reads a web page or another party's tool, Loro's Git and project commands ask you first."))
        Text(limitsStatus(shown), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        if (message.isNotEmpty()) Text(message, style = MaterialTheme.typography.bodySmall, color = GeminiError)
        if (shown.available) {
            Text("Who is held", style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                limitsModes.forEach { (value, label) ->
                    LoroTextButton(
                        onClick = { change("mode", JsonPrimitive(value)) },
                        style = if (shown.mode == value) LoroButtonStyle.Primary else LoroButtonStyle.Tonal,
                    ) { Text(label) }
                }
            }
        }
        if (!shown.networkAvailable) SettingsNote(postsNetwork(shown))
        if (shown.networkAvailable) {
            SwitchRow(
                title = "Limit the network",
                subtitle = "A held engine reaches only its maker's services and the sites you allow; this computer's own addresses stay open. Not GitHub: a held engine cannot publish. macOS only.",
                checked = shown.network,
                onCheckedChange = { change("network", JsonPrimitive(it)) },
            )
            SettingsNote(postsNetwork(shown))
            Text("Sites you allow", style = MaterialTheme.typography.bodyMedium, color = GeminiText)
            shown.allowedHosts.forEach { allowed ->
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(allowed, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    LoroTextButton(onClick = { change("remove_host", JsonPrimitive(allowed)) }) { Text("Remove") }
                }
            }
            Text(shown.defaultHosts.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            // Same look as the other fields with their action (Model of the helper): the button inside, on the right.
            val allow = { if (host.isNotBlank()) { change("allow_host", JsonPrimitive(host.trim())); host = "" } }
            LoroTextField(
                value = host,
                onValueChange = { host = it.replace("\n", "").take(253) },
                modifier = Modifier.fillMaxWidth(),
                placeholder = { Text("pypi.org") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { allow() }),
                trailingIcon = if (host.isNotBlank()) {
                    { LoroTextButton(onClick = allow, modifier = Modifier.padding(end = 6.dp)) { Text("Allow") } }
                } else null,
            )
            if (shown.blocked.isNotEmpty()) {
                Text("Recently blocked", style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                shown.blocked.forEach { blocked ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        val who = if (blocked.who.isNotBlank()) " · " + tr("asked by {}").replace("{}", blocked.who) else ""
                        Text("${blocked.host} · ${timesText(blocked.count)}$who", Modifier.weight(1f),
                            style = MaterialTheme.typography.bodySmall, color = GeminiText)
                        LoroTextButton(onClick = { change("allow_host", JsonPrimitive(blocked.host)) }) { Text("Allow") }
                    }
                }
            }
        }
        SettingsNote(tr("Loosening these limits is only possible from the server computer."))
    }
}

/** Only the proxy keeps a post from publishing for certain, and it exists only where the system can hold the network. */
internal fun postsNetwork(limits: SystemLimits): String =
    if (limits.networkAvailable && limits.mode != "off") {
        "The posts of Bots always go through it, even with this off: it is how Loro makes sure they cannot publish. Only a post you give a free network skips it."
    } else {
        "Here nothing limits the network of a post: Loro closes Git's push to it, but an agent could get around that. Write in its instructions what it may not do."
    }
