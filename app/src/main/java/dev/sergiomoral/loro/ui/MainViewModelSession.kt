package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.ServerLogSettings
import dev.sergiomoral.loro.data.ServerLogsResponse
import dev.sergiomoral.loro.util.catchingNonCancellation
import dev.sergiomoral.loro.voice.spokenLocalSummary
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

// Model, mode and effort, saved prompts, slash commands and the server logs.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

fun MainViewModel.selectModel(modelId: String) {
    val state = _uiState.value
    val s = state.settings
    viewModelScope.launch {
        try {
            val res = api.updateSession(activeBaseUrl(s), s.apiToken, model = modelId, engine = myEngine())
            _uiState.update {
                it.copy(activeModel = res.session.model)
            }
            if (res.session.engine == state.activeEngine) settingsRepo.updateDeviceSettings {
                it.copy(client = it.client.withNode(s.activeNodeId) { node ->
                    node.withEngine(state.activeEngine) { pref -> pref.copy(model = res.session.model) }
                })
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") }
        }
    }
}

fun MainViewModel.selectMode(mode: String) {
    if (mode == "auto") confirmed(tr("Let the agent act without asking")) { applyMode(mode) } else applyMode(mode)
}

internal fun MainViewModel.applyMode(mode: String) {
    val state = _uiState.value
    val s = state.settings
    viewModelScope.launch {
        try {
            val res = api.updateSession(activeBaseUrl(s), s.apiToken, mode = mode, engine = myEngine())
            _uiState.update {
                it.copy(activeMode = res.session.mode)
            }
            if (res.session.engine == state.activeEngine) settingsRepo.updateDeviceSettings {
                it.copy(client = it.client.withNode(s.activeNodeId) { node ->
                    node.withEngine(state.activeEngine) { pref -> pref.copy(mode = res.session.mode) }
                })
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") }
        }
    }
}

fun MainViewModel.selectEffort(effort: String) {
    val state = _uiState.value
    val s = state.settings
    viewModelScope.launch {
        try {
            val res = api.updateSession(activeBaseUrl(s), s.apiToken, effort = effort, engine = myEngine())
            _uiState.update {
                it.copy(activeEffort = res.session.effort)
            }
            if (res.session.engine == state.activeEngine) settingsRepo.updateDeviceSettings {
                it.copy(client = it.client.withNode(s.activeNodeId) { node ->
                    node.withEngine(state.activeEngine) { pref -> pref.copy(effort = res.session.effort) }
                })
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = "Error: ${e.localizedMessage}") }
        }
    }
}

fun MainViewModel.onPromptsOpened() {
    _uiState.update { it.copy(openPromptsRequested = false) }
}

fun MainViewModel.loadPrompts() {
    val state = _uiState.value
    val s = state.settings
    viewModelScope.launch {
        _uiState.update { it.copy(promptsLoading = true, promptsError = null) }
        try {
            val res = api.fetchPrompts(activeBaseUrl(s), s.apiToken, state.activeWorkdir)
            _uiState.update { it.copy(savedPrompts = res.prompts, promptsLoading = false) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(promptsLoading = false, promptsError = e.localizedMessage ?: tr("Could not load prompts")) }
        }
    }
}

fun MainViewModel.savePrompt(id: String?, title: String, content: String, projectOnly: Boolean) {
    val state = _uiState.value
    val s = state.settings
    val proj = if (projectOnly) state.activeWorkdir else ""
    viewModelScope.launch {
        _uiState.update { it.copy(promptsLoading = true, promptsError = null) }
        try {
            if (id.isNullOrBlank()) {
                api.createPrompt(activeBaseUrl(s), s.apiToken, title, content, proj)
            } else {
                api.updatePrompt(activeBaseUrl(s), s.apiToken, id, title, content, proj)
            }
            val res = api.fetchPrompts(activeBaseUrl(s), s.apiToken, state.activeWorkdir)
            _uiState.update { it.copy(savedPrompts = res.prompts, promptsLoading = false) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(promptsLoading = false, promptsError = e.localizedMessage ?: tr("Could not save the prompt")) }
        }
    }
}

fun MainViewModel.deletePrompt(id: String) {
    val state = _uiState.value
    val s = state.settings
    viewModelScope.launch {
        _uiState.update { it.copy(promptsLoading = true, promptsError = null) }
        try {
            api.deletePrompt(activeBaseUrl(s), s.apiToken, id)
            val res = api.fetchPrompts(activeBaseUrl(s), s.apiToken, state.activeWorkdir)
            _uiState.update { it.copy(savedPrompts = res.prompts, promptsLoading = false) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(promptsLoading = false, promptsError = e.localizedMessage ?: tr("Could not delete the prompt")) }
        }
    }
}

fun MainViewModel.loadSlashCommands() {
    val state = _uiState.value
    val s = state.settings
    if (s.apiToken.isBlank()) return
    viewModelScope.launch {
        try {
            val res = api.fetchCommands(activeBaseUrl(s), s.apiToken, state.activeEngine, state.activeWorkdir)
            _uiState.update { it.copy(slashCommands = res.commands) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Keep previous or fallback commands when offline
        }
    }
}

fun MainViewModel.cancelLocalCommand() {
    val s = _uiState.value.settings
    viewModelScope.launch { catchingNonCancellation { api.cancelLocalCommands(activeBaseUrl(s), s.apiToken) } }
}

fun MainViewModel.dismissInboxItem(item: dev.sergiomoral.loro.data.InboxItem) {
    val runId = item.runId ?: return
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.dismissInboxItem(activeBaseUrl(s), s.apiToken, runId) }
            .onSuccess {
                _uiState.update { st -> st.copy(inboxItems = st.inboxItems - item, inboxCount = (st.inboxCount - 1).coerceAtLeast(0)) }
            }
            // The notice shows on the main screen: with the sheet open on top nobody would see it.
            .onFailure { _uiState.update { st -> st.copy(inboxOpen = false, bannerMessage = tr("Could not discard.")) } }
    }
}

/** Applies or ignores a proposed team adjustment from «Activity»; its row leaves the list, and the settings see it decided. */
fun MainViewModel.decideInboxAdjustment(item: dev.sergiomoral.loro.data.InboxItem, apply: Boolean) {
    val action = item.action ?: return
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.decideAdjustment(activeBaseUrl(s), s.apiToken, action, apply) }
            .onSuccess {
                _uiState.update { st -> st.copy(inboxItems = st.inboxItems.filterNot { it.action == action }) }
                // The badges count proposals: read them again instead of waiting for the next poll.
                catchingNonCancellation { api.fetchStatus(activeBaseUrl(s), s.apiToken) }.getOrNull()?.pendingProposals?.let { pending ->
                    _uiState.update { st -> st.copy(serverStatus = st.serverStatus?.copy(pendingProposals = pending)) }
                }
            }
            .onFailure { _uiState.update { st -> st.copy(inboxOpen = false, bannerMessage = tr("Could not complete")) } }
    }
}

/**
 * CAP-13: the owner answers a question of the team (from «Waiting for you» or the live view). On success its row
 * leaves «Waiting for you» and the live view reads again; else the banner says why.
 */
fun MainViewModel.answerTeamQuestion(orchestrationId: String, questionId: String, answer: String) {
    if (orchestrationId.isBlank() || questionId.isBlank() || answer.isBlank()) return
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.answerTeamQuestion(activeBaseUrl(s), s.apiToken, orchestrationId, questionId, answer.trim()) }
            .onSuccess {
                _uiState.update { st ->
                    val left = st.inboxItems.filterNot { it.questionId == questionId }
                    st.copy(inboxItems = left, inboxCount = (st.inboxCount - (st.inboxItems.size - left.size)).coerceAtLeast(0))
                }
                orchestrationLive.refresh()
            }
            .onFailure { error ->
                val why = error.message?.let(::readableError).orEmpty()
                _uiState.update { st -> st.copy(inboxOpen = false, bannerMessage = why.ifBlank { tr("Could not send the answer.") }) }
            }
    }
}

/** «Deliver now»: the server tries once; on success the orchestration opens, else the banner says why. */
fun MainViewModel.deliverInboxReport(item: dev.sergiomoral.loro.data.InboxItem) {
    val oid = item.conversationId ?: return
    val reportId = item.reportId ?: return
    val s = _uiState.value.settings
    viewModelScope.launch {
        catchingNonCancellation { api.deliverPendingReport(activeBaseUrl(s), s.apiToken, oid, reportId) }
            .onSuccess {
                _uiState.update { st -> st.copy(inboxItems = st.inboxItems - item, inboxCount = (st.inboxCount - 1).coerceAtLeast(0)) }
                openInboxItem(item)
            }
            .onFailure { error ->
                val why = error.message?.let(::readableError).orEmpty()
                // The reason shows on the main screen: with the sheet open on top nobody would see it.
                _uiState.update { st -> st.copy(inboxOpen = false, bannerMessage = why.ifBlank { tr("Could not deliver the report.") }) }
            }
    }
}

fun MainViewModel.runLocalSlashCommand(rawCommand: String) {
    val state = _uiState.value
    val s = state.settings
    val cmdWord = rawCommand.trim().split(Regex("\\s+")).firstOrNull()?.lowercase().orEmpty()
    if (cmdWord == "/diffs") {
        files.openDiffViewer()
        return
    }
    val userMsg = ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.USER, text = rawCommand)
    val progress = ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.ASSISTANT, text = "Running $cmdWord…")
    _uiState.update { it.copy(messages = it.messages + userMsg + progress, localCommand = cmdWord) }
    fun answer(text: String) = _uiState.update { st ->
        st.copy(messages = st.messages.map { if (it.id == progress.id) it.copy(text = text) else it })
    }
    viewModelScope.launch {
        try {
            val res = api.runLocalCommand(activeBaseUrl(s), s.apiToken, rawCommand, state.activeEngine, state.activeWorkdir)
            if (res.action == "open_diffs") {
                // ADV-20: nothing to answer in the chat; the «Running…» line must not stay behind as an unfinished reply.
                _uiState.update { st -> st.copy(messages = st.messages.filterNot { it.id == progress.id || it.id == userMsg.id }) }
                files.openDiffViewer()
                return@launch
            }
            val reply = res.text.ifBlank { tr("Done.") }
            answer(reply)
            // Said out loud when the order came by voice or Live is open: one sentence, not the output.
            if (state.isLiveMode || lastTurnWasVoice) {
                (res.spokenSummary ?: spokenLocalSummary(cmdWord, res.changes, res.exitCode))?.let { voice.speakOneShot(it) }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            answer(tr("Could not run the command: ${e.localizedMessage ?: tr("network error")}"))
        } finally {
            _uiState.update { it.copy(localCommand = null) }
        }
    }
}

/** Adds the text of a saved prompt, with its variables already filled in, to the composer. */
fun MainViewModel.attachPrompt(content: String) {
    val addition = content.trim()
    if (addition.isBlank()) return
    _uiState.update { st ->
        val current = st.inputText.trim()
        val merged = if (current.isEmpty()) addition else "$current\n\n$addition"
        st.copy(inputText = merged)
    }
    saveDraft(_uiState.value.activeConversationId, _uiState.value.inputText)
}

fun MainViewModel.refreshServerLogs() {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) return
    viewModelScope.launch {
        _uiState.update { it.copy(serverLogsLoading = true) }
        try {
            val res = api.fetchServerLogs(baseUrl, s.apiToken)
            _uiState.update { it.copy(serverLogs = res, serverLogsLoading = false) }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            _uiState.update {
                it.copy(
                    serverLogsLoading = false,
                    bannerMessage = e.localizedMessage ?: tr("Could not load server logs")
                )
            }
        }
    }
}

fun MainViewModel.updateServerLogSettings(newSettings: ServerLogSettings) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) return
    val prev = _uiState.value.serverLogs
    if (prev != null) {
        _uiState.update { it.copy(serverLogs = prev.copy(settings = newSettings)) }
    }
    viewModelScope.launch {
        try {
            val res = api.updateServerLogSettings(baseUrl, s.apiToken, newSettings)
            _uiState.update { st ->
                val mergedLines = if (res.lines.isEmpty() && st.serverLogs != null) st.serverLogs.lines else res.lines
                st.copy(serverLogs = res.copy(lines = mergedLines))
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            _uiState.update {
                it.copy(
                    serverLogs = prev,
                    bannerMessage = e.localizedMessage ?: tr("Could not save log settings")
                )
            }
        }
    }
}

fun MainViewModel.clearServerLogs() {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) return
    viewModelScope.launch {
        _uiState.update { it.copy(serverLogsLoading = true) }
        try {
            val res = api.clearServerLogs(baseUrl, s.apiToken)
            _uiState.update {
                it.copy(
                    serverLogs = (it.serverLogs ?: ServerLogsResponse()).copy(lines = emptyList(), stats = res.stats),
                    serverLogsLoading = false,
                    bannerMessage = tr("Server logs cleared.")
                )
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            _uiState.update {
                it.copy(
                    serverLogsLoading = false,
                    bannerMessage = e.localizedMessage ?: tr("Could not clear logs")
                )
            }
        }
    }
}

fun MainViewModel.downloadServerLogs(onReady: (String, ByteArray) -> Unit) {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) return
    viewModelScope.launch {
        try {
            val bytes = api.downloadServerLogs(baseUrl, s.apiToken)
            onReady("loro-logs.txt", bytes)
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            _uiState.update { it.copy(bannerMessage = e.localizedMessage ?: tr("Could not download logs")) }
        }
    }
}
