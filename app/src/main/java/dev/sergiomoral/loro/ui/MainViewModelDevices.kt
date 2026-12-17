package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// The alert about a newly paired device: refreshed while the app is in front, confirmed or revoked from the banner.

internal const val NEW_DEVICE_CHECK_MS = 30_000L

/** Asks the server every so often (only in the foreground) whether a device was paired that nobody has confirmed. */
internal fun MainViewModel.watchNewDevices() {
    viewModelScope.launch {
        while (true) {
            delay(NEW_DEVICE_CHECK_MS)
            refreshNewDevices()
        }
    }
}

private fun MainViewModel.canCheckNewDevices(): Boolean {
    val s = _uiState.value.settings
    return isInForeground && s.apiToken.isNotBlank() && activeBaseUrl(s).isNotBlank() && _uiState.value.serverStatus != null
}

private suspend fun MainViewModel.refreshNewDevices() {
    if (!canCheckNewDevices()) return
    val s = _uiState.value.settings
    catchingNonCancellation { api.fetchStatus(activeBaseUrl(s), s.apiToken) }.getOrNull()?.let { fresh ->
        _uiState.update { st -> st.copy(serverStatus = st.serverStatus?.copy(newDevices = fresh.newDevices)) }
    }
}

private fun MainViewModel.dropNewDevice(id: String) {
    _uiState.update { st -> st.copy(serverStatus = st.serverStatus?.copy(newDevices = st.serverStatus.newDevices.filterNot { it.id == id })) }
}

/** «It is mine». */
fun MainViewModel.confirmNewDevice(id: String) {
    val s = _uiState.value.settings
    dropNewDevice(id)
    viewModelScope.launch { catchingNonCancellation { api.acknowledgeNewDevice(activeBaseUrl(s), s.apiToken, id) } }
}

/** «Revoke»: works from the owner's own app; any other device is told to do it from the computer. */
fun MainViewModel.revokeNewDevice(id: String) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.revokeDevice(activeBaseUrl(s), s.apiToken, id) }
            .onSuccess { dropNewDevice(id) }
            .onFailure {
                _uiState.update { st ->
                    st.copy(bannerMessage = tr("Only the owner can revoke devices: do it from Loro on the computer."))
                }
            }
    }
}
