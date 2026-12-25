package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.Fullscreen
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.DownloadableFile
import dev.sergiomoral.loro.data.PermissionRequestInfo
import dev.sergiomoral.loro.data.SandboxDraft
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono

// Cards inside an assistant message: Git sandbox draft, permission request and downloadable files.
@Composable
internal fun SandboxDraftCard(messageId: String, sb: SandboxDraft, onResolveSandbox: (String, String, Boolean, String) -> Unit) {
    val askWhy = LocalAskWhy.current
    var asking by androidx.compose.runtime.saveable.rememberSaveable { androidx.compose.runtime.mutableStateOf(false) }
    if (asking) {
        WhyDialog("Discard these changes?", "Discard", onDismiss = { asking = false }) { reason ->
            asking = false
            onResolveSandbox(messageId, sb.id, false, reason)
        }
    }
    var diffFullScreen by rememberMessageBoolean("sandbox_full:${sb.id}")
    var diffExpanded by rememberMessageBoolean("sandbox:${sb.id}")
    val resolved = sb.state == "applied" || sb.state == "discarded"
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = if (sb.needsApproval) "Sandbox draft · ${sb.files.size} file(s)"
                        else "Changes in a Git branch · ${sb.files.size} file(s)",
                    style = MaterialTheme.typography.labelLarge,
                    color = GeminiText
                )
                if (resolved) {
                    Text(
                        text = if (sb.state == "applied") "Applied" else "Discarded",
                        style = MaterialTheme.typography.labelSmall,
                        color = if (sb.state == "applied") GeminiSuccess else GeminiTextMuted
                    )
                }
            }
            if (sb.files.isNotEmpty()) {
                Text(
                    text = sb.files.joinToString(", "),
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = LoroMono,
                    color = GeminiTextMuted,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis
                )
            }
            if (sb.diff.isNotBlank()) {
                LoroTextButton(onClick = { diffExpanded = !diffExpanded }) {
                    Text(if (diffExpanded) "Hide diff" else "View diff")
                }
                if (diffExpanded) {
                    ColoredDiffText(
                        sb.diff,
                        Modifier
                            .fillMaxWidth()
                            .heightIn(max = 260.dp)
                            .background(GeminiBg, RoundedCornerShape(10.dp))
                            .verticalScroll(rememberScrollState())
                            .padding(8.dp)
                    )
                    LoroTextButton(onClick = { diffFullScreen = true }, autoIcon = false) {
                        Icon(Icons.Rounded.Fullscreen, contentDescription = null, modifier = Modifier.size(16.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Full screen")
                    }
                }
                if (diffFullScreen) FullScreenDiff(sb.diff) { diffFullScreen = false }
            }
            if (!sb.needsApproval) {
                Text(sb.branch, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiText)
                Text(
                    "Review it and merge it with Git, or ask any model to do it.",
                    style = MaterialTheme.typography.bodySmall,
                    color = GeminiTextMuted,
                )
            }
            if (sb.branchFailed) {
                Text(
                    "They could not be left in a branch because they touch work not yet committed (or the branch is open): approve them here.",
                    style = MaterialTheme.typography.bodySmall,
                    color = GeminiError,
                )
            }
            if (!resolved && sb.needsApproval) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    LoroTextButton(
                        onClick = { onResolveSandbox(messageId, sb.id, true, "") },
                        style = LoroButtonStyle.Primary
                    ) { Text("Apply") }
                    LoroTextButton(
                        // «Why?» first when learning from corrections is on; cancelling it keeps the changes.
                        onClick = { if (askWhy()) asking = true else onResolveSandbox(messageId, sb.id, false, "") }
                    ) { Text("Discard", color = GeminiError) }
                }
            }
        }
    }
}

@Composable
internal fun PermissionCard(messageId: String, pr: PermissionRequestInfo, queueSize: Int, onRespondPermission: (String, String, Boolean, String) -> Unit) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Icon(Icons.Rounded.Shield, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(18.dp))
                Column {
                    PermissionAskerLine(pr, queueSize)
                    androidx.compose.material3.Text(
                        text = pr.title.ifBlank { tr("Confirm action") },
                        style = MaterialTheme.typography.titleSmall,
                        color = GeminiText
                    )
                }
            }
            if (pr.detail.isNotBlank()) {
                Text(
                    text = pr.detail,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = LoroMono,
                    color = GeminiTextMuted
                )
            }
            if (pr.resolved != null) {
                Text(
                    text = when {
                        pr.resolved -> "✓ " + tr("Approved")
                        pr.unanswered -> "✕ " + tr("Denied: nobody answered in time")
                        else -> "✕ " + tr("Rejected")
                    },
                    style = MaterialTheme.typography.labelMedium,
                    color = if (pr.resolved) GeminiBlue else GeminiError
                )
            } else {
                PermissionActions(
                    pr = pr,
                    onApprove = { onRespondPermission(messageId, pr.requestId, true, "") },
                    onReject = { note -> onRespondPermission(messageId, pr.requestId, false, note) },
                )
            }
        }
    }
}

@Composable
internal fun DownloadableFilesList(
    files: List<DownloadableFile>,
    onOpenFile: (DownloadableFile) -> Unit,
    onOpenFileExternal: (DownloadableFile) -> Unit,
    onDownloadFile: (DownloadableFile) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        files.forEach { file ->
            val sizeLabel = when {
                file.size >= 1024 * 1024 -> String.format(java.util.Locale.US, "%.1f MB", file.size / (1024f * 1024f))
                file.size >= 1024 -> "${file.size / 1024} KB"
                else -> "${file.size} B"
            }
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceContainer,
                border = BorderStroke(1.dp, GeminiOutlineVariant),
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .clickable(role = Role.Button) { onOpenFile(file) }
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.weight(1f).padding(end = 8.dp)
                    ) {
                        Icon(
                            Icons.Rounded.Description,
                            contentDescription = null,
                            tint = GeminiBlue,
                            modifier = Modifier.size(20.dp)
                        )
                        Spacer(modifier = Modifier.width(10.dp))
                        Column {
                            androidx.compose.material3.Text(
                                text = file.name,
                                style = MaterialTheme.typography.titleSmall,
                                color = GeminiText,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text(
                                text = sizeLabel,
                                style = MaterialTheme.typography.labelSmall,
                                fontFamily = LoroMono,
                                color = GeminiTextMuted
                            )
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(2.dp), verticalAlignment = Alignment.CenterVertically) {
                        NamedIconButton(
                            name = tr("Open in…"),
                            onClick = { onOpenFileExternal(file) },
                            modifier = Modifier.size(48.dp)
                        ) {
                            Icon(
                                Icons.AutoMirrored.Rounded.OpenInNew,
                                contentDescription = tr("Open in…"),
                                tint = GeminiTextMuted,
                                modifier = Modifier.size(20.dp)
                            )
                        }
                        NamedIconButton(
                            name = tr("Save"),
                            onClick = { onDownloadFile(file) },
                            modifier = Modifier.size(48.dp)
                        ) {
                            Icon(
                                Icons.Rounded.Download,
                                contentDescription = tr("Save"),
                                tint = GeminiBlue,
                                modifier = Modifier.size(20.dp)
                            )
                        }
                    }
                }
            }
        }
    }
}
