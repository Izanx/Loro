package dev.sergiomoral.loro.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.foundation.layout.Box
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.material3.DrawerState
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.theme.GeminiBg
import kotlinx.coroutines.launch

/** The chat with its drawer: top bar, message area, bottom bar and the snackbars. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun MainChatLayout(
    state: MainUiState,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    drawerState: DrawerState,
    snackbarHostState: SnackbarHostState,
    listState: LazyListState,
    chatDensity: Density,
    looksConnected: Boolean,
    activeProjectName: String,
    activeModelDisplay: String,
    quotaRemaining: Int?,
    quotaDescription: String?,
    dictationLook: Boolean,
    transcribing: Boolean,
    rmsDbState: State<Float>,
    isListening: Boolean,
    isSpeaking: Boolean,
    previewServerImage: (String) -> Unit,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
    onLaunchSystemSpeech: () -> Unit,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val client = state.settings.client
    val focusManager = androidx.compose.ui.platform.LocalFocusManager.current
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    ModalNavigationDrawer(
        drawerState = drawerState,
        drawerContent = {
            MainDrawer(state, viewModel, ui, closeDrawer = { scope.launch { drawerState.close() } })
        }
    ) {
        // A tap that nothing else takes (outside the text box) folds the keyboard.
        Box(
            modifier = Modifier.fillMaxSize().background(GeminiBg).pointerInput(Unit) {
                detectTapGestures {
                    focusManager.clearFocus()
                    keyboard?.hide()
                }
            },
        ) {
            // Soft Gemini Aurora Background Waves
            // The microphone level changes many times a second: only the background may follow it.
            AuroraFollowingVoice(
                intensity = if (state.messages.isEmpty()) 1.0f else 0.45f,
                isListening = isListening,
                isStreaming = state.isStreaming,
                level = { rmsDbState.value },
            )

            Scaffold(
                containerColor = Color.Transparent,
                snackbarHost = {
                    SnackbarHost(hostState = snackbarHostState) { data -> LoroSnackbar(data) }
                },
                topBar = {
                    MainTopBar(
                        viewModel = viewModel,
                        ui = ui,
                        activeNode = state.settings.activeNode,
                        looksConnected = looksConnected,
                        startingUp = state.startingUp,
                        showTools = client.showTools,
                        showAudio = client.showAudio,
                        isOrchestrator = state.activeEngine == ORCHESTRATOR,
                        autoReadTts = state.settings.autoReadTts,
                        autoSpeakOnVoice = state.settings.autoSpeakOnVoice,
                        isVoiceTurnActive = state.isVoiceTurnActive,
                        isStreaming = state.isStreaming,
                        isSpeaking = isSpeaking,
                        safeMode = state.safeMode,
                        pendingTotal = (state.serverStatus?.pendingProposals?.total ?: 0) +
                            if (client.inboxBadge) state.inboxCount else 0,
                        onOpenDrawer = { scope.launch { drawerState.open() } },
                    )
                },
                bottomBar = {
                    MainBottomBar(
                        state = state,
                        viewModel = viewModel,
                        ui = ui,
                        dictationLook = dictationLook,
                        transcribing = transcribing,
                        rmsDbState = rmsDbState,
                        activeModelDisplay = activeModelDisplay,
                        quotaRemaining = quotaRemaining,
                        quotaDescription = quotaDescription,
                        onEnsureAudioPermission = onEnsureAudioPermission,
                        onLaunchSystemSpeech = onLaunchSystemSpeech,
                    )
                }
            ) { paddingValues ->
                // The strip floats over the top of the chat: the text goes behind it, not cut under it.
                var stripHeightPx by androidx.compose.runtime.remember { androidx.compose.runtime.mutableIntStateOf(0) }
                androidx.compose.foundation.layout.Box(Modifier.fillMaxSize().padding(paddingValues)) {
                    run {
                        MainChatArea(
                            state = state,
                            viewModel = viewModel,
                            ui = ui,
                            client = client,
                            listState = listState,
                            chatDensity = chatDensity,
                            activeProjectName = activeProjectName,
                            paddingValues = androidx.compose.foundation.layout.PaddingValues(),
                            previewServerImage = previewServerImage,
                            onOpenDrawer = { scope.launch { drawerState.open() } },
                            onExportFile = onExportFile,
                            onEnsureAudioPermission = onEnsureAudioPermission,
                            topInset = with(androidx.compose.ui.platform.LocalDensity.current) { stripHeightPx.toDp() },
                        )
                    }
                    androidx.compose.foundation.layout.Box(
                        Modifier.align(androidx.compose.ui.Alignment.TopCenter)
                            .onSizeChanged { stripHeightPx = it.height },
                    ) {
                        // A little air under the chips, so the soft fade starts below them. With no chips, no air either.
                        androidx.compose.foundation.layout.Column(Modifier.airBelowIfAny(10.dp)) {
                            ConversationMarks(
                                reviewLabel = state.activeConversationId?.let { state.reviewLabels[it] }.orEmpty(),
                                inCopy = state.activeConversationId?.let { it in state.copyConversations } == true,
                            )
                            if (state.settings.client.topStrip) MainTopStrip(state, viewModel)
                        }
                    }
                }
            }
        }
    }
}

/** Leaves [air] under the content, but only when there is content: an empty strip takes no room at all. */
private fun Modifier.airBelowIfAny(air: androidx.compose.ui.unit.Dp): Modifier = layout { measurable, constraints ->
    val content = measurable.measure(constraints)
    val extra = if (content.height > 0) air.roundToPx() else 0
    layout(content.width, content.height + extra) { content.placeRelative(0, 0) }
}
