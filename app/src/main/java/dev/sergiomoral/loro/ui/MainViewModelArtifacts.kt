package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ProjectArtifact
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// CAP-23: the gallery of a project's artifacts. Functions of MainViewModel.

/** Reads the artifacts of the active project; the list on screen stays while it loads. */
internal fun MainViewModel.refreshArtifacts() {
    val state = _uiState.value
    val s = state.settings
    val workdir = state.activeWorkdir
    val baseUrl = activeBaseUrl(s)
    if (workdir.isBlank() || !canReachServer(s.apiToken, baseUrl) || isHttpsBlocked(s)) return
    _uiState.update {
        it.copy(
            artifactsLoading = true, artifactsError = null,
            artifacts = if (it.artifactsWorkdir == workdir) it.artifacts else emptyList(), artifactsWorkdir = workdir,
        )
    }
    viewModelScope.launch {
        catchingNonCancellation { api.fetchProjectArtifacts(baseUrl, s.apiToken, workdir) }
            .onSuccess { res ->
                _uiState.update { st ->
                    if (st.artifactsWorkdir != workdir) st else st.copy(artifacts = res.artifacts, artifactsLoading = false)
                }
            }
            .onFailure { e ->
                val why = e.message?.let(::readableError).orEmpty()
                _uiState.update { st ->
                    st.copy(artifactsLoading = false, artifactsError = tr("Could not load the artifacts.") + if (why.isBlank()) "" else " $why")
                }
            }
    }
}

/** Takes the artifact off the list (the file stays on the disk). */
internal fun MainViewModel.removeArtifact(artifact: ProjectArtifact) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    viewModelScope.launch {
        catchingNonCancellation { api.removeProjectArtifact(baseUrl, s.apiToken, artifact.id) }
            .onSuccess {
                _uiState.update { st -> st.copy(artifacts = st.artifacts.filterNot { it.id == artifact.id }) }
            }
            .onFailure { e ->
                val why = e.message?.let(::readableError).orEmpty()
                _uiState.update { it.copy(bannerMessage = tr("Could not remove the artifact.") + if (why.isBlank()) "" else " $why") }
            }
    }
}

private fun canReachServer(token: String, baseUrl: String) = token.isNotBlank() && baseUrl.isNotBlank()
