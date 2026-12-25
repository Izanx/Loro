package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.util.ModelNames
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import kotlinx.coroutines.launch
import androidx.compose.material3.SnackbarDuration
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Density
import dev.sergiomoral.loro.ui.components.LoroDropdownMenu
import dev.sergiomoral.loro.ui.components.LoroMenuItem
import dev.sergiomoral.loro.ui.components.WorkspaceFilesState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue

/** Fetches a server attachment (pinned TLS, token in the header); the image viewers read it from here. */
internal val LocalAttachmentFetcher = staticCompositionLocalOf<suspend (String) -> ByteArray?> { { null } }

/** An activity row of the orchestrator opens its executor through the same callback files use. */
internal const val DELEGATION_LINK = "delegation:"

@Composable
fun MainScreen(
    viewModel: MainViewModel,
    onPickGalleryImage: () -> Unit,
    onPickDocument: () -> Unit,
    onTakeCameraPhoto: () -> Unit,
    onLaunchSystemSpeech: () -> Unit,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit
) {
    val folds by remember(viewModel) {
        viewModel.uiState.map { StartFolded(it.settings.client.queueStartFolded, it.settings.client.otherQuotasStartFolded) }.distinctUntilChanged()
    }.collectAsState(StartFolded())
    CompositionLocalProvider(LocalAttachmentFetcher provides { url -> viewModel.fetchAttachment(url) }, LocalStartFolded provides folds) {
        Box(Modifier.fillMaxSize()) {
            MainScreenBody(viewModel, onPickGalleryImage, onPickDocument, onTakeCameraPhoto, onLaunchSystemSpeech,
                onExportFile, onEnsureAudioPermission)
            // Drawn last so it shows over every full-screen page (settings, knowledge, updates…).
            val pending by viewModel.pendingRequests.collectAsState()
            dev.sergiomoral.loro.ui.components.LoroLoadingBar(pending > 0, Modifier.align(Alignment.TopCenter))
            // A newly paired device nobody has confirmed: loud, over every page, until the owner decides.
            val paired = viewModel.uiState.collectAsState().value.serverStatus?.newDevices.orEmpty()
            paired.firstOrNull()?.let { device ->
                NewDeviceAlert(
                    device, paired.size - 1,
                    onMine = { viewModel.confirmNewDevice(device.id) },
                    onRevoke = { viewModel.revokeNewDevice(device.id) },
                    modifier = Modifier.align(Alignment.TopCenter),
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun MainScreenBody(
    viewModel: MainViewModel,
    onPickGalleryImage: () -> Unit,
    onPickDocument: () -> Unit,
    onTakeCameraPhoto: () -> Unit,
    onLaunchSystemSpeech: () -> Unit,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit
) {
    val state by viewModel.uiState.collectAsState()
    val isListening by viewModel.isListening.collectAsState()
    val isSpeaking by viewModel.isSpeaking.collectAsState()
    val rmsDbState = viewModel.rmsDb.collectAsState()
    val rmsDb by rmsDbState
    val transcribing by viewModel.isTranscribing.collectAsState()
    // While the Mac writes the text down the box stays exactly as when listening: only the wording and the colours change.
    val dictationLook = state.isDictating || transcribing
    val localVoices by viewModel.localVoices.collectAsState()

    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)
    val ui = rememberSaveable(saver = listSaver(save = { it.toSaved() }, restore = { MainScreenUi.fromSaved(it) })) { MainScreenUi() }
    val workspace = remember(state.settings.activeNode, state.activeWorkdir) { viewModel.workspace() }
    val workspaceFiles = remember(workspace) { WorkspaceFilesState() }
    MainScreenEffects(state, viewModel, ui, drawerState)

    val listState = rememberChatList(state, ui)
    val snackbarHostState = remember { SnackbarHostState() }
    val noticeScope = rememberCoroutineScope()
    val notice: (String) -> Unit = remember(snackbarHostState) {
        { message ->
            noticeScope.launch {
                snackbarHostState.currentSnackbarData?.dismiss()
                snackbarHostState.showSnackbar(message, duration = SnackbarDuration.Short)
            }
        }
    }

    // UX-4: a brief drop shows nothing (same icon, same buttons); a long one is explained, with «Retry».
    val looksConnected = state.isConnected || state.connectionDrop == ConnectionDrop.Brief
    ConnectionSnackbars(
        snackbarHostState, state.connectionDrop == ConnectionDrop.Long && !state.isConnected, state.bannerMessage, viewModel,
    )

    val activeProjectName = state.activeWorkdir.substringAfterLast('/').ifBlank { "Home" }
    val client = state.settings.client
    val nodePrefs = client.node(state.settings.activeNodeId)
    val contextDensity = LocalDensity.current
    val chatDensity = remember(contextDensity, client.textScale) {
        Density(contextDensity.density, contextDensity.fontScale * client.textScale)
    }
    val activeModelDisplay = state.models.firstOrNull { it.id == state.activeModel }?.name
        ?: ModelNames.current(state.activeModel).ifBlank { dev.sergiomoral.loro.data.EngineNames.of(state.activeEngine) }
    val (quotaRemaining, quotaDescription) = quotaOutlineOf(state, client)
    val previewServerImage: (String) -> Unit = remember(ui, viewModel) {
        { path -> ui.previewImageSourceState.value = viewModel.serverImageUrl(path) to path.trim().substringAfterLast('/') }
    }

    CompositionLocalProvider(LocalLoroNotice provides notice) {
        Box(modifier = Modifier.fillMaxSize()) {
            MainChatLayout(
                state = state,
                viewModel = viewModel,
                ui = ui,
                drawerState = drawerState,
                snackbarHostState = snackbarHostState,
                listState = listState,
                chatDensity = chatDensity,
                looksConnected = looksConnected,
                activeProjectName = activeProjectName,
                activeModelDisplay = activeModelDisplay,
                quotaRemaining = quotaRemaining,
                quotaDescription = quotaDescription,
                dictationLook = dictationLook,
                transcribing = transcribing,
                rmsDbState = rmsDbState,
                isListening = isListening,
                isSpeaking = isSpeaking,
                previewServerImage = previewServerImage,
                onExportFile = onExportFile,
                onLaunchSystemSpeech = onLaunchSystemSpeech,
                onEnsureAudioPermission = onEnsureAudioPermission,
            )

            MainLiveOverlay(
                state = state,
                viewModel = viewModel,
                ui = ui,
                isListening = isListening,
                transcribing = transcribing,
                isSpeaking = isSpeaking,
                rmsDbState = rmsDbState,
                activeModelDisplay = activeModelDisplay,
                onTakeCameraPhoto = onTakeCameraPhoto,
                onExportFile = onExportFile,
            )
            MainSettingsPage(state, viewModel, ui, localVoices, onExportFile)
        }
    }

    MainScreenOverlays(
        state = state,
        viewModel = viewModel,
        client = client,
        workspace = workspace,
        workspaceFiles = workspaceFiles,
        nodePrefs = nodePrefs,
        previewServerImage = previewServerImage,
        onPickGalleryImage = onPickGalleryImage,
        onPickDocument = onPickDocument,
        onTakeCameraPhoto = onTakeCameraPhoto,
        onExportFile = onExportFile,
        templateState = ui.templateState,
        retryPromptTargetState = ui.retryPromptTargetState,
        prefillPromptTextState = ui.prefillPromptTextState,
        editingQueuedState = ui.editingQueuedState,
        workspaceReferenceState = ui.workspaceReferenceState,
        showSchedulesState = ui.showSchedulesState,
        showPromptsSheetState = ui.showPromptsSheetState,
        showInChatSearchState = ui.showInChatSearchState,
        editingMessageTargetState = ui.editingMessageTargetState,
        editingImageState = ui.editingImageState,
        codeViewerTargetState = ui.codeViewerTargetState,
        showSettingsScreenState = ui.showSettingsScreenState,
        settingsStartSectionState = ui.settingsStartSectionState,
        showServerConnectionSheetState = ui.showServerConnectionSheetState,
        showModelAgentSheetState = ui.showModelAgentSheetState,
        showChatActionsSheetState = ui.showChatActionsSheetState,
        showAttachmentSheetState = ui.showAttachmentSheetState,
        previewImageSourceState = ui.previewImageSourceState,
        inChatSearchQueryState = ui.inChatSearchQueryState,
    )
}

@Composable
internal fun MessageMoreMenu(entries: List<MessageMenuEntry>) {
    var open by remember { mutableStateOf(false) }
    Box {
        MessageActionBubble(Icons.Rounded.MoreVert, "More actions") { open = true }
        LoroDropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            for (entry in entries) {
                LoroMenuItem(text = entry.text, icon = entry.icon, onClick = { open = false; entry.onClick() })
            }
        }
    }
}
