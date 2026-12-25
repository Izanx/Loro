package dev.sergiomoral.loro.ui

import androidx.compose.runtime.MutableState
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.components.cappedHeight
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.components.ScheduledTasksScreen
import dev.sergiomoral.loro.ui.components.NewsOnce
import dev.sergiomoral.loro.ui.components.ImageEditorScreen
import dev.sergiomoral.loro.ui.components.ImageReviewScreen
import dev.sergiomoral.loro.ui.components.PromptTemplateDialog
import dev.sergiomoral.loro.ui.components.NewProjectFolderDialog
import dev.sergiomoral.loro.ui.components.PromptsSheet
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import androidx.compose.material3.CircularProgressIndicator
import dev.sergiomoral.loro.ui.components.LoroAlertDialog
import dev.sergiomoral.loro.ui.components.LoroSegmented
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.LoroTextField
import android.net.Uri
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Edit
import dev.sergiomoral.loro.ui.components.ChatActionsSheet
import dev.sergiomoral.loro.ui.components.InboxSheet
import dev.sergiomoral.loro.ui.components.WorkspaceFilesState
import dev.sergiomoral.loro.ui.components.ArtifactsPanel
import dev.sergiomoral.loro.ui.components.WorkspaceToolTab
import dev.sergiomoral.loro.ui.components.WorkspaceScreen
import dev.sergiomoral.loro.ui.components.CodeFileViewerDialog
import dev.sergiomoral.loro.ui.components.FullScreenLayer
import dev.sergiomoral.loro.ui.components.EditMessageSheet
import dev.sergiomoral.loro.ui.components.ServerConnectionSheet
import dev.sergiomoral.loro.ui.components.LoroBottomSheet
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.components.AttachmentSheet
import dev.sergiomoral.loro.ui.components.DiffViewerSheet
import dev.sergiomoral.loro.ui.components.MarkdownText
import dev.sergiomoral.loro.ui.components.ModelAgentSheet
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// The sheets, dialogs and full-screen layers of the main screen (tarea 19: out of MainScreenBody).
@Composable
internal fun MainScreenOverlays(
    state: MainUiState,
    viewModel: MainViewModel,
    client: dev.sergiomoral.loro.data.ClientPreferences,
    workspace: dev.sergiomoral.loro.network.LoroApiClient.Workspace,
    workspaceFiles: dev.sergiomoral.loro.ui.components.WorkspaceFilesState,
    nodePrefs: dev.sergiomoral.loro.data.NodePreferences,
    previewServerImage: (String) -> Unit,
    onPickGalleryImage: () -> Unit,
    onPickDocument: () -> Unit,
    onTakeCameraPhoto: () -> Unit,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
    templateState: MutableState<String?>,
    retryPromptTargetState: MutableState<String?>,
    prefillPromptTextState: MutableState<String?>,
    editingQueuedState: MutableState<WaitingMessage?>,
    workspaceReferenceState: MutableState<String?>,
    showSchedulesState: MutableState<Boolean>,
    showPromptsSheetState: MutableState<Boolean>,
    showInChatSearchState: MutableState<Boolean>,
    editingMessageTargetState: MutableState<Pair<String, String>?>,
    editingImageState: MutableState<Uri?>,
    codeViewerTargetState: MutableState<Pair<java.io.File, String>?>,
    showSettingsScreenState: MutableState<Boolean>,
    settingsStartSectionState: MutableState<dev.sergiomoral.loro.ui.components.SettingsSection>,
    showServerConnectionSheetState: MutableState<Boolean>,
    showModelAgentSheetState: MutableState<Boolean>,
    showChatActionsSheetState: MutableState<Boolean>,
    showAttachmentSheetState: MutableState<Boolean>,
    previewImageSourceState: MutableState<Pair<Any, String>?>,
    inChatSearchQueryState: MutableState<String>,
) {
    val context = LocalContext.current
    var template by templateState
    var retryPromptTarget by retryPromptTargetState
    var prefillPromptText by prefillPromptTextState
    var editingQueued by editingQueuedState
    var workspaceReference by workspaceReferenceState
    var showSchedules by showSchedulesState
    var showPromptsSheet by showPromptsSheetState
    var showInChatSearch by showInChatSearchState
    var editingMessageTarget by editingMessageTargetState
    var editingImage by editingImageState
    var codeViewerTarget by codeViewerTargetState
    var showSettingsScreen by showSettingsScreenState
    var showServerConnectionSheet by showServerConnectionSheetState
    var showModelAgentSheet by showModelAgentSheetState
    var showChatActionsSheet by showChatActionsSheetState
    var showAttachmentSheet by showAttachmentSheetState
    var previewImageSource by previewImageSourceState
    var inChatSearchQuery by inChatSearchQueryState
    if (showAttachmentSheet) {
        AttachmentSheet(
            activeWorkdir = state.activeWorkdir,
            onDismiss = { showAttachmentSheet = false },
            onTakeCamera = onTakeCameraPhoto,
            onPickGallery = onPickGalleryImage,
            onPickDocument = onPickDocument,
            onOpenPrompts = {
                prefillPromptText = null
                showPromptsSheet = true
            },
            onOpenContract = { viewModel.openContract() },
        )
    }
    // Only once the criteria are there: a sheet opened while loading keeps its small height and hides its buttons.
    state.contractEditor?.takeIf { !it.loading }?.let { editor ->
        dev.sergiomoral.loro.ui.components.ContractEditorDialog(editor, onDismiss = { viewModel.closeContract() },
            onStart = { viewModel.startContract(it) })
    }

    template?.let { content ->
        PromptTemplateDialog(
            content, state.activeWorkdir, workspace,
            onDismiss = { template = null },
        ) { filled ->
            template = null
            viewModel.attachPrompt(filled)
        }
    }

    // Not over the welcome tour: it would hide behind the first thing a new user sees; it waits until the tour is closed.
    NewsOnce(state.isConnected && !state.welcomeTourOpen) { viewModel.maintenance() }
    // The Automation switches decide things in the chat too («Why?» when rejecting a change): read them once connected.
    androidx.compose.runtime.LaunchedEffect(state.isConnected) { if (state.isConnected) viewModel.loadAutomation() }
    if (showSchedules) {
        ScheduledTasksScreen(
            remember { viewModel.maintenance() }, state.activeWorkdir,
            state.engines.filter { it.available }.map { it.id to it.name }, state.activeEngine,
            onClose = { showSchedules = false }, onListen = { viewModel.speakMessage(it) },
            onOpenConversation = { cid, engine ->  // from a bot's page: its run's conversation, in its engine
                if (engine.isNotBlank() && engine != state.activeEngine) viewModel.selectEngine(engine, cid) else viewModel.selectConversation(cid)
            },
        )
    }

    editingQueued?.let { waitingItem ->
        QueuedMessageEditor(
            item = waitingItem,
            onDismiss = { editingQueued = null },
            onSave = { text, attachments, onSaved ->
                viewModel.editQueuedMessage(waitingItem, text, attachments, onSaved)
            },
        )
    }

    if (state.imagesToReview.isNotEmpty()) {
        ImageReviewScreen(
            images = state.imagesToReview,
            onDismiss = { viewModel.discardReview() },
            onAttach = { viewModel.attachReviewed(it) },
        )
    }

    editingImage?.let { source ->
        ImageEditorScreen(source, onDismiss = { editingImage = null }) { edited ->
            viewModel.replaceAttachment(source, edited)
            editingImage = null
        }
    }

    if (showPromptsSheet) {
        PromptsSheet(
            prompts = state.savedPrompts,
            isLoading = state.promptsLoading,
            error = state.promptsError,
            prefillContent = prefillPromptText,
            onLoad = { viewModel.loadPrompts() },
            onAttach = { prompt -> template = prompt.content },
            onSave = { id, title, content, projectOnly ->
                viewModel.savePrompt(id, title, content, projectOnly)
                prefillPromptText = null
            },
            onDelete = { id -> viewModel.deletePrompt(id) },
            onDismiss = {
                showPromptsSheet = false
                prefillPromptText = null
            }
        )
    }

    if (showServerConnectionSheet) {
        ServerConnectionSheet(
            nodes = state.settings.nodes,
            activeNodeId = state.settings.activeNodeId,
            isConnected = state.isConnected,
            connectionError = state.connectionError,
            serverStatus = state.serverStatus,
            onReconnect = { viewModel.reconnectAndLoadContext() },
            onSelectNode = { viewModel.selectNode(it) },
            onOpenSettings = {
                viewModel.refreshContext()
                showSettingsScreen = true
            },
            onDismiss = { showServerConnectionSheet = false }
        )
    }

    // «Te esperan» badge: asked every 15 s while the app is on screen and connected.
    val inboxLifecycle = androidx.lifecycle.compose.LocalLifecycleOwner.current
    LaunchedEffect(inboxLifecycle, state.isConnected, client.inboxBadge) {
        if (!state.isConnected || !client.inboxBadge) return@LaunchedEffect
        inboxLifecycle.repeatOnLifecycle(androidx.lifecycle.Lifecycle.State.STARTED) {
            while (true) {
                viewModel.refreshInboxCount()
                kotlinx.coroutines.delay(15_000)
            }
        }
    }
    if (state.inboxOpen) {
        InboxSheet(
            items = state.inboxItems,
            loading = state.inboxLoading,
            onOpen = { item ->
                viewModel.openInboxItem(item)
                if (item.target == "automation" && item.conversationId.isNullOrBlank()) {  // the engine check: its results are in Settings
                    settingsStartSectionState.value = dev.sergiomoral.loro.ui.components.SettingsSection.Automation
                    showSettingsScreen = true
                }
            },
            onDismissItem = viewModel::dismissInboxItem,
            onDecideAdjustment = viewModel::decideInboxAdjustment,
            onDeliver = viewModel::deliverInboxReport,
            onAnswerTeam = { item, answer -> viewModel.answerTeamQuestion(item.conversationId.orEmpty(), item.questionId.orEmpty(), answer) },
            onDismiss = viewModel::closeInbox,
            history = state.history,
            historyFailed = state.historyFailed,
            hasOlder = state.historyNext != null,
            engineName = { id -> state.engines.firstOrNull { it.id == id }?.name ?: dev.sergiomoral.loro.data.EngineNames.of(id) },
            onOpenEntry = viewModel::openActivityEntry,
            onLoadOlder = viewModel::loadOlderActivity,
        )
    }
    if (showChatActionsSheet) {
        ChatActionsSheet(
            hasMessages = state.messages.isNotEmpty(),
            onOpenFiles = if (state.isConnected && !client.showFiles) ({ viewModel.files.openWorkspaceTool(WorkspaceToolTab.Files) }) else null,
            onOpenTools = if (state.isConnected && !client.showTools) ({ viewModel.files.openDiffViewer(null) }) else null,
            onToggleAudio = if (!client.showAudio) viewModel::toggleAutoReadTts else null,
            safeMode = state.safeMode,
            isLightTheme = state.settings.themeMode == "light" ||
                (state.settings.themeMode == "system" && !androidx.compose.foundation.isSystemInDarkTheme()),
            onSearchInChat = {
                showInChatSearch = !showInChatSearch
                if (!showInChatSearch) inChatSearchQuery = ""
            },
            onExportMarkdown = {
                val md = viewModel.buildExportMarkdown()
                val cid = state.activeConversationId?.take(10) ?: "session"
                onExportFile("loro-chat-$cid.md", md.toByteArray())
            },
            onToggleSafeMode = { viewModel.toggleSafeMode() },
            onToggleTheme = { viewModel.toggleLightDarkTheme() },
            onOpenSettings = {
                viewModel.refreshContext()
                showSettingsScreen = true
            },
            onDismiss = { showChatActionsSheet = false },
            onContinueWithOtherAgent = if (state.isConnected && state.activeConversationId != null) ({ viewModel.openRelay() }) else null,
            onCompact = compactAction(state, viewModel),
            onOpenSchedules = if (state.isConnected) ({ showSchedules = true }) else null,
            onOpenKnowledge = if (state.isConnected) ({
                val p = state.serverStatus?.pendingProposals
                val hasKnowledgeProposals = ((p?.memories ?: 0) + (p?.skills ?: 0)) > 0
                viewModel.knowledge.openKnowledge(
                    if (hasKnowledgeProposals) dev.sergiomoral.loro.ui.KnowledgeTab.Proposals
                    else dev.sergiomoral.loro.ui.KnowledgeTab.Memories
                )
            }) else null,
            pendingKnowledgeCount = state.serverStatus?.pendingProposals?.let { it.memories + it.skills } ?: 0,
            pendingOrchestratorCount = state.serverStatus?.pendingProposals?.orchestrator ?: 0,
            onOpenOrchestrator = if (state.isConnected) ({ viewModel.orchestratorConfig.openOrchestratorConfig() }) else null,
            onOpenMetrics = if (state.isConnected) ({ viewModel.openMetrics() }) else null,
            onOpenInbox = if (state.isConnected) ({ viewModel.openInbox() }) else null,
            // The inbox also lists the proposals: one row for memories and skills, one for the orchestrator (C-54).
            inboxCount = if (!client.inboxBadge) 0 else state.inboxCount + proposalRows(state.serverStatus?.pendingProposals),
            onOpenContext = if (state.isConnected) ({ viewModel.openContextOptions(false) }) else null,
            onOpenContextDefaults = if (state.isConnected) ({ viewModel.openContextOptions(true) }) else null,
        )
    }

    editingMessageTarget?.let { target ->
        EditMessageSheet(
            initialText = target.second,
            onDismiss = { editingMessageTarget = null },
            onConfirm = { editedText ->
                viewModel.editAndResendMessage(target.first, editedText)
                editingMessageTarget = null
            }
        )
    }

    codeViewerTarget?.let { (localFile, content) ->
        CodeFileViewerDialog(
            file = localFile,
            content = content,
            onDismiss = { codeViewerTarget = null },
            onOpenExternal = {
                codeViewerTarget = null
                openDownloadedFile(context, localFile)
            }
        )
    }

    // Relay links of the open conversation (needs the task store; refreshed when the chat changes).
    LaunchedEffect(state.activeEngine, state.activeConversationId, state.isConnected) {
        if (state.isConnected) {
            viewModel.refreshTaskLinks()
            viewModel.refreshInterruptedRun()
        }
    }

    if (state.stopOrchestrationFor != null) {
        // C-32: «Send now» on a message for the orchestration on screen; the message stays queued unless agreed.
        LoroAlertDialog(
            onDismissRequest = { viewModel.answerStopOrchestration(stop = false) },
            title = { Text(if (state.queuedPrompts.firstOrNull { it.id == state.stopOrchestrationFor }?.engine == ORCHESTRATOR) "This will stop the orchestration" else "This will stop the turn in progress") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = { viewModel.answerStopOrchestration(stop = true) }) {
                    Text("Stop and send")
                }
            },
            dismissButton = {
                LoroTextButton(onClick = { viewModel.answerStopOrchestration(stop = false) }) { Text("Cancel") }
            },
        )
    }

    if (state.confirmStopBackground) {
        LoroAlertDialog(
            onDismissRequest = { viewModel.answerStopBackground(stop = false) },
            title = { Text("Stop the commands") },
            text = { Text("The agent already answered. Stopping now ends its background commands.") },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = { viewModel.answerStopBackground(stop = true) }) {
                    Text("Stop the commands")
                }
            },
            dismissButton = {
                LoroTextButton(onClick = { viewModel.answerStopBackground(stop = false) }) { Text("Keep waiting") }
            },
        )
    }

    state.copyOffer?.let { offer ->
        LoroAlertDialog(
            onDismissRequest = { viewModel.dismissCopyOffer() },
            title = {
                when (offer.kind) {
                    CopyOfferKind.Refused -> Text("This conversation cannot go on here now")
                    CopyOfferKind.NeedsWrite -> Text("To do this I have to change files")
                    CopyOfferKind.StopsOrchestration -> Text("This will stop the orchestration")
                }
            },
            text = { Text(offer.reason) },
            confirmButton = {
                if (offer.canCopy) {
                    LoroTextButton(style = LoroButtonStyle.Primary, onClick = { viewModel.continueInCopy() }) {
                        Text("Continue in a copy")
                    }
                } else if (offer.canWait) {
                    LoroTextButton(style = LoroButtonStyle.Primary, onClick = { viewModel.waitForProject() }) { Text("Wait in the queue") }
                }
            },
            dismissButton = {
                if (offer.canWait && offer.canCopy) LoroTextButton(onClick = { viewModel.waitForProject() }) { Text("Wait in the queue") }
                when (offer.kind) {
                    CopyOfferKind.NeedsWrite ->
                        LoroTextButton(style = LoroButtonStyle.Danger, onClick = { viewModel.stopOtherAndSend() }) { Text("Stop the other work") }
                    CopyOfferKind.StopsOrchestration ->
                        LoroTextButton(style = LoroButtonStyle.Danger, onClick = { viewModel.stopOtherAndSend() }) { Text("Stop and send") }
                    CopyOfferKind.Refused -> Unit
                }
                LoroTextButton(onClick = { viewModel.dismissCopyOffer() }) { Text("Cancel") }
            },
        )
    }

    state.quotaOffer?.let { offer ->
        val engineName = state.engines.firstOrNull { it.id == offer.engine }?.name ?: offer.engineName.ifBlank { offer.engine }
        // C-59: a chat other than the one on screen is continued from where it stopped.
        val source = offer.conversationId?.let { Triple(offer.engine, it, offer.workdir ?: state.activeWorkdir) }
        LoroAlertDialog(
            onDismissRequest = { viewModel.dismissQuotaOffer() },
            title = { Text(quotaNoticeText(engineName, offer.resetAt)) },
            text = {
                Text(
                    when {
                        source != null -> "It stopped in another conversation. Continue it with another agent? It gets the goal, your instructions and the state of the work."
                        offer.hadEffects -> "It made changes before stopping. You can continue with another agent: it gets what was done and checks the real state of the files."
                        else -> "Continue this conversation with another agent? It gets the goal, your instructions and the state of the work."
                    }
                )
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = { viewModel.openRelay("$engineName has run out of quota.", source) }) {
                    Text("Continue with another agent")
                }
            },
            dismissButton = {
                // 65: only when the server knew when the quota comes back.
                if (quotaResetAhead(offer.resetAt)) {
                    LoroTextButton(onClick = { viewModel.resumeAfterQuota(offer) }) { Text("Carry on when it is back") }
                }
                LoroTextButton(onClick = { viewModel.dismissQuotaOffer() }) { Text("Not now") }
            },
        )
    }

    state.knowledge?.let { knowledge ->
        dev.sergiomoral.loro.ui.components.KnowledgeScreen(
            state = knowledge,
            onTab = { viewModel.knowledge.setKnowledgeTab(it) },
            onNew = { viewModel.knowledge.newMemory() },
            onEdit = { viewModel.knowledge.editMemory(it) },
            onApprove = { viewModel.knowledge.approveProposal(it) },
            onDiscard = { viewModel.knowledge.discardMemory(it) },
            onToggleSkill = { id, on -> viewModel.knowledge.setSkillEnabled(id, on) },
            onViewSkill = { viewModel.knowledge.viewSkill(it) },
            onCloseSkill = { viewModel.knowledge.closeSkill() },
            onClose = { viewModel.knowledge.closeKnowledge() },
            onToSkill = { viewModel.knowledge.convertToSkill(it) },
            onKeepBoth = { viewModel.knowledge.keepBothProposal(it) },
            onReviewSkill = { viewModel.knowledge.reviewSkillProposal(it) },
            onDiscardSkill = { viewModel.knowledge.discardSkillProposal(it) },
            onGroup = viewModel.knowledge::groupIntoSkill,
            onExport = viewModel.knowledge::exportKnowledge,
            onImport = viewModel.knowledge::importKnowledge,
            onDiscoverSearch = viewModel.knowledge::discoverSearch,
            onDiscoverDetail = viewModel.knowledge::discoverDetail,
            onDiscoverInstall = viewModel.knowledge::discoverInstall,
            onMcpSearch = viewModel.knowledge::mcpSearch,
            onMcpDetail = viewModel.knowledge::mcpDetail,
            mcpInstaller = viewModel.knowledge.mcpInstaller(),
        )
    }

    state.skillEditor?.let { editor ->
        dev.sergiomoral.loro.ui.components.SkillEditorLayer(
            editor = editor,
            onSave = { name, description, content, scope -> viewModel.knowledge.saveSkill(name, description, content, scope) },
            onClose = { viewModel.knowledge.closeSkillEditor() },
        )
    }

    state.orchestrator?.let { orchestrator ->
        dev.sergiomoral.loro.ui.components.OrchestratorConfigScreen(
            state = orchestrator,
            engines = state.engines,
            usage = state.engineUsage,
            workdir = state.activeWorkdir,
            onClose = { viewModel.orchestratorConfig.closeOrchestratorConfig() },
            onSave = { viewModel.orchestratorConfig.saveOrchestratorProfile(it) },
            onApplyAptitude = { id, area, value -> viewModel.orchestratorConfig.applyAptitude(id, area, value) },
            onDismissAptitude = { id, area -> viewModel.orchestratorConfig.dismissAptitude(id, area) },
            onDecideCapability = { sug, apply -> viewModel.orchestratorConfig.decideCapability(sug, apply) },
            onCreateProfile = { name, profile -> viewModel.orchestratorConfig.createOrchestratorProfile(name, profile) },
            onRenameProfile = { id, name -> viewModel.orchestratorConfig.renameOrchestratorProfile(id, name) },
            onActivateProfile = { viewModel.orchestratorConfig.activateOrchestratorProfile(it) },
            onDeleteProfile = { viewModel.orchestratorConfig.deleteOrchestratorProfile(it) },
            onRestoreVersion = { viewModel.orchestratorConfig.restoreOrchestratorVersion(it) },
            onAckExternalChange = { viewModel.orchestratorConfig.ackOrchestratorExternalChange() },
            onAcceptProposal = { viewModel.orchestratorConfig.acceptOrchestratorProposal(it) },
            onDismissProposal = { viewModel.orchestratorConfig.dismissOrchestratorProposal(it) },
            onOpenLive = if (state.activeEngine == dev.sergiomoral.loro.ui.ORCHESTRATOR && !state.activeConversationId.isNullOrBlank()) {
                { viewModel.orchestrationLive.open() }
            } else null,
            liveBadge = liveBadgeCount(state.orchestrationLive, state.activeConversationId, state.serverStatus?.pendingProposals?.orchestrator ?: 0),
        )
    }

    // ORQ-VISTA: the «Live view» of the open orchestration, over its settings when opened from there.
    if (state.orchestrationLive.open) {
        dev.sergiomoral.loro.ui.components.OrchestrationLiveScreen(
            live = state.orchestrationLive,
            engines = state.engines,
            onClose = { viewModel.orchestrationLive.close() },
            onRefresh = { viewModel.orchestrationLive.refresh() },
            onSettings = {
                viewModel.orchestrationLive.close()
                if (state.orchestrator == null) viewModel.orchestratorConfig.openFromWorktree()
            },
            onFullScreen = { id -> viewModel.orchestrator.openDelegation(id) { file, text -> codeViewerTarget = file to text } },
            onExport = { format -> viewModel.orchestrationLive.export(format) { name, bytes -> onExportFile(name, bytes) } },
            onAnswerTeam = { questionId, answer ->
                viewModel.answerTeamQuestion(state.orchestrationLive.orchestrationId, questionId, answer)
            },
            suggestions = state.serverStatus?.pendingProposals?.orchestrator ?: 0,
            onStopTask = { id, reason -> viewModel.orchestrationLive.stopTask(id, reason) },
            onLoadDetail = { id -> viewModel.orchestrationLive.loadTaskDetail(id) },
            onLoadFullText = { key -> viewModel.orchestrationLive.loadFullText(key) },
            onTaskShown = { viewModel.orchestrationLive.taskShown() },
        )
    }

    // SUB-1: the «Team» of the subagents of the conversation on screen: the same screen as the orchestrator's Worktree.
    if (state.conversationTeam.open) {
        dev.sergiomoral.loro.ui.components.OrchestrationLiveScreen(
            live = state.conversationTeam,
            engines = state.engines,
            onClose = { viewModel.conversationTeam.close() },
            onRefresh = { viewModel.conversationTeam.refresh() },
            onSettings = {},
            onFullScreen = {},
            onTaskShown = { viewModel.conversationTeam.taskShown() },
            conversation = true,
            onLoadActivity = { id -> viewModel.conversationTeam.loadActivity(id) },
        )
    }

    state.metricsDays?.let { days ->
        dev.sergiomoral.loro.ui.components.MetricsScreen(
            days = days, data = state.metrics, error = state.metricsError,
            showDayChart = state.settings.client.statsDayChart, showByModel = state.settings.client.statsByModel,
            onDays = { viewModel.openMetrics(it) }, onClose = { viewModel.closeMetrics() },
        )
    }

    state.memoryEditor?.let { editor ->
        dev.sergiomoral.loro.ui.components.MemoryEditorLayer(
            editor = editor,
            projectLabel = state.activeWorkdir.takeIf { it.isNotBlank() && it != "~" },
            onSave = { text, scope, category, force, updateExisting -> viewModel.knowledge.saveMemory(text, scope, category, force, updateExisting) },
            onClose = { viewModel.knowledge.closeMemoryEditor() },
        )
    }

    state.relay?.let { relay ->
        dev.sergiomoral.loro.ui.components.RelaySheet(
            state = relay,
            engines = state.engines,
            onConfirmStop = { viewModel.confirmStopForRelay() },
            onContinueInCopy = { viewModel.continueRelayInCopy() },
            onStart = { target, goal, packet, workdir, model -> viewModel.startRelay(target, goal, packet, workdir, model) },
            onLoadModels = { viewModel.loadRelayModels(it) },
            onClose = { viewModel.closeRelay() },
        )
    }

    state.contextEditor?.let { editor ->
        var choice by remember(editor) { mutableStateOf(editor.current) }
        LoroAlertDialog(
            onDismissRequest = { viewModel.closeContextOptions() },
            title = { Text(if (editor.general) "What is sent by default" else "What is sent to the agent") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        if (editor.general) "The default for every conversation that has no choice of its own."
                        else if (!editor.conversationId.isNullOrBlank()) "Applies to this conversation from the next message. The agent already saw what it was sent before."
                        else "Applies to the next new conversation.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                    )
                    Text("Memory and skills in the context", style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    LoroSegmented(
                        listOf("all" to "Memories and skills", "memories" to "Only memories", "titles" to "Only titles", "none" to "Nothing"),
                        choice.knowledge, { choice = choice.copy(knowledge = it) },
                    )
                    Text("Loro tools for the agent (MCP)", style = MaterialTheme.typography.bodySmall, color = GeminiText)
                    LoroSegmented(
                        listOf("all" to "All of them", "read" to "Only the ones that read", "none" to "None"),
                        choice.tools, { choice = choice.copy(tools = it) },
                    )
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Ask the agent for a name when the conversation is new", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                        dev.sergiomoral.loro.ui.components.LoroSwitch(checked = choice.title, onCheckedChange = { choice = choice.copy(title = it) }, label = "Ask the agent for a name when the conversation is new")
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Let the agent propose memories and skills", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                        dev.sergiomoral.loro.ui.components.LoroSwitch(checked = choice.proposals, onCheckedChange = { choice = choice.copy(proposals = it) }, label = "Let the agent propose memories and skills")
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Ask for a short progress line every few steps on long tasks", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, color = GeminiText)
                        dev.sergiomoral.loro.ui.components.LoroSwitch(checked = choice.progress, onCheckedChange = { choice = choice.copy(progress = it) }, label = "Ask for a short progress line every few steps on long tasks")
                    }
                }
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = { viewModel.saveContextOptions(choice) }) { Text("Save") }
            },
            dismissButton = { LoroTextButton(onClick = { viewModel.closeContextOptions() }) { Text("Cancel") } },
        )
    }

    state.pendingPrincipalChange?.let { name ->
        LoroAlertDialog(
            onDismissRequest = { viewModel.orchestrator.declinePrincipalChange() },
            title = { Text("Change the principal?") },
            text = {
                Text(tr("The orchestrator profile now uses another principal ({}). This conversation would continue with it, with a summary of what happened. Continue?").replace("{}", name))
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = { viewModel.orchestrator.confirmPrincipalChange() }) {
                    Text("Change and continue")
                }
            },
            dismissButton = { LoroTextButton(onClick = { viewModel.orchestrator.declinePrincipalChange() }) { Text("Cancel") } },
        )
    }

    if (state.pendingBusyChange) {
        LoroAlertDialog(
            onDismissRequest = { viewModel.dismissBusyChange() },
            title = { Text("A task is running") },
            text = {
                Text(
                    "That project is working. This change needs it stopped; what it has done so far stays in your files."
                )
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = { viewModel.stopTaskAndApplyChange() }) {
                    Text("Stop and continue")
                }
            },
            dismissButton = { LoroTextButton(onClick = { viewModel.dismissBusyChange() }) { Text("Wait") } },
        )
    }

    if (state.diffViewerOpen) {
        DiffViewerSheet(
            diffData = state.diffData,
            selectedPath = state.diffSelectedPath,
            isLoading = state.diffLoading,
            onSelectFile = { path -> viewModel.files.openDiffViewer(path) },
            onOpenWorktree = viewModel::openWorktree,
            onOpenFile = { reference ->
                workspaceReference = reference
                viewModel.files.openWorkspaceTool(WorkspaceToolTab.Files)
            },
            onDismiss = { viewModel.files.closeDiffViewer() },
            onSendReview = { text -> viewModel.files.prefillComposer(text) },
            activeWorkdir = state.activeWorkdir,
            terminalOutput = state.terminalOutput,
            terminalRunning = state.terminalRunning,
            onRunCommand = { cmd -> viewModel.runTerminalCommand(cmd) },
            onCancelTerminal = { viewModel.cancelTerminalCommand() },
            gitCommitTitle = state.gitCommitTitle,
            gitCommitDescription = state.gitCommitDescription,
            gitGeneratingCommit = state.gitGeneratingCommit,
            gitBusy = state.gitBusy,
            gitStatusMessage = state.gitStatusMessage,
            onCommitTitleChange = { viewModel.updateGitCommitTitle(it) },
            onCommitDescChange = { viewModel.updateGitCommitDescription(it) },
            onGenerateAiCommit = { viewModel.generateAiCommitMessage() },
            onCommit = { push -> viewModel.submitGitCommit(push) },
            onPush = { viewModel.runGitPush() },
            onRevert = { path -> viewModel.runGitRevert(path) },
            onSelectDiffSource = { src -> viewModel.files.setDiffSource(src) },
            onAcceptSessionDiff = { path -> viewModel.files.acceptSessionDiff(path) },
            onRejectSessionDiff = { path -> viewModel.files.rejectSessionDiff(path) },
            workspace = workspace,
            gitScope = state.gitDiffScope,
            onGitDiff = { path, kind -> viewModel.files.openDiffViewer(path, "git", kind) },
            activeTab = state.workspaceToolTab,
            onSelectTab = viewModel.files::openWorkspaceTool,
            filesContent = { visible ->
                WorkspaceScreen(
                    visible, workspace, workspaceFiles, viewModel.files::closeDiffViewer, viewModel::attachWorkspaceFile,
                    requestedFile = workspaceReference, onFileRequestHandled = { workspaceReference = null },
                    onViewImage = previewServerImage,
                    onOpenOutsideProject = { outPath ->
                        viewModel.files.closeDiffViewer()
                        viewModel.openArtifact(outPath)
                    },
                )
            },
            artifactsContent = {
                ArtifactsPanel(
                    workdir = state.activeWorkdir,
                    artifacts = state.artifacts,
                    loading = state.artifactsLoading,
                    error = state.artifactsError,
                    onRefresh = viewModel::refreshArtifacts,
                    onOpen = { artifact ->
                        viewModel.files.closeDiffViewer()
                        viewModel.openArtifact(artifact.path)
                    },
                    onOpenConversation = { artifact ->
                        viewModel.files.closeDiffViewer()
                        viewModel.selectConversation(artifact.conversationId, artifact.engine)
                    },
                    onRemove = viewModel::removeArtifact,
                )
            },
            reviewCommit = state.openCommitReview,
            sessionScope = state.sessionScope,
            onSessionScope = viewModel.files::setSessionScope,
            onSendTerminalOutput = { text ->
                viewModel.onInputTextChange(listOf(state.inputText, text).filter { it.isNotBlank() }.joinToString("\n\n"))
                viewModel.files.closeDiffViewer()
            }
        )
    }

    val previewPair = previewImageSource
    if (previewPair != null) {
        FullScreenImageDialog(
            source = previewPair.first,
            title = previewPair.second,
            onDismiss = { previewImageSource = null }
        )
    }

    if (state.artifactViewerTitle != null) {
        FullScreenLayer(GeminiBg, onDismiss = { viewModel.closeArtifact() }) {
            Column(Modifier.fillMaxSize().padding(horizontal = 16.dp, vertical = 8.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        androidx.compose.material3.Text(
                            state.artifactViewerTitle.orEmpty(), style = MaterialTheme.typography.titleMedium,
                            color = GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        )
                        Text("Generated artifact", style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted)
                    }
                    NamedIconButton(name = tr("Close"), onClick = { viewModel.closeArtifact() }) {
                        Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiText)
                    }
                }
                Box(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                    if (state.artifactViewerLoading) {
                        androidx.compose.material3.CircularProgressIndicator(
                            color = GeminiBlue,
                            modifier = Modifier.align(Alignment.Center).size(26.dp)
                        )
                    } else {
                        MarkdownText(markdown = state.artifactViewerContent.orEmpty())
                    }
                }
            }
        }
    }

    if (state.folderBrowserOpen) {
        val browseData = state.folderBrowserData
        LoroBottomSheet(
            title = "Project folder",
            icon = Icons.Rounded.Folder,
            subtitle = browseData?.currentPath ?: state.activeWorkdir,
            onDismiss = { viewModel.closeFolderBrowser() }
        ) {
            var newFolderIn by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf<String?>(null) }
            newFolderIn?.let { folder ->
                NewProjectFolderDialog(
                    onDismiss = { newFolderIn = null },
                    onCreate = { name, git, failed ->
                        viewModel.createProjectFolder(folder, name, git) { error ->
                            if (error == null) newFolderIn = null else failed(error)
                        }
                    }
                )
            }
            LoroTextButton(onClick = { newFolderIn = browseData?.currentPath }, enabled = browseData != null) {
                Text("New folder")
            }
            val parent = browseData?.parentPath
            if (parent != null) {
                Surface(
                    shape = CircleShape,
                    color = GeminiSurfaceContainer,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button) { viewModel.browseFolder(parent) }
                ) {
                    Text(
                        text = "↑ Up one folder",
                        style = MaterialTheme.typography.labelMedium,
                        color = GeminiBlue,
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                    )
                }
            }
            if (state.folderBrowserLoading) {
                Box(
                    modifier = Modifier.fillMaxWidth().height(120.dp),
                    contentAlignment = Alignment.Center
                ) {
                    androidx.compose.material3.CircularProgressIndicator(color = GeminiBlue)
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().height(cappedHeight(280)),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    items(browseData?.dirs.orEmpty(), key = { it.path }) { dir ->
                        Surface(
                            shape = RoundedCornerShape(14.dp),
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button) { viewModel.browseFolder(dir.path) }
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    modifier = Modifier.weight(1f)
                                ) {
                                    Icon(
                                        Icons.Rounded.Folder,
                                        contentDescription = null,
                                        tint = if (dir.isGit) GeminiBlue else GeminiTextMuted,
                                        modifier = Modifier.size(18.dp)
                                    )
                                    androidx.compose.material3.Text(
                                        text = dir.name,
                                        color = GeminiText,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                                if (dir.isGit) {
                                    Text(text = "git", style = MaterialTheme.typography.labelSmall, color = GeminiBlue)
                                }
                            }
                        }
                    }
                }
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                LoroTextButton(
                    onClick = { viewModel.closeFolderBrowser() },
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Cancel")
                }
                LoroTextButton(
                    onClick = {
                        val chosen = browseData?.currentPath ?: state.activeWorkdir
                        viewModel.selectCustomProjectFolder(chosen)
                    },
                    style = LoroButtonStyle.Primary,
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Use this folder")
                }
            }
        }
    }

    if (state.desktopImportOpen) {
        LoroBottomSheet(
            title = "Import from Antigravity App",
            icon = Icons.Rounded.Download,
            subtitle = "Recent desktop conversations",
            onDismiss = { if (state.desktopImportingId == null) viewModel.closeDesktopImport() }
        ) {
            if (state.desktopImportLoading) {
                Box(
                    modifier = Modifier.fillMaxWidth().height(120.dp),
                    contentAlignment = Alignment.Center
                ) {
                    androidx.compose.material3.CircularProgressIndicator(color = GeminiBlue)
                }
            } else if (state.desktopConversations.isEmpty()) {
                Text(
                    "No conversations left to import.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = GeminiTextMuted
                )
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().height(cappedHeight(320)),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    items(state.desktopConversations, key = { it.id }) { item ->
                        val importingThis = state.desktopImportingId == item.id
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = GeminiSurfaceContainer,
                            border = BorderStroke(1.dp, GeminiOutlineVariant),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Row(
                                modifier = Modifier.padding(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    androidx.compose.material3.Text(
                                        text = item.title,
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = GeminiText,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                    Text(
                                        text = item.modified,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiTextMuted
                                    )
                                }
                                Surface(
                                    shape = CircleShape,
                                    color = GeminiPrimaryContainer,
                                    modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, enabled = state.desktopImportingId == null) {
                                        viewModel.importDesktopConversation(item.id)
                                    }
                                ) {
                                    Text(
                                        text = if (importingThis) "Importing…" else "Import",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = GeminiOnPrimaryContainer,
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp)
                                    )
                                }
                            }
                        }
                    }
                }
            }
            LoroTextButton(
                enabled = state.desktopImportingId == null,
                onClick = { viewModel.closeDesktopImport() },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Close")
            }
        }
    }

    if (showModelAgentSheet) {
        ModelAgentSheet(
            models = state.models,
            favorites = nodePrefs.engines[state.activeEngine]?.favorites.orEmpty(),
            onToggleFavorite = viewModel::toggleFavoriteModel,
            engineId = state.activeEngine,
            activeModel = state.activeModel,
            activeEffort = state.activeEffort,
            activeMode = state.activeMode,
            onSelectModel = { viewModel.selectModel(it) },
            onSelectEffort = { viewModel.selectEffort(it) },
            onSelectMode = { viewModel.selectMode(it) },
            onDismiss = { showModelAgentSheet = false },
            quotas = state.quotas,
            otherEngines = state.engineUsage.filter { it.id != state.activeEngine },
        )
    }

    if (retryPromptTarget != null) {
        ModelAgentSheet(
            models = state.models,
            favorites = nodePrefs.engines[state.activeEngine]?.favorites.orEmpty(),
            onToggleFavorite = viewModel::toggleFavoriteModel,
            engineId = state.activeEngine,
            activeModel = state.activeModel,
            activeEffort = state.activeEffort,
            activeMode = state.activeMode,
            onSelectModel = { viewModel.selectModel(it) },
            onSelectEffort = { viewModel.selectEffort(it) },
            onSelectMode = { viewModel.selectMode(it) },
            onDismiss = { retryPromptTarget = null },
            quotas = state.quotas,
            otherEngines = state.engineUsage.filter { it.id != state.activeEngine },
            titleText = "Retry with another model",
            helperNotice = "Pick the model and effort to generate this answer again.",
            onConfirmRetry = {
                val p = retryPromptTarget.orEmpty()
                retryPromptTarget = null
                if (p.isNotBlank()) viewModel.retryPrompt(p)
            }
        )
    }
}

@Composable
internal fun MainExitConfirmation(showExitConfirm: MutableState<Boolean>) {
    if (showExitConfirm.value) {
        val activity = LocalContext.current as? android.app.Activity
        LoroAlertDialog(
            onDismissRequest = { showExitConfirm.value = false },
            title = { Text("Leave Loro?") },
            text = { Text("If a response is running, the server keeps working on it.") },
            confirmButton = {
                LoroTextButton(
                    onClick = { showExitConfirm.value = false; activity?.finish() },
                    style = LoroButtonStyle.Primary
                ) { Text("Leave") }
            },
            dismissButton = { LoroTextButton(onClick = { showExitConfirm.value = false }) { Text("Cancel") } }
        )
    }
}

/** Whether the quota notice's reset time is known and still ahead. */
private fun quotaResetAhead(resetAt: String): Boolean =
    resetAt.isNotBlank() && runCatching { java.time.OffsetDateTime.parse(resetAt).toInstant().isAfter(java.time.Instant.now()) }.getOrDefault(false)
