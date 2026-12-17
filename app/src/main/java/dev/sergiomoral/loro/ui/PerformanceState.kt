package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.EngineProcess
import dev.sergiomoral.loro.data.PerformanceSnapshot
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

@ConsistentCopyVisibility
data class PerformanceState internal constructor(
    internal val node: ServerNode? = null,
    internal val snapshot: PerformanceSnapshot? = null,
    internal val loading: Boolean = false,
    internal val failed: Boolean = false,
)

internal fun MainViewModel.refreshPerformance(engine: EngineProcess? = null) {
    val state = _uiState.value
    val settings = state.settings
    val baseUrl = activeBaseUrl(settings)
    val node = settings.activeNode
    val existing = state.performance.takeIf { it.node == node } ?: PerformanceState(node)
    if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) return
    if (existing.loading) return
    if (engine != null && (!engine.restartAllowed || existing.snapshot?.engines?.contains(engine) != true)) return
    val loading = existing.copy(loading = true, failed = false)
    _uiState.update { it.copy(performance = loading) }
    viewModelScope.launch {
        val restartError = engine?.let {
            catchingNonCancellation { api.restartEngine(baseUrl, settings.apiToken, engine) }.exceptionOrNull()
        }
        val snapshot = catchingNonCancellation { api.fetchPerformance(baseUrl, settings.apiToken) }.getOrNull()
        _uiState.update { current ->
            if (current.performance !== loading) return@update current
            if (current.settings.activeNode != settings.activeNode) return@update current.copy(performance = PerformanceState())
            current.copy(
                performance = PerformanceState(node, snapshot, failed = snapshot == null),
                bannerMessage = restartError?.let { it.localizedMessage ?: tr("The engine process did not stop.") }
                    ?: current.bannerMessage,
            )
        }
    }
}
