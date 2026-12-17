package dev.sergiomoral.loro.data

import kotlinx.serialization.Serializable

@Serializable
enum class ChatStartup { ContinueChat, Conversations, NewChat }

@Serializable
/** How much of each step of the agent is shown: one line, details on demand, or all open. */
enum class ActivityDisplay { Compact, Summary, Expanded }

/** How much is said aloud on its own: everything, the final answer and decisions, or only alerts. */
@Serializable
enum class SpeechDetail { All, Summary, Alerts }

/** What the running-task pill says besides the state: the last step, the project, or nothing. */
@Serializable
enum class PillDetail { Step, Project, State }

/** What a spoken sentence is about, so the chosen detail can leave it out. */
enum class SpeechKind { Progress, LiveAnswer, FinalAnswer, Extra, Alert }

fun SpeechDetail.speaks(kind: SpeechKind): Boolean = when (kind) {
    SpeechKind.Alert -> true
    SpeechKind.Progress, SpeechKind.LiveAnswer -> this == SpeechDetail.All
    SpeechKind.FinalAnswer -> this == SpeechDetail.Summary
    SpeechKind.Extra -> this != SpeechDetail.Alerts
}

/** Longest wait before Live sends what it heard. */
const val MAX_SEND_COUNTDOWN_SECONDS = 3

@Serializable
data class EnginePreference(
    val model: String = "",
    val effort: String = "",
    val mode: String = "",
    val favorites: Set<String> = emptySet()
)

@Serializable
data class NodePreferences(
    val hiddenEngines: Set<String> = emptySet(),
    val engineOrder: List<String> = emptyList(),
    val engines: Map<String, EnginePreference> = emptyMap()
) {
    fun orderedEngines(available: List<EngineItem>): List<EngineItem> {
        val order = engineOrder.withIndex().associate { it.value to it.index }
        return available.sortedBy { order[it.id] ?: Int.MAX_VALUE }
    }

    fun movedEngine(id: String, delta: Int, available: List<EngineItem>): NodePreferences {
        val order = orderedEngines(available).map { it.id }.toMutableList()
        val from = order.indexOf(id)
        val to = from + delta
        if (from < 0 || to !in order.indices) return this
        order.add(to, order.removeAt(from))
        return copy(engineOrder = order + engineOrder.filterNot(order::contains))
    }

    fun withEngine(id: String, change: (EnginePreference) -> EnginePreference) =
        copy(engines = engines + (id to change(engines[id] ?: EnginePreference())))
}

@Serializable
data class ClientPreferences(
    val nodes: Map<String, NodePreferences> = emptyMap(),
    val startup: ChatStartup = ChatStartup.ContinueChat,
    val activityDisplay: ActivityDisplay = ActivityDisplay.Summary,
    val compactChat: Boolean = false,
    val allowRotation: Boolean = true,
    val confirmRisky: Boolean = false,
    val language: String = "es",
    /** The shared language last seen on the server, to notice when someone changes it. */
    val serverLanguage: String = "",
    val textScale: Float = 1f,
    val showFiles: Boolean = true,
    val showTools: Boolean = true,
    val toolsFullScreen: Boolean = false,
    val showAudio: Boolean = true,
    val showTokens: Boolean = true,
    /** Gallery and camera pictures open the review screen before they are attached. */
    val reviewImages: Boolean = true,
    /** Suggest compacting the conversation when it gets long. */
    val compactNotices: Boolean = true,
    val showQuotaOutline: Boolean = true,
    val autoSendDictation: Boolean = false,
    val voiceInterruptions: Boolean = true,
    /** Dictate with Whisper on the server instead of the phone's recognizer. */
    val macDictation: Boolean = false,
    val speechDetail: SpeechDetail = SpeechDetail.All,
    /** Seconds Live shows what it heard before sending it; 0 sends at once. */
    val sendCountdownSeconds: Int = 1,
    val notifyCompleted: Boolean = true,
    val notifyApproval: Boolean = true,
    val notifyError: Boolean = true,
    /** An engine ran out of quota, in any conversation (C-59). */
    val notifyQuota: Boolean = true,
    /** The notice of a running task asks to be a Live Update (the pill with the clock on the status bar / island). */
    val livePill: Boolean = true,
    /** Chips under the last answer with what to ask next (run the tests, review, summarize). */
    val suggestedReplies: Boolean = true,
    /** The running task shows on the lock screen (with only «Working» and the clock). */
    val lockScreenNotice: Boolean = true,
    val pillDetail: PillDetail = PillDetail.Step,
    /** Ask before «Send now» stops a turn that has been working for a while. */
    val confirmInterrupt: Boolean = true,
    /** The chat melts into the bar above and the box below. */
    val chatFade: Boolean = true,
    /** The strip under the bar with the branch and the notices. */
    val topStrip: Boolean = true,
    /** Seconds away from the app after which the orchestrator reloads on return; 0 never. */
    val awayReloadSeconds: Int = 10,
    /** The time of each message and how long it worked. */
    val messageTimes: Boolean = true,
    /** Statistics: the period it opens with (days), and whether the chart per day and the ranking per model show. */
    val statsDays: Int = 30,
    val statsDayChart: Boolean = true,
    val statsByModel: Boolean = true,
    /** The queue of waiting messages starts folded (until the owner opens it once). */
    val queueStartFolded: Boolean = true,
    /** The quotas of the other engines, in the model sheet, start folded. */
    val otherQuotasStartFolded: Boolean = true,
    val privateNotifications: Boolean = true,
    /** UX-8: an encrypted copy of the latest conversations is kept on the phone to read them without the Mac. */
    val offlineCopy: Boolean = true,
    /** The number of things in «Waiting for you» on the options button and its entry. */
    val inboxBadge: Boolean = true,
    /** Words the recognizer gets wrong → how they should be written (IDEA-01). */
    val voiceDictionary: Map<String, String> = emptyMap(),
    /** The same, for one project: project path → (spoken → written). Added to the general one (IDEA-01). */
    val voiceDictionaryByProject: Map<String, Map<String, String>> = emptyMap(),
) {
    fun node(id: String): NodePreferences = nodes[id] ?: NodePreferences()

    fun withNode(id: String, change: (NodePreferences) -> NodePreferences) =
        copy(nodes = nodes + (id to change(node(id))))

    fun resetAppearance() = copy(compactChat = false, allowRotation = true, textScale = 1f)

    fun resetChat() = copy(
        startup = ChatStartup.ContinueChat,
        activityDisplay = ActivityDisplay.Summary,
        showFiles = true,
        showTools = true,
        toolsFullScreen = false,
        showAudio = true,
        showTokens = true,
        showQuotaOutline = true
    )
}
