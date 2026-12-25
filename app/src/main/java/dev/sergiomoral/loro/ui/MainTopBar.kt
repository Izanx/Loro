package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Menu
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.vectorResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.components.OrchestratorIcon
import dev.sergiomoral.loro.ui.components.ServerNodeIcon
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimary
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** The top bar of the chat: menu, connection chip, project tools, audio and the actions menu. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun MainTopBar(
    viewModel: MainViewModel,
    ui: MainScreenUi,
    activeNode: ServerNode,
    looksConnected: Boolean,
    startingUp: Boolean,
    showTools: Boolean,
    showAudio: Boolean,
    isOrchestrator: Boolean,
    autoReadTts: Boolean,
    autoSpeakOnVoice: Boolean,
    isVoiceTurnActive: Boolean,
    isStreaming: Boolean,
    isSpeaking: Boolean,
    safeMode: Boolean,
    pendingTotal: Int,
    onOpenDrawer: () -> Unit,
) {
    TopAppBar(
        colors = TopAppBarDefaults.topAppBarColors(containerColor = Color.Transparent),
        navigationIcon = {
            NamedIconButton(
                name = tr("Menu"),
                onClick = {
                    viewModel.refreshContext()
                    onOpenDrawer()
                }
            ) {
                Icon(Icons.Rounded.Menu, contentDescription = tr("Menu"), tint = GeminiText)
            }
        },
        title = {
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                TopBarConnectionChip(activeNode, looksConnected, startingUp, viewModel, ui)
            }
        },
        actions = {
            if (looksConnected) {
                ProjectToolbarButton(ImageVector.vectorResource(R.drawable.ic_folder_data), "Set working location") {
                    viewModel.openFolderBrowser()
                }
                // Files, Diffs and Terminal live together in one tools screen.
                if (showTools) ProjectToolbarButton(Icons.Rounded.Code, "Project tools") {
                    viewModel.files.openDiffViewer(null)
                }
            }
            if (isOrchestrator) {
                // Only in orchestrator mode: the Worktree of the orchestration on screen (its settings are one button away), or the settings when there is none yet.
                ProjectToolbarButton(OrchestratorIcon, "Orchestrator Worktree") {
                    if (orchestratorButtonOpensWorktree(true, viewModel.uiState.value.activeConversationId)) viewModel.orchestrationLive.open()
                    else viewModel.orchestratorConfig.openOrchestratorConfig()
                }
            }
            val audioState = resolveToolbarAudioState(
                autoReadTts = autoReadTts,
                autoSpeakOnVoice = autoSpeakOnVoice,
                isVoiceTurnActive = isVoiceTurnActive,
                isStreaming = isStreaming,
                isSpeaking = isSpeaking
            )
            if (showAudio || audioState.isActive) {
                TopBarAudioButton(audioState, viewModel)
            }
            TopBarMoreButton(safeMode, pendingTotal, ui)
        }
    )
}

@Composable
internal fun TopBarConnectionChip(
    activeNode: ServerNode,
    looksConnected: Boolean,
    startingUp: Boolean,
    viewModel: MainViewModel,
    ui: MainScreenUi,
) {
    val nodeName = activeNode.displayName
    // Neutral until the first answer: it is not "offline" while we have not tried yet.
    val statusTint = if (looksConnected) GeminiSuccess else if (startingUp) GeminiTextMuted else GeminiError
    Surface(
        shape = CircleShape,
        color = GeminiSurfaceLow.copy(alpha = 0.90f),
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) {
            viewModel.refreshContext()
            ui.showServerConnectionSheetState.value = true
        }
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(7.dp)
        ) {
            ServerNodeIcon(
                iconId = activeNode.icon,
                tint = statusTint,
                modifier = Modifier.size(15.dp),
                contentDescription = tr(if (looksConnected) "Connected" else "Offline")
            )
            Text(
                text = nodeName,
                style = MaterialTheme.typography.labelMedium,
                color = GeminiText,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.widthIn(max = 185.dp)
            )
        }
    }
}

@Composable
internal fun TopBarAudioButton(audioState: ToolbarAudioState, viewModel: MainViewModel) {
        val bgColor = when {
            audioState.isBusy -> MaterialTheme.colorScheme.errorContainer
            audioState.isActive -> GeminiPrimaryContainer
            else -> GeminiSurfaceLow
        }
        val borderColor = when {
            audioState.isBusy -> GeminiError.copy(alpha = 0.55f)
            audioState.isActive -> GeminiBlue.copy(alpha = 0.45f)
            else -> GeminiOutlineVariant
        }
        val iconTint = when {
            audioState.isBusy -> MaterialTheme.colorScheme.onErrorContainer
            audioState.isActive -> GeminiOnPrimaryContainer
            else -> GeminiTextMuted
        }
        Surface(
            shape = CircleShape,
            color = bgColor,
            border = BorderStroke(1.dp, borderColor),
            modifier = Modifier
                .padding(end = 6.dp)
                .size(34.dp)
                .clip(CircleShape)
                .clickable(role = Role.Button) { viewModel.onAudioToolbarClick() }
        ) {
            Box(contentAlignment = Alignment.Center) {
                Icon(
                    imageVector = if (audioState.isActive) {
                        Icons.AutoMirrored.Rounded.VolumeUp
                    } else {
                        Icons.AutoMirrored.Rounded.VolumeOff
                    },
                    contentDescription = tr(if (audioState.isBusy) "Mute voice" else "Read aloud"),
                    tint = iconTint,
                    modifier = Modifier.size(18.dp)
                )
            }
        }
}

@Composable
internal fun TopBarMoreButton(safeMode: Boolean, pendingTotal: Int, ui: MainScreenUi) {
    Box(modifier = Modifier.padding(end = 10.dp)) {
        Surface(
            shape = CircleShape,
            color = if (safeMode) GeminiPrimaryContainer else GeminiSurfaceLow,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier
                .size(34.dp)
                .clip(CircleShape)
                .clickable(role = Role.Button) { ui.showChatActionsSheetState.value = true }
        ) {
            Box(contentAlignment = Alignment.Center) {
                Icon(
                    imageVector = Icons.Rounded.MoreVert,
                    contentDescription = tr("More options"),
                    tint = if (safeMode) GeminiOnPrimaryContainer else GeminiTextMuted,
                    modifier = Modifier.size(18.dp)
                )
            }
        }
        if (pendingTotal > 0) {
            Surface(
                shape = CircleShape,
                color = GeminiBlue,
                modifier = Modifier.align(Alignment.TopEnd)
            ) {
                Text(
                    text = if (pendingTotal > 99) "99+" else pendingTotal.toString(),
                    style = MaterialTheme.typography.labelSmall,
                    color = GeminiOnPrimary,
                    modifier = Modifier.padding(horizontal = 4.dp, vertical = 1.dp)
                )
            }
        }
    }
}

/**
 * What is special about the conversation on screen, under the bar. Inside it, these lines pushed the computer's name up
 * and out of line with the buttons.
 */
@Composable
internal fun ConversationMarks(reviewLabel: String, inCopy: Boolean, modifier: Modifier = Modifier) {
    if (reviewLabel.isBlank() && !inCopy) return
    Row(
        modifier.fillMaxWidth().padding(horizontal = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // Loro opened this conversation by itself to review a change: say so, or it would appear unexplained.
        // Already in the server's language: the plain Material Text, not the translating one.
        if (reviewLabel.isNotBlank()) ConversationMark(Icons.Rounded.Search, reviewLabel, Modifier.weight(1f, fill = false))
        // It works in a copy of the project apart: answering it must not take the owner there without a word.
        if (inCopy) ConversationMark(Icons.Rounded.ContentCopy, tr("Separate copy"))
    }
}

@Composable
private fun ConversationMark(icon: ImageVector, text: String, modifier: Modifier = Modifier) {
    Surface(modifier, shape = CircleShape, color = GeminiSurfaceLow.copy(alpha = 0.90f), border = BorderStroke(1.dp, GeminiOutlineVariant)) {
        Row(
            Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Icon(icon, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(13.dp))
            androidx.compose.material3.Text(text, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}
