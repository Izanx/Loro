package dev.sergiomoral.loro.ui

import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.material3.DrawerState
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.platform.LocalContext
import dev.sergiomoral.loro.data.ChatStartup
import dev.sergiomoral.loro.data.ClientPreferences
import dev.sergiomoral.loro.ui.components.WorkspaceToolTab
import dev.sergiomoral.loro.ui.components.countedQuotaOf
import dev.sergiomoral.loro.ui.components.displayLabel
import dev.sergiomoral.loro.ui.i18n.tr
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.launch

/**
 * What the chat screen does without drawing: opens what the view model asks for, answers the back button,
 * reads the quota again when the model changes and applies the startup choice once.
 */
@Composable
internal fun MainScreenEffects(state: MainUiState, viewModel: MainViewModel, ui: MainScreenUi, drawerState: DrawerState) {
    val scope = rememberCoroutineScope()
    LaunchedEffect(state.openPromptsRequested) {
        if (state.openPromptsRequested) {
            ui.showPromptsSheetState.value = true
            viewModel.onPromptsOpened()
        }
    }
    LaunchedEffect(state.activeEngine, state.activeWorkdir, state.isConnected) {
        if (state.isConnected) viewModel.loadSlashCommands()
    }

    // Registered before any child screen, so their own BackHandlers take priority; this one
    // only runs when the chat itself is on top: close its topmost layer, then confirm exit.
    androidx.activity.compose.BackHandler {
        when (mainBackTarget(ui.showSettingsScreenState.value, state.isLiveMode, drawerState.isOpen, ui.showInChatSearchState.value)) {
            MainBackTarget.Settings -> ui.showSettingsScreenState.value = false
            MainBackTarget.Live -> viewModel.closeLiveMode()
            MainBackTarget.Drawer -> scope.launch { drawerState.close() }
            MainBackTarget.InChatSearch -> ui.showInChatSearchState.value = false
            MainBackTarget.ExitConfirm -> ui.showExitConfirmState.value = true
        }
    }
    MainExitConfirmation(ui.showExitConfirmState)

    LaunchedEffect(state.voiceDestination) {
        state.voiceDestination?.let { destination ->
            if (destination == "files") viewModel.files.openWorkspaceTool(WorkspaceToolTab.Files)
            viewModel.openVoiceDestination(destination)
        }
    }

    var startupApplied by rememberSaveable { mutableStateOf(false) }
    // The quota that counts depends on the model and the engine: read it again when either changes.
    LaunchedEffect(state.activeModel, state.activeEngine) { viewModel.refreshQuota() }
    LaunchedEffect(state.isConnected, state.serverStatus, state.isContextLoading) {
        val status = state.serverStatus ?: return@LaunchedEffect
        if (!startupApplied && state.isConnected && !state.isContextLoading) {
            startupApplied = true
            when (state.settings.client.startup) {
                ChatStartup.ContinueChat -> Unit
                ChatStartup.Conversations -> drawerState.open()
                ChatStartup.NewChat -> if (!status.busy && !state.isStreaming) viewModel.startNewSession()
            }
        }
    }
}

/**
 * The list of messages: a new one per conversation, already positioned at the end (it never paints from the top and
 * then jumps), or where the user left it (MOV-11); it follows the end while the answer grows.
 */
@Composable
internal fun rememberChatList(state: MainUiState, ui: MainScreenUi): LazyListState {
    val node = state.settings.activeNodeId
    val engine = state.activeEngine
    val hasMessages = state.messages.isNotEmpty()
    val listIdentity = remember(node, engine) { ListIdentity() }
    listIdentity.observe(state.activeConversationId, hasMessages, state.isStreaming)
    val appContext = LocalContext.current
    val conversationViews = remember(appContext) { ConversationViews(appContext) }
    val savedView = remember(listIdentity, listIdentity.generation, hasMessages) {
        state.activeConversationId?.let { conversationViews.load(node, engine, it) }
            ?.takeIf { hasMessages && it.index < state.messages.size + leadingListItems(state) }
    }
    val listState = remember(listIdentity, listIdentity.generation, hasMessages) {
        LazyListState(
            firstVisibleItemIndex = savedView?.index ?: (state.messages.size - 1).coerceAtLeast(0),
            firstVisibleItemScrollOffset = savedView?.offset ?: if (state.messages.isEmpty()) 0 else 100_000,
        )
    }
    state.activeConversationId?.takeIf { hasMessages }?.let { conversation ->
        SaveReadingPosition(listState, conversationViews, node, engine, conversation)
    }

    val lastMsgSignature = state.messages.lastOrNull()?.let {
        "${it.id}:${it.text.length}:${it.steps.size}:${it.steps.lastOrNull()?.rawDetail?.length ?: 0}:${it.downloadableFiles.size}:${it.checklist.size}:${it.isStreaming}"
    }
    val linkItems = leadingListItems(state)
    FollowChatEnd(
        listState = listState,
        generation = listIdentity.generation,
        hasSavedView = savedView != null,
        messageCount = state.messages.size,
        lastMsgSignature = lastMsgSignature,
        isStreaming = state.isStreaming,
        linkItems = linkItems,
        autoFollow = ui.autoFollowState,
    )
    return listState
}

@OptIn(kotlinx.coroutines.FlowPreview::class)
@Composable
private fun SaveReadingPosition(listState: LazyListState, views: ConversationViews, node: String, engine: String, conversation: String) {
    fun position(): Triple<Int, Int, Boolean>? {
        if (listState.layoutInfo.totalItemsCount == 0) return null
        return Triple(listState.firstVisibleItemIndex, listState.firstVisibleItemScrollOffset, !listState.canScrollForward)
    }

    fun save(position: Triple<Int, Int, Boolean>) {
        val (index, offset, atBottom) = position
        views.save(node, engine, conversation, index, offset, atBottom)
    }

    LaunchedEffect(listState, node, engine, conversation) {
        snapshotFlow { position() }.filterNotNull().debounce(600).collect { save(it) }
    }
    // A quick chat switch can happen before the debounced write.
    DisposableEffect(listState, node, engine, conversation) {
        onDispose { position()?.let(::save) }
    }
}

/** The notice of a long connection drop (with «Retry», gone as soon as it is back) and the banners of the view model. */
@Composable
internal fun ConnectionSnackbars(host: SnackbarHostState, connectionLost: Boolean, bannerMessage: String?, viewModel: MainViewModel) {
    LaunchedEffect(connectionLost) {
        if (!connectionLost) return@LaunchedEffect
        val result = host.showSnackbar(
            message = tr("Lost the connection with the server. Loro keeps trying."),
            actionLabel = tr("Retry"),
            duration = SnackbarDuration.Indefinite,
        )
        if (result == SnackbarResult.ActionPerformed) viewModel.connection.retry()
    }

    LaunchedEffect(bannerMessage) {
        val msg = bannerMessage
        if (!msg.isNullOrBlank()) {
            host.showSnackbar(readableError(msg))
            viewModel.clearBanner()
        }
    }
}

/**
 * The remaining quota that outlines the model pill and what it says to a screen reader. The server decides which quota
 * counts for the model: the screen only shows its number and window. In the orchestrator (C-68) it is the principal's.
 */
internal fun quotaOutlineOf(state: MainUiState, client: ClientPreferences): Pair<Int?, String?> {
    val orchestrating = state.activeEngine == ORCHESTRATOR
    val countedQuota = state.quotaUsage?.let(::countedQuotaOf)
    val principalQuota = state.orchestratorQuotas?.principal?.takeIf { orchestrating }
    val remaining = (if (orchestrating) principalQuota?.percent else countedQuota?.percent)
        ?.takeIf { client.showQuotaOutline }
    val window = (if (orchestrating) {
        principalQuota?.window?.let { dev.sergiomoral.loro.data.QuotaItem(principalQuota.group.orEmpty(), it) }
    } else countedQuota?.window)?.takeIf { client.showQuotaOutline && remaining != null }
    return remaining to window?.let { "$remaining% quota left, ${it.displayLabel()}" }
}
