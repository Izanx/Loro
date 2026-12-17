package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Popup
import androidx.compose.ui.window.PopupProperties
import dev.sergiomoral.loro.ui.components.CheckpointsDialog
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/**
 * A notice about the conversation as a small chip. Its detail opens over the chat, so the text does not move and
 * nothing piles up over the composer.
 */
@Composable
private fun NoticeChip(label: String, accent: Boolean = false, detail: @Composable () -> Unit) {
    var open by rememberSaveable(label) { mutableStateOf(false) }
    val density = LocalDensity.current
    val popupWidth = (LocalConfiguration.current.screenWidthDp - 32).coerceIn(240, 728).dp
    Box {
        Surface(
            onClick = { open = !open },
            shape = RoundedCornerShape(50),
            color = GeminiSurfaceLow,
            border = BorderStroke(1.dp, if (accent) GeminiBlue.copy(alpha = 0.6f) else GeminiOutlineVariant),
        ) {
            Row(Modifier.padding(start = 12.dp, end = 6.dp, top = 5.dp, bottom = 5.dp), verticalAlignment = Alignment.CenterVertically) {
                androidx.compose.material3.Text(
                    label, style = MaterialTheme.typography.labelMedium, color = if (accent) GeminiBlue else GeminiTextMuted,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
                Icon(foldIcon(open), null, Modifier.size(16.dp), tint = GeminiTextMuted)
            }
        }
        if (open) {
            Popup(
                alignment = Alignment.TopStart,
                offset = IntOffset(0, with(density) { 34.dp.roundToPx() }),
                onDismissRequest = { open = false },
                properties = PopupProperties(focusable = true),
            ) {
                // Inside a chip row the touch size is 0; what opens from it keeps Material's 48 dp.
                Box(Modifier.width(popupWidth)) {
                    CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides 48.dp) { detail() }
                }
            }
        }
    }
}

/** Under the top bar: the branch and its changes, the team, and the notices that used to pile up over the composer. */
@Composable
internal fun MainTopStrip(state: MainUiState, viewModel: MainViewModel) {
    var checkpointsOpen by rememberSaveable { mutableStateOf(false) }
    var subagentsSheet by rememberSaveable { mutableStateOf(false) }
    val chipSubagents = lastSubagents(state.messages)
    val activeChat = state.conversations.firstOrNull { it.id == state.activeConversationId }
    val project = activeChat?.workdir?.ifBlank { state.activeWorkdir } ?: state.activeWorkdir
    // The list can carry the Git summary on a newer conversation in the same project.
    val projectChanges = activeChat?.changes ?: state.conversations.firstNotNullOfOrNull {
        it.changes.takeIf { _ -> project.isNotBlank() && it.workdir == project }
    }
    val chipChanges = projectChanges?.takeIf { !it.isEmpty && state.activeConversationId != null }
    val ownerNotice = ownerNoticeText(state.ownerNotices)
    val hasProposals = state.proposalHint.isNotEmpty() || state.skillProposalHint != null
    val hasNotices = state.compactHint != null || ownerNotice != null || hasProposals || state.taskHint != null
    // Column: the caller puts this in a Box, and two siblings there would be drawn one over the other.
    androidx.compose.foundation.layout.Column(Modifier.fillMaxWidth()) {
        if (chipChanges != null || chipSubagents.isNotEmpty() || hasNotices) {
            Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(top = 4.dp)) {
                ChangesChip(chipChanges, onClick = { viewModel.files.openDiffViewer() }, onCheckpoints = { checkpointsOpen = true }) {
                    if (chipSubagents.isNotEmpty()) SubagentsChip(chipSubagents) { subagentsSheet = true }
                    state.compactHint?.let { hint ->
                        NoticeChip("${tr("Long conversation")} · ${hint.percent} %", accent = true) { CompactHintBar(hint, viewModel) }
                    }
                    ownerNotice?.let { notice -> NoticeChip(tr("Needs your attention"), accent = true) { OwnerNoticeBar(notice, viewModel) } }
                    if (hasProposals) NoticeChip(tr("Suggestions"), accent = true) {
                        ProposalHintBar(state.proposalHint, state.skillProposalHint, viewModel)
                    }
                    state.taskHint?.let { hint -> NoticeChip(tr("Task")) { TaskHintBar(hint, viewModel) } }
                }
            }
        }
        // The orchestrator bar (team, context, versions, quotas) lives here, not over the composer.
        if (state.activeEngine == ORCHESTRATOR) Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) { OrchestratorBarSection(state, viewModel) }
    }
    if (subagentsSheet && chipSubagents.isNotEmpty()) {
        SubagentsSheet(chipSubagents, onDismiss = { subagentsSheet = false }, onDetail = {
            subagentsSheet = false
            viewModel.conversationTeam.open()
        })
    }
    state.activeConversationId?.takeIf { checkpointsOpen }?.let { conversation ->
        CheckpointsDialog(viewModel.workspace(), conversation, onDismiss = { checkpointsOpen = false })
    }
}
