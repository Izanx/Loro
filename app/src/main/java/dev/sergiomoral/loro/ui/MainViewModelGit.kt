package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

// Git commits and pushes, step labels, the terminal and the actions on a conversation.
// Functions of MainViewModel, moved out of MainViewModel.kt (tarea 19).

fun MainViewModel.updateGitCommitTitle(title: String) {
    _uiState.update { it.copy(gitCommitTitle = title) }
}

fun MainViewModel.updateGitCommitDescription(description: String) {
    _uiState.update { it.copy(gitCommitDescription = description) }
}

fun MainViewModel.generateAiCommitMessage() {
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    val workdir = _uiState.value.activeWorkdir
    viewModelScope.launch {
        _uiState.update {
            it.copy(
                gitGeneratingCommit = true,
                gitStatusMessage = tr("Writing title and description with AI…")
            )
        }
        catchingNonCancellation { api.generateGitCommit(baseUrl, s.apiToken, workdir) }
            .onSuccess { res ->
                _uiState.update {
                    it.copy(
                        gitGeneratingCommit = false,
                        gitCommitTitle = res.title,
                        gitCommitDescription = res.description,
                        gitStatusMessage = tr("Ready to review and confirm")
                    )
                }
            }
            .onFailure { e ->
                _uiState.update {
                    it.copy(
                        gitGeneratingCommit = false,
                        gitStatusMessage = e.localizedMessage ?: tr("Could not write the message")
                    )
                }
            }
    }
}

fun MainViewModel.submitGitCommit(push: Boolean) {
    val st = _uiState.value
    val title = st.gitCommitTitle.trim()
    if (title.isBlank()) {
        _uiState.update { it.copy(gitStatusMessage = tr("Write a commit title")) }
        return
    }
    val baseUrl = activeBaseUrl(st.settings)
    viewModelScope.launch {
        _uiState.update {
            it.copy(
                gitBusy = true,
                gitStatusMessage = if (push) tr("Committing and pushing…") else tr("Committing…")
            )
        }
        catchingNonCancellation {
            api.gitCommit(
                baseUrl,
                st.settings.apiToken,
                st.activeWorkdir,
                title,
                st.gitCommitDescription,
                push
            )
        }.onSuccess { res ->
            val msg = when {
                push && res.pushError.isNotBlank() -> "Commit ${res.hash} OK, fallo push: ${res.pushError}"
                push -> "Commit ${res.hash} + Push completado"
                else -> "Commit ${res.hash} creado"
            }
            _uiState.update {
                it.copy(
                    gitBusy = false,
                    gitCommitTitle = "",
                    gitCommitDescription = "",
                    gitStatusMessage = msg
                )
            }
            files.openDiffViewer(null)
        }.onFailure { e ->
            _uiState.update {
                it.copy(
                    gitBusy = false,
                    gitStatusMessage = e.localizedMessage ?: tr("Commit failed")
                )
            }
        }
    }
}

fun MainViewModel.runGitPush() = confirmed(tr("Upload the changes with git push")) { pushNow() }

internal fun MainViewModel.pushNow() {
    val st = _uiState.value
    val baseUrl = activeBaseUrl(st.settings)
    viewModelScope.launch {
        _uiState.update { it.copy(gitBusy = true, gitStatusMessage = tr("Pushing…")) }
        catchingNonCancellation { api.gitPush(baseUrl, st.settings.apiToken, st.activeWorkdir) }
            .onSuccess {
                _uiState.update { it.copy(gitBusy = false, gitStatusMessage = tr("Push done")) }
            }
            .onFailure { e ->
                _uiState.update {
                    it.copy(gitBusy = false, gitStatusMessage = e.localizedMessage ?: tr("Push failed"))
                }
            }
    }
}

fun MainViewModel.runGitRevert(path: String) {
    val st = _uiState.value
    val baseUrl = activeBaseUrl(st.settings)
    viewModelScope.launch {
        _uiState.update { it.copy(gitBusy = true, gitStatusMessage = tr("Reverting file…")) }
        catchingNonCancellation { api.gitRevert(baseUrl, st.settings.apiToken, st.activeWorkdir, path) }
            .onSuccess { res ->
                _uiState.update {
                    it.copy(gitBusy = false, gitStatusMessage = res.output.ifBlank { tr("File reverted") })
                }
                files.openDiffViewer(null)
            }
            .onFailure { e ->
                _uiState.update {
                    it.copy(gitBusy = false, gitStatusMessage = e.localizedMessage ?: tr("Revert failed"))
                }
            }
    }
}

internal fun MainViewModel.agentStepHint(step: AgentStep): String = when {
    step.kind == "thought" -> tr("Thinking…")
    step.detail.isNotBlank() -> "${step.title} ${step.detail.take(40)}"
    else -> "${step.title}…"
}

internal fun MainViewModel.agentToolLabel(toolName: String): String? = when (toolName.trim().lowercase()) {
    "read_file", "view_file" -> tr("Reading")
    "edit_file" -> tr("Editing")
    "write_file" -> tr("Writing")
    "run_command" -> tr("Running")
    "call_mcp_tool" -> "MCP"
    "search_web", "read_url_content", "read_url" -> tr("Searching the web")
    "grep_search", "find_by_name", "find_files" -> tr("Searching the code")
    "list_dir" -> tr("Listing folder")
    "manage_task" -> tr("Managing task")
    "invoke_subagent" -> tr("Subagent")
    "send_message" -> tr("Internal message")
    "update_steps", "update_checklist" -> tr("Updating plan")
    "ask_question" -> tr("Asking")
    "schedule" -> tr("Scheduling task")
    "thinking", "reasoning", "thought" -> tr("Thinking")
    "tool" -> tr("Working")
    else -> null
}

internal fun MainViewModel.formatAgentStep(
    index: Int,
    kind: String,
    toolName: String,
    rawDetail: String,
    output: String = "",
    isDone: Boolean = false,
    serverLabel: String = "",
): AgentStep {
    val title = when {
        kind == "thought" -> tr("Reasoning")
        serverLabel.isNotBlank() -> serverLabel
        toolName.isBlank() -> tr("Working")
        else -> agentToolLabel(toolName) ?: toolName.replace('_', ' ')
    }
    val clean = rawDetail.trim()
    val shortDetail = when {
        kind == "thought" -> clean
        clean.startsWith("/") -> {
            val parts = clean.split("/").filter { it.isNotBlank() }
            if (parts.size > 2) "…/${parts.takeLast(2).joinToString("/")}" else clean
        }
        clean.length > 90 -> clean.take(87) + "…"
        else -> clean
    }
    return AgentStep(
        index = index,
        title = title,
        detail = shortDetail,
        output = output,
        isDone = isDone,
        kind = kind,
        toolName = toolName,
        rawDetail = clean
    )
}

fun MainViewModel.runTerminalCommand(command: String) = confirmed(tr("Run a command in the computer terminal")) { runTerminalCommandNow(command) }

internal fun MainViewModel.runTerminalCommandNow(command: String) {
    val cmd = command.trim()
    if (cmd.isBlank()) return
    val s = _uiState.value.settings
    val baseUrl = activeBaseUrl(s)
    val workdir = _uiState.value.activeWorkdir

    _uiState.update {
        it.copy(
            terminalRunning = true,
            terminalOutput = (it.terminalOutput + (cmd to tr("Running…"))).takeLast(30)
        )
    }

    val streamBuf = StringBuilder()
    var started = false
    api.connectTerminal(baseUrl, s.apiToken) { type, text, rc ->
        when (type) {
            "stdout", "stderr" -> {
                streamBuf.append(text)
                _uiState.update { st ->
                    val list = st.terminalOutput.toMutableList()
                    if (list.isNotEmpty()) {
                        list[list.lastIndex] = cmd to streamBuf.toString().trimEnd()
                    }
                    st.copy(terminalOutput = list)
                }
            }
            "done" -> {
                val out = buildString {
                    append(streamBuf.toString().trimEnd().ifBlank { tr("(no output)") })
                    if (rc != 0) append("\n[exit $rc]")
                }
                _uiState.update { st ->
                    val list = st.terminalOutput.toMutableList()
                    if (list.isNotEmpty()) list[list.lastIndex] = cmd to out
                    st.copy(terminalRunning = false, terminalOutput = list)
                }
                api.disconnectTerminal()
            }
            "error" -> {
                _uiState.update { st ->
                    val list = st.terminalOutput.toMutableList()
                    if (list.isNotEmpty()) list[list.lastIndex] = cmd to "${tr("Error")}: ${readableError(text)}"
                    st.copy(terminalRunning = false, terminalOutput = list)
                }
                api.disconnectTerminal()
            }
        }
    }

    viewModelScope.launch {
        delay(250)
        started = api.sendTerminalExec(cmd, workdir)
        if (!started) {
            api.disconnectTerminal()
            catchingNonCancellation { api.execTerminal(baseUrl, s.apiToken, cmd, workdir) }
                .onSuccess { res ->
                    val combined = buildString {
                        if (res.stdout.isNotBlank()) append(res.stdout.trimEnd())
                        if (res.stderr.isNotBlank()) {
                            if (isNotEmpty()) append("\n")
                            append(res.stderr.trimEnd())
                        }
                        if (isEmpty()) append(tr("(no output)"))
                        if (res.returncode != 0) append("\n[exit ${res.returncode}]")
                    }
                    _uiState.update { st ->
                        val list = st.terminalOutput.toMutableList()
                        if (list.isNotEmpty()) list[list.lastIndex] = cmd to combined
                        st.copy(terminalRunning = false, terminalOutput = list)
                    }
                }
                .onFailure { e ->
                    _uiState.update { st ->
                        val list = st.terminalOutput.toMutableList()
                        if (list.isNotEmpty()) list[list.lastIndex] = cmd to "${tr("Error")}: ${readableError(e.localizedMessage.orEmpty())}"
                        st.copy(terminalRunning = false, terminalOutput = list)
                    }
                }
        }
    }
}

fun MainViewModel.cancelTerminalCommand() {
    api.sendTerminalCancel()
    api.disconnectTerminal()
    _uiState.update { it.copy(terminalRunning = false) }
}

fun MainViewModel.startNewSession() {
    if (_uiState.value.isSwitchingEngine) return
    saveDraft(_uiState.value.activeConversationId, _uiState.value.inputText)
    if (isOrchestrating()) {
        orchestrator.leaveForNewConversation()
        leaveRunningChat()
        // The previous orchestration's team, batches and status stay with it, not on the new one.
        _uiState.update {
            it.copy(activeConversationId = null, messages = emptyList(), isStreaming = false, inputText = loadDraft(null), taskLinks = null,
                orchestratorStatus = OrchestratorStatus(), orchestratorTeam = emptyList(), orchestratorBatches = emptyList(),
                principalGauge = null, principalHint = null, principalConfirm = null)
        }
        return
    }
    val s = _uiState.value.settings
    viewModelScope.launch {
        try {
            val res = api.updateSession(activeBaseUrl(s), s.apiToken, newSession = true, engine = myEngine())
            leaveRunningChat()
            _uiState.update {
                it.copy(
                    activeConversationId = res.session.conversationId,
                    messages = emptyList(),
                    inputText = loadDraft(null),
                    bannerMessage = tr("New conversation started")
                )
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            reportSessionError(e) { startNewSession() }
        }
    }
}

fun MainViewModel.compactConversation(conversationId: String? = null) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        try {
            api.compactSession(activeBaseUrl(s), s.apiToken, conversationId ?: _uiState.value.activeConversationId, engine = myEngine())
            _uiState.update { it.copy(bannerMessage = tr("Conversation compacted")) }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = tr("Could not compact: ${e.localizedMessage}")) }
        }
    }
}

fun MainViewModel.deleteConversation(conversationId: String) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        try {
            if (isOrchestrating()) api.deleteOrchestration(activeBaseUrl(s), s.apiToken, conversationId)
            else api.deleteConversation(activeBaseUrl(s), s.apiToken, conversationId, engine = myEngine())
            forgetOfflineCopy(conversationId)
            _uiState.update { st ->
                val clearingActive = st.activeConversationId == conversationId
                st.copy(
                    conversations = st.conversations.filterNot { it.id == conversationId },
                    activeConversationId = if (clearingActive) null else st.activeConversationId,
                    messages = if (clearingActive) emptyList() else st.messages,
                    bannerMessage = tr("Conversation deleted")
                )
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = tr("Could not delete: ${e.localizedMessage}")) }
        }
    }
}

fun MainViewModel.renameConversation(conversationId: String, newTitle: String) {
    val s = _uiState.value.settings
    val clean = newTitle.trim()
    if (clean.isEmpty()) return
    viewModelScope.launch {
        try {
            api.updateConversationMeta(activeBaseUrl(s), s.apiToken, conversationId, title = clean)
            _uiState.update { st ->
                st.copy(
                    conversations = st.conversations.map {
                        if (it.id == conversationId) it.copy(title = clean) else it
                    }
                )
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = tr("Could not rename: ${e.localizedMessage}")) }
        }
    }
}

fun MainViewModel.togglePinConversation(conversationId: String, pinned: Boolean) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        try {
            api.updateConversationMeta(activeBaseUrl(s), s.apiToken, conversationId, pinned = pinned)
            _uiState.update { st ->
                val updated = st.conversations.map {
                    if (it.id == conversationId) it.copy(pinned = pinned) else it
                }.sortedBy { if (it.pinned) 0 else 1 }
                st.copy(conversations = updated)
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = tr("Could not pin: ${e.localizedMessage}")) }
        }
    }
}

fun MainViewModel.setConversationArchived(conversationId: String, archived: Boolean) {
    val s = _uiState.value.settings
    viewModelScope.launch {
        try {
            api.updateConversationMeta(activeBaseUrl(s), s.apiToken, conversationId, archived = archived)
            _uiState.update { st ->
                st.copy(conversations = st.conversations.map { if (it.id == conversationId) it.copy(archived = archived) else it })
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e  // AND84-04: cancelling a job is not an error to show
        } catch (e: Exception) {
            _uiState.update { it.copy(bannerMessage = tr("Could not archive: ${e.localizedMessage}")) }
        }
    }
}
