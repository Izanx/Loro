package dev.sergiomoral.loro.ui

import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Menu
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.ui.components.CheckpointsDialog
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.PlanBar
import dev.sergiomoral.loro.ui.components.activeReplyTo
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** Everything under the chat: queue, attachments, suggestions, notices, status bars and the composer. */
@Composable
internal fun MainBottomBar(
    state: MainUiState,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    dictationLook: Boolean,
    transcribing: Boolean,
    rmsDbState: State<Float>,
    activeModelDisplay: String,
    quotaRemaining: Int?,
    quotaDescription: String?,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit,
    onLaunchSystemSpeech: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .wrapContentWidth(Alignment.CenterHorizontally)
            .widthIn(max = 760.dp)
            .navigationBarsPadding()
            .imePadding()
            .padding(horizontal = 16.dp, vertical = if (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp < 500) 4.dp else 10.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        state.localCommand?.let { running ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text("Running $running…", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                LoroTextButton(onClick = { viewModel.cancelLocalCommand() }) { Text("Cancel") }
            }
        }
        if (state.offlineCopyShown && !state.loadingHistory) {
            Text(
                "Offline copy",
                style = MaterialTheme.typography.labelSmall,
                color = GeminiTextMuted,
                modifier = Modifier.fillMaxWidth()
            )
        }
        val planned = state.messages.lastOrNull { it.checklist.isNotEmpty() }
        PlanBar(planned?.checklist.orEmpty(), planned?.isStreaming == true)


        val serverBase = viewModel.activeBaseUrl(state.settings).trim().trimEnd('/')
        val waiting = state.serverQueue.map { queued ->
            WaitingMessage(
                queued.id, queued.prompt, viewModel.isServerItemInActiveChat(queued), queued.paused, queueWaitText(queued.waitingFor, queued.paused),
                queued.attachments.map { QueueAttachmentView(it.id, it.filename, it.isImage, url = "$serverBase/files/${it.id}", serverId = it.id) },
            )
        } + state.queuedPrompts.map { local ->
            WaitingMessage(
                local.id, local.prompt, viewModel.isQueuedPromptInActiveChat(local), local.paused,
                attachments = local.attachments.map { QueueAttachmentView(it.serverId ?: it.localUri.toString(), it.filename, it.isImage, uri = it.localUri, serverId = it.serverId) },
            )
        }
        val queueHeld = (state.serverQueue.isNotEmpty() && state.serverQueuePaused.isNotEmpty()) ||
            state.queuePaused || state.queuedPrompts.any { it.held }
        QueuedPromptsBar(waiting, queueHeld, state.serverQueuePaused == "quota", state.isConnected, viewModel, ui)
        PendingAttachmentsRow(state.pendingAttachments, viewModel, ui)
        SlashMentionMenu(state.inputText, state.slashCommands, state.mentionFiles, viewModel, ui)
        // The proposals, owner notices, long conversation, task hint and changes chip are in MainTopStrip, under the top bar.
        // With the top strip switched off in Settings, the orchestrator bar stays here.
        if (state.activeEngine == ORCHESTRATOR && !state.settings.client.topStrip) OrchestratorBarSection(state, viewModel)
        // CAP-10: «Write your answer» moves the focus to the composer, which then says «Replying to».
        val composerFocus = remember { FocusRequester() }
        RunStatusBar(
            message = state.messages.lastOrNull(),
            onApprove = { m, pr -> viewModel.respondPermission(m.id, pr.requestId, true) },
            onReject = { m, pr, note -> viewModel.respondPermission(m.id, pr.requestId, false, note) },
            onAnswer = { ui.autoFollowState.value = true; viewModel.sendQuickPrompt(it) },
            onWriteAnswer = { id, question ->
                viewModel.replyToQuestion(id, question)
                runCatching { composerFocus.requestFocus() }
            },
        )
        state.backgroundRun?.let { BackgroundRunBar(it, viewModel) }
        state.quote?.let { QuoteBar(it, onClear = { viewModel.clearQuote() }) }
        activeReplyTo(state.replyTo, state.messages)?.let { reply ->
            ReplyToBar(reply.question, onClear = { viewModel.clearReplyTo() }, plan = reply.plan)
        }
        // 73: «Change» on a plan moves the focus to the composer, like «Write your answer».
        LaunchedEffect(state.replyTo) {
            if (state.replyTo?.plan == true) runCatching { composerFocus.requestFocus() }
        }
        if (state.readOnlyDevice) {
            ReadOnlyDeviceNotice()
        } else ChatComposerBar(
            inputText = state.inputText,
            hasAttachments = state.pendingAttachments.isNotEmpty(),
            isStreaming = state.isStreaming,
            dictationLook = dictationLook,
            transcribing = transcribing,
            rmsDbState = rmsDbState,
            composerFocus = composerFocus,
            orchestrating = state.activeEngine == ORCHESTRATOR,
            engines = state.engines,
            orchestratorProfile = state.orchestratorProfile,
            activeModelDisplay = activeModelDisplay,
            activeMode = state.activeMode,
            quotaRemaining = quotaRemaining,
            quotaDescription = quotaDescription,
            viewModel = viewModel,
            ui = ui,
            onEnsureAudioPermission = onEnsureAudioPermission,
            onLaunchSystemSpeech = onLaunchSystemSpeech,
        )
    }
}

/** A device paired read-only can look at everything and send nothing: it says so where the composer would be. */
@Composable
private fun ReadOnlyDeviceNotice() {
    Surface(
        shape = RoundedCornerShape(20.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Text(
            "This device is read-only: you can look, not send. Pair it again with a full-access code to use it.",
            style = MaterialTheme.typography.bodyMedium,
            color = GeminiTextMuted,
            modifier = Modifier.padding(16.dp),
        )
    }
}
