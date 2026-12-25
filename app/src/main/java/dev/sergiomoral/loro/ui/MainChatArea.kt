package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.data.ClientPreferences
import dev.sergiomoral.loro.ui.components.ChatSkeleton

/** The chat area: skeleton, welcome or the message list with its search, scroll button and team pill. */
@Composable
internal fun MainChatArea(
    state: MainUiState,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    client: ClientPreferences,
    listState: LazyListState,
    chatDensity: Density,
    activeProjectName: String,
    paddingValues: PaddingValues,
    previewServerImage: (String) -> Unit,
    onOpenDrawer: () -> Unit,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
    onEnsureAudioPermission: (onGranted: () -> Unit) -> Unit,
    topInset: androidx.compose.ui.unit.Dp = 0.dp,
) {
val contextDensity = LocalDensity.current
    AnimatedContent(
        targetState = chatContent(
            hasMessages = state.messages.isNotEmpty(),
            startingUp = state.startingUp,
            loadingHistory = state.loadingHistory || state.isSwitchingEngine,
            refreshingAConversation = state.isContextLoading && state.activeConversationId != null,
        ),
        transitionSpec = { fadeIn() togetherWith fadeOut() },
        label = "chat_vs_welcome",
        modifier = Modifier
            .fillMaxSize()
            .padding(paddingValues)
            .clipToBounds()
    ) { content ->
        if (content == ChatContent.Loading) {
            ChatSkeleton()
        } else if (content == ChatContent.Welcome) {
            EmptyWelcomeState(
                activeProjectName = activeProjectName,
                activeWorkdir = state.activeWorkdir,
                isConnected = state.isConnected,
                connectionError = state.connectionError,
                onOpenSettings = {
                    viewModel.refreshContext()
                    ui.showSettingsScreenState.value = true
                },
                onOpenDrawer = {
                    viewModel.refreshContext()
                    onOpenDrawer()
                },
                onQuickPrompt = { ui.autoFollowState.value = true; viewModel.sendQuickPrompt(it) },
                onStartLive = {
                    onEnsureAudioPermission { viewModel.startLiveMode() }
                },
                modifier = Modifier.fillMaxSize().padding(top = topInset)
            )
        } else {
            // The search box goes under the strip of notices; then the list has nothing floating over it.
            val searching = ui.showInChatSearchState.value
            val listInset = if (searching) 0.dp else topInset
            Column(modifier = Modifier.fillMaxSize().padding(top = if (searching) topInset else 0.dp)) {
                ChatMessageSearch(state.messages, listState, ui, leadingListItems(state))
                val messageIds = remember(state.messages) { state.messages.map { it.id } }
                val teamSize = state.orchestratorProfile?.executors?.size ?: 0
                val teamChipShown = state.activeEngine == ORCHESTRATOR &&
                    !state.activeConversationId.isNullOrBlank() && teamSize > 0
                var teamChipHeightPx by remember { mutableStateOf(0) }
                val teamChipInset = if (teamChipShown) with(contextDensity) { teamChipHeightPx.toDp() } + 6.dp else 0.dp
                Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                    ChatMessageList(
                        messages = state.messages,
                        activeConversationId = state.activeConversationId,
                        activeEngine = state.activeEngine,
                        models = state.models,
                        engines = state.engines,
                        contextGauge = state.contextGauge?.takeIf {
                            state.contextGaugeConversation == state.activeConversationId
                        },
                        taskLinks = state.taskLinks,
                        interruptedRun = state.interruptedRun,
                        client = client,
                        viewModel = viewModel,
                        listState = listState,
                        ui = ui,
                        chatDensity = chatDensity,
                        previewServerImage = previewServerImage,
                        onExportFile = onExportFile,
                        modifier = Modifier
                            .fadeEdges(
                                height = if (client.chatFade) 28.dp else 0.dp,
                                inset = maxOf(listInset, teamChipInset),
                                top = { listState.canScrollBackward },
                                bottom = { listState.canScrollForward && listState.hiddenBelowPx() > 160 },
                            )
                            .padding(top = teamChipInset),
                        topInset = listInset,
                    )

                    ChatScrollToEnd(
                        listState = listState,
                        hasMessages = state.messages.isNotEmpty(),
                        messageIds = messageIds,
                        autoFollow = ui.autoFollowState,
                        modifier = Modifier.align(Alignment.BottomEnd),
                    )
                    // Reserve only the chip's measured height; the expanded card floats over the list.
                    if (teamChipShown) {
                        val live = state.orchestrationLive
                        dev.sergiomoral.loro.ui.components.OrchestrationTeamPill(
                            executors = teamSize,
                            busy = state.orchestratorTeam.isNotEmpty() || state.isStreaming,
                            open = live.teamOpen && live.orchestrationId == state.activeConversationId,
                            data = live.data?.takeIf { live.orchestrationId == state.activeConversationId },
                            engines = state.engines,
                            onToggle = { viewModel.orchestrationLive.toggleTeam() },
                            onOpenLive = { viewModel.orchestrationLive.open(fromTeam = true) },
                            onChipHeightChanged = { teamChipHeightPx = it },
                            modifier = Modifier.align(Alignment.TopEnd).padding(top = 6.dp + listInset, end = 10.dp),
                            badge = liveBadgeCount(live, state.activeConversationId, state.serverStatus?.pendingProposals?.orchestrator ?: 0),
                        )
                    }
                    LaunchedEffect(state.activeEngine, state.activeConversationId) {
                        viewModel.orchestrationLive.conversationChanged()
                    }
                }
            }
        }
    }
}

/** How many pixels of the list are still below the screen (a big number while the last item is far off). */
internal fun androidx.compose.foundation.lazy.LazyListState.hiddenBelowPx(): Int {
    val info = layoutInfo
    val last = info.visibleItemsInfo.lastOrNull() ?: return 0
    if (last.index < info.totalItemsCount - 1) return Int.MAX_VALUE
    return (last.offset + last.size - info.viewportEndOffset).coerceAtLeast(0)
}

/**
 * Makes the top and the bottom [height] of what is drawn fade to nothing, so scrolled text goes behind the bar above and
 * the queue and composer below softly, not cut in a straight line. An edge fades only while [top] / [bottom] say there is
 * more text beyond it: at the very end the last lines stay fully readable.
 * Nothing is drawn in the first [inset], where the notices float: the text goes away there instead of being covered with
 * a painted background, which showed as a dark band over the aurora.
 */
private fun Modifier.fadeEdges(
    height: androidx.compose.ui.unit.Dp,
    inset: androidx.compose.ui.unit.Dp,
    top: () -> Boolean,
    bottom: () -> Boolean,
): Modifier = this
    .graphicsLayer { compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen }
    .drawWithContent {
        drawContent()
        val fade = height.toPx().coerceAtMost(size.height / 2)
        val clear = androidx.compose.ui.graphics.Color.Transparent
        val solid = androidx.compose.ui.graphics.Color.Black
        val from = inset.toPx()
        if (from > 0f) drawRect(
            color = solid,
            size = androidx.compose.ui.geometry.Size(size.width, from),
            blendMode = androidx.compose.ui.graphics.BlendMode.Clear,
        )
        if (fade > 0f && top()) drawRect(
            brush = androidx.compose.ui.graphics.Brush.verticalGradient(listOf(clear, solid), startY = from, endY = from + fade),
            topLeft = androidx.compose.ui.geometry.Offset(0f, from),
            size = androidx.compose.ui.geometry.Size(size.width, fade),
            blendMode = androidx.compose.ui.graphics.BlendMode.DstIn,
        )
        if (fade > 0f && bottom()) drawRect(
            brush = androidx.compose.ui.graphics.Brush.verticalGradient(listOf(solid, clear), startY = size.height - fade, endY = size.height),
            topLeft = androidx.compose.ui.geometry.Offset(0f, size.height - fade),
            size = androidx.compose.ui.geometry.Size(size.width, fade),
            blendMode = androidx.compose.ui.graphics.BlendMode.DstIn,
        )
    }
