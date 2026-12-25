package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import android.app.Application
import android.net.Uri
import android.provider.OpenableColumns
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.util.catchingNonCancellation
import dev.sergiomoral.loro.util.allowedShared
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// Shared content, artifacts, retries and importing desktop conversations (diffs and mentions: ProjectFilesController).
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

fun MainViewModel.addSharedContent(sharedText: String?, sharedUris: List<Uri>) {
    // Only what another app really shares (content://): never a file:// path into Loro's own folders (ADR-08).
    val own = "${getApplication<Application>().packageName}.fileprovider"
    val uris = sharedUris.allowedShared(own)
    if (uris.size < sharedUris.size) {
        _uiState.update { it.copy(bannerMessage = tr("Some shared files were not attached: they could not be read safely.")) }
    }
    if (!sharedText.isNullOrBlank()) {
        pendingSharedText = sharedText.trim()
        _uiState.update { st ->
            val cur = st.inputText.trim()
            val next = if (cur.isEmpty()) sharedText.trim() else "$cur\n${sharedText.trim()}"
            st.copy(inputText = next)
        }
    }
    if (uris.isNotEmpty()) {
        val resolver = getApplication<Application>().contentResolver
        val newAttachments = uris.map { uri ->
            val mime = resolver.getType(uri).orEmpty()
            val isImage = mime.startsWith("image/")
            var name = tr("file")
            runCatching {
                resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
                    if (cursor.moveToFirst()) {
                        val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                        if (idx >= 0) name = cursor.getString(idx) ?: name
                    }
                }
            }
            PendingAttachment(localUri = uri, filename = name, isImage = isImage)
        }
        _uiState.update { st ->
            st.copy(pendingAttachments = st.pendingAttachments + newAttachments)
        }
    }
}

fun MainViewModel.openArtifact(path: String) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    _uiState.update {
        it.copy(
            artifactViewerTitle = path.substringAfterLast('/'),
            artifactViewerContent = null,
            artifactViewerLoading = true
        )
    }
    viewModelScope.launch {
        catchingNonCancellation { api.fetchArtifact(baseUrl, s.apiToken, path) }
            .onSuccess { res ->
                _uiState.update {
                    it.copy(
                        artifactViewerTitle = res.name.ifBlank { path.substringAfterLast('/') },
                        artifactViewerContent = res.content,
                        artifactViewerLoading = false
                    )
                }
            }
            .onFailure { e ->
                _uiState.update {
                    it.copy(
                        artifactViewerTitle = null,
                        artifactViewerContent = null,
                        artifactViewerLoading = false,
                        bannerMessage = e.localizedMessage ?: tr("Could not open artifact")
                    )
                }
            }
    }
}

fun MainViewModel.closeArtifact() {
    _uiState.update {
        it.copy(artifactViewerTitle = null, artifactViewerContent = null, artifactViewerLoading = false)
    }
}

fun MainViewModel.retryPrompt(promptText: String) {
    if (promptText.isBlank()) return
    sendPrompt(promptText, attachmentsOverride = attachmentsOfLast(promptText))
}

/**
 * Reads the quota that counts for the active model and engine: the server counts per model, so this runs
 * again whenever the model or the engine changes.
 */
fun MainViewModel.refreshQuota() {
    val state = _uiState.value
    if (!state.isConnected) return
    val s = state.settings
    val baseUrl = activeBaseUrl(s)
    val engine = myEngine()
    val model = state.activeModel
    viewModelScope.launch {
        catchingNonCancellation { api.fetchUsage(baseUrl, s.apiToken, engine, model) }
            .onSuccess { usage -> _uiState.update { it.copy(quotas = usage.quotas, quotaUsage = usage) } }
    }
}

fun MainViewModel.retryWithModel(promptText: String, modelId: String) {
    if (promptText.isBlank() || modelId.isBlank()) return
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    viewModelScope.launch {
        catchingNonCancellation { api.updateSession(baseUrl, s.apiToken, model = modelId, engine = myEngine()) }
            .onSuccess {
                _uiState.update { it.copy(activeModel = modelId) }
                sendPrompt(promptText)
            }
            .onFailure { e ->
                _uiState.update { it.copy(bannerMessage = e.localizedMessage) }
            }
    }
}

fun MainViewModel.openDesktopImport() {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) return
    _uiState.update { it.copy(desktopImportOpen = true, desktopImportLoading = true) }
    viewModelScope.launch {
        catchingNonCancellation { api.fetchDesktopConversations(baseUrl, s.apiToken) }
            .onSuccess { resp ->
                _uiState.update {
                    it.copy(desktopImportLoading = false, desktopConversations = resp.conversations)
                }
            }
            .onFailure { err ->
                _uiState.update {
                    it.copy(
                        desktopImportLoading = false,
                        desktopImportOpen = false,
                        bannerMessage = tr("Error loading conversations: ${err.localizedMessage}")
                    )
                }
            }
    }
}

fun MainViewModel.closeDesktopImport() {
    _uiState.update { it.copy(desktopImportOpen = false) }
}

fun MainViewModel.importDesktopConversation(conversationId: String) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) return
    _uiState.update { it.copy(desktopImportingId = conversationId) }
    viewModelScope.launch {
        catchingNonCancellation { api.importDesktopConversation(baseUrl, s.apiToken, conversationId) }
            .onSuccess { res ->
                _uiState.update {
                    it.copy(
                        desktopImportingId = null,
                        desktopImportOpen = false,
                        activeWorkdir = res.workdir.ifBlank { it.activeWorkdir },
                        bannerMessage = "${tr("Imported in agy:")} ${res.title}"
                    )
                }
                refreshContext()
                if (res.conversationId.isNotBlank()) {
                    selectConversation(res.conversationId)
                }
            }
            .onFailure { err ->
                _uiState.update {
                    it.copy(
                        desktopImportingId = null,
                        bannerMessage = tr("Import failed: ${err.localizedMessage}")
                    )
                }
            }
    }
}
