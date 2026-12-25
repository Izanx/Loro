package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.CompactHint
import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.components.swipeAway
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// Notices that sit over the composer: proposals, owner notices, long conversation, task hint and a turn in another chat.
@Composable
internal fun ProposalHintBar(proposalHint: List<MemoryEntry>, skillProposalHint: String?, viewModel: MainViewModel) {
    val proposals = proposalHint
if (proposalHint.isNotEmpty() || skillProposalHint != null) {
        Surface(
            shape = RoundedCornerShape(18.dp),
            color = GeminiSurfaceContainer,
            border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.45f)),
            modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp).swipeAway { viewModel.knowledge.dismissProposalHint() }
        ) {
            Row(
                modifier = Modifier.padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    when {
                        proposals.isEmpty() -> "The agent suggests a skill: “${skillProposalHint}”"
                        proposals.size == 1 -> "The agent suggests remembering: “${proposals.first().text.replace(Regex("\\s+"), " ")}”"
                        else -> "The agent suggests remembering ${proposals.size} things"
                    },
                    modifier = Modifier.weight(1f),
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiText,
                    maxLines = 2,
                    overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                )
                LoroTextButton(onClick = { viewModel.knowledge.openKnowledge(dev.sergiomoral.loro.ui.KnowledgeTab.Proposals) }) { Text("Review") }
                NamedIconButton(name = tr("Close notice"), onClick = { viewModel.knowledge.dismissProposalHint() }) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close notice"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                }
            }
        }
    }
}

@Composable
internal fun OwnerNoticeBar(notice: String, viewModel: MainViewModel) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.45f)),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp).swipeAway { viewModel.orchestratorConfig.dismissOwnerNotices() }
    ) {
        Row(
            modifier = Modifier.padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                notice,
                modifier = Modifier.weight(1f),
                style = MaterialTheme.typography.labelMedium,
                color = GeminiText,
                maxLines = 2,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
            )
            LoroTextButton(onClick = { viewModel.orchestratorConfig.reviewOwnerNotices() }) { Text("Review") }
            NamedIconButton(name = tr("Close notice"), onClick = { viewModel.orchestratorConfig.dismissOwnerNotices() }) {
                Icon(Icons.Rounded.Close, contentDescription = tr("Close notice"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
            }
        }
    }
}

@Composable
internal fun CompactHintBar(hint: CompactHint, viewModel: MainViewModel) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp).swipeAway { viewModel.dismissCompactHint() }
    ) {
        Row(
            modifier = Modifier.padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                "Long conversation: ${hint.tokens / 1000}k tokens (${hint.percent} %)",
                modifier = Modifier.weight(1f),
                style = MaterialTheme.typography.labelMedium,
                color = GeminiTextMuted
            )
            if (!hint.canCompact) {
                LoroTextButton(onClick = { viewModel.dismissCompactHint(); viewModel.openRelay() }) { Text("Another agent") }
            }
            LoroTextButton(onClick = { viewModel.shortenConversation() }) {
                Text(if (hint.canCompact) "Compact" else "New conversation")
            }
            NamedIconButton(name = tr("Close notice"), onClick = { viewModel.dismissCompactHint() }) {
                Icon(Icons.Rounded.Close, contentDescription = tr("Close notice"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
            }
        }
    }
}

@Composable
internal fun TaskHintBar(hint: String, viewModel: MainViewModel) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp).swipeAway { viewModel.dismissTaskHint() }
    ) {
        Row(
            modifier = Modifier.padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                if (hint == "edits") "The agent edited files." else "This work can continue with another agent.",
                modifier = Modifier.weight(1f),
                style = MaterialTheme.typography.labelMedium,
                color = GeminiTextMuted
            )
            LoroTextButton(onClick = { viewModel.openRelay() }) { Text("Continue") }
            NamedIconButton(name = tr("Close notice"), onClick = { viewModel.dismissTaskHint() }) {
                Icon(Icons.Rounded.Close, contentDescription = tr("Close notice"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
            }
        }
    }
}

@Composable
internal fun BackgroundRunBar(run: ActiveRunInfo, viewModel: MainViewModel) {
    val notice = backgroundRunNotice(run.waitingBackground)
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.5f)),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp)
    ) {
        Row(
            modifier = Modifier.padding(start = 14.dp, end = 6.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            CircularProgressIndicator(color = GeminiBlue, strokeWidth = 2.dp, modifier = Modifier.size(14.dp))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(notice.title, style = MaterialTheme.typography.labelLarge, color = GeminiText)
                Text(
                    run.prompt.ifBlank { run.status }.take(80),
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiTextMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
            LoroTextButton(onClick = { viewModel.followBackgroundRun() }) { Text("Follow") }
            Spacer(Modifier.width(6.dp))
            LoroTextButton(style = LoroButtonStyle.Danger, onClick = { viewModel.stopBackgroundRun() }) { Text(notice.stopLabel) }
        }
    }
}
