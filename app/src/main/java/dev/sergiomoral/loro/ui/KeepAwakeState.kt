package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

internal fun MainViewModel.loadKeepAwake() {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) return
    viewModelScope.launch {
        catchingNonCancellation { api.getKeepAwake(baseUrl, settings.apiToken) }
            .onSuccess { setting -> _uiState.update { it.copy(keepAwake = setting) } }
    }
}

internal fun MainViewModel.setKeepAwake(enabled: Boolean) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    val before = _uiState.value.keepAwake ?: return
    _uiState.update { it.copy(keepAwake = before.copy(enabled = enabled)) }
    viewModelScope.launch {
        catchingNonCancellation { api.setKeepAwake(baseUrl, settings.apiToken, enabled) }
            .onSuccess { setting -> _uiState.update { it.copy(keepAwake = setting ?: before.copy(enabled = enabled)) } }
            .onFailure { error ->
                _uiState.update {
                    it.copy(keepAwake = before, bannerMessage = error.localizedMessage ?: tr("Could not change keep awake"))
                }
            }
    }
}
