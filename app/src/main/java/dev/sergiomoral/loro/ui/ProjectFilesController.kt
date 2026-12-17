package dev.sergiomoral.loro.ui

import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.ui.components.WorkspaceToolTab
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

/** While a turn works, the open diffs are read again at most once every this long. */
private const val DIFF_FOLLOW_MS = 1_500L

/**
 * The project's files seen from the chat (REV-075): the diff viewer and its actions, following the diffs while a
 * turn works, and the files offered for an @ mention. Owned by [MainViewModel].
 */
internal class ProjectFilesController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope

    private var diffSoonJob: Job? = null
    private var turnChangesJob: Job? = null
    // Written from the socket's thread and read from the main one: a plain set would throw while being iterated (ADV-04).
    private val diffSoonPaths: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
    private var mentionSearchJob: Job? = null

    /** UX-9: reads the last turn's files with their added and removed lines (once per conversation and turn). */
    fun loadTurnChanges() {
        val st = state.value
        val s = st.settings
        val baseUrl = vm.activeBaseUrl(s)
        val conversation = st.activeConversationId ?: return
        if (s.apiToken.isBlank() || baseUrl.isBlank() || vm.isHttpsBlocked(s)) return
        val engine = vm.myEngine()
        turnChangesJob?.cancel()
        turnChangesJob = scope.launch {
            catchingNonCancellation {
                api.fetchDiff(
                    baseUrl = baseUrl, token = s.apiToken, workdir = st.activeWorkdir, conversationId = conversation,
                    source = "session", engine = engine, sessionScope = "last",
                )
            }.onSuccess { found ->
                state.update { now ->
                    val sameChat = now.activeConversationId == conversation && now.activeEngine == st.activeEngine
                    if (sameChat && now.activeWorkdir == st.activeWorkdir && now.settings.activeNodeId == s.activeNodeId) {
                        now.copy(turnChanges = found, turnChangesConversation = conversation)
                    } else now
                }
            }
        }
    }

    fun setSessionScope(scope: String) {
        state.update { it.copy(sessionScope = scope) }
        openDiffViewer(null, "session")
    }

    fun setDiffSource(source: String) {
        state.update { it.copy(diffSource = source) }
        openDiffViewer(null, source)
    }

    fun openWorkspaceTool(tab: WorkspaceToolTab) {
        val current = state.value
        val otherProject = current.diffData == null || current.diffData.workdir != current.activeWorkdir
        if (tab == WorkspaceToolTab.Diffs && !current.diffLoading && otherProject) {
            openDiffViewer()
            return
        }
        state.update { it.copy(diffViewerOpen = true, workspaceToolTab = tab) }
    }

    fun openDiffViewer(
        path: String? = null, sourceOverride: String? = null, gitScope: String = "combined",
        reviewCommit: Boolean = false,
    ) {
        val st = state.value
        val s = st.settings
        val baseUrl = vm.activeBaseUrl(s)
        if (s.apiToken.isBlank() || baseUrl.isBlank() || vm.isHttpsBlocked(s)) return
        val effectiveSource = sourceOverride ?: st.diffSource
        state.update {
            it.copy(
                diffViewerOpen = true, diffLoading = true, diffSelectedPath = path, gitDiffScope = gitScope,
                workspaceToolTab = WorkspaceToolTab.Diffs, openCommitReview = reviewCommit,
                diffSource = sourceOverride ?: it.diffSource,
            )
        }
        scope.launch {
            catchingNonCancellation {
                api.fetchDiff(
                    baseUrl = baseUrl,
                    token = s.apiToken,
                    workdir = st.activeWorkdir,
                    path = path,
                    conversationId = st.activeConversationId,
                    source = effectiveSource,
                    gitScope = gitScope,
                    engine = vm.myEngine(),
                    sessionScope = state.value.sessionScope,
                )
            }.onSuccess { diffResp ->
                state.update {
                    it.copy(diffLoading = false, diffData = diffResp)
                }
            }.onFailure { err ->
                state.update {
                    it.copy(
                        diffLoading = false,
                        diffViewerOpen = false,
                        bannerMessage = readableError(err.localizedMessage.orEmpty()).ifBlank { tr("Could not load diffs") }
                    )
                }
            }
        }
    }

    /**
     * While a turn works the open diffs follow it, without a loading state: the list as files change, an open file
     * only when that file changes (or when the turn ends, [whole]). At most once every [DIFF_FOLLOW_MS].
     */
    fun refreshDiffSoon(paths: List<String>, whole: Boolean = false) {
        val st = state.value
        if (!st.diffViewerOpen || st.workspaceToolTab != WorkspaceToolTab.Diffs) return
        diffSoonPaths += paths
        if (whole) diffSoonPaths += st.diffSelectedPath.orEmpty()
        if (diffSoonJob?.isActive == true) return
        diffSoonJob = scope.launch {
            delay(DIFF_FOLLOW_MS)
            val changed = diffSoonPaths.toSet()
            diffSoonPaths.clear()
            val now = state.value
            val s = now.settings
            val baseUrl = vm.activeBaseUrl(s)
            if (!now.diffViewerOpen || now.workspaceToolTab != WorkspaceToolTab.Diffs || now.diffLoading) return@launch
            if (now.diffSelectedPath != null && now.diffSelectedPath !in changed) return@launch
            if (s.apiToken.isBlank() || baseUrl.isBlank() || vm.isHttpsBlocked(s)) return@launch
            catchingNonCancellation {
                api.fetchDiff(
                    baseUrl = baseUrl, token = s.apiToken, workdir = now.activeWorkdir, path = now.diffSelectedPath,
                    conversationId = now.activeConversationId, source = now.diffSource, gitScope = now.gitDiffScope,
                    engine = vm.myEngine(), sessionScope = now.sessionScope,
                )
            }.onSuccess { diffResp ->
                // Only if nothing else was opened meanwhile.
                state.update {
                    if (it.diffSelectedPath == now.diffSelectedPath && !it.diffLoading) it.copy(diffData = diffResp) else it
                }
            }
        }
    }

    fun acceptSessionDiff(path: String?) {
        val st = state.value
        val s = st.settings
        val baseUrl = vm.activeBaseUrl(s)
        scope.launch {
            state.update { it.copy(gitBusy = true, gitStatusMessage = tr("Approving changes…")) }
            catchingNonCancellation {
                api.acceptSessionDiff(baseUrl, s.apiToken, st.activeConversationId, st.activeWorkdir, path, engine = vm.myEngine())
            }.onSuccess {
                state.update {
                    it.copy(
                        gitBusy = false,
                        gitStatusMessage = if (path != null) tr("Change approved") else tr("Changes approved")
                    )
                }
                openDiffViewer(null)
            }.onFailure { e ->
                state.update {
                    it.copy(gitBusy = false, gitStatusMessage = e.localizedMessage ?: tr("Could not approve"))
                }
            }
        }
    }

    fun rejectSessionDiff(path: String) {
        val st = state.value
        val s = st.settings
        val baseUrl = vm.activeBaseUrl(s)
        scope.launch {
            state.update { it.copy(gitBusy = true, gitStatusMessage = tr("Discarding changes…")) }
            catchingNonCancellation {
                api.rejectSessionDiff(baseUrl, s.apiToken, st.activeConversationId, st.activeWorkdir, path, engine = vm.myEngine())
            }.onSuccess { res ->
                state.update {
                    it.copy(
                        gitBusy = false,
                        gitStatusMessage = res.output.ifBlank { tr("Changes discarded") }
                    )
                }
                openDiffViewer(null)
            }.onFailure { e ->
                state.update {
                    it.copy(gitBusy = false, gitStatusMessage = e.localizedMessage ?: tr("Could not discard"))
                }
            }
        }
    }

    /** Review comments go to the composer, to read before sending (COD-01). */
    fun prefillComposer(text: String) {
        closeDiffViewer()
        vm.onInputTextChange(text)
    }

    fun closeDiffViewer() {
        state.update { it.copy(diffViewerOpen = false) }
    }

    fun searchMentionFiles(query: String) {
        val st = state.value
        val s = st.settings
        val baseUrl = vm.activeBaseUrl(s)
        mentionSearchJob?.cancel()
        mentionSearchJob = scope.launch {
            delay(150)
            catchingNonCancellation { api.fetchProjectFiles(baseUrl, s.apiToken, st.activeWorkdir, query, 15) }
                .onSuccess { res ->
                    state.update { it.copy(mentionFiles = res.files) }
                }
        }
    }

    fun clearMentionFiles() {
        mentionSearchJob?.cancel()
        state.update { it.copy(mentionFiles = emptyList()) }
    }
}
