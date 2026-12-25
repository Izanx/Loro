package dev.sergiomoral.loro.ui

import androidx.compose.foundation.layout.widthIn
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.layout.wrapContentWidth
import android.net.Uri
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.DragInteraction
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.KeyboardArrowUp
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.defaultMinSize
import dev.sergiomoral.loro.ui.components.LocalRichBlockHost
import dev.sergiomoral.loro.ui.components.RichBlockHost
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import androidx.compose.material3.HorizontalDivider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import kotlinx.coroutines.flow.map
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.gestures.scrollBy
import kotlinx.coroutines.flow.distinctUntilChanged
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ActivityDisplay
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ClientPreferences
import dev.sergiomoral.loro.data.ContextGauge
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.InterruptedRun
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.data.TaskLinks
import dev.sergiomoral.loro.ui.components.LocalPlanCardHost
import dev.sergiomoral.loro.ui.components.LocalVersionsCardHost
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.components.PlanAction
import dev.sergiomoral.loro.ui.components.PlanCardHost
import dev.sergiomoral.loro.ui.components.VersionsCardHost
import dev.sergiomoral.loro.ui.components.WorkspaceToolTab
import dev.sergiomoral.loro.ui.components.isTextPreviewableFile
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import kotlinx.coroutines.launch

@Composable
internal fun ChatMessageList(
    messages: List<ChatMessage>,
    activeConversationId: String?,
    activeEngine: String,
    models: List<ModelItem>,
    engines: List<EngineItem>,
    contextGauge: ContextGauge?,
    taskLinks: TaskLinks?,
    interruptedRun: InterruptedRun?,
    client: ClientPreferences,
    viewModel: MainViewModel,
    listState: LazyListState,
    ui: MainScreenUi,
    chatDensity: Density,
    previewServerImage: (String) -> Unit,
    onExportFile: (String, ByteArray) -> Unit,
    modifier: Modifier = Modifier,
    /** Room the text keeps free at the start for what floats over the top of the chat (the strip of notices). */
    topInset: androidx.compose.ui.unit.Dp = 0.dp,
) {
    val lastMessageId = messages.lastOrNull()?.id
    val canCompact = activeEngine == "agy" || activeEngine == "claude"
    val orchestrating = activeEngine == ORCHESTRATOR
    // 73: what the plan card of the orchestrator does with «Go ahead», «Change» and «Cancel».
    val planCardHost = remember(engines, viewModel) {
        PlanCardHost(
            engineName = { id -> engines.firstOrNull { it.id == id }?.name ?: id },
            onAction = { action ->
                when (action) {
                    PlanAction.Approve -> viewModel.orchestrator.approvePlan()
                    PlanAction.Change -> viewModel.orchestrator.changePlan()
                    PlanAction.Cancel -> viewModel.orchestrator.cancelPlan()
                }
            },
        )
    }
    // 67: «Apply this one» and «Discard all» of the versions cards.
    val versionsCardHost = remember(planCardHost, viewModel) {
        VersionsCardHost(
            engineName = planCardHost.engineName,
            onResolve = { messageId, version -> viewModel.orchestrationVersions.resolve(messageId, version) },
        )
    }
    val rememberedConversation = activeConversationId?.let { "${activeEngine}:$it" }
    val turnInfo by remember(viewModel) { viewModel.uiState.map { Triple(it.turnChanges, it.turnChangesConversation, it.activeWorkdir) } }
        .collectAsState(Triple(null, null, ""))
    val (turnChanges, turnConversation, workdir) = turnInfo
    val turnHost = remember(turnInfo, activeConversationId, viewModel) {
        TurnChangesHost(
            data = turnChanges.takeIf { turnConversation == activeConversationId },
            workdir = workdir,
            load = { viewModel.files.loadTurnChanges() },
        )
    }
    CompositionLocalProvider(LocalTurnChanges provides turnHost) {
    LazyColumn(
        state = listState,
        contentPadding = PaddingValues(
            start = 16.dp,
            end = 16.dp,
            top = 8.dp + topInset,
            bottom = 12.dp
        ),
        verticalArrangement = Arrangement.spacedBy(if (client.compactChat) 8.dp else 16.dp),
        // On tablets the text stays at a readable width, centered.
        modifier = modifier.fillMaxSize().wrapContentWidth(androidx.compose.ui.Alignment.CenterHorizontally).widthIn(max = 760.dp)
    ) {
        taskLinks?.let { links ->
            val here = links.conversations.indexOfFirst {
                it.engine == activeEngine && it.conversationId == activeConversationId
            }
            if (links.conversations.isNotEmpty() && here >= 0) item(key = "task-links") {
                TaskLinksBar(
                    title = links.task.title + " · " + (if (links.conversations.size == 1) tr("1 conversation") else tr("${links.conversations.size} conversations")),
                    previous = links.conversations.getOrNull(here - 1),
                    next = links.conversations.getOrNull(here + 1),
                    engineName = { id -> if (id == "orchestrator") "Orchestrator" else engines.firstOrNull { it.id == id }?.name ?: id },
                    onOpen = { c -> viewModel.openLinkedConversation(c.engine, c.conversationId) },
                    onExport = { viewModel.exportTask(links.task.id) { name, bytes -> onExportFile(name, bytes) } },
                )
            }
        }
        interruptedRun?.let { run ->
            item(key = "interrupted-run") {
                InterruptedRunCard(
                    run = run,
                    onContinue = { viewModel.continueInterrupted() },
                    onRelay = { viewModel.relayInterrupted() },
                    onDismiss = { viewModel.dismissInterrupted() },
                )
            }
        }
        items(messages, key = { it.id }) { msg ->
            ChatListMessage(
                msg = msg,
                isLastMessage = msg.id == lastMessageId,
                canCompact = canCompact,
                orchestrating = orchestrating,
                models = models,
                contextGauge = contextGauge,
                client = client,
                viewModel = viewModel,
                ui = ui,
                chatDensity = chatDensity,
                planCardHost = planCardHost,
                versionsCardHost = versionsCardHost,
                rememberedConversation = rememberedConversation,
                previewServerImage = previewServerImage,
                onExportFile = onExportFile,
            )
        }
    }
    }
}

@Composable
private fun ChatListMessage(
    msg: ChatMessage,
    isLastMessage: Boolean,
    canCompact: Boolean,
    orchestrating: Boolean,
    models: List<ModelItem>,
    contextGauge: ContextGauge?,
    client: ClientPreferences,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    chatDensity: Density,
    planCardHost: PlanCardHost,
    versionsCardHost: VersionsCardHost,
    rememberedConversation: String?,
    previewServerImage: (String) -> Unit,
    onExportFile: (String, ByteArray) -> Unit,
) {
    val context = LocalContext.current
    val openWorkspaceFile: (String) -> Unit = { path ->
        if (path.startsWith(DELEGATION_LINK)) {
            // C-62: a task of the chat opens its card in «Worktree».
            viewModel.orchestrationLive.openTask(path.removePrefix(DELEGATION_LINK))
        } else if (isImagePath(path)) {
            previewServerImage(path)
        } else {
            ui.workspaceReferenceState.value = path
            viewModel.files.openWorkspaceTool(WorkspaceToolTab.Files)
        }
    }
    val useOutput: (String) -> Unit = { text ->
        viewModel.onInputTextChange(
            listOf(viewModel.uiState.value.inputText, text).filter { it.isNotBlank() }.joinToString("\n\n")
        )
    }
    // CAP-22: the buttons of a `loro-actions` block; a tap runs a local command, opens a file or fills the box.
    val richHost = RichBlockHost(
        onCommand = { viewModel.runLocalSlashCommand(it) },
        onOpenFile = openWorkspaceFile,
        onPrompt = useOutput,
    )
    Box {
        CompositionLocalProvider(
            LocalDensity provides chatDensity,
            LocalPlanCardHost provides planCardHost,
            LocalVersionsCardHost provides versionsCardHost,
            LocalRememberedConversation provides rememberedConversation,
            LocalRememberedMessage provides msg.rememberedKey(),
            LocalRichBlockHost provides richHost,
        ) {
            androidx.compose.runtime.CompositionLocalProvider(LocalShowMessageTimes provides client.messageTimes) {
            Column {
                if (msg.compacted) CompactedMark()
                ChatMessageRow(
                    contextGauge = contextGauge,
                    canCompact = canCompact,
                    onCompact = { viewModel.shortenFromMeter() },
                    onRelay = { viewModel.openRelay() },
                    msg = msg,
                    showTokens = client.showTokens,
                    expandActivity = client.activityDisplay == ActivityDisplay.Expanded,
                    compactSteps = client.activityDisplay == ActivityDisplay.Compact,
                    isLastMessage = isLastMessage,
                    models = models,
                    onListen = { viewModel.speakMessage(msg.text) },
                    onRegenerate = { viewModel.regenerateLastResponse() },
                    onRetryPrompt = { txt -> viewModel.retryPrompt(txt) },
                    onRetryWithModel = { _ ->
                        val messages = viewModel.uiState.value.messages
                        val idx = messages.indexOfFirst { it.id == msg.id }
                        val prevUser = if (idx > 0) messages.subList(0, idx).lastOrNull { it.role == MessageRole.USER }?.text else null
                        if (!prevUser.isNullOrBlank()) ui.retryPromptTargetState.value = prevUser
                    },
                    onQuickReply = { txt -> viewModel.sendQuickPrompt(txt) },
                    onOpenArtifact = { path -> viewModel.openArtifact(path) },
                    onQuote = { text -> viewModel.quoteMessage(text) },
                    onWorkspaceFile = openWorkspaceFile,
                    onUseOutput = useOutput,
                    onDownloadFile = { file ->
                        viewModel.downloadFileForExport(file) { name, bytes ->
                            onExportFile(name, bytes)
                        }
                    },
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
                    onOpenFileExternal = { file ->
                        viewModel.openOrExecuteFile(file) { localFile ->
                            openDownloadedFile(context, localFile, forceChooser = true)
                        }
                    },
                    onEditPrompt = { id, text -> ui.editingMessageTargetState.value = id to text },
                    onSaveMemory = { text -> viewModel.knowledge.newMemory(text) },
                    onBranch = { viewModel.branchFrom(msg.id) },
                    onSavePrompt = { text ->
                        ui.prefillPromptTextState.value = text
                        ui.showPromptsSheetState.value = true
                    },
                    onRate = if (orchestrating && isLastMessage && !msg.isStreaming) ({ positive ->
                        viewModel.orchestratorConfig.rateOrchestration(positive)
                    }) else null,
                    onCrossReview = if (!orchestrating && isLastMessage && !msg.isStreaming) ({ viewModel.askCrossReview() }) else null,
                    onRespondPermission = { msgId, reqId, approved, note ->
                        viewModel.respondPermission(msgId, reqId, approved, note)
                    },
                    onResolveSandbox = { msgId, sandboxId, apply, reason ->
                        viewModel.resolveSandbox(msgId, sandboxId, apply, reason)
                    },
                    onOpenDiff = { path -> viewModel.files.openDiffViewer(path) },
                    onPreviewImage = { src, name -> ui.previewImageSourceState.value = src to name },
                    onOpenTeam = { id -> viewModel.conversationTeam.open(id) },
                )
            }
            }
        }
    }
}

/** The cards the list puts before the first message (the task's links, an interrupted run): positions shift by this many (ADV-16). */
internal fun leadingListItems(state: MainUiState): Int =
    (state.taskLinks?.let { links ->
        val here = links.conversations.indexOfFirst { it.engine == state.activeEngine && it.conversationId == state.activeConversationId }
        if (links.conversations.isNotEmpty() && here >= 0) 1 else 0
    } ?: 0) + (if (state.interruptedRun != null) 1 else 0)

@Composable
internal fun ChatMessageSearch(messages: List<ChatMessage>, listState: LazyListState, ui: MainScreenUi, leading: Int = 0) {
    val scope = rememberCoroutineScope()
    var query by ui.inChatSearchQueryState
    var index by ui.inChatSearchIdxState
    AnimatedVisibility(visible = ui.showInChatSearchState.value) {
        val searchMatches = remember(messages, query) {
            val q = query.trim()
            if (q.isBlank()) emptyList()
            else messages.mapIndexedNotNull { i, m ->
                if (m.text.contains(q, ignoreCase = true)) i else null
            }
        }
        Surface(
            color = GeminiSurfaceLow,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp),
            shape = RoundedCornerShape(14.dp)
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Icon(Icons.Rounded.Search, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                BasicTextField(
                    value = query,
                    onValueChange = {
                        query = it
                        index = 0
                        val first = messages.indexOfFirst { m ->
                            it.isNotBlank() && m.text.contains(it.trim(), ignoreCase = true)
                        }
                        if (first >= 0) scope.launch { listState.animateScrollToItem(leading + first) }
                    },
                    singleLine = true,
                    textStyle = MaterialTheme.typography.bodyMedium.copy(color = GeminiText),
                    modifier = Modifier.weight(1f),
                    decorationBox = { inner ->
                        if (query.isEmpty()) {
                            Text("Search this chat…", color = GeminiTextMuted, style = MaterialTheme.typography.bodyMedium)
                        }
                        inner()
                    }
                )
                val countLabel = if (searchMatches.isEmpty()) "0/0" else "${(index % searchMatches.size) + 1}/${searchMatches.size}"
                Text(countLabel, style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                NamedIconButton(
                    name = tr("Previous"),
                    onClick = {
                        if (searchMatches.isNotEmpty()) {
                            index = (index - 1 + searchMatches.size) % searchMatches.size
                            scope.launch { listState.animateScrollToItem(leading + searchMatches[index]) }
                        }
                    },
                    modifier = Modifier.size(40.dp)
                ) {
                    Icon(Icons.Rounded.KeyboardArrowUp, contentDescription = tr("Previous"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                }
                NamedIconButton(
                    name = tr("Next"),
                    onClick = {
                        if (searchMatches.isNotEmpty()) {
                            index = (index + 1) % searchMatches.size
                            scope.launch { listState.animateScrollToItem(leading + searchMatches[index]) }
                        }
                    },
                    modifier = Modifier.size(40.dp)
                ) {
                    Icon(Icons.Rounded.KeyboardArrowDown, contentDescription = tr("Next"), tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
                }
                NamedIconButton(
                    name = tr("Close"),
                    onClick = {
                        ui.showInChatSearchState.value = false
                        query = ""
                    },
                    modifier = Modifier.size(40.dp)
                ) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted, modifier = Modifier.size(16.dp))
                }
            }
        }
    }
}

/** The biggest gap (px) closed with an animation; beyond it the list jumps in one step. */
private const val STICK_SMOOTH_MAX_PX = 1200

/**
 * Whether the list must scroll down to keep the reader at the end after the room below changed: only if they were
 * following the end (they did not scroll up), are not dragging, and something is hidden below (0 = already there; a
 * huge value = the last item is not even on screen, so it needs a jump to it instead of a scroll by pixels).
 */
internal fun shouldStickToBottom(following: Boolean, dragging: Boolean, hiddenBelowPx: Int): Boolean =
    following && !dragging && hiddenBelowPx > 0

@Composable
internal fun FollowChatEnd(
    listState: LazyListState,
    generation: Int,
    hasSavedView: Boolean,
    messageCount: Int,
    lastMsgSignature: String?,
    isStreaming: Boolean,
    linkItems: Int,
    autoFollow: MutableState<Boolean>,
) {
    // Following the end happens before list measurement, so streamed text does not jump a frame later.
    val followed = remember(listState) { arrayOfNulls<Any>(1) }
    var userDragging by remember(listState) { mutableStateOf(false) }

    LaunchedEffect(listState) {
        listState.interactionSource.interactions.collect { interaction ->
            when (interaction) {
                is DragInteraction.Start -> userDragging = true
                is DragInteraction.Stop,
                is DragInteraction.Cancel -> userDragging = false
            }
        }
    }

    LaunchedEffect(userDragging, listState.canScrollForward) {
        if (userDragging && listState.canScrollForward) {
            autoFollow.value = false
        } else if (!listState.canScrollForward && listState.layoutInfo.totalItemsCount > 0) {
            // Before the first measure nothing scrolls forward yet: that is not «at the end».
            autoFollow.value = true
        }
    }

    // The room under the list changes without the messages changing: the «Thinking…» pill, the queue panel, the composer
    // or the keyboard grow the bottom bar and shrink the viewport. If the reader was at the end, keep them there.
    LaunchedEffect(listState) {
        snapshotFlow {
            val info = listState.layoutInfo
            Triple(info.viewportEndOffset - info.viewportStartOffset, info.visibleItemsInfo.lastOrNull()?.size ?: 0, info.totalItemsCount)
        }.distinctUntilChanged().collect {
            val hidden = listState.hiddenBelowPx()
            if (shouldStickToBottom(autoFollow.value, userDragging, hidden)) {
                val total = listState.layoutInfo.totalItemsCount
                when {
                    // The viewport shrank so much that the last item left the screen: jump to its end.
                    hidden == Int.MAX_VALUE -> if (total > 0) listState.scrollToItem(total - 1, 100_000)
                    // One smooth step for the small gap; a big one (a long item) jumps.
                    hidden <= STICK_SMOOTH_MAX_PX -> listState.animateScrollBy(hidden.toFloat())
                    else -> listState.scrollBy(hidden.toFloat())
                }
            }
        }
    }

    // Decided while composing, before the scroll below runs: a saved reading place must not be run over by «follow the end».
    @android.annotation.SuppressLint("RememberReturnType")
    remember(listState) { autoFollow.value = !hasSavedView }
    val shouldFollow = autoFollow.value
    SideEffect {
        if (shouldFollow && !userDragging && messageCount > 0) {
            val signature = listOf(lastMsgSignature, messageCount, isStreaming, generation)
            if (followed[0] != signature) {
                followed[0] = signature
                listState.requestScrollToItem(linkItems + messageCount - 1, 100_000)
            }
        }
    }
}

/** CAP-6: how many messages come after [anchorId]; 0 while it is unknown or the list no longer has it. */
internal fun messagesAfterAnchor(ids: List<String>, anchorId: String?): Int {
    if (anchorId == null) return 0
    val at = ids.indexOf(anchorId)
    return if (at < 0) 0 else ids.size - at - 1
}

@Composable
internal fun ChatScrollToEnd(
    listState: LazyListState,
    hasMessages: Boolean,
    autoFollow: MutableState<Boolean>,
    modifier: Modifier,
    messageIds: List<String> = emptyList(),
) {
    val scope = rememberCoroutineScope()
    val showScrollBottom by remember(listState, hasMessages, autoFollow) {
        derivedStateOf { hasMessages && listState.canScrollForward && !autoFollow.value }
    }
    // UX-7 / CAP-6: the last message the reader saw at the end is the anchor; only what comes after it is new.
    // Counting sizes was wrong: a refresh that replaces the list (or adds history above) moved the count, not the end.
    var anchorId by remember { mutableStateOf<String?>(null) }
    val lastId = messageIds.lastOrNull()
    LaunchedEffect(showScrollBottom, lastId) {
        if (!showScrollBottom || anchorId == null || messageIds.none { it == anchorId }) anchorId = lastId
    }
    val fresh = messagesAfterAnchor(messageIds, anchorId)
    AnimatedVisibility(
        visible = showScrollBottom,
        enter = fadeIn() + slideInVertically { it / 2 },
        exit = fadeOut() + slideOutVertically { it / 2 },
        modifier = modifier
            .padding(end = 16.dp, bottom = 12.dp)
    ) {
        Surface(
            shape = CircleShape,
            color = GeminiSurfaceHigh,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            shadowElevation = 6.dp,
            modifier = Modifier
                .size(40.dp)
                .clickable(role = Role.Button) {
                    autoFollow.value = true
                    val total = listState.layoutInfo.totalItemsCount
                    if (total > 0) {
                        scope.launch { listState.animateScrollToItem(total - 1, scrollOffset = 100_000) }
                    }
                }
        ) {
            Box(contentAlignment = Alignment.Center) {
                Icon(
                    imageVector = Icons.Rounded.KeyboardArrowDown,
                    contentDescription = tr("Go to the end"),
                    tint = GeminiBlue,
                    modifier = Modifier.size(22.dp)
                )
                if (fresh > 0) {
                    Surface(
                        shape = CircleShape,
                        color = GeminiPrimaryContainer,
                        modifier = Modifier.align(Alignment.TopEnd).offset(x = 6.dp, y = (-6).dp).defaultMinSize(minWidth = 18.dp, minHeight = 18.dp)
                    ) {
                        androidx.compose.material3.Text(
                            text = if (fresh > 9) "9+" else fresh.toString(),
                            style = MaterialTheme.typography.labelSmall,
                            color = GeminiOnPrimaryContainer,
                            modifier = Modifier.padding(horizontal = 4.dp),
                            textAlign = androidx.compose.ui.text.style.TextAlign.Center
                        )
                    }
                }
            }
        }
    }
}

/** CAP-18: a thin line over the first message after the conversation's context was compacted. */
@Composable
private fun CompactedMark() {
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        HorizontalDivider(modifier = Modifier.weight(1f), color = GeminiOutlineVariant)
        Text(tr("Context compacted here"), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
        HorizontalDivider(modifier = Modifier.weight(1f), color = GeminiOutlineVariant)
    }
}
