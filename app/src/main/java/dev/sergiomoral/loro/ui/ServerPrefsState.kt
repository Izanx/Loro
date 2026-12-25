package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ServerPrefs
import dev.sergiomoral.loro.data.ServerPrefsChoices
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive

internal fun MainViewModel.loadServerPrefs() {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) return
    viewModelScope.launch {
        catchingNonCancellation { api.getServerPrefs(baseUrl, settings.apiToken) }
            .onSuccess { prefs -> _uiState.update { it.copy(serverPrefs = prefs) } }
    }
}

/** The kinds of file that go to the gallery: [kind] is added or taken away, and the kinds keep their usual order. */
internal fun MainViewModel.setArtifactKind(kind: String, on: Boolean) {
    val before = _uiState.value.serverPrefs ?: return
    val kinds = ServerPrefsChoices.KINDS.filter { if (it == kind) on else it in before.artifactKinds }
    changeServerPrefs(before.copy(artifactKinds = kinds), "artifact_kinds", JsonArray(kinds.map { JsonPrimitive(it) }))
}

/** Hours between copies of the databases (0: none). */
internal fun MainViewModel.setBackupEveryHours(hours: Int) {
    val before = _uiState.value.serverPrefs ?: return
    changeServerPrefs(before.copy(backupEveryHours = hours), "backup_every_hours", JsonPrimitive(hours))
}

private fun MainViewModel.changeServerPrefs(shown: ServerPrefs, name: String, value: JsonElement) {
    val settings = _uiState.value.settings
    val baseUrl = activeBaseUrl(settings)
    val before = _uiState.value.serverPrefs ?: return
    _uiState.update { it.copy(serverPrefs = shown) }
    viewModelScope.launch {
        catchingNonCancellation { api.patchServerPrefs(baseUrl, settings.apiToken, name, value) }
            .onSuccess { prefs -> _uiState.update { it.copy(serverPrefs = prefs ?: shown) } }
            .onFailure { error ->
                _uiState.update { it.copy(serverPrefs = before, bannerMessage = error.localizedMessage ?: tr("Could not change this setting")) }
            }
    }
}
