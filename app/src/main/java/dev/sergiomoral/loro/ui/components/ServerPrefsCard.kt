package dev.sergiomoral.loro.ui.components

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.data.ServerPrefs
import dev.sergiomoral.loro.data.ServerPrefsChoices
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr

/** The name of each kind of file that may go to the gallery. */
private val KIND_NAMES = mapOf(
    "md" to "Markdown (.md)", "html" to "Web pages (.html)", "txt" to "Plain text (.txt)", "csv" to "Tables (.csv)",
    "json" to "Data (.json)", "svg" to "Drawings (.svg)", "pdf" to "PDF (.pdf)",
)

/** Settings → Storage: which files go to the gallery and how often the databases are copied (both already in the web). */
@Composable
internal fun ServerPrefsCard(
    node: ServerNode,
    connected: Boolean,
    prefs: ServerPrefs?,
    load: () -> Unit,
    onKind: (String, Boolean) -> Unit,
    onBackup: (Int) -> Unit,
) {
    LaunchedEffect(node, connected) { if (connected) load() }
    // An older server has neither setting: nothing to show.
    if (prefs == null || !connected) return
    SettingsCard {
        Text("Files kept as artifacts")
        PanelExplanation("The new files a turn creates, of these kinds, go to the artifact gallery of the project.")
        ServerPrefsChoices.KINDS.forEach { kind ->
            SwitchRow(
                title = KIND_NAMES.getValue(kind),
                subtitle = "",
                checked = kind in prefs.artifactKinds,
                onCheckedChange = { onKind(kind, it) },
            )
        }
    }
    SettingsCard {
        Text("Encrypted backups")
        PanelExplanation("Stored in the data folder, in db_backups/programadas. The key to open them is the backup.key file.")
        LoroSegmented(
            ServerPrefsChoices.BACKUP_HOURS.map { it to tr(backupLabel(it)) }, prefs.backupEveryHours, onBackup,
        )
    }
}

private fun backupLabel(hours: Int) = when (hours) {
    0 -> "No backups"
    168 -> "Every week"
    else -> "Every day"
}
