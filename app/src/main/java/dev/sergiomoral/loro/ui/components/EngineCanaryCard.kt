package dev.sergiomoral.loro.ui.components

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import dev.sergiomoral.loro.data.AutomationSetting
import dev.sergiomoral.loro.data.CanaryEngine
import dev.sergiomoral.loro.data.CanaryStatus
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** «Claude Code 2.1.332 · Understood»: an engine and what the last check said about it. */
internal fun canaryLine(engine: CanaryEngine): String {
    val said = when (engine.verdict) {
        "ok" -> tr("Understood")
        "changed" -> tr("Its output changed")
        "broken" -> tr("Loro does not understand it")
        else -> when (engine.refused) {
            "quota" -> tr("Not checked: out of quota")
            "auth" -> tr("Not checked: not signed in")
            "low_quota" -> tr("Not checked: little quota left")
            "busy" -> tr("Not checked: it was working for you")
            "network" -> tr("Not checked: no connection to the engine")
            else -> tr("Not checked")
        }
    }
    return listOf("${engine.name} ${engine.version}".trim(), said).filter { it.isNotBlank() }.joinToString(" · ")
}

/** The compatibility check: its switch, the last result of each engine and «Check now». A server without it shows nothing. */
@Composable
internal fun EngineCanaryCard(
    setting: AutomationSetting,
    status: CanaryStatus?,
    onChange: (Boolean) -> Unit,
    onLoad: () -> Unit,
    onRun: () -> Unit,
) {
    val on = setting.engineCanary ?: return
    LaunchedEffect(Unit) { onLoad() }
    SettingsCard {
        SwitchRow(
            title = "Check every night that Loro understands the engines",
            subtitle = "Each installed engine answers two short fixed requests in an empty folder. If Loro stops understanding one, or its output changes after an update, you get a note in «Waiting for you». It uses a little quota every day.",
            checked = on,
            onCheckedChange = onChange,
        )
        status?.engines?.forEach { engine ->
            val alarm = engine.verdict == "broken" || engine.verdict == "changed"
            // Already in the owner's language (and the engine's name stays as it is).
            androidx.compose.material3.Text(
                canaryLine(engine), style = MaterialTheme.typography.bodySmall, color = if (alarm) GeminiError else GeminiTextMuted,
            )
        }
        if (status?.running == true) SettingsNote("Checking the engines…")
        LoroTextButton(onClick = onRun, enabled = status?.running != true) { Text("Check now") }
    }
}
