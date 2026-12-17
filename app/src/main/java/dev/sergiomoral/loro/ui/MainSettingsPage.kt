package dev.sergiomoral.loro.ui

import androidx.compose.animation.AnimatedVisibility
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
    val settingsDetailTitle = when {
        state.updatesOpen -> "Updates"
        state.mcpOpen -> "MCP tools"
        ui.showMaintenanceState.value -> "Storage and diagnostics"
        else -> ""
    }
    val settingsDetail: (@Composable () -> Unit)? = when {
        state.updatesOpen -> {
            {
                dev.sergiomoral.loro.ui.components.UpdatesScreen(
                    data = state.updates, message = state.updatesMessage, busy = state.updatesBusy,
                    onRefresh = { viewModel.loadUpdates() }, onSaveRepository = { viewModel.loadUpdates(it) },
                    onUpdateEngine = viewModel::updateEngine, onUpdateSpeech = viewModel::updateSpeech,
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
            inlinePage = { section ->
                when (section) {
                    dev.sergiomoral.loro.ui.components.SettingsSection.Connection -> ({ KeepAwakeCard(state.settings.activeNode, state.isConnected, state.keepAwake, viewModel::loadKeepAwake, viewModel::setKeepAwake) })
                    dev.sergiomoral.loro.ui.components.SettingsSection.Diagnostic -> ({
                        PerformanceCard(state.settings.activeNode, state.isConnected, state.performance, viewModel::refreshPerformance)
                    })
                    dev.sergiomoral.loro.ui.components.SettingsSection.Updates -> ({
                        dev.sergiomoral.loro.ui.components.UpdatesScreen(
                            data = state.updates, message = state.updatesMessage, busy = state.updatesBusy,
                            onRefresh = { viewModel.loadUpdates() }, onSaveRepository = { viewModel.loadUpdates(it) },
                            onUpdateEngine = viewModel::updateEngine, onUpdateSpeech = viewModel::updateSpeech,
                        )
                    })
                    dev.sergiomoral.loro.ui.components.SettingsSection.Mcp -> ({
                        dev.sergiomoral.loro.ui.components.McpScreen(data = state.mcpConfig, message = state.mcpMessage, onSave = viewModel::saveMcp)
                    })
                    dev.sergiomoral.loro.ui.components.SettingsSection.Storage -> ({
                        MaintenanceScreen(remember { viewModel.maintenance() })
                    })
                    else -> null
                }
            },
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
