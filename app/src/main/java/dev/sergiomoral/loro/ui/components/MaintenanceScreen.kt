package dev.sergiomoral.loro.ui.components

import android.content.Context
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.rounded.Close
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.News
import dev.sergiomoral.loro.data.StorageRow
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

private fun storageName(id: String): String = when (id) {
    "attachments" -> "Attached files"
    "logs" -> "Server logs"
    "removed_copies" -> "Changes of removed copies"
    else -> "Previous versions of skills"
}

internal fun sizeText(bytes: Long): String = when {
    bytes < 1024 -> "$bytes B"
    bytes < 1024 * 1024 -> "%.1f KB".format(java.util.Locale.ROOT, bytes / 1024.0)
    else -> "%.1f MB".format(java.util.Locale.ROOT, bytes / (1024.0 * 1024.0))
}

/** What the server leaves behind, with a button to clear each kind, and the diagnostic report. */
@Composable
fun MaintenanceScreen(api: LoroApiClient.Maintenance, scrolls: Boolean = true) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var rows by remember { mutableStateOf(emptyList<StorageRow>()) }
    var status by remember { mutableStateOf("") }
    var clearing by remember { mutableStateOf<StorageRow?>(null) }
    var news by remember { mutableStateOf<News?>(null) }

    fun act(block: suspend () -> Unit) {
        scope.launch {
            try {
                status = ""
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = e.message.orEmpty()
            }
        }
    }

    val saveReport = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/plain")) { uri ->
        if (uri != null) act {
            val report = api.diagnostics()
            context.contentResolver.openOutputStream(uri)?.use { it.write(report.toByteArray()) }
            status = "Report saved."
        }
    }

    LaunchedEffect(Unit) { act { rows = api.storage() } }

    // Lives inside the Ajustes page (its top bar gives the title and the back arrow), not as a layer of its own.
    // Inside a page that already scrolls (Storage, under the server card) it is one more block, not a second scroll.
    val area = if (scrolls) Modifier.fillMaxSize().verticalScroll(rememberScrollState()) else Modifier.fillMaxWidth()
    Column(area, verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Conversations, projects and knowledge are never removed here.",
            style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
        rows.forEach { row ->
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                androidx.compose.material3.Text(
                    "${tr(storageName(row.id))} · ${sizeText(row.bytes)}", Modifier.weight(1f), color = GeminiText,
                )
                LoroTextButton(onClick = { clearing = row }, enabled = row.files > 0, style = LoroButtonStyle.Danger) {
                    Text("Clear")
                }
            }
        }
        LoroTextButton(onClick = { saveReport.launch("loro-diagnostico.txt") }) { Text("Save diagnostic report") }
        LoroTextButton(onClick = { act { news = api.news() } }) { Text("What is new") }
        if (status.isNotEmpty()) Text(status, color = GeminiError)
    }

    clearing?.let { row ->
        ConfirmGitDialog("Clear?", storageName(row.id), "Clear", onDismiss = { clearing = null }) {
            clearing = null
            act { rows = api.clean(row.id) }
        }
    }
    news?.let { NewsDialog(it) { news = null } }
}

@Composable
private fun NewsDialog(news: News, onDismiss: () -> Unit) {
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("What is new") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                news.items.forEach { androidx.compose.material3.Text("• $it") }
            }
        },
        confirmButton = { LoroTextButton(onClick = onDismiss) { Text("Close") } },
    )
}

/** Shows what is new once after each update. */
@Composable
fun NewsOnce(connected: Boolean, api: () -> LoroApiClient.Maintenance) {
    val context = LocalContext.current
    var news by remember { mutableStateOf<News?>(null) }
    LaunchedEffect(connected) {
        if (!connected) return@LaunchedEffect
        val latest = catchingNonCancellation { api().news() }.getOrNull() ?: return@LaunchedEffect
        val seen = context.getSharedPreferences("news", Context.MODE_PRIVATE)
        if (latest.id.isNotEmpty() && seen.getString("seen", "") != latest.id) news = latest
    }
    news?.let { shown ->
        NewsDialog(shown) {
            context.getSharedPreferences("news", Context.MODE_PRIVATE).edit().putString("seen", shown.id).apply()
            news = null
        }
    }
}
