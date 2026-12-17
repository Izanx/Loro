package dev.sergiomoral.loro.ui

import android.net.Uri
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.ui.platform.LocalContext
import dev.sergiomoral.loro.ui.components.LiveVoiceOverlay
import dev.sergiomoral.loro.ui.components.isTextPreviewableFile
import dev.sergiomoral.loro.ui.i18n.Text

/** Loro Live over the chat: the voice conversation screen. */
@Composable
internal fun MainLiveOverlay(
    state: MainUiState,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    isListening: Boolean,
    transcribing: Boolean,
    isSpeaking: Boolean,
    rmsDbState: State<Float>,
    activeModelDisplay: String,
    onTakeCameraPhoto: () -> Unit,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
) {
val context = LocalContext.current
    AnimatedVisibility(
        visible = state.isLiveMode,
        enter = fadeIn() + slideInVertically { it / 8 },
        exit = fadeOut() + slideOutVertically { it / 8 }
    ) {
        LiveVoiceOverlay(
            // From the collected states: reading the flows' values inside this lambda is not observed, so
            // the screen stayed at «Paused» while the microphone was already listening.
            phase = livePhaseOf(isListening, transcribing, state.isStreaming, isSpeaking, state.livePaused || !state.settings.handsFreeLive),
            rmsDb = rmsDbState.value,
            activeModelLabel = activeModelDisplay,
            liveTranscript = state.liveTranscript,
            liveResponseSnippet = state.liveResponseSnippet,
            attachments = state.liveAttachments,
            handsFree = state.settings.handsFreeLive,
            keepScreenOn = state.settings.keepScreenOnLive,
            isConnected = state.isConnected,
            sendSeconds = state.liveSendSeconds,
            pauseSeconds = state.settings.speechSilenceSeconds,
            onPauseChange = { viewModel.setPauseSeconds(it) },
            sendTone = state.settings.liveSendTone,
            onSendToneChange = { viewModel.setLiveSendTone(it) },
            onCancelSend = { viewModel.discardLiveSend() },
            onEditSend = { viewModel.editLiveSend() },
            onToggleMic = { viewModel.toggleLiveMic() },
            onTakePhoto = onTakeCameraPhoto,
            onOpenFile = { file ->
                viewModel.openOrExecuteFile(file) { localFile ->
                    if (isImagePath(localFile.name)) {
                        ui.previewImageSourceState.value = Uri.fromFile(localFile) to localFile.name
                    } else if (isTextPreviewableFile(localFile)) {
                        val txt = runCatching { localFile.readText() }.getOrElse { "" }
                        ui.codeViewerTargetState.value = localFile to txt
                    } else {
                        openDownloadedFile(context, localFile, forceChooser = true)
                    }
                }
            },
            onDownloadFile = { file ->
                viewModel.downloadFileForExport(file) { name, bytes ->
                    onExportFile(name, bytes)
                }
            },
            onStopAll = { viewModel.stopLiveActivity() },
            onClose = { viewModel.closeLiveMode() }
        )
    }
}
