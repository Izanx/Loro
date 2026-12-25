package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.verticalScroll
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import dev.sergiomoral.loro.ui.components.KeepAwakeCard
import dev.sergiomoral.loro.ui.components.MaintenanceScreen
import dev.sergiomoral.loro.ui.components.PerformanceCard
import dev.sergiomoral.loro.ui.components.SettingsAndStatusScreen
import dev.sergiomoral.loro.voice.LocalVoiceOption

/** The settings page, with the pages opened from its summary (Updates, MCP tools, Storage). */
@Composable
internal fun MainSettingsPage(
    state: MainUiState,
    viewModel: MainViewModel,
    ui: MainScreenUi,
    localVoices: List<LocalVoiceOption>,
    onExportFile: (name: String, bytes: ByteArray) -> Unit,
) {
    AskForAutomation(state, viewModel)
    val settingsDetailTitle = if (state.updatesOpen) "Updates" else if (state.mcpOpen) "MCP tools"
        else if (ui.showMaintenanceState.value) "Storage and diagnostics" else ""
    val settingsDetail: (@Composable () -> Unit)? = when {
        state.updatesOpen -> {
            {
                dev.sergiomoral.loro.ui.components.UpdatesScreen(
                    data = state.updates, message = state.updatesMessage, busy = state.updatesBusy,
                    updatingEngine = state.updatingEngine, engineUpdates = state.engineUpdates,
                    onRefresh = { viewModel.loadUpdates() }, onSaveRepository = { viewModel.loadUpdates(it) },
                    onUpdateEngine = viewModel::updateEngine, onUpdateSpeech = viewModel::updateSpeech,
                onAutoUpdate = viewModel::setAutoUpdate,
                )
            }
        }
        state.mcpOpen -> {
            {
                dev.sergiomoral.loro.ui.components.McpScreen(
                    data = state.mcpConfig, message = state.mcpMessage,
                    onSave = viewModel::saveMcp,
                )
            }
        }
        ui.showMaintenanceState.value -> {
            { MaintenanceScreen(remember { viewModel.maintenance() }) }
        }
        else -> null
    }

    AnimatedVisibility(
        visible = ui.showSettingsScreenState.value,
        enter = fadeIn() + slideInVertically { it / 10 },
        exit = fadeOut() + slideOutVertically { it / 10 }
    ) {
        // Back to the first tab for the next opening, whoever asked for another one.
        androidx.compose.runtime.DisposableEffect(Unit) {
            onDispose { ui.settingsStartSectionState.value = dev.sergiomoral.loro.ui.components.SettingsSection.Home }
        }
        SettingsAndStatusScreen(
            startSection = ui.settingsStartSectionState.value,
            inlinePage = { section -> inlineSettingsPage(section, state, viewModel) },
            onSectionShown = { section ->
                if (state.isConnected) when (section) {
                    dev.sergiomoral.loro.ui.components.SettingsSection.Updates -> viewModel.loadUpdates()
                    dev.sergiomoral.loro.ui.components.SettingsSection.Mcp -> viewModel.loadMcp()
                    else -> Unit
                }
            },
            safeMode = state.safeMode,
            onToggleSafeMode = { viewModel.toggleSafeMode() },
            activeProject = state.activeWorkdir,
            speechModels = { viewModel.speechModels() },
            currentSettings = state.settings,
            engines = state.engines,
            activeEngine = state.activeEngine,
            connectionError = state.connectionError,
            isConnected = state.isConnected,
            serverStatus = state.serverStatus,
            quotas = state.quotas,
            engineUsage = state.engineUsage,
            localVoices = localVoices,
            isLoading = state.isContextLoading,
            sandboxTurns = state.sandboxTurns,
            onSetSandboxTurns = { viewModel.setSandboxTurns(it) },
            copyChangesInBranch = state.copyChangesInBranch,
            onSetCopyChangesInBranch = { viewModel.setCopyChangesInBranch(it) },
            projectSharing = state.projectSharing,
            onSetProjectSharing = { viewModel.setProjectSharing(it) },
            onRefresh = { viewModel.refreshContext() },
            onSelectNode = { viewModel.selectNode(it) },
            onUpsertNode = { node, makeActive -> viewModel.upsertNode(node, makeActive) },
            onDeleteNode = { viewModel.deleteNode(it) },
            onTestVoice = { useNeural, neuralId, localName, rate, pitch ->
                viewModel.testVoiceSample(useNeural, neuralId, localName, rate, pitch)
            },
            onChangeSettings = viewModel::updateDeviceSettings,
            onBack = { ui.showSettingsScreenState.value = false },
            serverLogs = state.serverLogs,
            serverLogsLoading = state.serverLogsLoading,
            onRefreshServerLogs = { viewModel.refreshServerLogs() },
            onUpdateServerLogSettings = { viewModel.updateServerLogSettings(it) },
            onClearServerLogs = { viewModel.clearServerLogs() },
            onDownloadServerLogs = {
                viewModel.downloadServerLogs { name, bytes -> onExportFile(name, bytes) }
            },
            detailTitle = settingsDetailTitle,
            detailContent = settingsDetail,
            onCloseDetail = {
                when {
                    state.updatesOpen -> viewModel.closeUpdates()
                    state.mcpOpen -> viewModel.closeMcp()
                    else -> ui.showMaintenanceState.value = false
                }
            },
        )
    }
}

/** The Automation tab exists only with a server that has those settings: it is asked before the screen opens. */
@Composable
private fun AskForAutomation(state: MainUiState, viewModel: MainViewModel) {
    androidx.compose.runtime.LaunchedEffect(state.settings.activeNode, state.isConnected) {
        if (state.isConnected) viewModel.loadAutomation()
    }
}

/** What the Automation tab draws; null (no tab) with a server that does not know those settings. */
private fun automationPage(state: MainUiState, viewModel: MainViewModel): (@Composable () -> Unit)? =
    state.automation?.let { setting ->
        {
            // An inline page has no scroll of its own: with every switch on, the card is taller than a phone.
            androidx.compose.foundation.layout.Column(
                // With the keyboard up, the model fields scroll above it instead of being typed blind under it.
                androidx.compose.ui.Modifier.fillMaxSize().imePadding().verticalScroll(androidx.compose.foundation.rememberScrollState()),
            ) {
                dev.sergiomoral.loro.ui.components.AutomationCard(
                    setting, state.activeWorkdir, state.caseCount,
                    viewModel::setCaseBank, viewModel::loadCaseCount, viewModel::deleteCases, viewModel::setStaleMemories,
                    viewModel::setLoopWatch, viewModel::setLoopAttempts, viewModel::setTaskState,
                    viewModel::setDayAfter, viewModel::setDayAfterEngine, viewModel::setDayAfterModel,
                    viewModel::setCrossReview, { viewModel.orchestratorConfig.openOrchestratorConfig() },
                    viewModel::setLearnCorrections, viewModel::setAutomationNumber,
                )
                androidx.compose.foundation.layout.Spacer(androidx.compose.ui.Modifier.height(12.dp))
                dev.sergiomoral.loro.ui.components.HelperEngineCard(setting, viewModel::setHelperEngine, viewModel::setHelperModel)
                androidx.compose.foundation.layout.Spacer(androidx.compose.ui.Modifier.height(12.dp))
                dev.sergiomoral.loro.ui.components.EngineCanaryCard(
                    setting, state.engineCanary, viewModel::setEngineCanary, viewModel::loadEngineCanary, viewModel::runEngineCanary,
                )
            }
        }
    }

/** The pages of the settings that come from the server or have their own card, by section; null: the usual page. */
private fun inlineSettingsPage(
    section: dev.sergiomoral.loro.ui.components.SettingsSection, state: MainUiState, viewModel: MainViewModel,
): (@Composable () -> Unit)? =
    when (section) {
        dev.sergiomoral.loro.ui.components.SettingsSection.Connection -> ({ KeepAwakeCard(state.settings.activeNode, state.isConnected, state.keepAwake, viewModel::loadKeepAwake, viewModel::setKeepAwake) })
        dev.sergiomoral.loro.ui.components.SettingsSection.Automation -> automationPage(state, viewModel)
        dev.sergiomoral.loro.ui.components.SettingsSection.Diagnostic -> ({
            PerformanceCard(state.settings.activeNode, state.isConnected, state.performance, viewModel::refreshPerformance)
        })
        dev.sergiomoral.loro.ui.components.SettingsSection.Updates -> ({
            dev.sergiomoral.loro.ui.components.UpdatesScreen(
                data = state.updates, message = state.updatesMessage, busy = state.updatesBusy,
        updatingEngine = state.updatingEngine, engineUpdates = state.engineUpdates,
                onRefresh = { viewModel.loadUpdates() }, onSaveRepository = { viewModel.loadUpdates(it) },
                onUpdateEngine = viewModel::updateEngine, onUpdateSpeech = viewModel::updateSpeech,
            )
        })
        dev.sergiomoral.loro.ui.components.SettingsSection.Mcp -> ({
            dev.sergiomoral.loro.ui.components.McpScreen(data = state.mcpConfig, message = state.mcpMessage, onSave = viewModel::saveMcp)
        })
        dev.sergiomoral.loro.ui.components.SettingsSection.Engines -> acpPage(state, viewModel)
        dev.sergiomoral.loro.ui.components.SettingsSection.Security -> limitsPage(state, viewModel)
        dev.sergiomoral.loro.ui.components.SettingsSection.Storage -> ({
            // One column with one scroll: the page host stacks its children (they were drawn on top of each other).
            androidx.compose.foundation.layout.Column(
                androidx.compose.ui.Modifier.fillMaxSize().verticalScroll(androidx.compose.foundation.rememberScrollState()),
            ) {
                MaintenanceScreen(remember { viewModel.maintenance() }, scrolls = false)
                androidx.compose.foundation.layout.Spacer(androidx.compose.ui.Modifier.height(12.dp))
                dev.sergiomoral.loro.ui.components.ServerPrefsCard(
                    state.settings.activeNode, state.isConnected, state.serverPrefs, viewModel::loadServerPrefs,
                    viewModel::setArtifactKind, viewModel::setBackupEveryHours,
                )
            }
        })
        else -> null
    }

/** Settings → Security: what the system imposes on the engines (block 13). */
private fun limitsPage(state: MainUiState, viewModel: MainViewModel): @Composable () -> Unit = {
    dev.sergiomoral.loro.ui.components.SystemLimitsCard(remember { viewModel.maintenance() }, state.isConnected)
}

/** Settings → Engines: the ACP catalogue under the engines of this phone (block 12). */
private fun acpPage(state: MainUiState, viewModel: MainViewModel): @Composable () -> Unit = {
    dev.sergiomoral.loro.ui.components.AcpEnginesCard(
        remember { viewModel.maintenance() }, state.isConnected, onChanged = { viewModel.refreshEngines() },
    )
}
