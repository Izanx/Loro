package dev.sergiomoral.loro.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import dev.sergiomoral.loro.ui.components.ConversationNotesDialog
import dev.sergiomoral.loro.ui.components.NotesActions
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.ui.components.NavigationDrawerContent
import dev.sergiomoral.loro.ui.components.countedQuotaOf

/** The conversations drawer. */
@Composable
internal fun MainDrawer(state: MainUiState, viewModel: MainViewModel, ui: MainScreenUi, closeDrawer: () -> Unit) {
    val nodePrefs = state.settings.client.node(state.settings.activeNodeId)
    var notesFor by remember { mutableStateOf<String?>(null) }
    notesFor?.let { cid ->
        ConversationNotesDialog(
            NotesActions(
                load = { viewModel.loadNotes(cid) },
                save = { notes, include -> viewModel.saveNotes(cid, notes, include) },
                summarize = { useModel -> viewModel.summarize(cid, useModel) },
                regenerateTitle = { useModel -> viewModel.regenerateTitle(cid, useModel) },
            ),
            onDismiss = { notesFor = null },
        )
    }
    NavigationDrawerContent(
        isConnected = state.isConnected,
        checkingConnection = state.startingUp,
        nodes = state.settings.nodes,
        activeNode = state.settings.activeNode,
        engines = nodePrefs.orderedEngines(state.engines),
        activity = withLocalRun(state),
        hiddenEngines = nodePrefs.hiddenEngines,
        activeEngine = state.activeEngine,
        orchestratorOpen = state.activeEngine == dev.sergiomoral.loro.ui.ORCHESTRATOR,
        isSwitchingEngine = state.isSwitchingEngine,
        loadingLists = state.startingUp || state.isContextLoading,
        projects = state.projects,
        activeWorkdir = state.activeWorkdir,
        conversations = state.conversations,
        searchResults = state.conversationSearchResults,
        activeConversationId = state.activeConversationId,
        serverStatus = state.serverStatus,
        quotaPercent = state.quotaUsage?.let(::countedQuotaOf)?.percent,
        onNewChat = {
            closeDrawer()
            viewModel.startNewSession()
        },
        onSearchConversations = { viewModel.searchConversationsContent(it) },
        onSelectNode = { viewModel.selectNode(it) },
        onSelectEngine = { viewModel.selectEngine(it) },
        onOpenOrchestrator = {
            closeDrawer()
            viewModel.selectEngine(dev.sergiomoral.loro.ui.ORCHESTRATOR)
        },
        onSelectProject = {
            closeDrawer()
            viewModel.selectProject(it)
        },
        onSelectConversation = { id, engine ->
            closeDrawer()
            viewModel.selectConversation(id, engine)
        },
        onSelectChild = { orchestrationId, delegationId ->
            closeDrawer()
            viewModel.orchestrator.openChild(orchestrationId, delegationId) { file, text -> ui.codeViewerTargetState.value = file to text }
        },
        onRenameConversation = { cid, title -> viewModel.renameConversation(cid, title) },
        onTogglePinConversation = { cid, pinned -> viewModel.togglePinConversation(cid, pinned) },
        onArchiveConversation = { cid, archived -> viewModel.setConversationArchived(cid, archived) },
        onCompactConversation = { viewModel.compactConversation(it) },
        onConversationNotes = { notesFor = it },
        onDeleteConversation = { viewModel.deleteConversation(it) },
        onImportDesktop = {
            closeDrawer()
            viewModel.openDesktopImport()
        },
        onOpenFolderBrowser = {
            closeDrawer()
            viewModel.openFolderBrowser()
        },
        onOpenServerAndSettings = {
            closeDrawer()
            viewModel.refreshContext()
            ui.settingsStartSectionState.value = dev.sergiomoral.loro.ui.components.SettingsSection.Connection
            ui.showSettingsScreenState.value = true
        }
    )
}
