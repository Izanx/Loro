package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.util.ModelNames
import dev.sergiomoral.loro.network.branchContext
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.components.WorkspaceToolTab
import dev.sergiomoral.loro.ui.components.QuestionReply
import dev.sergiomoral.loro.ui.components.activeReplyTo
import dev.sergiomoral.loro.ui.components.questionReplyText
import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.sergiomoral.loro.data.EngineNames
import dev.sergiomoral.loro.data.ActiveRunInfo
import dev.sergiomoral.loro.data.SavedPrompt
import dev.sergiomoral.loro.data.SlashCommandItem
import dev.sergiomoral.loro.data.ActivityItem
import dev.sergiomoral.loro.data.AppSettings
import dev.sergiomoral.loro.data.EngineUsage
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.ContextChoice
import dev.sergiomoral.loro.data.CompactHint
import dev.sergiomoral.loro.data.ConversationItem
import dev.sergiomoral.loro.data.DesktopConversationItem
import dev.sergiomoral.loro.data.DiffResponse
import dev.sergiomoral.loro.data.DownloadableFile
import dev.sergiomoral.loro.data.EngineItem
import dev.sergiomoral.loro.data.OrchestratorSettings
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.OrchestrationItem
import dev.sergiomoral.loro.data.OrchestrationMessage
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.FsBrowseResponse
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.data.PermissionRequestInfo
import dev.sergiomoral.loro.data.ProjectItem
import dev.sergiomoral.loro.data.ProjectSharing
import dev.sergiomoral.loro.data.QueuedPrompt
import dev.sergiomoral.loro.data.ServerQueueItem
import dev.sergiomoral.loro.data.QuotaItem
import dev.sergiomoral.loro.data.UsageResponse
import dev.sergiomoral.loro.data.SandboxDraft
import dev.sergiomoral.loro.data.ServerLogsResponse
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.network.NetworkMonitor
import dev.sergiomoral.loro.network.ServerFeatures
import dev.sergiomoral.loro.network.blockedUrlReason
import dev.sergiomoral.loro.network.isCleartextAllowed
import dev.sergiomoral.loro.network.isVpnActive
import dev.sergiomoral.loro.data.SpeechKind
import dev.sergiomoral.loro.data.speaks
import dev.sergiomoral.loro.util.catchingNonCancellation
import dev.sergiomoral.loro.voice.VoiceCommand
import dev.sergiomoral.loro.voice.parseVoiceCommand
import dev.sergiomoral.loro.voice.speakableText
import dev.sergiomoral.loro.voice.spokenAction
import dev.sergiomoral.loro.data.SettingsRepository
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.data.sharedLanguageOf
import dev.sergiomoral.loro.data.followSharedLanguage
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.util.StepUp
import dev.sergiomoral.loro.util.NotificationHelper
import dev.sergiomoral.loro.util.TaskMonitorService
import dev.sergiomoral.loro.voice.LocalVoiceOption
import dev.sergiomoral.loro.voice.VoiceManager
import kotlinx.coroutines.withContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ContextEditor(val general: Boolean, val conversationId: String?, val defaults: ContextChoice, val current: ContextChoice)

data class MainUiState(
    val settings: AppSettings = AppSettings(),
    /** True once the saved settings were read (before that `settings` holds only the defaults). */
    val settingsLoaded: Boolean = false,
    /** The welcome tour is on screen. */
    val welcomeTourOpen: Boolean = false,
    val isConnected: Boolean = false,
    /** This device was paired read-only: it can look but not send; it has no socket and refreshes by itself. */
    val readOnlyDevice: Boolean = false,
    /** UX-4: how a drop of a working connection shows: not at all while brief, then explained with «Retry». */
    val connectionDrop: ConnectionDrop = ConnectionDrop.None,
    val connectionError: String? = null,
    val messages: List<ChatMessage> = emptyList(),
    val inputText: String = "",
    /** The task contract being prepared or edited before the message goes out; null when none. */
    val contractEditor: ContractEditor? = null,
    /** CAP-10: the agent's question the composer is answering («Replying to»); only valid while it waits. */
    val replyTo: QuestionReply? = null,
    /** A message quoted for the next one: shown over the composer and sent as «> » lines before the text. */
    val quote: String? = null,
    val isStreaming: Boolean = false,
    val isDictating: Boolean = false,
    val isVoiceTurnActive: Boolean = false,
    val isLiveMode: Boolean = false,
    val liveTranscript: String = "",
    /** Seconds left before Live sends [liveTranscript]; 0 when nothing is waiting. */
    val liveSendSeconds: Int = 0,
    val livePaused: Boolean = false,
    val liveResponseSnippet: String = "",
    val liveAttachments: List<DownloadableFile> = emptyList(),
    val pendingAttachments: List<PendingAttachment> = emptyList(),
    /** Pictures just picked or taken, waiting in the review screen before they join the message. */
    val imagesToReview: List<PendingAttachment> = emptyList(),
    val engines: List<EngineItem> = emptyList(),
    val activeEngine: String = "agy",
    val isSwitchingEngine: Boolean = false,
    val projects: List<ProjectItem> = emptyList(),
    val conversations: List<ConversationItem> = emptyList(),
    val models: List<ModelItem> = emptyList(),
    val quotas: List<QuotaItem> = emptyList(),
    /** The reading of the active model: its counted percent and window come from the server. */
    val quotaUsage: UsageResponse? = null,
    val engineUsage: List<EngineUsage> = emptyList(),
    /** A run the server is executing for another conversation/engine (not shown in this chat). */
    val backgroundRun: ActiveRunInfo? = null,
    /** A change the server refused because a task is running: offer to stop it and do the change. */
    val pendingBusyChange: Boolean = false,
    /** Label of the principal the orchestrator profile now names; set while the user is asked whether to move to it. */
    val pendingPrincipalChange: String? = null,
    /** What is sent to the agent: the dialog being edited (null when closed). */
    val contextEditor: ContextEditor? = null,
    /** tr("Continue with another agent") sheet; null when closed. */
    val relay: RelaySheetState? = null,
    /** Conversations of the open chat's task (relay links); null when it has no task. */
    val taskLinks: dev.sergiomoral.loro.data.TaskLinks? = null,
    /** Set after a quota rejection: offer to continue with another engine. */
    val quotaOffer: QuotaOffer? = null,
    /** "edits" | "turns": discreet hint that this chat is sustained work. */
    val taskHint: String? = null,
    /** Suggests compacting the conversation on screen. */
    val compactHint: CompactHint? = null,
    /** The window of the active conversation, as of its last answer. */
    val contextGauge: dev.sergiomoral.loro.data.ContextGauge? = null,
    val contextGaugeConversation: String? = null,
    val orchestratorStatus: OrchestratorStatus = OrchestratorStatus(),
    /** C-48: how full the principal's conversation of the open orchestration is, its «long conversation»
     * notice, and an action ("compact" or "new_conversation") the server asked to confirm (tasks in the background). */
    val principalGauge: dev.sergiomoral.loro.data.ContextGauge? = null,
    val principalHint: CompactHint? = null,
    val principalConfirm: String? = null,
    /** 67: who would make each version, shown in the confirmation of «Several versions» while it is open. */
    val versionsPreview: dev.sergiomoral.loro.data.VersionsPreview? = null,
    /** C-51: the summary of each batch of the open orchestration. */
    val orchestratorBatches: List<dev.sergiomoral.loro.data.BatchSummary> = emptyList(),
    /** 64: the executors of the orchestration on screen working in the background. */
    val orchestratorTeam: List<dev.sergiomoral.loro.data.TeamRow> = emptyList(),
    /** ORQ-VISTA: the «Live view» of the orchestration on screen and the team card over the chat (CAP-12). */
    val orchestrationLive: OrchestrationLiveState = OrchestrationLiveState(),
    /** SUB-1: the «Team» view of the subagents of the conversation on screen (same state as the live view). */
    val conversationTeam: OrchestrationLiveState = OrchestrationLiveState(),
    /** tr("Knowledge") screen (memories, proposals, skills); null when closed. */
    val knowledge: KnowledgeState? = null,
    /** tr("Statistics") screen: period in days (null = closed), data and error. */
    val metricsDays: Int? = null,
    val metrics: dev.sergiomoral.loro.data.MetricsResponse? = null,
    /** tr("MCP tools") screen. */
    val mcpOpen: Boolean = false,
    /** tr("Updates") screen. */
    val updatesOpen: Boolean = false,
    val updates: dev.sergiomoral.loro.data.UpdatesInfo? = null,
    val updatesMessage: String? = null,
    val updatesBusy: Boolean = false,
    /** The engine the server is updating now, and how each update ended: shown in that engine's row. */
    val updatingEngine: String? = null,
    val engineUpdates: Map<String, dev.sergiomoral.loro.data.EngineUpdateOutcome> = emptyMap(),
    val mcpConfig: dev.sergiomoral.loro.data.McpConfig? = null,
    val mcpMessage: String? = null,
    val metricsError: String? = null,
    /** Orchestrator settings screen; null when closed. */
    val orchestrator: OrchestratorUiState? = null,
    /** Saved orchestrator profile (principal → executor), shown in the composer in orchestrator mode. */
    val orchestratorProfile: OrchestratorProfile? = null,
    val orchestratorQuotas: dev.sergiomoral.loro.data.ParticipantQuotas? = null,
    /** Memory editor (new, edit, review a proposal, save a message); null when closed. */
    val memoryEditor: MemoryEditorState? = null,
    /** A turn of the open chat that a server restart cut off (never replayed automatically). */
    val interruptedRun: dev.sergiomoral.loro.data.InterruptedRun? = null,
    /** Memories the agent proposed in the last turn, waiting for review. */
    val proposalHint: List<dev.sergiomoral.loro.data.MemoryEntry> = emptyList(),
    /** Name of a skill the agent proposed in the last turn. */
    val skillProposalHint: String? = null,
    /** What else the agent left to review in the orchestrator settings in the last turn (C-54). */
    val ownerNotices: List<dev.sergiomoral.loro.data.OwnerNotice> = emptyList(),
    /** Skill editor (convert a memory, or review an agent's proposal); null when closed. */
    val skillEditor: SkillEditorState? = null,
    val savedPrompts: List<SavedPrompt> = emptyList(),
    val slashCommands: List<SlashCommandItem> = emptyList(),
    val promptsLoading: Boolean = false,
    val promptsError: String? = null,
    /** Set when the user sends `/prompts`: the screen opens the library and clears it. */
    val openPromptsRequested: Boolean = false,
    val sandboxTurns: Boolean = false,
    val copyChangesInBranch: Boolean = false,
    val copyOffer: CopyOffer? = null,
    /** A message for the orchestration on screen whose «Send now» waits for the user to agree to stop it (C-32). */
    val stopOrchestrationFor: String? = null,
    /** The turn on screen already answered and only waits for background commands: Stop asks before ending them. */
    val confirmStopBackground: Boolean = false,
    /** The queued message whose «Send now» waits for that same answer; null when the composer's Stop asked. */
    val stopBackgroundFor: String? = null,
    val projectSharing: ProjectSharing? = null,
    val serverStatus: StatusResponse? = null,
    val activeWorkdir: String = "~",
    /** C-79: the orchestration on screen and its folder (id to workdir), so Knowledge lists that project's
     * skills even if a later answer about the direct session moves [activeWorkdir]. */
    val openOrchestrationWorkdir: Pair<String, String>? = null,
    val activeModel: String = "gemini-4-hydrogen-medium",
    val activeMode: String = "auto",
    val activeEffort: String = "medium",
    val safeMode: Boolean = false,
    val activeConversationId: String? = null,
    val isContextLoading: Boolean = false,
    /** True until the first connection has decided what the chat shows. */
    val startingUp: Boolean = true,
    val loadingHistory: Boolean = false,
    /** UX-8: the messages on screen come from the copy on the phone, not from the server (yet). */
    val offlineCopyShown: Boolean = false,
    /** Conversations of a review (Loro's own or one the owner asked for): id → what their top bar says. */
    val reviewLabels: Map<String, String> = emptyMap(),
    /** Conversations that work in a copy of the project apart (the top bar says «Separate copy»). */
    val copyConversations: Set<String> = emptySet(),
    val bannerMessage: String? = null,
    /** What the server does not have: messages written offline, until they reach it, and the orchestrator's. */
    val queuedPrompts: List<QueuedPrompt> = emptyList(),
    /** After Stop or an error the orchestrator's queue waits for the user: it never fires by itself. */
    val queuePaused: Boolean = false,
    /** The queue the server keeps and sends (CONV-02), and why it waits: "", "stopped", "quota", "restart", "held". */
    val serverQueue: List<ServerQueueItem> = emptyList(),
    val serverQueuePaused: String = "",
    /** What each conversation is doing, told by the server as it changes. */
    val activity: List<ActivityItem> = emptyList(),
    /** «Te esperan» (UI-01): open, and what is waiting. */
    val inboxOpen: Boolean = false,
    val inboxLoading: Boolean = false,
    /** The local `/` command running on the server, if any. */
    val localCommand: String? = null,
    val inboxItems: List<dev.sergiomoral.loro.data.InboxItem> = emptyList(),
    /** «Actividad»: what has happened, newest first, and where the next page starts (null: no more). */
    val history: List<dev.sergiomoral.loro.data.ActivityEntry> = emptyList(),
    val historyNext: String? = null,
    val historyFailed: Boolean = false,
    /** Badge of «Te esperan»: what waits besides the knowledge proposals. */
    val inboxCount: Int = 0,
    val diffViewerOpen: Boolean = false,
    val diffLoading: Boolean = false,
    val diffData: DiffResponse? = null,
    /** UX-9: what the conversation's last turn with changes did, for the card under its answer. */
    val turnChanges: DiffResponse? = null,
    val turnChangesConversation: String? = null,
    val diffSelectedPath: String? = null,
    val voiceDestination: String? = null,
    val workspaceToolTab: WorkspaceToolTab = WorkspaceToolTab.Diffs,
    val openCommitReview: Boolean = false,
    val gitDiffScope: String = "combined",
    val diffSource: String = "auto",
    /** REPO-1: the AI session view, its last turn with changes ("last") or the whole conversation ("all"). */
    val sessionScope: String = "all",
    val desktopImportOpen: Boolean = false,
    val desktopImportLoading: Boolean = false,
    val desktopImportingId: String? = null,
    val desktopConversations: List<DesktopConversationItem> = emptyList(),
    val folderBrowserOpen: Boolean = false,
    val folderBrowserLoading: Boolean = false,
    val folderBrowserData: FsBrowseResponse? = null,
    val terminalOutput: List<Pair<String, String>> = emptyList(),
    val terminalRunning: Boolean = false,
    val conversationSearchResults: List<ConversationItem>? = null,
    val gitCommitTitle: String = "",
    val gitCommitDescription: String = "",
    val gitGeneratingCommit: Boolean = false,
    val gitBusy: Boolean = false,
    val gitStatusMessage: String? = null,
    val mentionFiles: List<String> = emptyList(),
    /** CAP-23: the artifacts of the active project ([artifactsWorkdir]) in the «Artifacts» tool. */
    val artifacts: List<dev.sergiomoral.loro.data.ProjectArtifact> = emptyList(),
    val artifactsWorkdir: String = "",
    val artifactsLoading: Boolean = false,
    val artifactsError: String? = null,
    val artifactViewerTitle: String? = null,
    val artifactViewerContent: String? = null,
    val artifactViewerLoading: Boolean = false,
    internal val performance: PerformanceState = PerformanceState(),
    internal val keepAwake: dev.sergiomoral.loro.data.KeepAwakeSetting? = null,
    /** The gallery's file kinds and the backup interval; null with a server that does not have them. */
    internal val serverPrefs: dev.sergiomoral.loro.data.ServerPrefs? = null,
    /** The «Automation» settings; null with a server that does not have them (the tab is hidden). */
    internal val automation: dev.sergiomoral.loro.data.AutomationSetting? = null,
    /** The last compatibility check of the engines; null until read, or with a server without it. */
    internal val engineCanary: dev.sergiomoral.loro.data.CanaryStatus? = null,
    /** Tasks the record keeps for the project on screen; null while unknown or without a project. */
    internal val caseCount: Int? = null,
    val serverLogs: ServerLogsResponse? = null,
    val serverLogsLoading: Boolean = false
)

enum class RelayPhase { ConfirmStop, Loading, Form, Running, Failed }

data class RelaySheetState(
    val phase: RelayPhase,
    val sourceEngine: String,
    val sourceConversationId: String,
    val workdir: String,
    val reason: String? = null,
    val preview: dev.sergiomoral.loro.data.HandoffPreview? = null,
    val targetEngine: String? = null,
    val requestId: String? = null,
    val progress: String = "",
    val streamedText: String = "",
    /** The owner chose «Continue in a copy»: the handover goes in one even if the project is free by then (WEB-FU-01). */
    val inCopy: Boolean = false,
    val error: String? = null,
    /** The orchestrator can be the destination (it has a profile and the source is not itself). */
    val orchestratorAvailable: Boolean = false,
    /** Model catalog per destination engine (loaded on selection). */
    val models: Map<String, List<dev.sergiomoral.loro.data.ModelItem>> = emptyMap(),
    /** What would stop is an orchestration: it can keep working while the handover goes in a copy (C-32). */
    val stopsOrchestration: Boolean = false,
)

/**
 * An engine ran out of quota (C-59). [conversationId] and [workdir] are set when it was a chat other than the one on
 * screen (its relay starts from there); [resetAt] only when the server knew when the quota comes back.
 */
data class QuotaOffer(
    val engine: String,
    val hadEffects: Boolean,
    val conversationId: String? = null,
    val workdir: String? = null,
    val resetAt: String = "",
    val engineName: String = "",
)

/** How to go on when the project is busy (C-32). [queuedId]: the server's queued message «Send now» was for. */
data class CopyOffer(
    val reason: String,
    val canWait: Boolean,
    val refused: QueuedPrompt,
    val kind: CopyOfferKind = CopyOfferKind.Refused,
    val canCopy: Boolean = true,
    val queuedId: String? = null,
)

/** Refused: the message did not go. NeedsWrite: a read-only answer needs to change files. StopsOrchestration:
 * «Send now» would stop an orchestration. */
enum class CopyOfferKind { Refused, NeedsWrite, StopsOrchestration }

enum class KnowledgeTab { Memories, Proposals, Skills, Discover }

data class KnowledgeState(
    val tab: KnowledgeTab = KnowledgeTab.Memories,
    val data: dev.sergiomoral.loro.data.KnowledgeOverview? = null,
    /** The project the last load asked for (null = general), to drop answers about another one. */
    val requestedProject: String? = null,
    val error: String? = null,
    /** Skill whose content is being shown. */
    val skill: dev.sergiomoral.loro.data.SkillInfo? = null,
    /** Opened from «Waiting for you» on the memories that may be outdated: the list starts with that filter. */
    val reviewOnly: Boolean = false,
)

data class MemoryEditorState(
    val title: String,
    val text: String = "",
    val scope: String = "project",
    val category: String = "otro",
    /** Existing memory being edited, or the proposal being reviewed (null = new memory). */
    val id: String? = null,
    val isProposal: Boolean = false,
    /** Project of the edited entry (keeps it when the active folder is a different one). */
    val project: String? = null,
    /** A similar memory found on save: offer to update it instead of creating a duplicate. */
    val similar: dev.sergiomoral.loro.data.MemoryEntry? = null,
    val saving: Boolean = false,
    val error: String? = null,
)

/** Where a message the server did not take because its project was working goes (C-32): last in the queue; for
 * an orchestration still working, first: the server sends it when that turn ends (C-105). */
fun queueWithRefused(queued: List<QueuedPrompt>, refused: QueuedPrompt): List<QueuedPrompt> =
    if (refused.engine == ORCHESTRATOR) listOf(refused) + queued else queued + refused

/** «Send now» on a message for the orchestration on screen while it works would stop it halfway: ask first (C-32). */
fun sendNowStopsOrchestration(item: QueuedPrompt, isStreaming: Boolean): Boolean =
    item.engine == ORCHESTRATOR && isStreaming

/** Whether the next queued prompt of the orchestrator may be sent now. A paused queue (after Stop or an error) waits. */
fun canFlushQueuedPrompt(
    paused: Boolean,
    isStreaming: Boolean,
    isSwitchingEngine: Boolean,
    isSpeaking: Boolean,
    isConnected: Boolean,
    chosenFirst: Boolean = false,
): Boolean = !chosenFirst && !paused && !isStreaming && !isSwitchingEngine && !isSpeaking && isConnected

data class ToolbarAudioState(
    val isActive: Boolean,
    val isBusy: Boolean,
    val shouldSilenceOnTap: Boolean
)

fun resolveToolbarAudioState(
    autoReadTts: Boolean,
    autoSpeakOnVoice: Boolean,
    isVoiceTurnActive: Boolean,
    isStreaming: Boolean,
    isSpeaking: Boolean
): ToolbarAudioState {
    val willAutoSpeakTurn = isVoiceTurnActive && autoSpeakOnVoice
    val isActive = autoReadTts || willAutoSpeakTurn || isSpeaking
    val isBusy = isSpeaking || (isStreaming && (autoReadTts || willAutoSpeakTurn))
    val shouldSilenceOnTap = isSpeaking || willAutoSpeakTurn
    return ToolbarAudioState(
        isActive = isActive,
        isBusy = isBusy,
        shouldSilenceOnTap = shouldSilenceOnTap
    )
}

data class OrchestratorUiState(
    val settings: OrchestratorSettings? = null,
    val modelCatalog: Map<String, List<ModelItem>> = emptyMap(),
    val history: List<OrchestrationItem> = emptyList(),
    val currentId: String? = null,
    val title: String = tr("New conversation"),
    val messages: List<OrchestrationMessage> = emptyList(),
    val activity: List<String> = emptyList(),
    val running: Boolean = false,
    val loading: Boolean = false,
    val error: String? = null,
    val permission: OrchestrationEvent? = null,
    /** The principal ran out of quota and the profile does not substitute it: offer a relay. */
    val quotaRelayOffer: String? = null,
    /** Aptitude suggestions and per-executor performance (§16). */
    val advice: dev.sergiomoral.loro.data.AptitudeSuggestions = dev.sergiomoral.loro.data.AptitudeSuggestions(),
)

data class SkillEditorState(
    val title: String,
    val name: String,
    val description: String,
    val content: String,
    val scope: String,
    val project: String? = null,
    /** Agent proposal being reviewed (null = the user is converting a memory). */
    val proposalId: String? = null,
    /** Memories gathered into the skill; `keepMemories` leaves them in place once it exists. */
    val memoryIds: List<String> = emptyList(),
    val keepMemories: Boolean = false,
    /** The proposal replaces a skill that already has this name (a copy of the old one is kept). */
    val overwrite: Boolean = false,
    val saving: Boolean = false,
    val error: String? = null,
)

val MEMORY_CATEGORIES = listOf(
    "entorno" to tr("Environment"), "trampa" to tr("Pitfall"), "preferencia" to tr("Preference"),
    "decision" to tr("Decision"), "ubicacion" to tr("Location"), "descartado" to tr("Dead end"), "otro" to tr("Other"),
)

/** Pseudo-engine id of the orchestrator in the chat (it is not a server session engine). */
const val ORCHESTRATOR = "orchestrator"

/** How long Live opened from outside waits for the server before starting anyway. */
internal const val LIVE_CONNECT_WAIT_MS = 8_000L
private const val READ_ONLY_REFRESH_MS = 15_000L

/** What an export may hold in memory at once (the file picker takes bytes). */
private const val MAX_EXPORT_IN_MEMORY = 96L * 1024 * 1024

/** The chosen neural voice, or an English one while the app speaks English with a Spanish voice selected. */
private fun voiceFor(chosen: String): String =
    if (AppLanguage.english && chosen.startsWith("es-")) "en-US-AvaNeural" else chosen

class MainViewModel(application: Application) : AndroidViewModel(application) {

    internal val settingsRepo = SettingsRepository(application)
    internal val api = LoroApiClient()

    /** How many requests the user is waiting for (loading bar). */
    val pendingRequests get() = api.activity.pending
    internal val networkMonitor = NetworkMonitor(application)
    internal val draftsPrefs = application.getSharedPreferences("loro_drafts", android.content.Context.MODE_PRIVATE)
    val voice = VoiceManager(application)
    /** «Waiting for you» reports already read aloud on this device (a post with «Read its report aloud»). */
    internal val heardReports = mutableSetOf<String>()
    /** This phone's own open chat: another device switching chats must not move it. */
    internal val myChatPrefs = application.getSharedPreferences("loro_my_chat", android.content.Context.MODE_PRIVATE)
    internal var resumedMyChat = false
    internal val offlineStore = dev.sergiomoral.loro.data.OfflineChatStore.of(application)

    internal val _uiState = MutableStateFlow(MainUiState())
    val uiState: StateFlow<MainUiState> = _uiState.asStateFlow()

    /** Reconnect back-off, the lost-connection notice and the socket check (REV-075). */
    internal val connection = ConnectionController(
        viewModelScope, _uiState, api, isInForeground = { isInForeground }, reconnect = { reconnectAndLoadContext() },
    )

    /** The diff viewer, the diffs that follow a turn and the @ mention search (REV-075). */
    internal val files = ProjectFilesController(this)

    /** Collective memory and skills, their proposals and editors (REV-075). */
    internal val knowledge = KnowledgeController(this)

    /** The orchestrator's settings, profiles, suggestions and the owner's notices (REV-075). */
    internal val orchestratorConfig = OrchestratorConfigController(this)

    /** The orchestrator in the chat: entering it, its conversations, turns and events (REV-075). */
    internal val orchestrator = OrchestratorController(this)

    /** 67: the confirmation and the owner's choice of «Several versions». */
    internal val orchestrationVersions = OrchestrationVersionsController(this)

    /** ORQ-VISTA: the «Live view» of the open orchestration and the team card (CAP-12). */
    internal val orchestrationLive = OrchestrationLiveController(this)

    /** SUB-1: the «Team» view of the subagents of the conversation on screen. */
    internal val conversationTeam = ConversationTeamController(this)

    /** The recording has ended and the Mac is still turning it into text. */
    val isTranscribing: StateFlow<Boolean> = voice.isTranscribing

    val isListening: StateFlow<Boolean> = voice.isListening
    val isSpeaking: StateFlow<Boolean> = voice.isSpeaking
    val rmsDb: StateFlow<Float> = voice.rmsDb
    val localVoices: StateFlow<List<LocalVoiceOption>> = voice.localVoices

    internal var activeAssistantMsgId: String? = null
    internal var activeRunPollJob: Job? = null
    internal var searchJob: Job? = null
    internal var contextJob: Job? = null
    internal var canaryPoll: Job? = null
    internal var conversationJob: Job? = null
    internal var historyLoad: HistoryLoad? = null
    internal var lastTurnWasVoice: Boolean = false
        private set

    internal fun setLastTurnWasVoice(value: Boolean) {
        lastTurnWasVoice = value
        _uiState.update { st ->
            if (st.isVoiceTurnActive == value) st else st.copy(isVoiceTurnActive = value)
        }
    }
    @Volatile
    internal var lastVoiceProgressAtMs = 0L

    /** C-90: in Live the first spoken sign that it is working comes sooner than the following ones. */
    private var spokeProgressThisTurn = false
    @Volatile
    internal var lastSpokenProgressHint = ""
    @Volatile
    internal var lastSpokenFullPhrase = ""
    internal var lastPromptSent: String? = null
    private val eventsOnMain = android.os.Handler(android.os.Looper.getMainLooper())

    /** Goes up with every message sent: a background history load compares it before painting over the chat. */
    @Volatile internal var sendSerial: Int = 0

    internal var isInForeground: Boolean = true
    /** «Send» was tapped while the dictation was still being recorded or written down: it goes out with the text. */
    internal var sendAfterDictation: Boolean = false
    /** When the app left the screen, and whether it was away long enough for the open orchestration to need reloading. */
    private var leftAtMs: Long = 0L
    private var reloadOrchestrationOnReturn: Boolean = false

    /** The activity stopped only to be recreated (a rotation): the next start is not a return to the app (ADV-13). */
    internal var skipNextForeground: Boolean = false

    /** The app was opened by a share: the welcome tour does not open (set by the activity before the settings are read). */
    internal var launchedForPairing: Boolean = false
    internal var welcomeDecided: Boolean = false

    fun reportExportFailed() {
        _uiState.update { it.copy(bannerMessage = tr("The file could not be saved.")) }
    }
    internal var activeTurnStartMs: Long = 0L
    internal var lastWsEventAtMs: Long = 0L
    internal var streamWatchdogJob: Job? = null
    internal val pendingDisplayBuffer = StringBuilder()
    internal var holdingTextForAudio: Boolean = false

    /** Set when the user pauses Live on purpose, so the end of a turn does not reopen the mic. */
    /** C-85: interruptions in a row that came to nothing: after two the monitor stops for this answer. */
    internal var falseBargeIns = 0

    /** C-86: silences in a row while Live listens. */
    internal var silentRounds = 0
    internal var bargeResumeJob: Job? = null

    internal var livePausedByUser = false
        set(value) {
            field = value
            _uiState.update { it.copy(livePaused = value) }  // the screen shows «Paused» only for this
        }

    /** Live shows plain text: no file markers, markdown links reduced to their label, no backticks. */
    internal fun cleanLiveSnippet(raw: String): String =
        raw.replace(Regex("\\[\\[SEND_FILE:[^\\]]*\\]?\\]?"), "")
            .replace(Regex("\\[([^\\]]+)\\]\\([^)\\s]+\\)"), "$1")
            .replace(Regex("`+|\\*\\*|(?m)^#{1,6}\\s+"), "")
            .trim().takeLast(1200)

    /**
     * The speech queue can empty before the turn ends (its "all spoken" callback then does nothing),
     * which left hands-free Live paused. Called when a turn ends: listen again if nothing else will.
     */
    internal suspend fun resumeLiveListeningIfIdle() {
        delay(700L)
        val st = _uiState.value
        if (!st.isLiveMode || !st.settings.handsFreeLive || st.isStreaming || livePausedByUser) return
        if (!voice.isSpeaking.value && !voice.isListening.value) startLiveListening()
    }

    internal fun releaseHeldText() {
        if (!holdingTextForAudio) return
        holdingTextForAudio = false
        val buffered = pendingDisplayBuffer.toString()
        pendingDisplayBuffer.clear()
        val msgId = activeAssistantMsgId ?: return
        if (buffered.isNotEmpty()) {
            _uiState.update { st ->
                st.copy(
                    messages = st.messages.map {
                        if (it.id == msgId) {
                            it.copy(text = it.text + buffered, statusHint = null)
                        } else it
                    },
                    liveResponseSnippet = cleanLiveSnippet(buffered)
                )
            }
        }
    }

    internal fun activeBaseUrl(s: AppSettings = _uiState.value.settings): String = s.serverUrl

    /** Address of an image a step or the explorer names, for the full-screen viewer. */
    fun serverImageUrl(path: String): String =
        "${activeBaseUrl().trim().trimEnd('/')}/fs/image?path=${Uri.encode(path.trim())}" +
            "&project=${Uri.encode(_uiState.value.activeWorkdir)}"

    /** Bytes of a server attachment for the image viewers (pinned TLS, token in the header). */
    suspend fun fetchAttachment(url: String): ByteArray? {
        val s = _uiState.value.settings
        return api.downloadAttachment(activeBaseUrl(s), s.apiToken, url)
    }

    internal fun isHttpsBlocked(s: AppSettings = _uiState.value.settings): Boolean {
        val url = s.serverUrl.trim()
        if (url.isBlank()) return false
        // Strict mode asks for HTTPS everywhere; otherwise plain HTTP is only allowed towards this device,
        // the local network or Tailscale: over the Internet the token would travel in clear text.
        return (s.requireHttps && !url.startsWith("https://", ignoreCase = true)) ||
            !isCleartextAllowed(url, isVpnActive(getApplication()))
    }

    init {
        watchNewDevices()
        viewModelScope.launch {
            _uiState.map { it.activeEngine to it.activeConversationId }.distinctUntilChanged().collect { (engine, cid) ->
                // The "agent edited files" hint belongs to the chat it appeared in.
                _uiState.update { it.copy(taskHint = null) }
                if (cid != null && engine != ORCHESTRATOR) {
                    myChatPrefs.edit().putString("engine", engine).putString("conversation", cid).apply()
                }
            }
        }
        // A queue left when the app closed comes back paused: it never goes out by itself.
        val queueStore = dev.sergiomoral.loro.data.QueueStore(application)
        val restored = queueStore.load()
        if (restored.isNotEmpty()) {
            _uiState.update { it.copy(queuedPrompts = restored, queuePaused = restored.any { q -> q.engine == ORCHESTRATOR }) }
        }
        viewModelScope.launch {
            _uiState.map { it.queuedPrompts }.distinctUntilChanged().collect { queue ->
                withContext(Dispatchers.IO) { queueStore.save(queue) }
            }
        }
        voice.setOnPlaybackStartedListener {
            releaseHeldText()
        }
        connection.watchDrops()
        watchOfflineCopy()
        viewModelScope.launch {
            networkMonitor.networkRestored.collect {
                dev.sergiomoral.loro.util.LocalDiagnostics.log("Red", "Network / VPN change detected (fg=$isInForeground)")
                val s = _uiState.value.settings
                if (isInForeground && s.apiToken.isNotBlank() && activeBaseUrl(s).isNotBlank() && !isHttpsBlocked(s)) {
                    connection.resetBackoff()
                    connection.cancelReconnect()
                    reconnectAndLoadContext(s)
                }
            }
        }
        viewModelScope.launch {
            var wasSpeaking = false
            voice.isSpeaking.collect { speaking ->
                if (wasSpeaking && !speaking) {
                    tryFlushNextQueuedPrompt()
                }
                wasSpeaking = speaking
            }
        }
        viewModelScope.launch {
            combine(
                _uiState.map { (it.isLiveMode && it.settings.client.voiceInterruptions) to it.isStreaming }.distinctUntilChanged(),
                voice.isSpeaking,
                voice.isListening
            ) { (isLiveMode, isStreaming), isSpeaking, isListening ->
                // In a car or over Bluetooth speakers the microphone would hear the answer and cut it.
                // Also while the answer is still being written: the speech will come out of the same speaker.
                val hearsItself = voice.speakersReachTheMic()
                isLiveMode && (isStreaming || isSpeaking) && !isListening && !hearsItself
            }.distinctUntilChanged().collect { shouldMonitorBargeIn ->
                if (shouldMonitorBargeIn) {
                    voice.startBargeInMonitor {
                        if (_uiState.value.isLiveMode && (_uiState.value.isStreaming || voice.isSpeaking.value)) {
                            interruptByVoice()
                        }
                    }
                } else {
                    voice.stopBargeInMonitor()
                }
            }
        }
        viewModelScope.launch {
            _uiState.map { it.isStreaming }.distinctUntilChanged().collectLatest { streaming ->
                if (!streaming) {
                    resumeLiveListeningIfIdle()
                    return@collectLatest
                }
                lastVoiceProgressAtMs = System.currentTimeMillis()
                lastSpokenProgressHint = ""
                spokeProgressThisTurn = false
                while (_uiState.value.isStreaming) {
                    delay(3000L)
                    val st = _uiState.value
                    if (!st.isStreaming) break
                    val shouldSpeak = st.isLiveMode || st.settings.autoReadTts || (lastTurnWasVoice && st.settings.autoSpeakOnVoice)
                    if (!shouldSpeak || !hears(SpeechKind.Progress) || voice.isSpeaking.value || voice.isListening.value) continue
                    val activeMsg = st.messages.lastOrNull { it.id == activeAssistantMsgId } ?: st.messages.lastOrNull() ?: continue
                    if (activeMsg.permissionRequest != null && activeMsg.permissionRequest.resolved == null) continue
                    if (activeMsg.text.isNotBlank()) continue
                    val now = System.currentTimeMillis()
                    val firstSign = st.isLiveMode && !spokeProgressThisTurn
                    if (now - lastVoiceProgressAtMs < (if (firstSign) 5_000L else 15_000L)) continue
                    // Only the action is spoken ("estoy leyendo"), never the command or the path it works on.
                    // CAP-11: an orchestrator event line says only its action, never the task text after « · ».
                    val rawHint = activeMsg.steps.lastOrNull()?.takeIf { it.kind != "thought" }
                        ?.let { if (it.kind == EVENT_KIND) it.title.substringBefore(" · ") else it.title }.orEmpty().trim()
                    val stepPrefixes = listOf(tr("Now"), tr("Going on:"), tr("One moment,"))
                    val waitPhrases = listOf(
                        tr("Still working on it, give me a moment."),
                        tr("Still processing your request."),
                        tr("One more second, finishing the check."),
                        tr("Still making progress."),
                        tr("Almost there, just the last details."),
                        tr("This is taking a bit longer, still on it."),
                        tr("Still working, I will answer shortly.")
                    )
                    val phrase = if (rawHint.isNotBlank() && rawHint != lastSpokenProgressHint) {
                        val prefix = stepPrefixes.shuffled().firstOrNull { !lastSpokenFullPhrase.startsWith(it) } ?: stepPrefixes.first()
                        "$prefix ${spokenAction(rawHint)}."
                    } else {
                        waitPhrases.filter { it != lastSpokenFullPhrase }.random()
                    }
                    val stNow = _uiState.value
                    if (!stNow.isStreaming) break
                    val stillSpeak = stNow.isLiveMode || stNow.settings.autoReadTts || (lastTurnWasVoice && stNow.settings.autoSpeakOnVoice)
                    if (!stillSpeak) continue
                    lastVoiceProgressAtMs = now
                    spokeProgressThisTurn = true
                    lastSpokenProgressHint = rawHint
                    lastSpokenFullPhrase = phrase
                    voice.speakOneShot(phrase)
                }
            }
        }
        viewModelScope.launch {
            settingsRepo.settingsFlow.collectLatest { settings ->
                voice.updateTtsParams(settings.ttsRate, settings.ttsPitch)
                voice.setTranscriber(
                    if (!settings.client.macDictation) null
                    else { wav -> api.transcribe(activeBaseUrl(settings), settings.apiToken, wav) }
                )
                voice.setSpeechSilenceSeconds(settings.speechSilenceSeconds)
                voice.setLocalVoiceName(settings.localVoiceName)
                voice.setNeuralConfig(
                    enabled = settings.useNeuralVoice,
                    fetcher = { sentence ->
                        val baseUrl = activeBaseUrl(settings)
                        if (settings.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(settings)) {
                            null
                        } else {
                            val ratePct = (((settings.ttsRate - 1.0f) * 100f).toInt()).let {
                                if (it >= 0) "+${it}%" else "${it}%"
                            }
                            val pitchHz = (((settings.ttsPitch - 1.0f) * 50f).toInt()).let {
                                if (it >= 0) "+${it}Hz" else "${it}Hz"
                            }
                            catchingNonCancellation {
                                api.fetchTtsAudioBytes(
                                    baseUrl = baseUrl,
                                    token = settings.apiToken,
                                    text = sentence,
                                    voice = voiceFor(settings.neuralVoiceId),
                                    rate = ratePct,
                                    pitch = pitchHz
                                )
                            }.getOrNull()
                        }
                    }
                )
                val prev = _uiState.value.settings
                AppLanguage.choose(settings.client.language)
                // Chosen here: tell the server, so the web follows too.
                if (settings.client.language != prev.client.language &&
                    sharedLanguageOf(settings.client.language) != settings.client.serverLanguage && settings.apiToken.isNotBlank()
                ) {
                    viewModelScope.launch {
                        val shared = sharedLanguageOf(settings.client.language)
                        catchingNonCancellation { api.setServerLanguage(activeBaseUrl(settings), settings.apiToken, shared) }
                            .onSuccess {
                                settingsRepo.updateDeviceSettings { it.copy(client = it.client.copy(serverLanguage = shared)) }
                            }
                    }
                }
                val tour = firstWelcomeDecision(settings.nodes)
                _uiState.update { it.copy(settings = settings, settingsLoaded = true, welcomeTourOpen = tour ?: it.welcomeTourOpen) }
                api.configureTlsPinning(settings.activeNode.certSha256)
                applyOfflineCopyChanges(prev, settings)
                val credsChanged = settings.activeNodeId != prev.activeNodeId ||
                    settings.serverUrl != prev.serverUrl ||
                    settings.apiToken != prev.apiToken ||
                    settings.requireHttps != prev.requireHttps ||
                    settings.activeNode.certSha256 != prev.activeNode.certSha256 ||
                    settings.client.language != prev.client.language
                if (settings.activeNodeId != prev.activeNodeId) {
                    leaveRunningChat()  // the turn on screen belonged to the other server (ADV-09)
                    _uiState.update {
                        it.copy(
                            relay = null,
                            quotaOffer = null,
                            copyOffer = null,
                            messages = emptyList(),
                            projects = emptyList(),
                            engines = emptyList(),
                            models = emptyList(),
                            conversations = emptyList(),
                            quotas = emptyList(),
                            engineUsage = emptyList(),
                            serverStatus = null,
                            activeConversationId = null
                        )
                    }
                }
                if (settings.apiToken.isNotBlank() && (credsChanged || !_uiState.value.isConnected)) {
                    reconnectAndLoadContext(settings)
                }
            }
        }
    }

    fun setAppForeground(inForeground: Boolean) {
        isInForeground = inForeground
        if (inForeground) {
            val awayMs = _uiState.value.settings.client.awayReloadSeconds * 1000L
            reloadOrchestrationOnReturn = awayMs > 0 && leftAtMs > 0 && System.currentTimeMillis() - leftAtMs >= awayMs
            TaskMonitorService.stop(getApplication())
            NotificationHelper.dismissSeen(getApplication(), _uiState.value.activeConversationId)
            val s = _uiState.value.settings
            if (s.apiToken.isNotBlank() && activeBaseUrl(s).isNotBlank()) {
                if (!_uiState.value.isConnected || _uiState.value.isStreaming) {
                    // A drop while away gets a fresh short grace: nothing shows if this reconnect is quick.
                    if (!_uiState.value.isConnected && _uiState.value.connectionDrop != ConnectionDrop.None) connection.startDropNotice()
                    connection.resetBackoff()
                    reconnectAndLoadContext(s)
                } else if (!isHttpsBlocked(s)) {
                    connection.probeSocket()  // UX-4: a socket that looks open after a sleep may be dead
                    refreshContext()
                }
            }
            val liveNow = _uiState.value
            if (liveNow.isLiveMode && s.handsFreeLive && !liveNow.isStreaming && !voice.isSpeaking.value && !voice.isListening.value) {
                startLiveListening()
            }
        } else {
            leftAtMs = System.currentTimeMillis()
            connection.cancelReconnect()
            // A turn of another chat is watched too, not only the one on screen.
            val elsewhere = _uiState.value.activity.firstOrNull { it.state == "running" }
            if (_uiState.value.isStreaming || elsewhere != null) {
                val s = _uiState.value.settings
                val onScreen = _uiState.value.isStreaming
                TaskMonitorService.start(
                    getApplication(),
                    activeBaseUrl(s),
                    s.apiToken,
                    if (onScreen) _uiState.value.activeConversationId else elsewhere?.conversationId,
                    s.activeNode.certSha256,
                    s.client,
                    if (onScreen) _uiState.value.activeWorkdir.substringAfterLast('/') else "",
                    s.activeNode.id,
                    _uiState.value.messages.lastOrNull { it.isStreaming }?.turnStartedMs ?: 0L,
                )
            }
        }
    }

    /** One attempt to connect at a time: going to another computer ends the one still asking the previous. */
    private var connectJob: Job? = null

    fun reconnectAndLoadContext(settings: AppSettings = _uiState.value.settings) {
        connection.cancelReconnect()
        connectJob?.cancel()
        val targetUrl = activeBaseUrl(settings)
        if (settings.apiToken.isBlank() || targetUrl.isBlank()) {
            _uiState.update {
                it.copy(
                    isConnected = false,
                    connectionError = tr("Set the URL and API token in Settings")
                )
            }
            return
        }
        if (isHttpsBlocked(settings)) {
            _uiState.update {
                it.copy(
                    isConnected = false,
                    connectionError = if (settings.requireHttps) tr("HTTPS is required: use https:// or turn it off in Settings")
                    else tr("HTTP is only accepted on your local network or with an active VPN (Tailscale): elsewhere use https://")
                )
            }
            if (isInForeground && !settings.requireHttps) {
                connection.scheduleReconnect()
            }
            return
        }
        api.evictIdleConnections()
        connectJob = viewModelScope.launch {
            // A read-only device is refused every socket: ask first, instead of failing and retrying forever.
            val scope = catchingNonCancellation { api.fetchStatus(targetUrl, settings.apiToken).deviceScope }.getOrNull()
            // The answer may be late: only the computer that is still the active one is connected.
            val now = _uiState.value.settings
            if (now.activeNode.id != settings.activeNode.id || activeBaseUrl(now) != targetUrl) return@launch
            if (scope == "readonly") enterReadOnly() else openLiveConnection(settings, targetUrl)
        }
    }

    private var readOnlyJob: Job? = null

    /** Looking is allowed: the context loads over HTTP and is refreshed now and then, without a socket. */
    private fun enterReadOnly() {
        _uiState.update { it.copy(readOnlyDevice = true, isConnected = true, connectionError = null) }
        loadContext()
        if (readOnlyJob?.isActive == true) return
        readOnlyJob = viewModelScope.launch {
            while (_uiState.value.readOnlyDevice) {
                delay(READ_ONLY_REFRESH_MS)
                if (isInForeground) loadContext()
            }
        }
    }

    private fun openLiveConnection(settings: AppSettings, targetUrl: String) {
        if (_uiState.value.readOnlyDevice) _uiState.update { it.copy(readOnlyDevice = false) }  // it was promoted
        api.connectWebSocket(
            baseUrl = targetUrl,
            token = settings.apiToken,
            // The socket reads on OkHttp's thread; the screen state belongs to the main one, in the same order (ADV-03).
            onEvent = { ev -> eventsOnMain.post { handleWsEvent(ev) } },
            // The socket reports on OkHttp's thread too: what it changes (the send counter, the outbox, the reading
            // aloud) belongs to the main one, like the events above (AND84-01).
            onConnectionChanged = { connected, err -> eventsOnMain.post { handleConnectionChanged(targetUrl, connected, err) } }
        )
    }

    private fun handleConnectionChanged(targetUrl: String, connected: Boolean, err: String?) {
        dev.sergiomoral.loro.util.LocalDiagnostics.log(
            "WS",
            if (connected) tr("Connected to") + " $targetUrl" else tr("Disconnected") + ": ${err ?: tr("no reason given")}"
        )
        _uiState.update {
            it.copy(isConnected = connected, connectionError = err?.let(::readableError))
        }
        if (connected) {
            connection.resetBackoff()
            connection.cancelReconnect()
            refreshContext()
            resumeAfterReconnect()
            flushOutbox()
            tryFlushNextQueuedPrompt()
        } else {
            showLastChatFromCopy()
            if (isInForeground && err?.contains("401") != true) connection.scheduleReconnect()
        }
    }

    fun refreshContext() {
        if (!_uiState.value.isSwitchingEngine) loadContext()
    }

    internal fun loadContext(restoringEngine: Boolean = false): Job? {
        val s = _uiState.value.settings
        val baseUrl = activeBaseUrl(s)
        if (s.apiToken.isBlank() || baseUrl.isBlank() || isHttpsBlocked(s)) {
            _uiState.update { it.copy(startingUp = false) }
            return null
        }
        contextJob?.cancel()
        return viewModelScope.launch {
            _uiState.update { it.copy(isContextLoading = true) }

            val statusJob = launch {
                catchingNonCancellation { api.getSandboxTurns(baseUrl, s.apiToken) }
                    .onSuccess { enabled -> _uiState.update { it.copy(sandboxTurns = enabled) } }
                catchingNonCancellation { api.getCopyChangesInBranch(baseUrl, s.apiToken) }
                    .onSuccess { inBranch -> _uiState.update { it.copy(copyChangesInBranch = inBranch) } }
                catchingNonCancellation { api.getProjectSharing(baseUrl, s.apiToken) }
                    .onSuccess { sharing -> _uiState.update { it.copy(projectSharing = sharing) } }
                val mine = resumeMyChat(baseUrl, s.apiToken)
                // The turn of the conversation on screen: another client (the web on another engine) may have moved the
                // shared session meanwhile, and then `activeRun` would be that one's and this chat would look finished.
                val asked = mine?.conversationId ?: statusConversation(_uiState.value)
                val askedFolder = _uiState.value.activeWorkdir.takeIf { asked == null && it.isNotBlank() }
                catchingNonCancellation { api.fetchStatus(baseUrl, s.apiToken, asked, workdir = askedFolder, engine = myEngine()) }
                    .onSuccess { status ->
                        if (_uiState.value.readOnlyDevice && status.deviceScope != "readonly") {
                            reconnectAndLoadContext()  // the owner gave this device full access: open the socket now
                            return@onSuccess
                        }
                        if (followSharedLanguage(_uiState.value.settings.client, status.language) != _uiState.value.settings.client) {
                            settingsRepo.updateDeviceSettings { it.copy(client = followSharedLanguage(it.client, status.language)) }
                        }
                        if (orchestrator.orchestratorRemembered()) {
                            // The orchestrator keeps its own conversation; the server session belongs to direct engines.
                            val cid = _uiState.value.activeConversationId.takeIf { _uiState.value.activeEngine == ORCHESTRATOR }
                                ?: orchestrator.lastOrchestration()
                            _uiState.update {
                                it.copy(serverStatus = status, inboxCount = status.inboxCount, activeEngine = ORCHESTRATOR, activeConversationId = cid,
                                    safeMode = status.session.safeMode, connectionError = null,
                                    activeWorkdir = workdirFromSession(it.activeEngine, it.activeWorkdir, status.session.workdir))
                            }
                            orchestrator.loadOrchestratorProfile()
                            // C-81: also with messages on screen, a running turn nothing follows is re-attached.
                            if (cid != null) {
                                val away = reloadOrchestrationOnReturn
                                reloadOrchestrationOnReturn = false
                                orchestrator.reattacher.resumeOnReconnect(cid, afterAbsence = away)
                            }
                            return@onSuccess
                        }
                        // Another client (the web on another engine) may have moved the shared session after this device
                        // claimed it: then the session's engine and conversation are not this device's, and adopting them
                        // switched the chat on screen to another engine's conversation.
                        val session = sessionForThisDevice(status.session, mine)
                        _uiState.update {
                            val changedEngine = session.engine != it.activeEngine
                            val cid = if (changedEngine) session.conversationId
                            else session.conversationId ?: it.activeConversationId
                            val changedChat = cid != it.activeConversationId
                            it.copy(
                                serverStatus = status,
                                inboxCount = status.inboxCount,
                                // CAL-05: an older server works, but the app says what it cannot do.
                                bannerMessage = it.bannerMessage ?: if (it.serverStatus == null) ServerFeatures.notice(status.features) else null,
                                activeWorkdir = session.workdir.ifBlank { it.activeWorkdir },
                                activeModel = session.model.ifBlank { it.activeModel },
                                activeMode = session.mode.ifBlank { it.activeMode.ifBlank { "auto" } },
                                activeEffort = session.effort.ifBlank { it.activeEffort.ifBlank { "medium" } },
                                activeEngine = session.engine.ifBlank { it.activeEngine },
                                safeMode = status.session.safeMode,
                                activeConversationId = cid,
                                messages = if (changedChat) emptyList() else it.messages,
                                inputText = if (changedChat) loadDraft(cid) else it.inputText,
                                connectionError = null
                            )
                        }
                        resumePendingRelay()
                        val run = status.activeRun
                        val currentCid = _uiState.value.activeConversationId
                        _uiState.update { it.copy(backgroundRun = runElsewhere(status, currentCid, it.backgroundRun)) }
                        // A new chat only takes over a turn that has no conversation yet; one with an id belongs elsewhere.
                        // Without a conversation, `/status` was asked about this chat's folder: its run is this new chat's.
                        val folderAnswered = askedFolder != null && "status_by_folder" in status.features
                        if (run != null && runIsThisChats(run, currentCid, askedByFolder = folderAnswered, unnamedIsMine = currentCid == null && status.busy, engine = myEngine())) {
                            // Opened while the agent works (app restarted or updated): bring the history first,
                            // otherwise the chat shows only the running turn.
                            if (currentCid != null && _uiState.value.needsHistory() && !restoringEngine) {
                                loadHistoryOnce(currentCid).join()
                                _uiState.update { st ->
                                    val keep = messagesBeforeRunningTurn(
                                        st.messages.map { m -> m.text.takeIf { m.role == MessageRole.USER } }, run.prompt
                                    )
                                    st.copy(messages = st.messages.take(keep))
                                }
                            }
                            attachToActiveRun(run)
                        } else if (currentCid != null && _uiState.value.isStreaming && (run == null || !run.running)) {
                            _uiState.update { it.copy(isStreaming = false) }
                            activeAssistantMsgId = null
                            syncActiveConversationIfNeeded(currentCid)
                        } else if (currentCid != null && _uiState.value.needsHistory() && !restoringEngine) {
                            loadHistoryOnce(currentCid)
                        } else if (currentCid != null && !restoringEngine) {
                            syncActiveConversationIfNeeded(currentCid)
                        }
                    }
                    .onFailure { err ->
                        if (err is kotlinx.coroutines.CancellationException) throw err
                        if (isInForeground) {
                            _uiState.update {
                                it.copy(
                                    isConnected = false,
                                    connectionError = readableError(err.localizedMessage ?: tr("Connection error"))
                                )
                            }
                            connection.scheduleReconnect()
                        }
                    }
            }
            val projectsJob = launch {
                catchingNonCancellation { api.fetchProjects(baseUrl, s.apiToken) }
                    .onSuccess { projects ->
                        _uiState.update {
                            it.copy(
                                projects = projects.projects,
                                // C-79: the direct session's folder never replaces the open orchestration's.
                                activeWorkdir = workdirFromSession(it.activeEngine, it.activeWorkdir, projects.activeWorkdir)
                            )
                        }
                    }
            }
            val modelsJob = launch {
                catchingNonCancellation { api.fetchModels(baseUrl, s.apiToken, engine = myEngine()) }
                    .onSuccess { models ->
                        _uiState.update {
                            it.copy(
                                models = models.models,
                                activeModel = ModelNames.pinned(models.models, models.activeModel.ifBlank { it.activeModel })
                            )
                        }
                    }
            }
            val convsJob = launch { refreshConversationList() }
            val enginesJob = launch {
                catchingNonCancellation { api.fetchEngines(baseUrl, s.apiToken) }
                    .onSuccess { engines ->
                        EngineNames.learn(engines.engines)
                        _uiState.update {
                            it.copy(
                                engines = engines.engines
                            )
                        }
                    }
            }
            launch {
                // The number that counts depends on the model: without it the server counts the engine's default
                // (Gemini in Antigravity) and the chip showed Gemini's 1 % while using Sonnet.
                statusJob.join()
                catchingNonCancellation { api.fetchUsage(baseUrl, s.apiToken, myEngine(), _uiState.value.activeModel) }
                    .onSuccess { usage ->
                        _uiState.update { it.copy(quotas = usage.quotas, quotaUsage = usage) }
                    }
            }

            launch {  // not awaited on purpose: usage is informative
                catchingNonCancellation { api.fetchAllUsage(baseUrl, s.apiToken) }
                    .onSuccess { usage -> _uiState.update { it.copy(engineUsage = usage.engines) } }
            }

            // Quotas are informative: never let a slow usage call keep chats and engines "loading".
            listOf(statusJob, projectsJob, modelsJob, convsJob, enginesJob).forEach { it.join() }
            _uiState.update { it.copy(isContextLoading = false, startingUp = false) }
        }.also { contextJob = it }
    }

    fun updateSettings(newSettings: AppSettings) {
        viewModelScope.launch {
            try {
                settingsRepo.updateSettings(newSettings)
            } catch (e: IllegalStateException) {
                _uiState.update { it.copy(bannerMessage = e.message) }
            }
        }
    }

    fun updateDeviceSettings(change: (AppSettings) -> AppSettings) {
        viewModelScope.launch { settingsRepo.updateDeviceSettings(change) }
    }

    fun toggleFavoriteModel(modelId: String) {
        val state = _uiState.value
        updateDeviceSettings {
            it.copy(client = it.client.withNode(state.settings.activeNodeId) { node ->
                node.withEngine(state.activeEngine) { engine ->
                    val favorites = engine.favorites
                    engine.copy(favorites = if (modelId in favorites) favorites - modelId else favorites + modelId)
                }
            })
        }
    }

    fun selectNode(nodeId: String) {
        if (_uiState.value.isSwitchingEngine) return
        if (nodeId == _uiState.value.settings.activeNodeId) return
        voice.stopSpeaking()
        viewModelScope.launch {
            settingsRepo.setActiveNode(nodeId)
        }
    }

    fun upsertNode(node: ServerNode, makeActive: Boolean = true) {
        if (node.apiToken.startsWith("pair:")) {
            val blocked = blockedUrlReason(node.primaryUrl, _uiState.value.settings.requireHttps, isVpnActive(getApplication()))
            if (blocked != null) {
                _uiState.update { it.copy(bannerMessage = blocked) }
                android.widget.Toast.makeText(getApplication(), blocked, android.widget.Toast.LENGTH_LONG).show()
                return
            }
            val code = node.apiToken.removePrefix("pair:").trim()
            val devName = android.os.Build.MODEL?.takeIf { it.isNotBlank() } ?: "Android"
            viewModelScope.launch {
                val res = catchingNonCancellation { api.pairWithCode(node.primaryUrl, code, devName, node.certSha256) }
                val exchanged = res.getOrNull()
                if (!exchanged.isNullOrBlank()) {
                    saveUpsertedNode(node.copy(apiToken = exchanged), makeActive)
                } else {
                    val errText = res.exceptionOrNull()?.localizedMessage ?: tr("Invalid or expired pairing code")
                    _uiState.update { it.copy(bannerMessage = errText) }
                    android.widget.Toast.makeText(getApplication(), errText, android.widget.Toast.LENGTH_LONG).show()
                }
            }
            return
        }
        saveUpsertedNode(node, makeActive)
    }

    internal fun saveUpsertedNode(node: ServerNode, makeActive: Boolean) {
        val cur = _uiState.value.settings
        val exists = cur.nodes.any { it.id == node.id }
        val updatedList = if (exists) {
            cur.nodes.map { if (it.id == node.id) node else it }
        } else {
            cur.nodes + node
        }
        val nextActive = if (makeActive) node.id else cur.activeNodeId
        updateSettings(cur.copy(nodes = updatedList, activeNodeId = nextActive))
    }

    fun deleteNode(nodeId: String) {
        val cur = _uiState.value.settings
        if (cur.nodes.size <= 1) return
        val updatedList = cur.nodes.filterNot { it.id == nodeId }
        val nextActive = if (cur.activeNodeId == nodeId) updatedList.first().id else cur.activeNodeId
        updateSettings(cur.copy(nodes = updatedList, activeNodeId = nextActive))
    }

    fun toggleAutoReadTts() {
        val next = !_uiState.value.settings.autoReadTts
        if (!next) {
            silenceActiveSpeech(clearVoiceTurn = true)
        }
        viewModelScope.launch {
            settingsRepo.setAutoReadTts(next)
        }
    }

    fun onAudioToolbarClick() {
        val st = _uiState.value
        val audioState = resolveToolbarAudioState(
            autoReadTts = st.settings.autoReadTts,
            autoSpeakOnVoice = st.settings.autoSpeakOnVoice,
            isVoiceTurnActive = lastTurnWasVoice,
            isStreaming = st.isStreaming,
            isSpeaking = voice.isSpeaking.value
        )
        if (audioState.shouldSilenceOnTap) {
            silenceActiveSpeech(clearVoiceTurn = true)
            if (st.settings.autoReadTts) {
                viewModelScope.launch { settingsRepo.setAutoReadTts(false) }
            }
            tryFlushNextQueuedPrompt()
            return
        }
        toggleAutoReadTts()
    }

    internal fun silenceActiveSpeech(clearVoiceTurn: Boolean) {
        voice.stopSpeaking()
        voice.resetStreamBuffer()
        releaseHeldText()
        if (clearVoiceTurn) {
            setLastTurnWasVoice(false)
        }
    }

    fun setThemeMode(mode: String) {
        viewModelScope.launch {
            settingsRepo.setThemeMode(mode)
        }
    }

    fun toggleLightDarkTheme() {
        val current = _uiState.value.settings.themeMode
        val next = if (current == "light") "dark" else "light"
        setThemeMode(next)
    }

    fun stopSpeakingNow() {
        voice.stopSpeaking()
    }

    fun speakMessage(text: String) {
        voice.speakOneShot(text)
    }

    fun testVoiceSample(
        useNeural: Boolean,
        neuralId: String,
        localName: String,
        rate: Float,
        pitch: Float
    ) {
        val s = _uiState.value.settings
        voice.updateTtsParams(rate, pitch)
        voice.setLocalVoiceName(localName)
        voice.setNeuralConfig(
            enabled = useNeural,
            fetcher = { sentence ->
                val baseUrl = activeBaseUrl(s)
                if (s.apiToken.isBlank() || baseUrl.isBlank()) null
                else {
                    val ratePct = (((rate - 1.0f) * 100f).toInt()).let { if (it >= 0) "+${it}%" else "${it}%" }
                    val pitchHz = (((pitch - 1.0f) * 50f).toInt()).let { if (it >= 0) "+${it}Hz" else "${it}Hz" }
                    catchingNonCancellation {
                        api.fetchTtsAudioBytes(baseUrl, s.apiToken, sentence, voiceFor(neuralId), ratePct, pitchHz)
                    }.getOrNull()
                }
            }
        )
        voice.speakOneShot(tr("Hello, this is a voice test in Loro."))
    }

    internal fun cachedDownloadFile(file: DownloadableFile): java.io.File {
        val dir = java.io.File(getApplication<Application>().cacheDir, "downloads").apply { mkdirs() }
        val safeName = file.name.replace(Regex("[^A-Za-z0-9._-]"), "_").ifBlank { "file" }
        val safeId = file.id.replace(Regex("[^A-Za-z0-9._-]"), "_").take(24)
        return java.io.File(dir, "${safeId}_$safeName")
    }

    fun downloadFileForExport(file: DownloadableFile, onDownloaded: (name: String, bytes: ByteArray) -> Unit) {
        val s = _uiState.value.settings
        viewModelScope.launch {
            try {
                _uiState.update { it.copy(bannerMessage = "Downloading ${file.name}…") }
                val saved = api.downloadFileToDisk(activeBaseUrl(s), s.apiToken, file.id, cachedDownloadFile(file))
                if (saved.length() > MAX_EXPORT_IN_MEMORY) throw java.io.IOException(tr("The file is too large to export from here."))
                val bytes = saved.readBytes()
                onDownloaded(file.name, bytes)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e  // AND84-04: cancelling a job is not an error to show
            } catch (e: Exception) {
                _uiState.update { it.copy(bannerMessage = tr("Download failed: ${e.localizedMessage}")) }
            } catch (_: OutOfMemoryError) {
                _uiState.update { it.copy(bannerMessage = tr("The file is too large to export from here.")) }
            }
        }
    }

    fun openOrExecuteFile(file: DownloadableFile, onReadyToOpen: (java.io.File) -> Unit) {
        val cached = cachedDownloadFile(file)
        if (cached.isFile && cached.length() > 0L) {
            onReadyToOpen(cached)
            return
        }
        val s = _uiState.value.settings
        viewModelScope.launch {
            try {
                _uiState.update { it.copy(bannerMessage = "Downloading ${file.name}…") }
                api.downloadFileToDisk(activeBaseUrl(s), s.apiToken, file.id, cached)
                _uiState.update { it.copy(bannerMessage = null) }
                onReadyToOpen(cached)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e  // AND84-04: cancelling a job is not an error to show
            } catch (e: Exception) {
                _uiState.update { it.copy(bannerMessage = tr("Could not open: ${e.localizedMessage}")) }
            }
        }
    }

    /** The engine this device is looking at, for the requests that would otherwise follow the server's shared session. */
    internal fun myEngine(): String? = _uiState.value.run {
        activeEngine.takeIf { serverStatus != null && it.isNotBlank() && it != ORCHESTRATOR }
    }

    /**
     * The server keeps one session (engine, model, conversation) for every device. Another device choosing something
     * else moves it, and this one must not follow: it puts back what it has open before reading the session.
     * The first time it takes what the phone remembered from the last run (the chat this phone had open).
     */
    /** Puts the shared session back on this device's chat; returns that chat, or null when the device has none to claim. */
    internal suspend fun resumeMyChat(baseUrl: String, token: String): MyChat? {
        val engine: String
        val cid: String?
        if (!resumedMyChat) {
            resumedMyChat = true
            engine = myChatPrefs.getString("engine", null) ?: return null
            cid = myChatPrefs.getString("conversation", null) ?: return null
        } else {
            val st = _uiState.value
            if (st.isSwitchingEngine || st.serverStatus == null || st.activeEngine == ORCHESTRATOR || st.activeEngine.isBlank()) return null
            engine = st.activeEngine
            cid = st.activeConversationId
        }
        if (orchestrator.orchestratorRemembered()) return null
        var claimed = true
        catchingNonCancellation {
            val now = api.fetchStatus(baseUrl, token).session
            if (now.engine != engine || (cid != null && now.conversationId != cid)) {
                // A conversation that no longer exists is rejected (404) and the server's own session stays.
                claimed = catchingNonCancellation {
                    api.updateSession(baseUrl, token, engine = engine, conversationId = cid, includeConversationId = cid != null)
                }.isSuccess
            }
        }
        return if (claimed) MyChat(engine, cid) else null
    }

    internal fun draftKey(cid: String?): String = "draft_${cid ?: "__new__"}"

    internal fun saveDraft(cid: String?, text: String) {
        if (text.isBlank()) {
            draftsPrefs.edit().remove(draftKey(cid)).apply()
        } else {
            draftsPrefs.edit().putString(draftKey(cid), text).apply()
        }
    }

    /**
     * Text another app shared while the app was starting. The server's state arrives afterwards and puts back each
     * conversation's draft over the box: without this the shared text was lost (FAB84-08). It stays until the user
     * types or sends.
     */
    internal var pendingSharedText: String? = null

    internal fun loadDraft(cid: String?): String {
        val draft = draftsPrefs.getString(draftKey(cid), "") ?: ""
        val shared = pendingSharedText ?: return draft
        return if (draft.isBlank()) shared else if (draft.contains(shared)) draft else "$draft\n$shared"
    }

    fun onInputTextChange(text: String) {
        pendingSharedText = null  // from now on the box is what the user has
        saveDraft(_uiState.value.activeConversationId, text)
        _uiState.update { it.copy(inputText = text) }
    }

    fun workspace(): LoroApiClient.Workspace {
        val state = _uiState.value
        return api.Workspace(activeBaseUrl(state.settings), state.settings.apiToken, state.activeWorkdir)
    }

    /** A new conversation that gets what was said up to this message as a file. */
    fun branchFrom(messageId: String) {
        val state = _uiState.value
        val upTo = state.messages.indexOfFirst { it.id == messageId }
        if (upTo < 0) return
        val history = state.messages.take(upTo + 1).filter { it.text.isNotBlank() }
            .map { (if (it.role == MessageRole.USER) "user" else "assistant") to it.text }
        val s = state.settings
        viewModelScope.launch {
            catchingNonCancellation { api.branchContext(activeBaseUrl(s), s.apiToken, history) }
                .onSuccess { file ->
                    startNewSession()
                    attachWorkspaceFile(file)
                }
                .onFailure { e -> _uiState.update { it.copy(bannerMessage = e.localizedMessage) } }
        }
    }

    fun attachWorkspaceFile(file: dev.sergiomoral.loro.data.UploadedImage) {
        _uiState.update { state ->
            state.copy(pendingAttachments = state.pendingAttachments + PendingAttachment(
                Uri.EMPTY, file.filename, serverId = file.id
            ))
        }
    }

    /** Pictures from the gallery or the camera go through the review screen before they are attached. */
    fun reviewImages(images: List<Pair<Uri, String>>) {
        if (images.isEmpty()) return
        if (!_uiState.value.settings.client.reviewImages) {
            attachReviewed(images.map { (uri, name) -> PendingAttachment(uri, name, true) })
            return
        }
        _uiState.update { state ->
            state.copy(imagesToReview = state.imagesToReview + images.map { (uri, name) -> PendingAttachment(uri, name, true) })
        }
    }

    fun attachReviewed(images: List<PendingAttachment>) {
        _uiState.update { it.copy(pendingAttachments = it.pendingAttachments + images, imagesToReview = emptyList()) }
    }

    fun discardReview() {
        _uiState.update { it.copy(imagesToReview = emptyList()) }
    }

    fun addAttachment(uri: Uri, filename: String) {
        val app = getApplication<Application>()
        val mime = runCatching { app.contentResolver.getType(uri) }.getOrNull()
        val ext = filename.substringAfterLast('.', "").lowercase()
        val isImg = (mime?.startsWith("image/") == true) || ext in setOf("jpg", "jpeg", "png", "webp", "gif", "heic")
        _uiState.update {
            it.copy(pendingAttachments = it.pendingAttachments + PendingAttachment(uri, filename, isImg))
        }
    }

    /** The edited picture takes the place of the original in the draft. */
    fun replaceAttachment(original: Uri, edited: Uri) {
        _uiState.update { state ->
            state.copy(pendingAttachments = state.pendingAttachments.map {
                if (it.localUri == original) {
                    PendingAttachment(edited, it.filename.substringBeforeLast('.') + ".png", true)
                } else it
            })
        }
    }

    fun removeAttachment(uri: Uri) {
        _uiState.update {
            it.copy(pendingAttachments = it.pendingAttachments.filterNot { att -> att.localUri == uri })
        }
    }

    fun clearBanner() {
        _uiState.update { it.copy(bannerMessage = null) }
    }

    fun sendQuickPrompt(prompt: String) {
        setLastTurnWasVoice(false)
        sendPrompt(prompt)
    }

    fun sendCurrentMessage() {
        if (_uiState.value.isSwitchingEngine) return
        // The attachments (or what was typed) must not go out alone while the voice is still turning into text.
        if (_uiState.value.isDictating || voice.isListening.value || voice.isTranscribing.value) {
            sendAfterDictation = true
            if (_uiState.value.isDictating || voice.isListening.value) toggleDictation()  // stop recording: the text comes next
            _uiState.update { it.copy(bannerMessage = tr("It will be sent when the dictation is written")) }
            return
        }
        val text = _uiState.value.inputText.trim()
        if (text.isEmpty() && _uiState.value.pendingAttachments.isEmpty()) return
        // CAP-10: an answer written in the user's own words goes next to the question it answers.
        val reply = activeReplyTo(_uiState.value.replyTo, _uiState.value.messages)
        val prompt = if (reply != null && text.isNotEmpty() && !reply.plan) {
            questionReplyText(reply.question, text)
        } else {
            text.ifEmpty { tr("Analyse the attached files.") }
        }
        val quote = _uiState.value.quote
        val full = if (quote.isNullOrBlank()) prompt else quotedPrompt(quote, prompt)
        saveDraft(_uiState.value.activeConversationId, "")
        pendingSharedText = null
        _uiState.update { it.copy(inputText = "", replyTo = null, quote = null) }
        sendPrompt(full)
    }

    fun quoteMessage(text: String) {
        _uiState.update { it.copy(quote = text.trim().take(QUOTE_MAX_CHARS)) }
    }

    fun clearQuote() {
        _uiState.update { it.copy(quote = null) }
    }

    /** CAP-10: «Write your answer» on a question card: the composer answers that question. */
    fun replyToQuestion(messageId: String, question: String) {
        _uiState.update { it.copy(replyTo = QuestionReply(messageId, question)) }
    }

    fun clearReplyTo() {
        _uiState.update { it.copy(replyTo = null) }
    }

    fun editAndResendMessage(messageId: String, newText: String) {
        val clean = newText.trim()
        if (clean.isEmpty()) return
        _uiState.update { st ->
            val idx = st.messages.indexOfFirst { it.id == messageId }
            if (idx >= 0) st.copy(messages = st.messages.take(idx)) else st
        }
        setLastTurnWasVoice(false)
        sendPrompt(clean)
    }

    fun buildExportMarkdown(): String {
        val sb = StringBuilder(tr("# Loro conversation\n\n"))
        for (m in _uiState.value.messages) {
            val header = if (m.role == MessageRole.USER) "## ${tr("User")}" else "## ${tr("Assistant")}"
            sb.append(header).append("\n\n").append(m.text.trim()).append("\n\n---\n\n")
        }
        return sb.toString()
    }

    fun toggleSafeMode() {
        val s = _uiState.value.settings
        val next = !_uiState.value.safeMode
        _uiState.update { it.copy(safeMode = next) }
        viewModelScope.launch {
            catchingNonCancellation {
                val res = api.updateSession(activeBaseUrl(s), s.apiToken, safeMode = next, engine = myEngine())
                _uiState.update {
                    it.copy(
                        safeMode = res.session.safeMode,
                        bannerMessage = if (res.session.safeMode) tr("Safe mode on") else tr("Safe mode off")
                    )
                }
            }.onFailure { e ->
                _uiState.update { it.copy(safeMode = !next, bannerMessage = "Error: ${e.localizedMessage}") }
            }
        }
    }

    /** General entries plus the active project's; the project's win on the same word (IDEA-01). */
    internal fun dictionaryFor(state: MainUiState): Map<String, String> =
        state.settings.client.voiceDictionary + state.settings.client.voiceDictionaryByProject[state.activeWorkdir].orEmpty()

    /** Runs [action] at once, or after the fingerprint when the owner asked for it (S3). */
    internal fun confirmed(reason: String, action: () -> Unit) {
        if (_uiState.value.settings.client.confirmRisky) StepUp.ask(reason, action) else action()
    }

    /** [onSettled] runs only once the Mac has taken the answer (not when the fingerprint is cancelled or the send fails). */
    fun respondPermission(
        messageId: String, requestId: String, approved: Boolean, explanation: String = "", onSettled: () -> Unit = {},
    ) {
        if (approved) {
            confirmed(tr("Allow what the agent asks")) { applyPermission(messageId, requestId, true, onSettled = onSettled) }
        } else {
            applyPermission(messageId, requestId, false, explanation, onSettled)
        }
    }

    /**
     * 72: answers what an executor working in the background asks (the card under the principal's answer). The card
     * goes once the Mac confirms the answer or says nobody waits for it. [sending] runs when the answer leaves
     * (after the confirmation, if one is asked) and [done] when it is settled either way.
     */
    fun answerExecutorPermission(requestId: String, approved: Boolean, sending: () -> Unit, done: () -> Unit) {
        val send = {
            val s = _uiState.value.settings
            sending()
            viewModelScope.launch {
                val failure = catchingNonCancellation {
                    api.postPermissionDecision(activeBaseUrl(s), s.apiToken, requestId, approved)
                }.exceptionOrNull()
                if (failure == null || failure is IllegalStateException) {
                    _uiState.update { st ->
                        st.copy(orchestratorTeam = st.orchestratorTeam.map {
                            if (it.permission?.requestId == requestId) it.copy(permission = null, waiting = false) else it
                        })
                    }
                }
                when {
                    failure is IllegalStateException ->
                        _uiState.update { it.copy(bannerMessage = tr("This permission is no longer pending.")) }
                    failure != null -> _uiState.update { it.copy(bannerMessage = tr("It didn't reach the Mac. Try again.")) }
                }
                done()
            }
            Unit
        }
        if (approved) confirmed(tr("Allow what the agent asks")) { send() } else send()
    }

    /** Changes the permission request of [requestId] (wherever it is) and nothing else. */
    internal fun updatePermission(requestId: String, change: (PermissionRequestInfo) -> PermissionRequestInfo?) {
        _uiState.update { st ->
            st.copy(
                messages = st.messages.map { m ->
                    val pr = m.permissionRequest
                    if (pr != null && pr.requestId == requestId) m.copy(permissionRequest = change(pr)) else m
                }
            )
        }
    }

    /**
     * The decision only counts as given once the Mac says it reached the agent. Until then the buttons wait; if it
     * does not arrive they come back with the reason, instead of a card that looks answered while the agent waits.
     */
    internal fun applyPermission(
        messageId: String, requestId: String, approved: Boolean, explanation: String = "", onSettled: () -> Unit = {},
    ) {
        val pending = _uiState.value.messages.firstOrNull { it.id == messageId }?.permissionRequest
        if (pending == null || pending.sending || pending.resolved != null) return
        updatePermission(requestId) { it.copy(sending = true) }
        val s = _uiState.value.settings
        viewModelScope.launch {
            val result = catchingNonCancellation { api.postPermissionDecision(activeBaseUrl(s), s.apiToken, requestId, approved, explanation) }
            val failure = result.exceptionOrNull()
            when {
                failure == null -> {
                    updatePermission(requestId) { it.copy(resolved = approved, sending = false) }
                    onSettled()
                }
                failure is IllegalStateException -> {  // nobody is waiting for it any more (answered or withdrawn)
                    _uiState.update { st -> st.copy(messages = st.messages.map { PermissionQueue.withdrawn(it, requestId) }) }
                    _uiState.update { it.copy(bannerMessage = tr("This permission is no longer pending.")) }
                }
                else -> {
                    updatePermission(requestId) { it.copy(sending = false) }
                    _uiState.update { it.copy(bannerMessage = tr("It didn't reach the Mac. Try again.")) }
                }
            }
        }
    }

    fun regenerateLastResponse() {
        val prompt = lastPromptSent ?: _uiState.value.messages
            .lastOrNull { it.role == MessageRole.USER }?.text ?: return
        setLastTurnWasVoice(false)
        sendPrompt(prompt, attachmentsOverride = attachmentsOfLast(prompt))
    }

    /** The files of the last message: «Try again» and «Regenerate» send them with it (B1). */
    internal var lastAttachmentsSent: List<PendingAttachment> = emptyList()

    internal fun attachmentsOfLast(prompt: String): List<PendingAttachment>? =
        lastAttachmentsSent.takeIf { it.isNotEmpty() && prompt == lastPromptSent }

    internal fun hears(kind: SpeechKind): Boolean = _uiState.value.settings.client.speechDetail.speaks(kind)

    internal var liveSendJob: Job? = null

    /** Live sends what it heard after a short wait, so a wrong transcription can be stopped. */
    internal fun sendFromLive(text: String) {
        val seconds = _uiState.value.settings.client.sendCountdownSeconds
        // Voice commands only move around the app: they need no second thoughts.
        if (seconds <= 0 || parseVoiceCommand(text) != null) {
            dev.sergiomoral.loro.voice.VoiceTimeline.mark("sent")
            sendPrompt(text)
            return
        }
        cancelLiveSend()
        liveSendJob = viewModelScope.launch {
            for (left in seconds downTo 1) {
                _uiState.update { it.copy(liveSendSeconds = left) }
                delay(1_000L)
            }
            _uiState.update { it.copy(liveSendSeconds = 0) }
            if (uiState.value.settings.liveSendTone) voice.playSendTone()
            dev.sergiomoral.loro.voice.VoiceTimeline.mark("sent")
            sendPrompt(text)
        }
    }

    internal fun cancelLiveSend() {
        liveSendJob?.cancel()
        liveSendJob = null
        _uiState.update { it.copy(liveSendSeconds = 0) }
    }

    /** "Cancel" on the countdown: nothing is sent and Live stays quiet until the user speaks again. */
    /** The pause that ends a sentence, changed from the Live screen itself. */
    fun setPauseSeconds(seconds: Float) {
        viewModelScope.launch { settingsRepo.updateDeviceSettings { it.copy(speechSilenceSeconds = seconds.coerceIn(1.0f, 8.0f)) } }
    }

    fun setLiveSendTone(on: Boolean) {
        viewModelScope.launch { settingsRepo.updateDeviceSettings { it.copy(liveSendTone = on) } }
    }

    fun discardLiveSend() {
        cancelLiveSend()
        livePausedByUser = true
        voice.holdConversationAudio(false)
        _uiState.update { it.copy(liveTranscript = "") }
    }

    /** "Edit" on the countdown: leave Live with the text in the message box. */
    fun editLiveSend() {
        val heard = _uiState.value.liveTranscript
        cancelLiveSend()
        closeLiveMode()
        onInputTextChange(heard)
    }

    internal fun shouldSpeakActiveTurn(): Boolean {
        val s = _uiState.value.settings
        return _uiState.value.isLiveMode || s.autoReadTts || (lastTurnWasVoice && s.autoSpeakOnVoice)
    }

    internal fun handleVoiceCommand(text: String): Boolean {
        when (val command = parseVoiceCommand(text) ?: return false) {
            is VoiceCommand.OpenDestination -> {
                closeLiveMode()
                _uiState.update { it.copy(voiceDestination = command.destination) }
            }
            is VoiceCommand.SwitchProject -> {
                val matches = _uiState.value.projects.filter {
                    val label = java.text.Normalizer.normalize(it.label.lowercase(), java.text.Normalizer.Form.NFD)
                        .replace(Regex("""\p{M}+"""), "")
                    label == command.name
                }
                if (matches.size == 1) selectProject(matches.single().path)
                else _uiState.update { it.copy(bannerMessage = tr("Pick a project with that name in the menu.")) }
            }
            VoiceCommand.RepeatLast -> {
                val last = _uiState.value.messages.lastOrNull { it.role == MessageRole.ASSISTANT && it.text.isNotBlank() }
                if (last != null) voice.speakOneShot(speakableText(last.text))
            }
            VoiceCommand.SkipSpeech -> silenceActiveSpeech(clearVoiceTurn = false)
            VoiceCommand.WhatIsWaiting -> sayWhatIsWaiting()
        }
        return true
    }

    fun openVoiceDestination(destination: String) {
        _uiState.update { it.copy(voiceDestination = null) }
        when (destination) {
            "terminal" -> files.openWorkspaceTool(WorkspaceToolTab.Terminal)
            "git" -> files.openDiffViewer(sourceOverride = "git")
            "commit" -> files.openDiffViewer(sourceOverride = "git", reviewCommit = true)
        }
    }

    internal val conversationListSerial = java.util.concurrent.atomic.AtomicLong()
    internal var outboxJob: Job? = null
    /** The turn whose socket events this chat is showing: several can work at once. */
    internal var shownStreamId: String? = null
    /** An approved task contract that goes with the next message sent (once), if it is for that project and chat. */
    internal var pendingContract: PendingContract? = null
    internal var lastSent: QueuedPrompt? = null
    internal val handedToServer = mutableMapOf<String, QueuedPrompt>()
    /** Queued with «Stop the other work» (C-32): once on the server, it is sent now, stopping what is in the way. */
    internal val stopOthersFor = mutableSetOf<String>()

    internal var pendingAfterCancel: QueuedPrompt? = null
    internal var holdingQueue = false

    internal val eventJson = kotlinx.serialization.json.Json { ignoreUnknownKeys = true; isLenient = true }

    // ---------- Relay: tr("Continue with another agent") (docs/design/tareas-relevo-memoria.md §3) ----------

    internal val relayPrefs by lazy { getApplication<Application>().getSharedPreferences("loro_relay", 0) }

    // --- Knowledge: collective memory and skills (docs/design/tareas-relevo-memoria.md §4) ---

    internal var busyChange: (() -> Unit)? = null

    internal var replayJob: Job? = null
    /** The open chat whose turn is being run by another device or the web: joined at its start, reread at its end. */
    internal var remoteRunSeen: String? = null
    /** When the drawer's list was last read because an unknown conversation showed up in the activity (not more than every 3 s). */
    internal var lastActivityListReadAtMs: Long = 0L
    internal var unackedSend: (() -> Boolean)? = null
    internal var unackedSendAtMs = 0L
    /** Characters of the reply already received (and spoken) before the current replay. */
    internal var replayHeardChars = 0

    override fun onCleared() {
        super.onCleared()
        connection.cancelReconnect()
        streamWatchdogJob?.cancel()
        networkMonitor.stop()
        voice.destroy()
        api.disconnect()
    }
}

/** An engine out of quota is back when the server says it can work, above the floor it blocks at. */


/** The last answer of a history carries the copy (sandbox) its turn left to review. */
internal fun List<ChatMessage>.withDraft(draft: SandboxDraft?): List<ChatMessage> {
    val answer = lastOrNull()?.takeIf { it.role == MessageRole.ASSISTANT }
    return if (draft == null || answer == null) this else dropLast(1) + answer.copy(sandbox = draft)
}

/** Of a replayed piece, what was not heard before, and how much heard text is still left to skip. */
internal fun unheardPart(delta: String, heardChars: Int): Pair<String, Int> =
    delta.drop(heardChars) to maxOf(0, heardChars - delta.length)

/** Epoch milliseconds of a server timestamp ("…Z" or "…+00:00"); 0 when missing or malformed. */
internal fun parseIsoMs(value: String): Long =
    if (value.isBlank()) 0L else runCatching { java.time.OffsetDateTime.parse(value).toInstant().toEpochMilli() }.getOrDefault(0L)

private const val QUOTE_MAX_CHARS = 3000

/** The quoted message as «> » lines, a blank line, and then what the user wrote. */
internal fun quotedPrompt(quote: String, text: String): String =
    quote.lineSequence().joinToString("\n") { "> $it".trimEnd() } + "\n\n" + text

/** A contract approved in [workdir] and [conversationId]: it only goes with a message of that same project and chat. */
internal data class PendingContract(val id: String, val workdir: String, val conversationId: String)
