package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.util.ModelNames
import android.app.Application
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.AgentStep
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ChatTurnOutcome
import dev.sergiomoral.loro.data.ConversationItem
import dev.sergiomoral.loro.data.DownloadableFile
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.OrchestrationMessage
import dev.sergiomoral.loro.data.OrchestrationPlan
import dev.sergiomoral.loro.data.OrchestrationVersions
import dev.sergiomoral.loro.data.QuestionItem
import dev.sergiomoral.loro.data.TeamRow
import dev.sergiomoral.loro.data.UsageInfo
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.network.PrincipalChangedException
import dev.sergiomoral.loro.ui.components.QuestionReply
import dev.sergiomoral.loro.ui.components.withWaitingPlansReplaced
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.UUID

/** C-82: a file sent again in the same answer (same name, say a new APK after a background report) replaces the
 * earlier card instead of showing twice. */
internal fun withSentFiles(known: List<DownloadableFile>, sent: List<DownloadableFile>): List<DownloadableFile> {
    val names = sent.map { it.displayName }.toSet()
    return (known.filterNot { it.displayName in names } + sent).distinctBy { it.id }
}

/**
 * The orchestrator inside the chat (REV-075, docs/design/tareas-relevo-memoria.md §6): entering it, its
 * conversations, following a turn and its events, and the principal's context. Its conversations use the normal
 * list and bubbles; delegations, executor steps and reports are activity steps. It never changes the server
 * session of the direct engines. Owned by [MainViewModel]; its settings are [OrchestratorConfigController].
 */
internal class OrchestratorController(private val vm: MainViewModel) {
    private val state get() = vm._uiState
    private val api get() = vm.api
    private val scope get() = vm.viewModelScope

    /** Whether the orchestrator was the chat's engine last time, and the last orchestration, per node. */
    private val prefs = vm.getApplication<Application>()
        .getSharedPreferences("loro_orchestrator", android.content.Context.MODE_PRIVATE)

    /** The turn being followed (sent, re-attached or retried). */
    internal var orchestrationJob: Job? = null

    /** Where the principal's current text segment starts. */
    internal var orchestrationSegment = 0
    private var orchestrationStepIndex = 10_000

    /** C-81: following a turn again after its stream drops, and after a reconnect. */
    internal val reattacher = OrchestratorReattach(vm, this)

    /** The same turn again once the user agrees to move to the profile's new principal. */
    private var principalRetry: (suspend () -> Unit)? = null

    private fun orchestrationKey(): String = "last_${state.value.settings.activeNode.id}"

    private fun orchestratorModeKey(): String = "mode_${state.value.settings.activeNode.id}"

    fun orchestratorRemembered(): Boolean = prefs.getBoolean(orchestratorModeKey(), false)

    /** The orchestration this node had open last time, if any. */
    fun lastOrchestration(): String? = prefs.getString(orchestrationKey(), null)

    /** A turn of the orchestrator is being followed. */
    fun isFollowing(): Boolean = orchestrationJob?.isActive == true

    fun forgetOrchestratorMode() {
        prefs.edit().putBoolean(orchestratorModeKey(), false).apply()
        orchestrationJob?.cancel()
    }

    /** «New conversation» in orchestrator mode: stop following and do not reopen the last one. */
    fun leaveForNewConversation() {
        orchestrationJob?.cancel()
        prefs.edit().remove(orchestrationKey()).apply()
    }

    /** Switch the chat to the orchestrator; [openId] = conversation to open (null = the last one). */
    fun enterOrchestrator(openId: String? = null, openLast: Boolean = true) {
        val current = state.value
        vm.saveDraft(current.activeConversationId, current.inputText)
        vm.contextJob?.cancel()
        vm.conversationJob?.cancel()
        prefs.edit().putBoolean(orchestratorModeKey(), true).apply()
        val target = openId ?: if (openLast) prefs.getString(orchestrationKey(), null) else null
        state.update {
            it.copy(activeEngine = ORCHESTRATOR, activeConversationId = target, messages = emptyList(), offlineCopyShown = false, conversations = emptyList(),
                conversationSearchResults = null, isSwitchingEngine = true, inputText = vm.loadDraft(target), taskLinks = null)
        }
        scope.launch {
            try {
                loadOrchestratorProfile()
                val list = loadOrchestrations()
                val cid = state.value.activeConversationId
                // The one remembered may be gone; the one asked for is opened even beyond the first page of the list.
                if (cid != null && openId == null && list.none { it.id == cid }) state.update { it.copy(activeConversationId = null) }
                else if (cid != null) openOrchestration(cid, activate = false).join()
            } finally {
                state.update { it.copy(isSwitchingEngine = false) }
            }
        }
    }

    suspend fun loadOrchestratorProfile() {
        val s = state.value.settings
        catchingNonCancellation { api.orchestratorSettings(vm.activeBaseUrl(s), s.apiToken) }
            .onSuccess { settings -> state.update { it.copy(orchestratorProfile = settings.profile, orchestratorQuotas = settings.participantQuotas) } }
    }

    suspend fun loadOrchestrations(): List<ConversationItem> {
        val s = state.value.settings
        val items = catchingNonCancellation { api.orchestrations(vm.activeBaseUrl(s), s.apiToken).orchestrations }
            .getOrElse { return state.value.conversations }
        val names = { id: String? -> if (id.isNullOrBlank()) "" else state.value.engines.firstOrNull { it.id == id }?.name ?: id }
        val mapped = items.map {
            ConversationItem(id = it.id, title = it.title, running = it.running, children = it.children,
                matchSnippet = names(it.principalEngine) + (it.executorEngine?.let { e -> " → ${names(e)}" } ?: ""))
        }
        if (vm.isOrchestrating()) state.update { it.copy(conversations = mapped) }
        return mapped
    }

    private fun formatUsageTag(usage: UsageInfo?): String {
        if (usage == null) return ""
        val n = usage.effectiveNewTokens()
        val p = usage.effectiveProcessedTokens()
        if (n <= 0L && p <= 0L) return ""
        fun fmt(v: Long): String = when {
            v >= 1_000_000L -> "%.1f M".format(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale, v / 1_000_000.0)
            v >= 1_000L -> "%.1f k".format(dev.sergiomoral.loro.ui.i18n.AppLanguage.locale, v / 1_000.0)
            else -> v.toString()
        }
        return if (p > n) " · ${fmt(n)} ${tr("new")} / ${fmt(p)} proc." else " · ${fmt(n.coerceAtLeast(p))} tokens"
    }

    /** CAP-11: the orchestrator's events as short lines of the bubble. */
    private val eventLines = OrchestratorEventLines { orchestrationStepIndex++ }

    private fun usageNote(model: String, usage: UsageInfo?): String =
        listOf(ModelNames.of(model), formatUsageTag(usage).removePrefix(" · ")).filter(String::isNotBlank).joinToString(" · ")

    private fun engineLabel(id: String): String =
        if (id == ORCHESTRATOR) tr("Orchestrator") else state.value.engines.firstOrNull { it.id == id }?.name ?: id

    /** History of an orchestration as chat messages: everything between two user messages is one answer. */
    private fun orchestrationMessages(list: List<OrchestrationMessage>): List<ChatMessage> {
        val out = mutableListOf<ChatMessage>()
        var text = ""
        var steps = mutableListOf<AgentStep>()
        var questions = emptyList<QuestionItem>()
        var files = emptyList<DownloadableFile>()
        var plan: OrchestrationPlan? = null
        var versions: OrchestrationVersions? = null
        var outcome: ChatTurnOutcome? = null
        var reviewState = ""
        var open = false
        fun flush() {
            if (open) out += ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.ASSISTANT, text = text, steps = steps,
                questions = questions, downloadableFiles = files, plan = plan, versions = versions, turnOutcome = outcome,
                reviewState = reviewState)
            text = ""; steps = mutableListOf(); questions = emptyList(); files = emptyList(); plan = null; versions = null; open = false
            reviewState = ""
            outcome = null
        }
        for (m in list) {
            when (m.role) {
                "user" -> {
                    flush()
                    // What the owner attached to the message (from this phone or another client) comes back from the server.
                    val base = vm.activeBaseUrl(state.value.settings).trim().trimEnd('/')
                    val attached = m.meta.attachments
                    out += ChatMessage(
                        id = UUID.randomUUID().toString(), role = MessageRole.USER, text = m.text,
                        imageNames = attached.filterNot { it.isImage }.map { it.displayName },
                        remoteImageUrls = attached.filter { it.isImage }.map { (if (it.url.isNotBlank()) base + it.url else "$base/files/${it.id}") to it.displayName },
                    )
                }
                "principal" -> {
                    open = true
                    outcome = null
                    text = if (text.isBlank()) m.text else "$text\n\n${m.text}"
                    // C-44: the card stays until the user answers; a later principal turn (a report arriving)
                    // only replaces it when it asks again.
                    if (m.meta.questions.isNotEmpty()) questions = m.meta.questions
                    m.meta.plan?.let { plan = it }  // 73: the plan, with its status
                    m.meta.versions?.let { versions = it }  // 67: the versions, with their status
                    if (m.meta.reviewState.isNotBlank()) reviewState = m.meta.reviewState  // the adversarial review's badge
                    files = withSentFiles(files, m.meta.attachments)  // C-47: what the principal sent
                }
                "delegation" -> {
                    open = true
                    val why = listOf(m.meta.reason, m.meta.selectionReason).filter(String::isNotBlank).joinToString(" · ")
                    steps += eventLines.delegation(engineLabel(m.meta.engine), m.text, why, m.meta.delegationId, m.meta.afterTitles, m.meta.taskTitle)
                }
                "waiting" -> { open = true; steps += eventLines.waiting(m.text, m.meta.afterTitles) }  // 74
                "report" -> {
                    open = true
                    steps += eventLines.report(ReportFacts(
                        name = engineLabel(m.meta.engine), text = m.text, delegationId = m.meta.delegationId,
                        note = usageNote(m.meta.model, m.meta.usage), files = m.meta.files, status = m.meta.status,
                        failed = m.meta.failed, skipped = m.meta.skipped, review = m.meta.review,
                        applied = m.meta.applied, commits = m.meta.commits, stoppedByOwner = m.meta.stoppedByOwner,
                    ))
                }
                "scope_warning" -> { open = true; steps += eventLines.line("orch_warning", tr("Files outside the scope"), m.text, "warning") }
                "notice" -> { open = true; steps += eventLines.notice("orch_context", tr("Principal's conversation"), m.text) }
                "team" -> {  // CAP-13: what the team says while it works
                    open = true
                    steps += eventLines.team(TeamLineFacts(m.meta.kind, m.meta.executorId, m.text, m.meta.by, m.meta.options,
                        m.meta.question, m.meta.files, m.meta.delegationId))
                }
                else -> {
                    open = true
                    if (m.meta.substitution) steps += eventLines.notice("orch_switch", tr("Agent change"), m.text)
                    else if (m.meta.quotaGuard) steps += eventLines.notice("orch_blocked", tr("Task not started"), m.text, "warning")
                    else if (m.role == "error" && orchestrationStopMark(m.text)) outcome = ChatTurnOutcome.CANCELLED
                    else {
                        outcome = ChatTurnOutcome.ERROR
                        text = if (text.isBlank()) "⚠️ ${m.text}" else "$text\n\n⚠️ ${m.text}"
                    }
                }
            }
        }
        flush()
        return out
    }


    /** Background work of an orchestration ended, or its principal is already reading the report. */
    fun orchestrationUpdated(id: String, title: String) {
        scope.launch { loadOrchestrations() }
        if (vm.isOrchestrating() && state.value.activeConversationId == id) {
            if (!state.value.isStreaming) {
                orchestrationJob?.cancel()
                orchestrationJob = null
                openOrchestration(id, activate = false)
            }
            return
        }
        val message = tr("A background task has finished") + ": $title"
        state.update { it.copy(bannerMessage = message) }
        vm.notifyBackground(tr("Loro finished"), message, state.value.settings.client.notifyCompleted)
    }

    /** «Second opinion» and «Committee»: one orchestrator turn that only reads, with other engines. */
    fun askTeamReview(kind: String) {
        val st = state.value
        if (st.isStreaming || !vm.isOrchestrating()) return
        val text = st.inputText.trim()
        val title = if (kind == "second_opinion") tr("Second opinion") else tr("Committee")
        vm.saveDraft(st.activeConversationId, "")  // the text left the box: it must not come back as a draft
        val assistantId = UUID.randomUUID().toString()
        vm.activeAssistantMsgId = assistantId
        vm.activeTurnStartMs = System.currentTimeMillis()
        state.update {
            it.copy(
                inputText = "",
                isStreaming = true,
                messages = it.messages +
                    ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.USER,
                        text = "$title: ${text.ifBlank { tr("what we have just discussed") }}") +
                    ChatMessage(id = assistantId, role = MessageRole.ASSISTANT, text = "", isStreaming = true, statusHint = tr("Thinking…")),
            )
        }
        orchestrationJob = reattacher.launchFollow { followOrchestration(st.activeConversationId, text, reattach = false, kind = kind) }
    }

    /** 67: the same task to [count] engines, each in its own copy; [check] runs in each copy when given. */
    fun askVersions(count: Int, check: String) {
        val st = state.value
        state.update { it.copy(versionsPreview = null) }
        if (st.isStreaming || !vm.isOrchestrating()) return
        val text = st.inputText.trim()
        if (text.isBlank()) return
        // 67: launched from a new conversation, the task must not come back as its draft (nor stick to the next text).
        vm.saveDraft(st.activeConversationId, "")
        val assistantId = UUID.randomUUID().toString()
        vm.activeAssistantMsgId = assistantId
        vm.activeTurnStartMs = System.currentTimeMillis()
        state.update {
            it.copy(
                inputText = "",
                isStreaming = true,
                messages = it.messages +
                    ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.USER, text = "${tr("Several versions")}: $text") +
                    ChatMessage(id = assistantId, role = MessageRole.ASSISTANT, text = "", isStreaming = true, statusHint = tr("Thinking…")),
            )
        }
        orchestrationJob = reattacher.launchFollow {
            followOrchestration(st.activeConversationId, text, reattach = false, kind = "versions", versions = count to check.trim())
        }
    }

    /** 73: the plan of the last answer while it waits for the user, or null. */
    private fun waitingPlan(): Pair<ChatMessage, OrchestrationPlan>? {
        val last = state.value.messages.lastOrNull() ?: return null
        val plan = last.plan?.takeIf { it.waiting && !last.isStreaming && last.role == MessageRole.ASSISTANT } ?: return null
        return last to plan
    }

    private fun markPlan(messageId: String, status: String) = state.update { st ->
        st.copy(messages = st.messages.map { m -> if (m.id == messageId) m.copy(plan = m.plan?.copy(status = status)) else m })
    }

    /** 73, «Go ahead»: the plan runs as it was shown. */
    fun approvePlan() {
        val st = state.value
        val id = st.activeConversationId ?: return
        val (message, plan) = waitingPlan() ?: return
        if (st.isStreaming || !vm.isOrchestrating()) return
        markPlan(message.id, "approved")
        val assistantId = UUID.randomUUID().toString()
        vm.activeAssistantMsgId = assistantId
        vm.activeTurnStartMs = System.currentTimeMillis()
        state.update {
            it.copy(
                isStreaming = true, replyTo = null,
                messages = it.messages +
                    ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.USER, text = tr("Go ahead with the plan.")) +
                    ChatMessage(id = assistantId, role = MessageRole.ASSISTANT, text = "", isStreaming = true, statusHint = tr("Thinking…")),
            )
        }
        orchestrationJob = reattacher.launchFollow { followOrchestration(id, null, reattach = false, planId = plan.id) }
    }

    /** 73, «Change»: what the user writes or says next goes to the principal, which redoes the plan. */
    fun changePlan() {
        val (message, _) = waitingPlan() ?: return
        state.update { it.copy(replyTo = QuestionReply(message.id, tr("Change the plan"), plan = true)) }
    }

    /** 73, «Cancel»: nothing of the plan runs. */
    fun cancelPlan() {
        val st = state.value
        val id = st.activeConversationId ?: return
        val (message, plan) = waitingPlan() ?: return
        scope.launch {
            catchingNonCancellation { api.cancelOrchestrationPlan(vm.activeBaseUrl(st.settings), st.settings.apiToken, id, plan.id) }
                .onSuccess {
                    markPlan(message.id, "cancelled")
                    state.update { it.copy(replyTo = null) }
                }
                .onFailure { err -> state.update { it.copy(bannerMessage = vm.orchestratorError(err, tr("Could not cancel the plan."))) } }
        }
    }

    /** Sends [prompt] to the open orchestration; [uploadImages] returns the attachment ids, or null when it failed. */
    fun sendTurn(conversationId: String?, prompt: String, uploadImages: suspend () -> List<String>?) {
        orchestrationJob = reattacher.launchFollow {
            val imageIds = uploadImages() ?: return@launchFollow
            state.update { it.copy(messages = withWaitingPlansReplaced(it.messages)) }  // 73: the server replaces it too
            followOrchestration(conversationId, prompt, reattach = false, imageIds = imageIds)
        }
    }

    /** CAP-2: a task tapped in the conversation list: open its orchestration, then the task. */
    fun openChild(orchestrationId: String, delegationId: String, onReady: (java.io.File, String) -> Unit) {
        scope.launch {
            if (state.value.activeConversationId != orchestrationId) vm.openConversation(orchestrationId, activate = true).join()
            if (state.value.activeConversationId == orchestrationId) openDelegation(delegationId, onReady)
        }
    }

    private val teamKeys = mutableMapOf<String, String>()

    /** CAP-2: the list asks again when a background task starts, ends or starts or stops waiting for a permission. */
    fun teamChanged(orchestrationId: String, team: List<TeamRow>) {
        val key = team.joinToString(",") { "${it.delegationId}:${it.waiting}" }
        if (teamKeys.put(orchestrationId, key) != key) scope.launch { loadOrchestrations() }
    }

    /** An executor's task, full report and conversation as one document for the reader. */
    fun openDelegation(delegationId: String, onReady: (java.io.File, String) -> Unit) {
        val st = state.value
        val orchestration = st.activeConversationId ?: return
        scope.launch {
            catchingNonCancellation { api.delegationDetail(vm.activeBaseUrl(st.settings), st.settings.apiToken, orchestration, delegationId) }
                .onSuccess { detail ->
                    val text = buildString {
                        append("# ${tr("Task")}\n\n${detail.instruction}\n\n")
                        // C-65: a task still working shows what it said and did so far (also in the background).
                        detail.activity?.takeIf { it.isNotEmpty() }?.let { acts ->
                            append("# ${tr("Activity")}\n\n")
                            acts.forEach { a -> append(if (a.kind == "text") "${a.text.orEmpty()}\n\n" else "· ${a.label.orEmpty()} ${a.detail.orEmpty()}\n") }
                            append("\n")
                        }
                        append("# ${tr("Full report")}\n\n${detail.report}\n")
                        detail.messages.forEach { m ->
                            val who = if (m.role == "user") tr("Loro to the executor") else engineLabel(detail.engine)
                            append("\n## $who\n\n")
                            m.steps.filter { it.toolName.isNotBlank() }.forEach { append("· ${it.label.ifBlank { it.toolName }} ${it.detail}\n") }
                            append("${m.text}\n")
                        }
                    }
                    val file = java.io.File(vm.getApplication<Application>().cacheDir, "executor-report.md")
                    withContext(Dispatchers.IO) { file.writeText(text) }
                    onReady(file, text)
                }
                .onFailure { err -> state.update { it.copy(bannerMessage = "Error: ${err.message}") } }
        }
    }

    fun openOrchestration(id: String, activate: Boolean): Job {
        if (activate) {
            vm.saveDraft(state.value.activeConversationId, state.value.inputText)
            orchestrationJob?.cancel()
        }
        val s = state.value.settings
        vm.conversationJob?.cancel()
        return scope.launch {
            try {
                val detail = api.orchestration(vm.activeBaseUrl(s), s.apiToken, id)
                prefs.edit().putString(orchestrationKey(), id).apply()
                reattacher.opened(id)  // C-81: the history replaces an answer a drop left broken
                state.update {
                    it.copy(
                        activeConversationId = id,
                        activeWorkdir = detail.orchestration.workdir.ifBlank { it.activeWorkdir },
                        openOrchestrationWorkdir = id to detail.orchestration.workdir,
                        messages = orchestrationMessages(detail.messages).withDraft(detail.sandbox),
                        inputText = if (activate) vm.loadDraft(id) else it.inputText,
                        isStreaming = false,
                        orchestratorStatus = if (detail.background > 0) {
                            OrchestratorStatus(OrchestratorStatus.Phase.BACKGROUND, background = detail.background,
                                sinceMs = detail.backgroundSince?.let { parseIsoMs(it) }?.takeIf { it > 0 }
                                    ?: System.currentTimeMillis())
                        } else OrchestratorStatus(),
                        principalGauge = detail.contextUsage,
                        orchestratorBatches = detail.batches,
                        orchestratorTeam = detail.team,
                        principalHint = detail.compactHint?.takeIf { _ -> !detail.running && it.settings.client.compactNotices },
                    )
                }
                vm.knowledge.refreshIfMoved()  // C-79: Knowledge opened before the folder arrived
                if (detail.running && orchestrationJob?.isActive != true) {
                    orchestrationJob = scope.launch { followOrchestration(id, null, reattach = true) }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state.update { it.copy(bannerMessage = vm.orchestratorError(e, tr("Could not open the orchestrator conversation."))) }
            }
        }.also { vm.conversationJob = it }
    }

    /** Streams one orchestration turn (or re-attaches) into the active assistant bubble. */
    internal suspend fun followOrchestration(
        id: String?, prompt: String?, reattach: Boolean,
        workdir: String? = null, goal: String? = null, source: Pair<String, String>? = null,
        imageIds: List<String> = emptyList(), kind: String = "", confirmPrincipal: Boolean = false, planId: String = "",
        versions: Pair<Int, String>? = null,
    ) {
        val s = state.value.settings
        if (reattach) {
            val assistantId = UUID.randomUUID().toString()
            vm.activeAssistantMsgId = assistantId
            state.update {
                it.copy(isStreaming = true, messages = it.messages + ChatMessage(id = assistantId, role = MessageRole.ASSISTANT,
                    text = "", isStreaming = true, statusHint = tr("Reconnecting…")))
            }
        }
        val sentWorkdir = workdir ?: state.value.activeWorkdir
        val seen = StreamSeen()
        var asking = false
        try {
            reattacher.stream(sentWorkdir, seen) { onEvent ->
                api.streamOrchestration(vm.activeBaseUrl(s), s.apiToken, id, prompt, sentWorkdir, reattach, goal, source, imageIds,
                    kind = kind, confirmPrincipalChange = confirmPrincipal, planId = planId, versions = versions, onEvent = onEvent)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: PrincipalChangedException) {
            // Nothing was sent yet: ask first, and the same bubble carries the answer if the user agrees.
            asking = true
            principalRetry = { followOrchestration(id, prompt, reattach, workdir, goal, source, imageIds, kind, confirmPrincipal = true, planId = planId, versions = versions) }
            state.update { it.copy(pendingPrincipalChange = engineLabel(e.to)) }
        } catch (_: dev.sergiomoral.loro.network.OrchestrationWorkingException) {
            // Nothing was taken: the message waits in the queue instead of being lost behind «connection dropped» (C-32).
            asking = true
            vm.queueWhatWasRefused()
        } catch (e: Exception) {
            if (planId.isNotBlank() && e.message.orEmpty().startsWith("HTTP 409")) {
                // 73: the plan was answered meanwhile (here or on another device): nothing ran.
                asking = true
                vm.failActiveAssistant(tr("This plan is no longer waiting for an answer."))
            } else if (kind in PRINCIPAL_CONTEXT_KINDS && e.message.orEmpty().contains("\"work_running\"")) {
                // Tasks started in the background meanwhile: nothing was done, the user confirms first (C-48).
                asking = true
                dropActiveAssistant()
                state.update { it.copy(principalConfirm = kind) }
            } else vm.reportToServer("orquestador", "Connection lost: ${e.message.orEmpty()}")
        }
        if (seen.ended || asking || !vm.isOrchestrating()) return
        // C-81: the principal may still be working. A turn the server took (a re-attach, or one whose events
        // arrived) is followed again; a new turn whose request got no answer is not, so its message is not lost.
        val oid = if (reattach || seen.any) id ?: state.value.activeConversationId else null
        if (oid == null) vm.failActiveAssistant(tr("The connection dropped. Open the conversation to reattach."))
        else reattacher.recoverDroppedTurn(oid, sentWorkdir)
    }

    internal fun updateActiveAssistant(change: (ChatMessage) -> ChatMessage) {
        val msgId = vm.activeAssistantMsgId ?: return
        state.update { st -> st.copy(messages = st.messages.map { if (it.id == msgId) change(it) else it }) }
    }

    /** [sentWorkdir] is the folder the turn was sent with, for a new orchestration whose id arrives here. */
    internal fun applyOrchestrationEvent(raw: String, sentWorkdir: String) {
        if (!vm.isOrchestrating()) return
        val ev = runCatching { vm.eventJson.decodeFromString<OrchestrationEvent>(raw) }.getOrNull() ?: return
        val wev = runCatching { vm.eventJson.decodeFromString<WsEvent>(raw) }.getOrNull()
        val type = orchestrationTurnEventType(ev.type, ev.agentRole, wev?.errorKind, ev.message)
        state.update {
            it.copy(orchestratorStatus = it.orchestratorStatus.after(
                type, ev.delegationId, ev.engine, ev.background, ev.agentRole, System.currentTimeMillis()))
        }
        // CAP-2: a task that starts or ends changes the children of the orchestration in the list.
        if (ev.type == "delegation" || ev.type == "report") scope.launch { loadOrchestrations() }
        when (ev.type) {
            "orchestration" -> {
                prefs.edit().putString(orchestrationKey(), ev.orchestrationId).apply()
                // C-79: a new orchestration (or one continued from another agent) takes its folder right away.
                state.update {
                    it.copy(openOrchestrationWorkdir = orchestrationWorkdirOnStart(
                        ev.orchestrationId, ev.workdir, sentWorkdir, it.openOrchestrationWorkdir))
                }
                vm.handleWsEvent(WsEvent(type = "init", conversationId = ev.orchestrationId))
                vm.knowledge.refreshIfMoved()
                scope.launch { loadOrchestrations() }
            }
            "principal_note" -> updateActiveAssistant { it.copy(text = ev.text) }.also { orchestrationSegment = ev.text.length }
            "plan" -> {
                updateActiveAssistant { it.copy(plan = ev.plan) }
                state.update { it.copy(messages = withWaitingPlansReplaced(it.messages, except = vm.activeAssistantMsgId)) }
            }
            "versions" -> updateActiveAssistant { it.copy(versions = ev.versions) }
            "delegation" -> updateActiveAssistant {
                val why = listOf(ev.reason, ev.selectionReason).filter(String::isNotBlank).joinToString(" · ")
                it.copy(steps = it.steps + eventLines.delegation(engineLabel(ev.engine), ev.instruction, why, ev.delegationId, ev.afterTitles, ev.taskTitle),
                    statusHint = "${engineLabel(ev.engine)} is working…")
            }
            // 74: a task that waits for others of its turn, and one that will not start.
            "delegation_waiting" -> updateActiveAssistant { it.copy(steps = it.steps + eventLines.waiting(ev.instruction, ev.afterTitles)) }
            "delegation_not_started" -> updateActiveAssistant {
                it.copy(steps = it.steps + eventLines.notice("orch_blocked", tr("Task not started"), ev.message, "warning"))
            }
            "scope_warning" -> updateActiveAssistant {
                it.copy(steps = it.steps + eventLines.line("orch_warning", tr("Files outside the scope"), ev.message, "warning"))
            }
            "team_message" -> updateActiveAssistant {  // CAP-13
                it.copy(steps = it.steps + eventLines.team(TeamLineFacts(ev.kind, ev.executorId, ev.text, ev.by, ev.options,
                    ev.question, ev.files, ev.delegationId)))
            }
            "report" -> updateActiveAssistant {
                orchestrationSegment = it.text.length
                it.copy(steps = (if (ev.review) finishReviewSteps(it.steps) else it.steps) + eventLines.report(ReportFacts(
                    name = engineLabel(ev.engine), text = ev.text, delegationId = ev.delegationId,
                    note = usageNote(ev.model, ev.usage), files = ev.files, status = ev.status, review = ev.review,
                    applied = ev.applied, commits = ev.commits, stoppedByOwner = ev.stoppedByOwner,
                )), statusHint = tr("The principal is reviewing the result…"))
            }
            "substitution", "quota_guard", "executor_unavailable", "executor_error" -> updateActiveAssistant {
                val (icon, title, tone) = when (ev.type) {
                    "substitution" -> Triple("orch_switch", tr("Agent change"), "")
                    "quota_guard", "executor_unavailable" -> Triple("orch_blocked", tr("Task not started"), "warning")
                    else -> Triple("orch_error", tr("The executor failed"), "error")
                }
                it.copy(steps = it.steps + eventLines.notice(icon, title, ev.message, tone))
            }
            "status" -> if (ev.agentRole == "executor") updateActiveAssistant { msg -> withExecutorStep(msg, ev) }
            else wev?.let { vm.handleWsEvent(it) }
            "delta" -> if (ev.agentRole != "executor") {
                if (orchestrationSegment > 0) updateActiveAssistant {
                    if (it.text.length == orchestrationSegment) it.copy(text = it.text + "\n\n") else it
                }
                wev?.let { vm.handleWsEvent(it) }
            }
            "init" -> Unit  // child sessions: the conversation here is the orchestration
            "context_notice" -> {
                // Only Loro's own decision is a step; a compaction or a new conversation the user asked for is the bubble.
                if (ev.auto) updateActiveAssistant { it.copy(steps = it.steps + eventLines.notice("orch_context", tr("Principal's conversation"), ev.message)) }
                state.update { it.copy(principalGauge = null, principalHint = null) }
            }
            "done" -> {
                // A review that could not run leaves no verdict; the adversarial review leaves its badge.
                updateActiveAssistant { it.copy(steps = finishReviewSteps(it.steps), reviewState = ev.reviewState.ifBlank { it.reviewState }) }
                // The orchestrator has its own meter and notice (C-48): the chat's ones stay out of it.
                wev?.let { vm.handleWsEvent(it.copy(conversationId = ev.orchestrationId.ifBlank { state.value.activeConversationId },
                    compactHint = null, contextUsage = null)) }
                state.update { st ->
                    if (ev.contextNotice != null) st.copy(principalGauge = null, principalHint = null)
                    else st.copy(principalGauge = ev.contextUsage ?: st.principalGauge,
                        principalHint = ev.compactHint?.takeIf { st.settings.client.compactNotices })
                }
                scope.launch { loadOrchestrations(); vm.orchestratorConfig.checkNewSuggestions(); refreshBatches(ev.orchestrationId) }
            }
            else -> wev?.let { vm.handleWsEvent(it.copy(type = type)) }
        }
    }

    /** An executor's step added to (or updated in) the bubble. */
    private fun withExecutorStep(msg: ChatMessage, ev: OrchestrationEvent): ChatMessage {
        // The engine's bare «agent response» marker is no step.
        if (isGenericAgentResponse(ev.toolName, ev.state, ev.label, ev.detail, ev.output, ev.command, ev.paths)) return msg
        val formatted = vm.formatAgentStep(0, "tool", ev.toolName.ifBlank { ev.state }, ev.detail, ev.output,
            ev.stepState.isBlank() || ev.stepState.equals("DONE", true), ev.label)
        // Parallel tasks interleave their steps (even two of the same executor): the key is the task and the step.
        val step = formatted.copy(
            key = executorStepKey(ev.delegationId, ev.executorId, ev.round, ev.attempt, ev.stepIndex ?: msg.steps.size),
            title = "${ev.executorId.ifBlank { tr("Executor") }} · ${formatted.title}", paths = ev.paths, command = ev.command,
            exitCode = ev.exitCode, phase = ev.stepState)
        if (isReviewEvent(ev.review, ev.executorId)) {  // the reviewer's steps fold into one «Final review · <engine>» step
            val engine = engineLabel(ev.executorEngine)
            val title = if (engine.isBlank()) tr("Final review") else tr("Final review") + " · " + engine
            val inner = formatted.copy(key = step.key, paths = ev.paths, command = ev.command, exitCode = ev.exitCode, phase = ev.stepState)
            return msg.copy(steps = foldReviewStep(msg.steps, "review-${ev.executorId}-${ev.round}", title, inner),
                statusHint = tr("Final review"))
        }
        val existing = msg.steps.indexOfFirst { it.key == step.key }
        return msg.copy(steps = if (existing >= 0) msg.steps.toMutableList().also { l -> l[existing] = step } else msg.steps + step,
            statusHint = "${tr("Executor")}: ${formatted.title}")
    }

    /** C-51: the batches of the orchestration on screen, after a turn ends. A failure keeps the last list. */
    private suspend fun refreshBatches(id: String) {
        val oid = id.ifBlank { state.value.activeConversationId ?: "" }
        if (oid.isBlank()) return
        val s = state.value.settings
        try {
            val batches = api.orchestration(vm.activeBaseUrl(s), s.apiToken, oid).batches
            state.update { if (it.activeConversationId == oid) it.copy(orchestratorBatches = batches) else it }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            android.util.Log.i("Loro", "Could not refresh the batches: ${e.message}")
        }
    }

    /** C-48 «Compact» (`compact`) or «Continue in a new conversation» (`new_conversation`) for the principal of the
     * open orchestration. [confirm] is the user's yes when tasks work in the background. */
    fun shortenPrincipal(kind: String, confirm: Boolean) {
        val st = state.value
        val id = st.activeConversationId ?: return
        if (st.isStreaming || !vm.isOrchestrating() || kind !in PRINCIPAL_CONTEXT_KINDS) return
        val assistantId = UUID.randomUUID().toString()
        vm.activeAssistantMsgId = assistantId
        vm.activeTurnStartMs = System.currentTimeMillis()
        state.update {
            it.copy(
                isStreaming = true, principalHint = null, principalConfirm = null,
                messages = it.messages + ChatMessage(id = assistantId, role = MessageRole.ASSISTANT, text = "", isStreaming = true,
                    statusHint = if (kind == "compact") tr("Compacting the principal…") else tr("Starting a new conversation…")),
            )
        }
        orchestrationJob = reattacher.launchFollow { followOrchestration(id, null, reattach = false, kind = kind, confirmPrincipal = confirm) }
    }

    fun dismissPrincipalHint() = state.update { it.copy(principalHint = null) }

    fun cancelPrincipalConfirm() = state.update { it.copy(principalConfirm = null) }

    /** The user agrees to move to the profile's new principal: the same turn goes again. */
    fun confirmPrincipalChange() {
        val retry = principalRetry
        principalRetry = null
        state.update { it.copy(pendingPrincipalChange = null) }
        if (retry != null) orchestrationJob = reattacher.launchFollow { retry() }
    }

    fun declinePrincipalChange() {
        principalRetry = null
        state.update { it.copy(pendingPrincipalChange = null) }
        vm.failActiveAssistant(tr("Not sent: the principal of the profile changed."))
    }

    /** Takes away the bubble of an action that did not start. */
    private fun dropActiveAssistant() {
        val msgId = vm.activeAssistantMsgId
        vm.activeAssistantMsgId = null
        state.update { st -> st.copy(isStreaming = false, messages = st.messages.filterNot { it.id == msgId }) }
    }

    /** Enter the orchestrator from tr("Continue with another agent"): the reviewed packet is the first request. */
    fun startOrchestrationFromRelay(packet: String, goal: String, workdir: String, source: Pair<String, String>) {
        if (!vm.isOrchestrating()) enterOrchestrator(openLast = false)
        prefs.edit().remove(orchestrationKey()).apply()
        val assistantId = UUID.randomUUID().toString()
        vm.activeAssistantMsgId = assistantId
        vm.activeTurnStartMs = System.currentTimeMillis()
        state.update {
            it.copy(activeConversationId = null, isStreaming = true, messages = listOf(
                ChatMessage(id = UUID.randomUUID().toString(), role = MessageRole.USER, text = packet),
                ChatMessage(id = assistantId, role = MessageRole.ASSISTANT, text = "", isStreaming = true, statusHint = tr("Thinking…")),
            ))
        }
        orchestrationJob = reattacher.launchFollow { followOrchestration(null, packet, false, workdir, goal, source) }
    }
}
