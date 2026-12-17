package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Error
import androidx.compose.material.icons.rounded.StopCircle
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ArtifactRef
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChecklistStep
import dev.sergiomoral.loro.data.QuestionItem
import dev.sergiomoral.loro.ui.components.ColorParrot
import dev.sergiomoral.loro.ui.components.isDone
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.LoroBrandIcon

// Small parts of the bubble of an assistant message: avatar, plan, sub-agents, stop notice and system line.
@Composable
internal fun AssistantAvatar(msg: ChatMessage, isLastMessage: Boolean) {
    if (!avatarHasBubble(LoroBrandIcon)) {
        val pose = rememberSteadyParrot(messageParrotState(msg, isLastMessage))
        ColorParrot(
            state = pose,
            animated = parrotMoves(msg, isLastMessage, pose),
            // 26 dp over a 24 dp first line: one up so it stays centred on it.
            modifier = Modifier.padding(top = parrotTopInset(msg)).offset(y = (-1).dp).size(26.dp),
        )
    } else {
        Surface(
            shape = CircleShape,
            color = GeminiSurfaceContainer,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier
                .padding(top = 2.dp)
                .size(28.dp)
        ) {
            Box(contentAlignment = Alignment.Center) {
                Icon(
                    LoroBrandIcon,
                    contentDescription = null,
                    tint = if (msg.isStreaming) GeminiViolet else GeminiBlue,
                    modifier = Modifier.size(16.dp)
                )
            }
        }
    }
}

@Composable
internal fun ChecklistCard(checklist: List<ChecklistStep>) {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Text(
                text = "Progress",
                style = MaterialTheme.typography.labelSmall,
                color = GeminiBlue
            )
            checklist.forEach { st ->
                val done = st.isDone()
                val inProg = st.status.equals("in_progress", ignoreCase = true)
                val failed = st.status.equals("failed", ignoreCase = true)
                val mark = when {
                    done -> "✓"
                    inProg -> "▶"
                    failed -> "✕"
                    else -> "○"
                }
                Text(
                    text = "$mark ${st.title}",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (done) GeminiTextMuted else if (failed) GeminiError else if (inProg) GeminiBlue else GeminiText
                )
            }
        }
    }
}

@Composable
internal fun StoppedNotice() {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Icon(
                imageVector = Icons.Rounded.StopCircle,
                contentDescription = null,
                tint = GeminiTextMuted,
                modifier = Modifier.size(16.dp)
            )
            Text(
                text = "Response stopped",
                style = MaterialTheme.typography.labelMedium,
                color = GeminiTextMuted
            )
        }
    }
}

@Composable
internal fun SystemMessageNotice(text: String) {
    Box(
        modifier = Modifier.fillMaxWidth(),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            shape = CircleShape,
            color = GeminiSurfaceLow,
            border = BorderStroke(1.dp, GeminiOutlineVariant)
        ) {
            Text(
                text = text,
                style = MaterialTheme.typography.labelMedium,
                color = GeminiTextMuted,
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
            )
        }
    }
}

@Composable
internal fun ArtifactChips(artifacts: List<ArtifactRef>, onOpenArtifact: (String) -> Unit) {
    Row(
        modifier = Modifier.horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        artifacts.forEach { art ->
            Surface(
                shape = CircleShape,
                color = GeminiPrimaryContainer.copy(alpha = 0.3f),
                border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.45f)),
                modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onOpenArtifact(art.path) }
            ) {
                Text(
                    text = "📄 ${art.name}",
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiBlue,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                )
            }
        }
    }
}

@Composable
internal fun QuestionChips(questions: List<QuestionItem>, onQuickReply: (String) -> Unit) {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.4f)),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(10.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            questions.forEach { q ->
                Text(q.question, style = MaterialTheme.typography.labelMedium, color = GeminiText)
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    q.options.forEach { opt ->
                        Surface(
                            shape = CircleShape,
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { onQuickReply(opt) }
                        ) {
                            Text(
                                text = opt,
                                style = MaterialTheme.typography.labelSmall,
                                color = GeminiText,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp)
                            )
                        }
                    }
                }
            }
        }
    }
}
