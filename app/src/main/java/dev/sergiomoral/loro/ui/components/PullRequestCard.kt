package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.Pending
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.PullRequestStatus
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.launch

/** CAP-16: the branch's pull request with its CI checks, and the buttons to create and merge it (needs `gh` on the computer). */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PullRequestCard(workspace: LoroApiClient.Workspace, reload: Int = 0) {
    var found by remember(workspace, reload) { mutableStateOf<PullRequestStatus?>(null) }
    var message by remember(workspace) { mutableStateOf("") }
    var confirmMerge by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun load() = scope.launch { found = catchingNonCancellation { workspace.pullRequest() }.getOrNull() }
    androidx.compose.runtime.LaunchedEffect(workspace, reload) { load() }
    val status = found ?: return
    Surface(
        shape = RoundedCornerShape(14.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            val pr = status.pr
            when {
                !status.available -> Text(status.message, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                pr == null -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(status.message.ifBlank { tr("No pull request for this branch.") }, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                    LoroTextButton(onClick = {
                        scope.launch {
                            catchingNonCancellation { workspace.createPullRequest("") }
                                .onFailure { message = it.message.orEmpty() }
                            load()
                        }
                    }) { Text("Create pull request") }
                }
                else -> {
                    Text("#${pr.number} ${pr.title}", style = MaterialTheme.typography.titleSmall, color = GeminiText)
                    Text(
                        "${pr.branch} → ${pr.base} · ${tr(pr.state.replaceFirstChar { it.uppercase() })}" +
                            (if (pr.draft) " · ${tr("Draft")}" else "") + (if (pr.mergeable == "conflicting") " · ${tr("Has conflicts")}" else ""),
                        style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                    )
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        pr.checks.forEach { check ->
                            val (icon, tint) = when (check.state) {
                                "passed" -> Icons.Rounded.CheckCircle to GeminiSuccess
                                "failed" -> Icons.Rounded.Error to GeminiError
                                else -> Icons.Rounded.Pending to GeminiWarning
                            }
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                                Icon(icon, null, Modifier.size(14.dp), tint = tint)
                                Text(check.name, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                            }
                        }
                    }
                    if (pr.state == "open") {
                        LoroTextButton(enabled = pr.canMerge, onClick = { confirmMerge = true }) { Text("Merge") }
                    }
                }
            }
            if (message.isNotBlank()) Text(message, style = MaterialTheme.typography.labelSmall, color = GeminiError, maxLines = 3)
        }
    }
    if (confirmMerge) {
        LoroAlertDialog(
            onDismissRequest = { confirmMerge = false },
            title = { Text("Merge this pull request?") },
            text = { Text("It is squashed into the base branch on GitHub.") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    confirmMerge = false
                    scope.launch {
                        catchingNonCancellation { workspace.mergePullRequest() }.onFailure { message = it.message.orEmpty() }
                        load()
                    }
                }) { Text("Merge") }
            },
            dismissButton = { LoroTextButton(onClick = { confirmMerge = false }) { Text("Cancel") } },
        )
    }
}
