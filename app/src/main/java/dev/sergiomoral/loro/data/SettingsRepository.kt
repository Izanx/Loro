package dev.sergiomoral.loro.data

import dev.sergiomoral.loro.ui.i18n.tr
import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.MutablePreferences
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.UUID

private val Context.dataStore by preferencesDataStore(name = "loro_settings")

@Serializable
data class ServerNode(
    val id: String = UUID.randomUUID().toString(),
    val name: String = "Local Server",
    val primaryUrl: String = "http://127.0.0.1:8765",
    val apiToken: String = "",
    val certSha256: String = "",
    val icon: String = "server",
) {
    /** What the screens show: the default name is translated, a name the owner chose is left as written. */
    val displayName: String get() = if (name == "Local Server") tr(name) else name
}

data class AppSettings(
    val nodes: List<ServerNode> = listOf(ServerNode(id = "default-node")),
    val activeNodeId: String = "default-node",
    val requireHttps: Boolean = false,
    val useNeuralVoice: Boolean = false,
    val neuralVoiceId: String = "es-ES-AlvaroNeural",
    val localVoiceName: String = "",
    val autoSpeakOnVoice: Boolean = true,
    val liveSendTone: Boolean = true,
    val autoReadTts: Boolean = false,
    val ttsRate: Float = 1.05f,
    val ttsPitch: Float = 0.98f,
    val speechSilenceSeconds: Float = DEFAULT_SPEECH_SILENCE_SECONDS,
    val handsFreeLive: Boolean = true,
    val keepScreenOnLive: Boolean = true,
    val themeMode: String = "dark",
    val themePalette: String = "loro",
    val themeFont: String = "loro",
    val themeIcon: String = "auto",
    val client: ClientPreferences = ClientPreferences()
) {
    val activeNode: ServerNode
        get() = nodes.firstOrNull { it.id == activeNodeId } ?: nodes.firstOrNull() ?: ServerNode()

    val serverUrl: String get() = activeNode.primaryUrl
    val apiToken: String get() = activeNode.apiToken
}

class SettingsRepository(private val context: Context) {
    private val json = Json { ignoreUnknownKeys = true }
    /** ADR-31: an unknown value of one setting (an enum from a newer version) falls to its default, not the whole set of preferences. */
    private val clientJson = Json { ignoreUnknownKeys = true; coerceInputValues = true }

    private object Keys {
        val SERVER_URL = stringPreferencesKey("server_url")
        val API_TOKEN = stringPreferencesKey("api_token")
        val SERVER_NODES_JSON = stringPreferencesKey("server_nodes_json")
        val ACTIVE_NODE_ID = stringPreferencesKey("active_node_id")
        val REQUIRE_HTTPS = booleanPreferencesKey("require_https")
        val AUTO_SPEAK_ON_VOICE = booleanPreferencesKey("auto_speak_on_voice")
        val LIVE_SEND_TONE = booleanPreferencesKey("live_send_tone")
        val USE_NEURAL_VOICE = booleanPreferencesKey("use_neural_voice")
        val NEURAL_VOICE_ID = stringPreferencesKey("neural_voice_id")
        val LOCAL_VOICE_NAME = stringPreferencesKey("local_voice_name")
        val AUTO_READ_TTS = booleanPreferencesKey("auto_read_tts")
        val TTS_RATE = floatPreferencesKey("tts_rate")
        val TTS_PITCH = floatPreferencesKey("tts_pitch")
        val SPEECH_SILENCE_SECONDS = floatPreferencesKey("speech_silence_seconds")
        val HANDS_FREE_LIVE = booleanPreferencesKey("hands_free_live")
        val KEEP_SCREEN_ON_LIVE = booleanPreferencesKey("keep_screen_on_live")
        val THEME_MODE = stringPreferencesKey("theme_mode")
        val THEME_PALETTE = stringPreferencesKey("theme_palette")
        val THEME_FONT = stringPreferencesKey("theme_font")
        val THEME_ICON = stringPreferencesKey("theme_icon")
        val CLIENT = stringPreferencesKey("client_preferences")
    }

    val settingsFlow: Flow<AppSettings> = context.dataStore.data.map(::readSettings)

    private fun readNodes(prefs: Preferences): Pair<List<ServerNode>, String> {
        val rawNodes = prefs[Keys.SERVER_NODES_JSON]
        val parsedNodes = if (!rawNodes.isNullOrBlank()) {
            runCatching { json.decodeFromString<List<ServerNode>>(rawNodes) }.getOrNull()
        } else {
            null
        }

        val nodes = if (!parsedNodes.isNullOrEmpty()) {
            parsedNodes.map { it.copy(apiToken = TokenCrypto.decrypt(it.apiToken)) }
        } else {
            // Migrate legacy single-server settings seamlessly
            listOf(
                ServerNode(
                    id = "default-node",
                    name = "Local Server",
                    primaryUrl = prefs[Keys.SERVER_URL] ?: "http://127.0.0.1:8765",
                    apiToken = TokenCrypto.decrypt(prefs[Keys.API_TOKEN] ?: "")
                )
            )
        }

        val savedActiveId = prefs[Keys.ACTIVE_NODE_ID]
        val activeId = if (savedActiveId != null && nodes.any { it.id == savedActiveId }) {
            savedActiveId
        } else {
            nodes.first().id
        }
        return nodes to activeId
    }

    private fun readSettings(prefs: Preferences): AppSettings {
        val (nodes, activeId) = readNodes(prefs)

        return AppSettings(
            nodes = nodes,
            activeNodeId = activeId,
            requireHttps = prefs[Keys.REQUIRE_HTTPS] ?: false,
            useNeuralVoice = prefs[Keys.USE_NEURAL_VOICE] ?: false,
            neuralVoiceId = prefs[Keys.NEURAL_VOICE_ID] ?: "es-ES-AlvaroNeural",
            localVoiceName = prefs[Keys.LOCAL_VOICE_NAME] ?: "",
            autoSpeakOnVoice = prefs[Keys.AUTO_SPEAK_ON_VOICE] ?: true,
            liveSendTone = prefs[Keys.LIVE_SEND_TONE] ?: true,
            autoReadTts = prefs[Keys.AUTO_READ_TTS] ?: false,
            ttsRate = prefs[Keys.TTS_RATE] ?: 1.05f,
            ttsPitch = prefs[Keys.TTS_PITCH] ?: 0.98f,
            speechSilenceSeconds = (prefs[Keys.SPEECH_SILENCE_SECONDS] ?: DEFAULT_SPEECH_SILENCE_SECONDS).coerceIn(1.0f, 8.0f),
            handsFreeLive = prefs[Keys.HANDS_FREE_LIVE] ?: true,
            keepScreenOnLive = prefs[Keys.KEEP_SCREEN_ON_LIVE] ?: true,
            themeMode = prefs[Keys.THEME_MODE] ?: "dark",
            themePalette = prefs[Keys.THEME_PALETTE] ?: "loro",
            themeFont = prefs[Keys.THEME_FONT] ?: "loro",
            themeIcon = prefs[Keys.THEME_ICON] ?: "auto",
            client = prefs[Keys.CLIENT]?.let {
                runCatching { clientJson.decodeFromString<ClientPreferences>(it) }.getOrNull()
            } ?: ClientPreferences()
        )
    }

    suspend fun updateSettings(settings: AppSettings) {
        val cleanedNodes = settings.nodes.map { n ->
            n.copy(
                name = n.name.trim().ifBlank { tr("Node") },
                primaryUrl = n.primaryUrl.trim().trimEnd('/'),
                // SEG-09: never in clear text. If the keystore fails, saving fails too instead of losing the key.
                apiToken = TokenCrypto.encrypt(n.apiToken).also {
                    check(it.isNotEmpty() || n.apiToken.isBlank()) { tr("The phone could not encrypt the key. Restart it and try again.") }
                },
                certSha256 = n.certSha256.trim().lowercase()
            )
        }
        context.dataStore.edit { prefs ->
            // ADR-14: a stored key the keystore cannot read right now reads as empty; saving that empty value
            // would destroy it for good, so the stored one stays unless the person typed a new key.
            val stored = prefs[Keys.SERVER_NODES_JSON]?.let { runCatching { json.decodeFromString<List<ServerNode>>(it) }.getOrNull() }.orEmpty()
                .associateBy { it.id }
            val kept = cleanedNodes.map { n ->
                val old = stored[n.id]?.apiToken.orEmpty()
                if (n.apiToken.isEmpty() && TokenCrypto.isUnreadable(old)) n.copy(apiToken = old) else n
            }
            prefs[Keys.SERVER_NODES_JSON] = json.encodeToString(kept)
            prefs[Keys.ACTIVE_NODE_ID] = settings.activeNodeId
            // ADR-13: the legacy single-server keys were migrated into the list; the old clear-text key goes.
            prefs.remove(Keys.API_TOKEN)
            prefs.remove(Keys.SERVER_URL)
        }
    }

    suspend fun updateDeviceSettings(change: (AppSettings) -> AppSettings) {
        context.dataStore.edit { prefs -> prefs.writeDeviceSettings(change(readSettings(prefs))) }
    }

    private fun MutablePreferences.writeDeviceSettings(settings: AppSettings) {
        this[Keys.REQUIRE_HTTPS] = settings.requireHttps
        this[Keys.USE_NEURAL_VOICE] = settings.useNeuralVoice
        this[Keys.NEURAL_VOICE_ID] = settings.neuralVoiceId
        this[Keys.LOCAL_VOICE_NAME] = settings.localVoiceName
        this[Keys.AUTO_SPEAK_ON_VOICE] = settings.autoSpeakOnVoice
        this[Keys.LIVE_SEND_TONE] = settings.liveSendTone
        this[Keys.AUTO_READ_TTS] = settings.autoReadTts
        this[Keys.TTS_RATE] = settings.ttsRate
        this[Keys.TTS_PITCH] = settings.ttsPitch
        this[Keys.SPEECH_SILENCE_SECONDS] = settings.speechSilenceSeconds.coerceIn(1.0f, 8.0f)
        this[Keys.HANDS_FREE_LIVE] = settings.handsFreeLive
        this[Keys.KEEP_SCREEN_ON_LIVE] = settings.keepScreenOnLive
        this[Keys.THEME_MODE] = settings.themeMode
        this[Keys.THEME_PALETTE] = settings.themePalette
        this[Keys.THEME_FONT] = settings.themeFont
        this[Keys.THEME_ICON] = settings.themeIcon
        this[Keys.CLIENT] = json.encodeToString(settings.client)
    }

    suspend fun setActiveNode(nodeId: String) {
        context.dataStore.edit { prefs ->
            prefs[Keys.ACTIVE_NODE_ID] = nodeId
        }
    }

    suspend fun setAutoReadTts(enabled: Boolean) {
        context.dataStore.edit { prefs ->
            prefs[Keys.AUTO_READ_TTS] = enabled
        }
    }

    suspend fun setThemeMode(mode: String) {
        context.dataStore.edit { prefs ->
            prefs[Keys.THEME_MODE] = mode
        }
    }
}

/** Silence that ends a sentence (C-84): the other assistants wait 0.3 to 1.5 s; 4 s felt like the app was not listening. */
const val DEFAULT_SPEECH_SILENCE_SECONDS = 1.5f
