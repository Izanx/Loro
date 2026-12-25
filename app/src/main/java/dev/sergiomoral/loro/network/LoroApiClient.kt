package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.util.ModelNames
import dev.sergiomoral.loro.data.ContextOptionsResponse
import dev.sergiomoral.loro.data.ContextPartial
import dev.sergiomoral.loro.data.Transcription
import dev.sergiomoral.loro.data.SpeechStatus
import dev.sergiomoral.loro.ui.i18n.tr
import android.content.Context
import android.net.Uri
import dev.sergiomoral.loro.data.StorageUse
import dev.sergiomoral.loro.data.PostHistory
import dev.sergiomoral.loro.data.StorageRow
import dev.sergiomoral.loro.data.ScheduledTasks
import dev.sergiomoral.loro.data.TeamTemplates
import dev.sergiomoral.loro.data.ScheduledTask
import dev.sergiomoral.loro.data.News
import dev.sergiomoral.loro.data.KnowledgeImported
import dev.sergiomoral.loro.data.PreviewPorts
import dev.sergiomoral.loro.data.WorkspaceDiskState
import dev.sergiomoral.loro.data.TerminalInputResult
import dev.sergiomoral.loro.data.GitStash
import dev.sergiomoral.loro.data.CreatedFolder
import dev.sergiomoral.loro.data.ProjectSearch
import dev.sergiomoral.loro.data.ArtifactContentResponse
import dev.sergiomoral.loro.data.ConversationMessagesResponse
import dev.sergiomoral.loro.data.ConversationsResponse
import dev.sergiomoral.loro.data.DesktopConversationsResponse
import dev.sergiomoral.loro.data.DiffResponse
import dev.sergiomoral.loro.data.KnowledgeOverview
import dev.sergiomoral.loro.data.MemoryCreateResult
import dev.sergiomoral.loro.data.MemoryEntry
import dev.sergiomoral.loro.data.SkillInfo
import dev.sergiomoral.loro.data.EnginesResponse
import dev.sergiomoral.loro.data.FsBrowseResponse
import dev.sergiomoral.loro.data.FsFilesResponse
import dev.sergiomoral.loro.data.GitActionResponse
import dev.sergiomoral.loro.data.GitGenerateCommitResponse
import dev.sergiomoral.loro.data.ImportConversationResponse
import dev.sergiomoral.loro.data.ModelItem
import dev.sergiomoral.loro.data.ModelsResponse
import dev.sergiomoral.loro.data.PendingAttachment
import dev.sergiomoral.loro.data.ProjectsResponse
import dev.sergiomoral.loro.data.LocalCommandResponse
import dev.sergiomoral.loro.data.SavedPromptResponse
import dev.sergiomoral.loro.data.SavedPromptsResponse
import dev.sergiomoral.loro.data.EngineProcess
import dev.sergiomoral.loro.data.PerformanceSnapshot
import dev.sergiomoral.loro.data.ServerLogSettings
import dev.sergiomoral.loro.data.ServerLogsResponse
import dev.sergiomoral.loro.data.SessionResponse
import dev.sergiomoral.loro.data.SlashCommandsResponse
import dev.sergiomoral.loro.data.StatusResponse
import dev.sergiomoral.loro.data.TerminalExecResponse
import dev.sergiomoral.loro.data.UploadResponse
import dev.sergiomoral.loro.data.UploadedImage
import dev.sergiomoral.loro.data.UsageResponse
import dev.sergiomoral.loro.data.AllUsageResponse
import dev.sergiomoral.loro.data.OrchestratorProfile
import dev.sergiomoral.loro.data.OrchestratorSettings
import dev.sergiomoral.loro.data.OrchestrationList
import dev.sergiomoral.loro.data.OrchestrationDetail
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.HandoffPreview
import dev.sergiomoral.loro.data.DelegationDetail
import dev.sergiomoral.loro.data.ProjectSharing
import dev.sergiomoral.loro.data.RelayState
import dev.sergiomoral.loro.data.ServerQueueItem
import dev.sergiomoral.loro.data.TaskLinks
import dev.sergiomoral.loro.data.WsEvent
import dev.sergiomoral.loro.data.GitCommitFiles
import dev.sergiomoral.loro.data.GitWorkspaceStatus
import dev.sergiomoral.loro.data.NamedTerminal
import dev.sergiomoral.loro.data.TerminalInventory
import dev.sergiomoral.loro.data.TerminalOutput
import dev.sergiomoral.loro.data.TerminalProfiles
import dev.sergiomoral.loro.data.PortPreview
import dev.sergiomoral.loro.data.WorkspaceListing
import dev.sergiomoral.loro.data.WorkspaceRevision
import dev.sergiomoral.loro.data.WorkspaceText
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.InternalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.isActive
import kotlinx.coroutines.Dispatchers
import dev.sergiomoral.loro.util.LocalDiagnostics
import kotlinx.coroutines.ensureActive
import kotlinx.serialization.SerializationException
import kotlinx.coroutines.withContext
import kotlin.coroutines.coroutineContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.Call
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.source
import java.io.IOException
import java.net.InetAddress
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

/** The profile of the orchestrator names another principal: the user must agree before the conversation moves to it. */
/** A file of a message cannot be read any more: trying again does not help. */
class UnreadableAttachmentException(message: String) : IOException(message)

class PrincipalChangedException(val to: String) : IOException("The principal of the profile changed")

/** The orchestration is still working: the message was not taken, so it goes back to the queue (C-32). */
/** The socket address of a server; the scheme may be written in capitals («Https://»). */
internal fun socketBase(baseUrl: String): String {
    val clean = baseUrl.trim().trimEnd('/')
    return when {
        clean.startsWith("https://", ignoreCase = true) -> "wss://" + clean.drop("https://".length)
        clean.startsWith("http://", ignoreCase = true) -> "ws://" + clean.drop("http://".length)
        else -> "wss://$clean"
    }
}

class OrchestrationWorkingException : IOException("This orchestration is already working")

/**
 * Runs the call so that cancelling the coroutine cancels the HTTP call too: a blocking `execute()` ignores
 * cancellation and would keep its thread (and, in a stream, keep delivering events) until the server speaks.
 */
@OptIn(InternalCoroutinesApi::class)  // `onCancelling`: the handler must run when cancellation starts, not when the blocked job ends
internal suspend fun Call.executeCancellable(): Response {
    val call = this
    val job = currentCoroutineContext()[Job]
    job?.invokeOnCompletion(onCancelling = true) { call.cancel() }
    return try {
        call.execute()
    } catch (e: IOException) {
        // The failure of a call this very cancellation cut is the cancellation, not a connection error to report.
        if (job != null && !job.isActive) throw CancellationException("The call was cancelled", e) else throw e
    }
}

/** The same for reading a stream whose call was cancelled with its coroutine. */
internal inline fun <T> CoroutineScope.cancelledIsNotAnError(block: () -> T): T = try {
    block()
} catch (e: IOException) {
    if (!isActive) throw CancellationException("The stream was cancelled", e) else throw e
}

/** The largest file the app downloads for the user to open or export. */
/** A spoken sentence is a few seconds of audio: anything bigger is not one. */
internal const val MAX_TTS_BYTES = 8L * 1024 * 1024

internal const val MAX_DOWNLOAD_BYTES = 256L * 1024 * 1024

/** ADR-21: how much of a server error body goes into an exception (and so into logs and the client report). */
internal const val MAX_ERROR_BODY = 600
private const val HTTP_NOT_FOUND = 404

class LoroApiClient {
    internal val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true  // a null where the model has a default takes the default instead of failing
    }

    /** Requests in progress, for the loading bar. Pinned clients are built from [baseClient] and keep counting. */
    val activity = RequestActivity()

    private val baseClient = OkHttpClient.Builder()
        // The network security config lets plain HTTP through (it cannot name address ranges): this is the filter.
        .addInterceptor(CleartextGuard(CarNetwork::vpnActive))
        .addNetworkInterceptor(CleartextGuard(CarNetwork::vpnActive))
        .addInterceptor { chain ->
            // The server answers and instructs the agents in the language of this phone.
            val request = chain.request().withLoroLanguage()
            activity.track(request.url.encodedPath) { chain.proceed(request) }
        }
        .dns(CarNetwork.dns)
        .socketFactory(CarNetwork.socketFactory)
        .connectTimeout(15, TimeUnit.SECONDS)
        // A half-open socket (Wi-Fi to mobile data, a sleeping Mac) must fail, not block a thread for hours. Streams
        // and the slow requests below raise their own read timeout.
        .readTimeout(120, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()
        .apply {
            dispatcher.maxRequests = 24
            dispatcher.maxRequestsPerHost = 12
        }

    @Volatile
    private var currentPinSha256: String = ""

    @Volatile
    private var client: OkHttpClient = baseClient

    @Synchronized
    fun configureTlsPinning(sha256: String?) {
        val normalized = sha256.orEmpty().trim().lowercase()
        if (normalized == currentPinSha256) return
        currentPinSha256 = normalized
        client = if (normalized.isEmpty()) baseClient else buildPinnedClient(normalized)
    }

    private fun buildPinnedClient(normalized: String): OkHttpClient {
        if (!isValidCertPin(normalized)) {
            // A malformed pin must not silently become "trust the system store": refuse every HTTPS connection.
            val refuse = object : X509TrustManager {
                override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) = Unit
                override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                    throw CertificateException("Invalid certificate pin configured")
                }
                override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
            }
            val refusing = SSLContext.getInstance("TLS").apply { init(null, arrayOf<TrustManager>(refuse), SecureRandom()) }
            return baseClient.newBuilder().sslSocketFactory(refusing.socketFactory, refuse).build()
        }
        val trustManager = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) = Unit
            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                val leaf = chain?.firstOrNull()
                    ?: throw CertificateException("Empty server certificate chain")
                try {
                    leaf.checkValidity()
                } catch (expired: java.security.cert.CertificateException) {
                    throw CertificateException(
                        tr("The server certificate has expired. Create a new one and pair again."), expired
                    )
                }
                val digestHex = certSha256Hex(leaf)
                if (!MessageDigest.isEqual(digestHex.toByteArray(), normalized.toByteArray())) {
                    throw CertificateException(
                        tr("The server certificate has changed. Pair the device again.")
                    )
                }
            }
            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        val sslContext = SSLContext.getInstance("TLS").apply {
            init(null, arrayOf<TrustManager>(trustManager), SecureRandom())
        }
        val verifier = HostnameVerifier { _, session ->
            val leaf = runCatching { session.peerCertificates.firstOrNull() as? X509Certificate }.getOrNull()
                ?: return@HostnameVerifier false
            val digestHex = certSha256Hex(leaf)
            MessageDigest.isEqual(digestHex.toByteArray(), normalized.toByteArray())
        }
        return baseClient.newBuilder()
            .sslSocketFactory(sslContext.socketFactory, trustManager)
            .hostnameVerifier(verifier)
            .build()
    }

    private fun certSha256Hex(cert: X509Certificate): String {
        val bytes = MessageDigest.getInstance("SHA-256").digest(cert.encoded)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    @Volatile private var webSocket: WebSocket? = null
    @Volatile private var termWebSocket: WebSocket? = null
    private val socketGeneration = java.util.concurrent.atomic.AtomicInteger()

    private fun buildWsUrl(baseUrl: String): String {
        return socketBase(baseUrl) + "/ws/chat"
    }

    internal suspend fun getJson(baseUrl: String, token: String, path: String): String =
        withContext(Dispatchers.IO) {
            val url = "${baseUrl.trim().trimEnd('/')}$path"
            val req = Request.Builder()
                .url(url)
                .header("Authorization", "Bearer $token")
                .get()
                .build()
            client.newCall(req).executeCancellable().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${body.take(MAX_ERROR_BODY)}")
                }
                body
            }
        }

    internal suspend fun postJson(baseUrl: String, token: String, path: String, jsonBody: String, method: String = "POST"): String =
        withContext(Dispatchers.IO) {
            val url = "${baseUrl.trim().trimEnd('/')}$path"
            val body = jsonBody.toRequestBody("application/json; charset=utf-8".toMediaType())
            val req = Request.Builder()
                .url(url)
                .header("Authorization", "Bearer $token")
                .method(method, body)
                .build()
            client.newCall(req).executeCancellable().use { resp ->
                val respBody = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${respBody.take(MAX_ERROR_BODY)}")
                }
                respBody
            }
        }

    /** Adds a message to the server's queue. The same id sent twice is kept once. */
    suspend fun addToQueue(baseUrl: String, token: String, item: ServerQueueItem) {
        postJson(baseUrl, token, "/queue", json.encodeToString(ServerQueueItem.serializer(), item))
    }

    /** `""` + DELETE clears; `/resume`, `/{id}` + DELETE and `/{id}/now` act on it. The socket tells the result. */
    suspend fun queueAction(baseUrl: String, token: String, path: String, method: String = "POST", body: String = "{}") {
        postJson(baseUrl, token, "/queue$path", body, method)
    }

    /** «Send now» on a queued message: false, with nothing stopped, when an orchestration is in the way and
     * [stop] does not confirm stopping it (C-32). */
    suspend fun sendQueuedNow(baseUrl: String, token: String, itemId: String, stop: Boolean): Boolean =
        withContext(Dispatchers.IO) {
            val body = buildJsonObject { put("stop", JsonPrimitive(stop)) }.toString()
                .toRequestBody("application/json; charset=utf-8".toMediaType())
            val req = Request.Builder()
                .url("${baseUrl.trim().trimEnd('/')}/queue/${Uri.encode(itemId)}/now")
                .header("Authorization", "Bearer $token")
                .post(body)
                .build()
            client.newCall(req).executeCancellable().use { resp ->
                if (resp.code == 409 && resp.loroErrorCode() == "stops_orchestration") return@use false
                if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}: ${resp.body?.string().orEmpty().take(MAX_ERROR_BODY)}")
                true
            }
        }

    /** Scheduled tasks, what is new, storage and the diagnostic report. */
    inner class Maintenance(private val base: String, private val token: String) {
        suspend fun tasks(): List<ScheduledTask> =
            json.decodeFromString<ScheduledTasks>(getJson(base, token, "/schedules")).tasks

        /** The ready-made posts in the owner's language; null when the server is older and has none. */
        suspend fun teamTemplates(): List<ScheduledTask>? = try {
            json.decodeFromString<TeamTemplates>(getJson(base, token, "/team/templates")).templates
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            null
        }

        /** The models one engine offers, to choose the one a task asks. */
        suspend fun modelsOf(engine: String): List<ModelItem>? =
            catchingNonCancellation { json.decodeFromString<ModelsResponse>(getJson(base, token, "/orchestrator/models/${Uri.encode(engine)}")).models.also { ModelNames.learn(it) } }
                .getOrNull()  // null: the list could not be loaded (an empty one is a real answer)

        suspend fun createTask(fields: JsonObject) {
            postJson(base, token, "/schedules", fields.toString())
        }

        suspend fun editTask(id: String, fields: JsonObject) {
            postJson(base, token, "/schedules/${Uri.encode(id)}", fields.toString(), method = "PUT")
        }

        suspend fun enableTask(id: String, enabled: Boolean) {
            val body = buildJsonObject { put("enabled", JsonPrimitive(enabled)) }
            postJson(base, token, "/schedules/${Uri.encode(id)}", body.toString(), method = "PATCH")
        }

        suspend fun deleteTask(id: String) {
            postJson(base, token, "/schedules/${Uri.encode(id)}", "{}", method = "DELETE")
        }

        /** 65: carry on in a conversation by itself a minute after its engine's quota is back. */
        suspend fun resumeAfterQuota(conversationId: String, engine: String, project: String, resetAt: String) {
            val body = buildJsonObject {
                put("conversation_id", JsonPrimitive(conversationId))
                put("engine", JsonPrimitive(engine))
                put("project", JsonPrimitive(project))
                put("reset_at", JsonPrimitive(resetAt))
            }
            postJson(base, token, "/schedules/resume", body.toString())
        }

        /** The three histories of a post: experience, performance by model and authorised autonomy. */
        suspend fun postHistory(id: String): PostHistory =
            json.decodeFromString(getJson(base, token, "/team/posts/${Uri.encode(id)}/history"))

        /** The owner's answer to «let it apply by itself in this folder». */
        suspend fun answerProposal(id: String, accept: Boolean) {
            val body = buildJsonObject { put("accept", JsonPrimitive(accept)) }
            postJson(base, token, "/team/posts/${Uri.encode(id)}/proposal", body.toString())
        }

        /** «More engines (ACP)» (block 12): the catalogue of agents Loro knows how to start. */
        suspend fun acpCatalog(): dev.sergiomoral.loro.data.AcpCatalog? = catchingNonCancellation {
            json.decodeFromString<dev.sergiomoral.loro.data.AcpCatalog>(getJson(base, token, "/engines/acp"))
        }.getOrNull()  // null: a server without the catalogue

        suspend fun addAcpEngine(id: String) {
            postJson(base, token, "/engines/acp/${Uri.encode(id)}", "{}")
        }

        suspend fun removeAcpEngine(id: String) {
            postJson(base, token, "/engines/acp/${Uri.encode(id)}", "{}", method = "DELETE")
        }

        /** «System limits» (block 13); null: a server without them. */
        suspend fun systemLimits(): dev.sergiomoral.loro.data.SystemLimits? = catchingNonCancellation {
            json.decodeFromString<dev.sergiomoral.loro.data.SystemLimits>(getJson(base, token, "/security/limits"))
        }.getOrNull()

        /** One change (`mode`, `network`, `allow_host` or `remove_host`); loosening is refused away from the computer. */
        suspend fun changeSystemLimits(change: kotlinx.serialization.json.JsonObject): dev.sergiomoral.loro.data.SystemLimits =
            json.decodeFromString(postJson(base, token, "/security/limits", change.toString(), method = "PUT"))

        /** «Compare models» (block 11): the reports, whether one is running and the night switch. */
        suspend fun comparisons(): dev.sergiomoral.loro.data.Comparisons? = catchingNonCancellation {
            json.decodeFromString<dev.sergiomoral.loro.data.Comparisons>(getJson(base, token, "/models/comparisons"))
        }.getOrNull()  // null: a server without comparisons

        suspend fun startComparison(project: String, a: Pair<String, String>, b: Pair<String, String>, cases: Int) {
            val side = { s: Pair<String, String> -> buildJsonObject { put("engine", JsonPrimitive(s.first)); put("model", JsonPrimitive(s.second)) } }
            val body = buildJsonObject {
                put("project", JsonPrimitive(project)); put("cases", JsonPrimitive(cases)); put("a", side(a)); put("b", side(b))
            }
            postJson(base, token, "/models/comparisons", body.toString())
        }

        suspend fun stopComparison() {
            postJson(base, token, "/models/comparisons/stop", "{}")
        }

        /** The owner's answer to «use the model that won in those posts». */
        suspend fun answerComparison(id: String, accept: Boolean) {
            postJson(base, token, "/models/comparisons/${Uri.encode(id)}/${if (accept) "adopt" else "dismiss"}", "{}")
        }

        suspend fun setCompareNewModels(enabled: Boolean) {
            val body = buildJsonObject { put("automation", buildJsonObject { put("compare_new_models", JsonPrimitive(enabled)) }) }
            postJson(base, token, "/config", body.toString(), method = "PUT")
        }

        /** Stops the run that is going on; the task keeps its next time. */
        suspend fun stopTask(id: String) {
            postJson(base, token, "/schedules/${Uri.encode(id)}/stop", "{}")
        }

        suspend fun runTask(id: String) {
            postJson(base, token, "/schedules/${Uri.encode(id)}/run", "{}")
        }

        suspend fun news(): News = json.decodeFromString(getJson(base, token, "/news"))

        suspend fun storage(): List<StorageRow> =
            json.decodeFromString<StorageUse>(getJson(base, token, "/maintenance/storage")).categories

        suspend fun clean(category: String): List<StorageRow> {
            val body = buildJsonObject { put("category", JsonPrimitive(category)) }
            return json.decodeFromString<StorageUse>(postJson(base, token, "/maintenance/clean", body.toString())).categories
        }

        suspend fun diagnostics(): String = withContext(Dispatchers.IO) { getJson(base, token, "/maintenance/diagnostics") }
    }

    inner class Workspace(private val base: String, private val token: String, val project: String) {
        /** The certificate fingerprint this node is pinned to ("" when it is not), and its host: for the page preview (ADR-12). */
        val certPin: String get() = currentPinSha256
        val host: String? get() = runCatching { java.net.URI(base.trim()).host }.getOrNull()

        private fun query(vararg values: Pair<String, String>): String =
            (listOf("project" to project) + values).joinToString("&") {
                "${it.first}=${URLEncoder.encode(it.second, "UTF-8")}"
            }

        private fun fields(vararg values: Pair<String, String>): JsonObject = buildJsonObject {
            put("project", JsonPrimitive(project))
            for ((key, value) in values) put(key, JsonPrimitive(value))
        }

        suspend fun preview(port: Int): String {
            val payload = JsonObject(fields() + ("port" to JsonPrimitive(port)))
            val preview = json.decodeFromString<PortPreview>(postJson(base, token, "/preview", payload.toString()))
            return base.trim().trimEnd('/') + preview.path
        }

        /** Ports previewed in this project before, newest first. */
        suspend fun previewPorts(): List<Int> =
            json.decodeFromString<PreviewPorts>(getJson(base, token, "/preview-ports?" + query())).ports

        suspend fun terminals(): TerminalInventory =
            json.decodeFromString(getJson(base, token, "/terminal/sessions?" + query()))

        suspend fun startTerminal(name: String): NamedTerminal =
            json.decodeFromString(postJson(base, token, "/terminal/sessions", fields("name" to name).toString()))

        suspend fun terminalOutput(id: String, cursor: Int): TerminalOutput =
            json.decodeFromString(getJson(base, token, "/terminal/sessions/${Uri.encode(id)}?" + query("cursor" to cursor.toString())))

        /** True when the input went to the shell's prompt: a command, not an answer to a running one. */
        suspend fun terminalInput(id: String, text: String): Boolean = json.decodeFromString<TerminalInputResult>(
            postJson(base, token, "/terminal/sessions/${Uri.encode(id)}/input", fields("text" to text).toString())
        ).atPrompt

        /** The terminal's size in characters: the shell formats its output (`ls` in columns) to the box that shows it. */
        suspend fun terminalResize(id: String, rows: Int, columns: Int) {
            val payload = JsonObject(fields() + mapOf("rows" to JsonPrimitive(rows), "columns" to JsonPrimitive(columns)))
            postJson(base, token, "/terminal/sessions/${Uri.encode(id)}/resize", payload.toString())
        }

        /** Uploads a file or screenshot and returns its path on the computer. */
        suspend fun uploadForTerminal(context: Context, source: Uri, name: String): String =
            uploadImages(context, base, token, listOf(PendingAttachment(source, name))).first().path

        suspend fun closeTerminal(id: String) = withContext(Dispatchers.IO) {
            val request = Request.Builder()
                .url(base.trim().trimEnd('/') + "/terminal/sessions/${Uri.encode(id)}?" + query())
                .header("Authorization", "Bearer $token").delete().build()
            client.newCall(request).executeCancellable().use {
                if (!it.isSuccessful) throw IOException(tr("Could not close the terminal (HTTP ${it.code})."))
            }
        }

        suspend fun terminalProfiles(): TerminalProfiles =
            json.decodeFromString(getJson(base, token, "/terminal/profiles?" + query()))

        suspend fun saveTerminalProfile(name: String, command: String, confirm: Boolean = false) {
            val body = kotlinx.serialization.json.buildJsonObject {
                put("project", kotlinx.serialization.json.JsonPrimitive(project))
                put("name", kotlinx.serialization.json.JsonPrimitive(name))
                put("command", kotlinx.serialization.json.JsonPrimitive(command))
                put("confirm", kotlinx.serialization.json.JsonPrimitive(confirm))
            }.toString()
            postJson(base, token, "/terminal/profiles", body)
        }

        suspend fun deleteTerminalProfile(name: String) = withContext(Dispatchers.IO) {
            val request = Request.Builder()
                .url(base.trim().trimEnd('/') + "/terminal/profiles?" + query("name" to name))
                .header("Authorization", "Bearer $token").delete().build()
            client.newCall(request).executeCancellable().use {
                if (!it.isSuccessful) throw IOException(tr("Could not delete the command (HTTP ${it.code})."))
            }
        }

        suspend fun search(text: String, inText: Boolean): ProjectSearch =
            json.decodeFromString(getJson(base, token, "/workspace/search?" + query("q" to text, "text" to inText.toString())))

        /** The revision the file has on disk now. */
        suspend fun revision(path: String): WorkspaceDiskState =
            json.decodeFromString(getJson(base, token, "/workspace/revision?" + query("path" to path)))

        /** `how` is "reveal" (show it in its folder) or "edit" (open it as text); it is never run. */
        suspend fun openOnComputer(path: String, how: String) {
            postJson(base, token, "/workspace/open", fields("path" to path, "how" to how).toString())
        }

        suspend fun gitStatus(): GitWorkspaceStatus =
            json.decodeFromString(getJson(base, token, "/git/workspace?" + query("workdir" to project)))

        suspend fun history(limit: Int, everyBranch: Boolean): dev.sergiomoral.loro.data.GitGraphHistory =
            json.decodeFromString(getJson(base, token, "/git/history?" + query(
                "workdir" to project, "limit" to limit.toString(), "every_branch" to everyBranch.toString())))

        suspend fun repository(): dev.sergiomoral.loro.data.GitRepositoryOverview =
            json.decodeFromString(getJson(base, token, "/git/repository?" + query("workdir" to project)))

        suspend fun commit(sha: String): dev.sergiomoral.loro.data.GitCommitDetail =
            json.decodeFromString(getJson(base, token, "/git/commit?" + query("workdir" to project, "commit" to sha)))

        suspend fun commitDiff(sha: String, path: String = ""): String =
            json.decodeFromString<dev.sergiomoral.loro.data.GitCommitDiff>(
                getJson(base, token, "/git/commit-diff?" + query("workdir" to project, "commit" to sha, "path" to path))).diff

        suspend fun branchAt(name: String, commit: String, switch: Boolean) {
            val payload = JsonObject(fields("workdir" to project, "name" to name, "commit" to commit) + ("switch" to JsonPrimitive(switch)))
            postJson(base, token, "/git/branch/at", payload.toString())
        }

        suspend fun deleteBranch(name: String) = git("/git/branch/delete", "name" to name)

        suspend fun push() = git("/git/push")

        /** 52: the turns of a conversation that changed the project, newest first. */
        suspend fun checkpoints(conversationId: String): dev.sergiomoral.loro.data.CheckpointList =
            json.decodeFromString(getJson(base, token, "/turns/checkpoints?" + query("conversation_id" to conversationId, "workdir" to project)))

        suspend fun restoreCheckpoint(conversationId: String, index: Int, reason: String = ""): dev.sergiomoral.loro.data.CheckpointRestored {
            val payload = JsonObject(fields("workdir" to project, "conversation_id" to conversationId) + ("index" to JsonPrimitive(index)) +
                (if (reason.isBlank()) emptyMap() else mapOf("reason" to JsonPrimitive(reason))))
            return json.decodeFromString(postJson(base, token, "/turns/restore", payload.toString()))
        }

        /** CAP-16: the pull request of the branch with its CI checks. */
        suspend fun pullRequest(): dev.sergiomoral.loro.data.PullRequestStatus =
            json.decodeFromString(getJson(base, token, "/git/pr?" + query("workdir" to project)))

        suspend fun createPullRequest(title: String) = git("/git/pr", "title" to title)

        suspend fun mergePullRequest() = git("/git/pr/merge", "method" to "squash")

        suspend fun commitFiles(commit: String): GitCommitFiles =
            json.decodeFromString(getJson(base, token, "/git/commit-files?" + query("workdir" to project, "commit" to commit)))

        suspend fun stage(path: String, staged: Boolean) {
            val payload = JsonObject(fields("workdir" to project, "path" to path) + ("staged" to JsonPrimitive(staged)))
            postJson(base, token, "/git/stage", payload.toString())
        }

        /** Discards unstaged changes of a tracked file, or deletes an untracked one. */
        suspend fun discard(path: String) {
            postJson(base, token, "/git/revert", fields("workdir" to project, "path" to path).toString())
        }

        private suspend fun git(route: String, vararg values: Pair<String, String>) {
            postJson(base, token, route, fields("workdir" to project, *values).toString())
        }

        /** `action` is "fetch" or "pull" (fast-forward only). */
        suspend fun remote(action: String) = git("/git/remote", "action" to action)

        /** `action` is "push", "pop" or "drop"; `saved` is the one acted on. */
        suspend fun stash(action: String, saved: GitStash? = null) =
            git("/git/stash", "action" to action, "ref" to saved?.ref.orEmpty(), "id" to saved?.id.orEmpty())

        /** Stages, unstages or discards one block of a file. */
        suspend fun hunk(path: String, hunk: String, action: String) =
            git("/git/hunk", "path" to path, "hunk" to hunk, "action" to action)

        /** `action` is "add" (a copy on `branch`) or "remove" (the one at `path`). */
        suspend fun worktree(action: String, branch: String = "", path: String = "") =
            git("/git/worktree", "action" to action, "branch" to branch, "path" to path)

        suspend fun branch(name: String, create: Boolean) {
            val payload = JsonObject(fields("workdir" to project, "branch" to name) + ("create" to JsonPrimitive(create)))
            postJson(base, token, "/git/branch", payload.toString())
        }

        suspend fun list(
            path: String, search: String, hidden: Boolean, offset: Int = 0, sort: String = "name",
        ): WorkspaceListing = json.decodeFromString(getJson(base, token, "/workspace/files?" +
            query("path" to path, "q" to search, "hidden" to hidden.toString(), "offset" to offset.toString(), "sort" to sort)))

        /** A copy next to the original. */
        suspend fun duplicate(path: String) {
            postJson(base, token, "/workspace/duplicate", fields("path" to path).toString())
        }

        suspend fun text(path: String): WorkspaceText =
            json.decodeFromString(getJson(base, token, "/workspace/text?" + query("path" to path)))

        suspend fun save(path: String, content: String, revision: String): WorkspaceRevision =
            json.decodeFromString(postJson(
                base, token, "/workspace/text",
                fields("path" to path, "content" to content, "revision" to revision).toString(), "PUT",
            ))

        suspend fun attach(path: String): UploadedImage =
            json.decodeFromString(postJson(base, token, "/workspace/attach", fields("path" to path).toString()))

        suspend fun create(path: String, directory: Boolean) {
            val payload = JsonObject(fields("path" to path) + ("directory" to JsonPrimitive(directory)))
            postJson(base, token, "/workspace/create", payload.toString())
        }

        suspend fun rename(path: String, destination: String) {
            postJson(base, token, "/workspace/move", fields("path" to path, "destination" to destination).toString())
        }

        /** True when it went to the computer's Trash; false when it was removed for good (FSG-19). */
        suspend fun delete(path: String): Boolean {
            val answer = json.parseToJsonElement(postJson(base, token, "/workspace/delete", fields("path" to path).toString()))
            return answer.jsonObject["trashed"]?.jsonPrimitive?.booleanOrNull != false
        }

        suspend fun download(context: Context, destination: Uri, paths: List<String>, archive: Boolean) =
            withContext(Dispatchers.IO) {
                val url = base.trim().trimEnd('/')
                val request = if (!archive && paths.size == 1) {
                    Request.Builder().url("$url/workspace/download?" + query("path" to paths.single()))
                } else {
                    val payload = JsonObject(fields() + ("paths" to JsonArray(paths.map { JsonPrimitive(it) })))
                    Request.Builder().url("$url/workspace/archive")
                        .post(payload.toString().toRequestBody("application/json".toMediaType()))
                }
                client.newCall(request.header("Authorization", "Bearer $token").build()).executeCancellable().use { response ->
                    if (!response.isSuccessful) throw IOException(tr("Download failed (HTTP ${response.code})."))
                    val input = response.body?.byteStream() ?: throw IOException(tr("The server did not return the file."))
                    val output = context.contentResolver.openOutputStream(destination, "w")
                        ?: throw IOException(tr("Could not open the destination."))
                    output.use { input.copyTo(it) }
                }
            }

        /**
         * False when the name is taken and `conflict` is "fail" ("replace" or "rename" decide otherwise).
         * `parents` creates the subfolders of a folder being uploaded.
         */
        suspend fun upload(
            context: Context, source: Uri, name: String, folder: String,
            conflict: String = "fail", parents: Boolean = false,
        ): Boolean =
            withContext(Dispatchers.IO) {
                val body = ContentUriBody(context.contentResolver, source, "application/octet-stream".toMediaType()) {
                    tr("Could not read $name.")
                }
                val multipart = MultipartBody.Builder().setType(MultipartBody.FORM)
                    .addFormDataPart("files", name, body).build()
                val request = Request.Builder()
                    .url(base.trim().trimEnd('/') + "/workspace/upload?" +
                        query("path" to folder, "conflict" to conflict, "parents" to parents.toString()))
                    .header("Authorization", "Bearer $token").post(multipart).build()
                client.newCall(request).executeCancellable().use {
                    if (!it.isSuccessful && it.code != 409) throw IOException(tr("Could not upload $name (HTTP ${it.code})."))
                    it.isSuccessful
                }
            }
    }

    /** [conversationId]: whose turn `activeRun` describes (by default, the chat the server session is on). */
    /**
     * `/status`; [conversationId] says whose turn `activeRun` describes. A new chat without an id yet passes its
     * [workdir] instead: then `activeRun` is only the new conversation working there, never another client's chat.
     */
    suspend fun fetchStatus(baseUrl: String, token: String, conversationId: String? = null, workdir: String? = null, engine: String? = null): StatusResponse {
        val query = conversationQuery(conversationId, "?").ifEmpty {
            workdir?.takeIf { it.isNotBlank() }?.let { "?workdir=${URLEncoder.encode(it, "UTF-8")}" + engine?.let { e -> "&engine=${URLEncoder.encode(e, "UTF-8")}" }.orEmpty() }.orEmpty()
        }
        val raw = getJson(baseUrl, token, "/status$query")
        return json.decodeFromString(raw)
    }

    /** «It is mine»: the alert about a newly paired device stops showing. */
    suspend fun acknowledgeNewDevice(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/notices/new-device/${Uri.encode(id)}/ack", "{}")
    }

    /** Only the owner may revoke: any other device gets a 403, which the caller explains. */
    suspend fun revokeDevice(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/devices/${Uri.encode(id)}", "{}", method = "DELETE")
    }

    suspend fun fetchProjects(baseUrl: String, token: String): ProjectsResponse {
        val raw = getJson(baseUrl, token, "/projects")
        return json.decodeFromString(raw)
    }

    /** `engine`: the engine this device is looking at; the server's session is shared and may have been moved by another device. */
    private fun engineParam(engine: String?, first: Boolean = false): String =
        if (engine.isNullOrBlank()) "" else "${if (first) "?" else "&"}engine=${java.net.URLEncoder.encode(engine, "UTF-8")}"

    /** The server whose model names were already fetched: once is enough, each list brings its own later. */
    @Volatile private var namesAskedOf = ""

    suspend fun fetchModels(baseUrl: String, token: String, engine: String? = null): ModelsResponse {
        val raw = getJson(baseUrl, token, "/models${engineParam(engine, first = true)}")
        // The names of the other engines' models too, for the cards that only hold an id (an older server has none).
        if (namesAskedOf != baseUrl) catchingNonCancellation { json.decodeFromString<dev.sergiomoral.loro.data.KnownModelNames>(getJson(baseUrl, token, "/models/names")) }
            .onSuccess { ModelNames.learn(it); namesAskedOf = baseUrl }
        return json.decodeFromString<ModelsResponse>(raw).also { ModelNames.learn(it.models) }
    }

    suspend fun fetchConversations(baseUrl: String, token: String, limit: Int = 20, engine: String? = null): ConversationsResponse {
        val raw = getJson(baseUrl, token, "/conversations?limit=$limit${engineParam(engine)}")
        return json.decodeFromString(raw)
    }

    suspend fun searchConversations(
        baseUrl: String,
        token: String,
        query: String,
        limit: Int = 25,
        allEngines: Boolean = false
    ): ConversationsResponse {
        val encoded = java.net.URLEncoder.encode(query, "UTF-8")
        val scope = if (allEngines) "&all_engines=true" else ""
        val raw = getJson(baseUrl, token, "/conversations/search?q=$encoded&limit=$limit$scope")
        return json.decodeFromString(raw)
    }

    suspend fun fetchDesktopConversations(baseUrl: String, token: String, limit: Int = 30): DesktopConversationsResponse {
        val raw = getJson(baseUrl, token, "/conversations/desktop?limit=$limit")
        return json.decodeFromString(raw)
    }

    suspend fun importDesktopConversation(
        baseUrl: String,
        token: String,
        conversationId: String
    ): ImportConversationResponse {
        val payload = buildJsonObject {
            put("conversation_id", JsonPrimitive(conversationId))
        }.toString()
        val raw = postJson(baseUrl, token, "/conversations/import", payload)
        return json.decodeFromString(raw)
    }

    suspend fun fetchInbox(baseUrl: String, token: String): dev.sergiomoral.loro.data.InboxResponse {
        return json.decodeFromString(getJson(baseUrl, token, "/inbox"))
    }

    /** What has happened, newest first; `before` is the `next` of the page already shown. */
    suspend fun fetchActivity(baseUrl: String, token: String, before: String? = null): dev.sergiomoral.loro.data.ActivityResponse {
        val query = if (before.isNullOrBlank()) "" else "?before=${URLEncoder.encode(before, "UTF-8")}"
        return json.decodeFromString(getJson(baseUrl, token, "/activity$query"))
    }

    /** The number on the «Waiting for you» badges (servers without it answer 404). */
    suspend fun fetchInboxCount(baseUrl: String, token: String): Int {
        return json.parseToJsonElement(getJson(baseUrl, token, "/inbox/count")).jsonObject["count"]?.jsonPrimitive?.intOrNull ?: 0
    }

    suspend fun fetchUsage(baseUrl: String, token: String, engine: String? = null, model: String = ""): UsageResponse {
        val extra = if (model.isBlank()) "" else "&model=${URLEncoder.encode(model, "UTF-8")}"
        val path = if (engine.isNullOrBlank()) "/usage" else "/usage?engine=${URLEncoder.encode(engine, "UTF-8")}$extra"
        val raw = getJson(baseUrl, token, path)
        val usage: UsageResponse = json.decodeFromString(raw)
        return usage.copy(countsOnServer = json.parseToJsonElement(raw).jsonObject.containsKey("available_percent"))
    }

    /** Quotas of every installed engine (servers older than this endpoint answer 404). */
    suspend fun fetchAllUsage(baseUrl: String, token: String): AllUsageResponse {
        val raw = getJson(baseUrl, token, "/usage/all")
        return json.decodeFromString(raw)
    }

    /**
     * Download an attachment of the server with the pinned client and the token in the header (never in the URL).
     * Returns null for another host, a failed request or a file over [maxBytes].
     */
    suspend fun downloadAttachment(baseUrl: String, token: String, url: String, maxBytes: Long = 25L * 1024 * 1024): ByteArray? =
        withContext(Dispatchers.IO) {
            if (!url.startsWith(baseUrl.trim().trimEnd('/') + "/")) return@withContext null // never send the token elsewhere
            val req = Request.Builder().url(url).header("Authorization", "Bearer $token").build()
            runCatching {
                client.newCall(req).executeCancellable().use { resp ->
                    if (!resp.isSuccessful) return@use null
                    val source = resp.body?.source() ?: return@use null
                    source.request(maxBytes + 1)
                    if (source.buffer.size > maxBytes) null else source.readByteArray()
                }
            }.getOrNull()
        }

    suspend fun orchestratorSettings(baseUrl: String, token: String): OrchestratorSettings =
        json.decodeFromString(getJson(baseUrl, token, "/orchestrator"))

    suspend fun orchestratorModels(baseUrl: String, token: String, engine: String): ModelsResponse =
        json.decodeFromString<ModelsResponse>(getJson(baseUrl, token, "/orchestrator/models/${Uri.encode(engine)}")).also { ModelNames.learn(it.models) }

    suspend fun saveOrchestratorProfile(baseUrl: String, token: String, profile: OrchestratorProfile): OrchestratorSettings =
        json.decodeFromString(postJson(baseUrl, token, "/orchestrator/profile", json.encodeToString(profile), method = "PUT"))

    suspend fun createOrchestratorProfile(baseUrl: String, token: String, name: String, profile: OrchestratorProfile) {
        postJson(baseUrl, token, "/orchestrator/profiles", buildJsonObject {
            put("name", JsonPrimitive(name)); put("activate", JsonPrimitive(true))
            put("profile", json.encodeToJsonElement(OrchestratorProfile.serializer(), profile.copy(name = name)))
        }.toString())
    }

    suspend fun renameOrchestratorProfile(baseUrl: String, token: String, id: String, name: String) {
        postJson(baseUrl, token, "/orchestrator/profiles/${Uri.encode(id)}",
            buildJsonObject { put("name", JsonPrimitive(name)) }.toString(), method = "PUT")
    }

    suspend fun activateOrchestratorProfile(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/orchestrator/profiles/${Uri.encode(id)}/activate", "{}")
    }

    suspend fun deleteOrchestratorProfile(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/orchestrator/profiles/${Uri.encode(id)}", "{}", method = "DELETE")
    }

    suspend fun restoreOrchestratorVersion(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/orchestrator/versions/${Uri.encode(id)}/restore", "{}")
    }

    suspend fun ackOrchestratorExternalChange(baseUrl: String, token: String) {
        postJson(baseUrl, token, "/orchestrator/external-change/ack", "{}")
    }

    suspend fun acceptOrchestratorProposal(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/orchestrator/proposals/${Uri.encode(id)}/accept",
            buildJsonObject { put("activate", JsonPrimitive(false)) }.toString())
    }

    suspend fun dismissOrchestratorProposal(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/orchestrator/proposals/${Uri.encode(id)}/dismiss", "{}")
    }

    suspend fun contextOptions(baseUrl: String, token: String, conversationId: String?): ContextOptionsResponse {
        val query = if (conversationId.isNullOrBlank()) "" else "?conversation_id=${URLEncoder.encode(conversationId, "UTF-8")}"
        return json.decodeFromString(getJson(baseUrl, token, "/context-options$query"))
    }

    /** `scope`: "general", "conversation" (needs the id) or "new" (the next new conversation). Empty options clear it. */
    suspend fun saveContextOptions(baseUrl: String, token: String, scope: String, conversationId: String?, options: ContextPartial?) {
        val body = buildJsonObject {
            put("scope", JsonPrimitive(scope))
            put("conversation_id", JsonPrimitive(conversationId.orEmpty()))
            put("options", if (options == null) buildJsonObject {} else json.encodeToJsonElement(ContextPartial.serializer(), options))
        }.toString()
        postJson(baseUrl, token, "/context-options", body, method = "PUT")
    }

    suspend fun orchestrations(baseUrl: String, token: String): OrchestrationList =
        json.decodeFromString(getJson(baseUrl, token, "/orchestrations"))

    suspend fun orchestration(baseUrl: String, token: String, id: String): OrchestrationDetail =
        json.decodeFromString(getJson(baseUrl, token, "/orchestrations/${URLEncoder.encode(id, "UTF-8")}"))

    /** ORQ-VISTA: the «Live view» of an orchestration (graph, home, cards and team conversation). */
    suspend fun orchestrationLive(baseUrl: String, token: String, id: String): dev.sergiomoral.loro.data.OrchestrationLiveView =
        json.decodeFromString(getJson(baseUrl, token, "/orchestrations/${URLEncoder.encode(id, "UTF-8")}/live"))

    /** SUB-1: the subagents of a conversation in the shape of the live view (read only). */
    suspend fun conversationTeam(baseUrl: String, token: String, id: String, engine: String): dev.sergiomoral.loro.data.OrchestrationLiveView =
        json.decodeFromString(getJson(baseUrl, token,
            "/conversations/${URLEncoder.encode(id, "UTF-8")}/team?engine=${URLEncoder.encode(engine, "UTF-8")}"))

    /** SUB-1: the actions of one subagent for its card. */
    suspend fun conversationTeamActivity(
        baseUrl: String, token: String, id: String, taskId: String, engine: String,
    ): dev.sergiomoral.loro.data.ConversationTeamActivity =
        json.decodeFromString(getJson(baseUrl, token,
            "/conversations/${URLEncoder.encode(id, "UTF-8")}/team/tasks/${URLEncoder.encode(taskId, "UTF-8")}/activity" +
                "?engine=${URLEncoder.encode(engine, "UTF-8")}"))

    /** 58: the orchestration as a self-contained HTML report (`html`) or its execution diagram (`svg`). */
    suspend fun exportOrchestration(baseUrl: String, token: String, id: String, format: String): ByteArray =
        getJson(baseUrl, token, "/orchestrations/${URLEncoder.encode(id, "UTF-8")}/export?format=${URLEncoder.encode(format, "UTF-8")}")
            .toByteArray()

    suspend fun deleteOrchestration(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/orchestrations/${URLEncoder.encode(id, "UTF-8")}", "{}", method = "DELETE")
    }

    /** The body of one turn of /orchestrations/stream. */
    @Suppress("LongParameterList")
    private fun orchestrationTurnBody(
        id: String?, prompt: String?, workdir: String?, goal: String?, source: Pair<String, String>?,
        imageIds: List<String>, kind: String, confirmPrincipalChange: Boolean, planId: String,
        versions: Pair<Int, String>? = null,
    ): String = buildJsonObject {
        id?.let { put("orchestration_id", JsonPrimitive(it)) }
        prompt?.let { put("prompt", JsonPrimitive(it)) }
        workdir?.let { put("workdir", JsonPrimitive(it)) }
        goal?.let { put("goal", JsonPrimitive(it)) }
        if (kind.isNotBlank()) put("kind", JsonPrimitive(kind))
        if (confirmPrincipalChange) put("confirm_principal_change", JsonPrimitive(true))
        versions?.let { (count, check) ->  // 67: how many versions and the check run in each copy
            put("count", JsonPrimitive(count))
            if (check.isNotBlank()) put("verification", JsonPrimitive(check))
        }
        if (planId.isNotBlank()) {  // 73: «Go ahead» with this plan
            put("plan_action", JsonPrimitive("approve"))
            put("plan_id", JsonPrimitive(planId))
        }
        if (imageIds.isNotEmpty()) put("image_ids", kotlinx.serialization.json.JsonArray(imageIds.map { JsonPrimitive(it) }))
        source?.let { (engine, cid) ->
            put("source", buildJsonObject {
                put("engine", JsonPrimitive(engine))
                put("conversation_id", JsonPrimitive(cid))
            })
        }
    }.toString()

    suspend fun streamOrchestration(
        baseUrl: String, token: String, id: String?, prompt: String?, workdir: String?, reattach: Boolean,
        goal: String? = null, source: Pair<String, String>? = null, imageIds: List<String> = emptyList(),
        afterSeq: Int = 0,
        kind: String = "",
        confirmPrincipalChange: Boolean = false,
        planId: String = "",
        versions: Pair<Int, String>? = null,
        onEvent: (OrchestrationEvent, String) -> Unit,
    ) = withContext(Dispatchers.IO) {
        val path = if (reattach) "/orchestrations/${URLEncoder.encode(requireNotNull(id), "UTF-8")}/events?after_seq=$afterSeq" else "/orchestrations/stream"
        val builder = Request.Builder().url("${baseUrl.trim().trimEnd('/')}$path")
            .header("Authorization", "Bearer $token").header("Accept", "text/event-stream")
        val request = if (reattach) builder.get().build() else {
            val body = orchestrationTurnBody(id, prompt, workdir, goal, source, imageIds, kind, confirmPrincipalChange, planId, versions)
            builder.post(body.toRequestBody("application/json".toMediaType())).build()
        }
        cancelledIsNotAnError {
        client.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).build().newCall(request).executeCancellable().use { resp ->
            if (!resp.isSuccessful) {
                val text = resp.body?.string().orEmpty()
                val problem = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull()
                if (resp.code == 409 && problem?.get("code")?.jsonPrimitive?.content == "principal_changed") {
                    throw PrincipalChangedException(problem["to"]?.jsonPrimitive?.content.orEmpty())
                }
                if (resp.code == 409 && resp.loroErrorCode() == "orchestration_working") {
                    throw OrchestrationWorkingException()
                }
                throw IOException("HTTP ${resp.code}: ${text.take(MAX_ERROR_BODY)}")
            }
            val source = resp.body?.source() ?: return@use
            while (true) {
                val line = source.readUtf8Line() ?: break
                coroutineContext.ensureActive()  // ADR-03: a cancelled stream delivers nothing more
                if (!line.startsWith("data: ")) continue
                val raw = line.removePrefix("data: ")
                val event = runCatching { json.decodeFromString<OrchestrationEvent>(raw) }.getOrNull() ?: continue
                onEvent(event, raw)
                if (event.type == "done" || event.type == "error" || event.type == "cancelled") break
            }
        }
        }
    }

    /**
     * The events of the running chat turn, from the first one (CONV-05): used to rebuild the reply after a drop,
     * so nothing is shown twice and nothing is missing. Throws when there is no running turn (HTTP 410).
     */
    suspend fun streamCurrentRun(
        baseUrl: String, token: String, conversationId: String?, onEvent: (WsEvent) -> Unit,
    ) = withContext(Dispatchers.IO) {
        val path = "/runs/current/events?after_seq=0" + conversationQuery(conversationId, "&")
        val request = Request.Builder().url("${baseUrl.trim().trimEnd('/')}$path")
            .header("Authorization", "Bearer $token").header("Accept", "text/event-stream").get().build()
        cancelledIsNotAnError {
        client.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS).build().newCall(request).executeCancellable().use { resp ->
            if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}")
            val source = resp.body?.source() ?: return@use
            while (true) {
                val line = source.readUtf8Line() ?: break
                coroutineContext.ensureActive()  // ADR-03: a cancelled stream delivers nothing more
                if (!isActive) break  // a newer replay took over: this one must not keep writing
                if (!line.startsWith("data: ")) continue
                val event = runCatching { json.decodeFromString<WsEvent>(line.removePrefix("data: ")) }.getOrNull() ?: continue
                onEvent(event)
                if (event.type == "done" || event.type == "error" || event.type == "cancelled") break
            }
        }
        }
    }

    /** Stops the running agent turn over plain HTTP (works even when the WebSocket is down). */
    // --- Relays between engines ---

    suspend fun handoffPreview(baseUrl: String, token: String, engine: String, conversationId: String): HandoffPreview {
        val body = buildJsonObject {
            put("engine", JsonPrimitive(engine))
            put("conversation_id", JsonPrimitive(conversationId))
        }.toString()
        return json.decodeFromString(postJson(baseUrl, token, "/tasks/handoff-preview", body))
    }

    suspend fun prepareRelay(
        baseUrl: String, token: String, requestId: String, sourceEngine: String, sourceConversationId: String,
        targetEngine: String, goal: String, packet: String, workdir: String, targetModel: String = "",
    ): RelayState {
        val body = buildJsonObject {
            put("request_id", JsonPrimitive(requestId))
            put("source_engine", JsonPrimitive(sourceEngine))
            put("source_conversation_id", JsonPrimitive(sourceConversationId))
            put("target_engine", JsonPrimitive(targetEngine))
            put("title", JsonPrimitive(goal.take(120)))
            put("goal", JsonPrimitive(goal.take(4000)))
            put("approved_packet", JsonPrimitive(packet))
            put("target_workdir", JsonPrimitive(workdir))
            if (targetModel.isNotBlank()) put("target_model", JsonPrimitive(targetModel))
        }.toString()
        return json.decodeFromString(postJson(baseUrl, token, "/tasks/relays", body))
    }

    suspend fun aptitudeSuggestions(baseUrl: String, token: String): dev.sergiomoral.loro.data.AptitudeSuggestions =
        json.decodeFromString(getJson(baseUrl, token, "/orchestrator/suggestions"))

    suspend fun applyAptitude(baseUrl: String, token: String, executorId: String, area: String, value: Int, profileId: String = "") {
        postJson(baseUrl, token, "/orchestrator/suggestions/apply", buildJsonObject {
            put("executor_id", JsonPrimitive(executorId)); put("area", JsonPrimitive(area)); put("value", JsonPrimitive(value))
            if (profileId.isNotBlank()) put("profile_id", JsonPrimitive(profileId))
        }.toString())
    }

    suspend fun dismissAptitude(baseUrl: String, token: String, executorId: String, area: String) {
        postJson(baseUrl, token, "/orchestrator/suggestions/dismiss", buildJsonObject {
            put("executor_id", JsonPrimitive(executorId)); put("area", JsonPrimitive(area))
        }.toString())
    }

    /** An adjustment row of «Activity»: applied or ignored with the same endpoints as the orchestrator's settings. */
    suspend fun decideAdjustment(baseUrl: String, token: String, action: dev.sergiomoral.loro.data.InboxAction, apply: Boolean) {
        if (action.type == "capability") {
            decideCapability(baseUrl, token, dev.sergiomoral.loro.data.CapabilitySuggestion(
                executorId = action.executorId, project = action.project, capability = action.capability), apply, action.profileId)
        } else if (apply) applyAptitude(baseUrl, token, action.executorId, action.area, action.value, action.profileId)
        else dismissAptitude(baseUrl, token, action.executorId, action.area)
    }

    /** C-55: accept (`apply`) or dismiss a capability that passed Loro's test. */
    suspend fun decideCapability(
        baseUrl: String, token: String, sug: dev.sergiomoral.loro.data.CapabilitySuggestion, apply: Boolean, profileId: String = "",
    ) {
        postJson(baseUrl, token, "/orchestrator/suggestions/capability/${if (apply) "apply" else "dismiss"}", buildJsonObject {
            put("executor_id", JsonPrimitive(sug.executorId)); put("project", JsonPrimitive(sug.project))
            put("capability", JsonPrimitive(sug.capability))
            if (profileId.isNotBlank()) put("profile_id", JsonPrimitive(profileId))
        }.toString())
    }

    /** 67: who would make each version now and their quota, for the confirmation of «Several versions». */
    suspend fun versionsPreview(baseUrl: String, token: String, workdir: String?, orchestrationId: String?):
        dev.sergiomoral.loro.data.VersionsPreview {
        val query = listOf("count" to "3", "workdir" to workdir.orEmpty(), "orchestration_id" to orchestrationId.orEmpty())
            .joinToString("&") { (k, v) -> "$k=${URLEncoder.encode(v, "UTF-8")}" }
        return json.decodeFromString(getJson(baseUrl, token, "/orchestrator/versions/preview?$query"))
    }

    /** 67: «Apply this one» ([version] ≥ 1) or «Discard all» ([version] = 0); the set as it is now. */
    suspend fun resolveVersions(baseUrl: String, token: String, id: String, setId: String, version: Int):
        dev.sergiomoral.loro.data.VersionsResolved {
        val base = "/orchestrations/${URLEncoder.encode(id, "UTF-8")}/versions/${URLEncoder.encode(setId, "UTF-8")}"
        val body = if (version > 0) buildJsonObject { put("version", JsonPrimitive(version)) }.toString() else "{}"
        return json.decodeFromString(postJson(baseUrl, token, if (version > 0) "$base/apply" else "$base/discard", body))
    }

    /** 73, «Cancel»: the plan waiting for an answer is dropped; nothing of it runs. */
    suspend fun cancelOrchestrationPlan(baseUrl: String, token: String, id: String, planId: String) {
        postJson(baseUrl, token,
            "/orchestrations/${URLEncoder.encode(id, "UTF-8")}/plans/${URLEncoder.encode(planId, "UTF-8")}/cancel", "{}")
    }

    suspend fun rateOrchestration(baseUrl: String, token: String, id: String, positive: Boolean) {
        postJson(baseUrl, token, "/orchestrations/${URLEncoder.encode(id, "UTF-8")}/rating",
            buildJsonObject { put("positive", JsonPrimitive(positive)) }.toString())
    }

    suspend fun metrics(baseUrl: String, token: String, days: Int): dev.sergiomoral.loro.data.MetricsResponse =
        json.decodeFromString(getJson(baseUrl, token, "/metrics?days=$days"))

    suspend fun mcpConfig(baseUrl: String, token: String): dev.sergiomoral.loro.data.McpConfig =
        json.decodeFromString(getJson(baseUrl, token, "/mcp/config"))

    /** [actions] only carries the changed commands; [root] is the project they were edited for. */
    suspend fun saveMcpConfig(
        baseUrl: String,
        token: String,
        disabledTools: List<String>,
        timeout: Int,
        actions: Map<String, String>,
        root: String,
    ): dev.sergiomoral.loro.data.McpConfig {
        val body = buildJsonObject {
            put("disabled_tools", kotlinx.serialization.json.JsonArray(disabledTools.map { JsonPrimitive(it) }))
            put("action_timeout", JsonPrimitive(timeout))
            if (actions.isNotEmpty()) {
                put("actions", kotlinx.serialization.json.JsonObject(actions.mapValues { JsonPrimitive(it.value) }))
                put("root", JsonPrimitive(root))
            }
        }.toString()
        return json.decodeFromString(postJson(baseUrl, token, "/mcp/config", body, method = "PUT"))
    }

    // Checking asks every CLI and registry, and updating one can take minutes: both need long timeouts.
    private suspend fun slowRequest(baseUrl: String, token: String, path: String, method: String, jsonBody: String?): String =
        withContext(Dispatchers.IO) {
            val body = jsonBody?.toRequestBody("application/json; charset=utf-8".toMediaType())
            val req = Request.Builder()
                .url("${baseUrl.trim().trimEnd('/')}$path")
                .header("Authorization", "Bearer ${token.trim()}")
                .method(method, body)
                .build()
            val slow = client.newBuilder().readTimeout(11, java.util.concurrent.TimeUnit.MINUTES)
                .callTimeout(11, java.util.concurrent.TimeUnit.MINUTES).build()
            slow.newCall(req).executeCancellable().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}: ${text.take(200)}")
                text
            }
        }

    suspend fun updates(baseUrl: String, token: String): dev.sergiomoral.loro.data.UpdatesInfo =
        json.decodeFromString(slowRequest(baseUrl, token, "/updates", "GET", null))

    suspend fun saveUpdateRepository(baseUrl: String, token: String, repository: String): dev.sergiomoral.loro.data.UpdatesInfo {
        val body = buildJsonObject { put("repository", JsonPrimitive(repository)) }.toString()
        return json.decodeFromString(slowRequest(baseUrl, token, "/updates", "PUT", body))
    }

    suspend fun setAutoUpdate(baseUrl: String, token: String, enabled: Boolean): dev.sergiomoral.loro.data.UpdatesInfo {
        val body = buildJsonObject { put("auto_update", JsonPrimitive(enabled)) }.toString()
        return json.decodeFromString(slowRequest(baseUrl, token, "/updates", "PUT", body))
    }

    internal suspend fun getServerPrefs(baseUrl: String, token: String): dev.sergiomoral.loro.data.ServerPrefs? =
        dev.sergiomoral.loro.data.parseServerPrefs(getJson(baseUrl, token, "/config"))

    /** A partial patch of the server's settings (`artifact_kinds`, `backup_every_hours`); the answer is the whole settings. */
    internal suspend fun patchServerPrefs(baseUrl: String, token: String, name: String, value: kotlinx.serialization.json.JsonElement) =
        dev.sergiomoral.loro.data.parseServerPrefs(
            postJson(baseUrl, token, "/config", buildJsonObject { put(name, value) }.toString(), method = "PUT")
        )

    suspend fun updateEngine(baseUrl: String, token: String, engine: String): dev.sergiomoral.loro.data.EngineUpdateResult =
        json.decodeFromString(slowRequest(baseUrl, token, "/updates/engines/${Uri.encode(engine)}", "POST", "{}"))

    /** Whole task (all linked conversations) as Markdown. */
    suspend fun exportTask(baseUrl: String, token: String, taskId: String): ByteArray =
        getJson(baseUrl, token, "/tasks/${URLEncoder.encode(taskId, "UTF-8")}/export.md").toByteArray()

    suspend fun relayState(baseUrl: String, token: String, requestId: String): RelayState =
        json.decodeFromString(getJson(baseUrl, token, "/tasks/relays/${URLEncoder.encode(requestId, "UTF-8")}"))

    suspend fun taskLinks(baseUrl: String, token: String, engine: String, conversationId: String): TaskLinks? = try {
        json.decodeFromString(getJson(baseUrl, token,
            "/tasks/by-conversation?engine=${URLEncoder.encode(engine, "UTF-8")}&conversation_id=${URLEncoder.encode(conversationId, "UTF-8")}"))
    } catch (e: IOException) {
        if (e.message?.startsWith("HTTP 404") == true) null else throw e
    }

    /** Sends a client-side error to the server log (best effort, for reviewing manual tests). */
    suspend fun reportClientLog(baseUrl: String, token: String, area: String, message: String) {
        catchingNonCancellation {
            postJson(baseUrl, token, "/client/log", buildJsonObject {
                put("source", JsonPrimitive("android"))
                put("area", JsonPrimitive(area))
                put("message", JsonPrimitive(message.take(600)))
            }.toString())
        }
    }

    // --- Turns cut off by a server restart ---

    suspend fun interruptedRuns(baseUrl: String, token: String): List<dev.sergiomoral.loro.data.InterruptedRun> =
        json.decodeFromString<dev.sergiomoral.loro.data.InterruptedRunsResponse>(getJson(baseUrl, token, "/runs/interrupted")).runs

    suspend fun acknowledgeRun(baseUrl: String, token: String, runId: String) {
        postJson(baseUrl, token, "/runs/${URLEncoder.encode(runId, "UTF-8")}/acknowledge", "{}")
    }

    /** Whether the open project's conversations may share its folder. */
    suspend fun getProjectSharing(baseUrl: String, token: String): ProjectSharing =
        json.decodeFromString(getJson(baseUrl, token, "/projects/sharing"))

    suspend fun setProjectSharing(baseUrl: String, token: String, path: String, shared: Boolean): ProjectSharing =
        json.decodeFromString(
            postJson(baseUrl, token, "/projects/sharing", buildJsonObject {
                put("path", JsonPrimitive(path))
                put("shared", JsonPrimitive(shared))
            }.toString(), method = "PUT")
        )

    suspend fun delegationDetail(baseUrl: String, token: String, orchestrationId: String, delegationId: String): DelegationDetail =
        json.decodeFromString(getJson(baseUrl, token,
            "/orchestrations/${URLEncoder.encode(orchestrationId, "UTF-8")}/delegations/${URLEncoder.encode(delegationId, "UTF-8")}"))

    /** C-67: the whole text of one line of an orchestration's team conversation (the live view clips long ones). */
    suspend fun orchestrationMessage(baseUrl: String, token: String, orchestrationId: String, seq: Int): String {
        val obj = json.parseToJsonElement(getJson(baseUrl, token,
            "/orchestrations/${URLEncoder.encode(orchestrationId, "UTF-8")}/messages/$seq")).jsonObject
        return obj["text"]?.jsonPrimitive?.contentOrNull.orEmpty()
    }

    suspend fun setServerLanguage(baseUrl: String, token: String, language: String) {
        postJson(baseUrl, token, "/config", buildJsonObject { put("language", JsonPrimitive(language)) }.toString(), method = "PUT")
    }

    suspend fun getSandboxTurns(baseUrl: String, token: String): Boolean {
        val obj = json.parseToJsonElement(getJson(baseUrl, token, "/config")).jsonObject
        return obj["sandbox_turns"]?.jsonPrimitive?.booleanOrNull == true
    }

    suspend fun getCopyChangesInBranch(baseUrl: String, token: String): Boolean {
        val obj = json.parseToJsonElement(getJson(baseUrl, token, "/config")).jsonObject
        return obj["copy_changes"]?.jsonPrimitive?.content == "branch"
    }

    suspend fun setCopyChangesInBranch(baseUrl: String, token: String, inBranch: Boolean) {
        postJson(baseUrl, token, "/config", buildJsonObject {
            put("copy_changes", JsonPrimitive(if (inBranch) "branch" else "approve"))
        }.toString(), method = "PUT")
    }

    suspend fun setSandboxTurns(baseUrl: String, token: String, enabled: Boolean) {
        postJson(baseUrl, token, "/config", buildJsonObject {
            put("sandbox_turns", JsonPrimitive(enabled))
        }.toString(), method = "PUT")
    }

    suspend fun applySandbox(baseUrl: String, token: String, sandboxId: String) {
        postJson(baseUrl, token, "/sandbox/${URLEncoder.encode(sandboxId, "UTF-8")}/apply", "{}")
    }

    /** `reason`: the owner's optional «Why?» (kept only with «Propose rules from my corrections»). */
    suspend fun discardSandbox(baseUrl: String, token: String, sandboxId: String, reason: String = "") {
        val body = if (reason.isBlank()) "{}" else buildJsonObject { put("reason", JsonPrimitive(reason)) }.toString()
        postJson(baseUrl, token, "/sandbox/${URLEncoder.encode(sandboxId, "UTF-8")}/discard", body)
    }

    suspend fun pairWithCode(baseUrl: String, code: String, deviceName: String, certSha256: String = ""): String =
        withContext(Dispatchers.IO) {
            val cleanPin = certSha256.trim().lowercase()
            // Never the active node's client: its pin or trust settings belong to another server (ADR-07).
            val pairClient = if (cleanPin.isNotEmpty()) buildPinnedClient(cleanPin) else baseClient
            val bodyJson = buildJsonObject {
                put("code", JsonPrimitive(code))
                put("name", JsonPrimitive(deviceName))
            }.toString()
            val url = "${baseUrl.trim().trimEnd('/')}/pair"
            val req = Request.Builder()
                .url(url)
                .post(bodyJson.toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            pairClient.newCall(req).executeCancellable().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${text.take(200)}")
                }
                val obj = json.parseToJsonElement(text).jsonObject
                obj["token"]?.jsonPrimitive?.content.orEmpty()
            }
        }

    /**
     * Starts (or, with [reattach], re-joins) a relay and delivers its SSE events until it ends.
     * The run keeps going on the server if this connection drops; call again with reattach = true.
     */
    suspend fun streamRelay(
        baseUrl: String, token: String, requestId: String, reattach: Boolean, inCopy: Boolean, onEvent: (WsEvent) -> Unit,
    ) = withContext(Dispatchers.IO) {
        val id = URLEncoder.encode(requestId, "UTF-8")
        val url = "${baseUrl.trim().trimEnd('/')}/tasks/relays/$id/${if (reattach) "events" else "stream" + if (inCopy) "?copy=true" else ""}"
        val builder = Request.Builder().url(url).header("Authorization", "Bearer $token").header("Accept", "text/event-stream")
        val request = if (reattach) builder.get().build() else builder.post(ByteArray(0).toRequestBody(null)).build()
        cancelledIsNotAnError {
        client.newBuilder().readTimeout(0, java.util.concurrent.TimeUnit.MILLISECONDS).build()
            .newCall(request).executeCancellable().use { resp ->
                if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}: ${resp.body?.string().orEmpty().take(MAX_ERROR_BODY)}")
                val source = resp.body?.source() ?: return@use
                while (true) {
                    val line = source.readUtf8Line() ?: break
                coroutineContext.ensureActive()  // ADR-03: a cancelled stream delivers nothing more
                    if (!line.startsWith("data: ")) continue
                    val event = runCatching { json.decodeFromString<WsEvent>(line.removePrefix("data: ")) }.getOrNull() ?: continue
                    onEvent(event)
                    if (event.type == "done" || event.type == "error") break
                }
            }
        }
    }

    /** Stops the turn of [conversationId]; for a new conversation without an id yet, the new turn in [workdir]. */
    suspend fun cancelRun(baseUrl: String, token: String, conversationId: String?, workdir: String) {
        val folder = "workdir=${URLEncoder.encode(workdir, "UTF-8")}"
        postJson(baseUrl, token, "/chat/cancel" + conversationQuery(conversationId, "?") +
            (if (conversationId.isNullOrBlank()) "?" else "&") + folder, "{}")
    }

    private fun conversationQuery(conversationId: String?, separator: String): String =
        if (conversationId.isNullOrBlank()) "" else "${separator}conversation_id=${URLEncoder.encode(conversationId, "UTF-8")}"

    suspend fun fetchEngines(baseUrl: String, token: String): EnginesResponse {
        val raw = getJson(baseUrl, token, "/engines")
        return json.decodeFromString(raw)
    }

    /** 54: the notes, the summary and whether the notes go with every turn, of one conversation. */
    suspend fun conversationNotes(baseUrl: String, token: String, conversationId: String): dev.sergiomoral.loro.data.ConversationNotes =
        json.decodeFromString(getJson(baseUrl, token, "/conversations/${Uri.encode(conversationId)}/notes"))

    suspend fun saveConversationNotes(
        baseUrl: String, token: String, conversationId: String, notes: String, includeNotes: Boolean,
    ): dev.sergiomoral.loro.data.ConversationNotes {
        val body = buildJsonObject {
            put("notes", JsonPrimitive(notes))
            put("include_notes", JsonPrimitive(includeNotes))
        }
        return json.decodeFromString(postJson(baseUrl, token, "/conversations/${Uri.encode(conversationId)}/notes", body.toString(), method = "PUT"))
    }

    /** [useModel] asks the engine for a small turn; otherwise the summary is made locally, for free. */
    suspend fun summarizeConversation(baseUrl: String, token: String, conversationId: String, useModel: Boolean): dev.sergiomoral.loro.data.ConversationNotes {
        val body = buildJsonObject { put("use_model", JsonPrimitive(useModel)) }
        return json.decodeFromString(postJson(baseUrl, token, "/conversations/${Uri.encode(conversationId)}/summary", body.toString()))
    }

    suspend fun regenerateConversationTitle(baseUrl: String, token: String, conversationId: String, useModel: Boolean): dev.sergiomoral.loro.data.TitleRegenerated {
        val body = buildJsonObject { put("use_model", JsonPrimitive(useModel)) }
        return json.decodeFromString(postJson(baseUrl, token, "/conversations/${Uri.encode(conversationId)}/title/regenerate", body.toString()))
    }

    suspend fun fetchDiff(
        baseUrl: String,
        token: String,
        workdir: String? = null,
        path: String? = null,
        conversationId: String? = null,
        source: String? = null,
        gitScope: String = "combined",
        engine: String? = null,
        sessionScope: String = "all",
    ): DiffResponse {
        val params = buildList {
            if (sessionScope == "last") add("session_scope=last")
            if (!engine.isNullOrBlank()) add("engine=${java.net.URLEncoder.encode(engine, "UTF-8")}")
            if (gitScope != "combined") add("git_scope=$gitScope")
            if (!workdir.isNullOrBlank()) add("workdir=${java.net.URLEncoder.encode(workdir, "UTF-8")}")
            if (!path.isNullOrBlank()) add("path=${java.net.URLEncoder.encode(path, "UTF-8")}")
            if (!conversationId.isNullOrBlank()) add("conversation_id=${java.net.URLEncoder.encode(conversationId, "UTF-8")}")
            if (!source.isNullOrBlank() && source != "auto") add("source=${java.net.URLEncoder.encode(source, "UTF-8")}")
        }.joinToString("&")
        val endpoint = if (params.isEmpty()) "/diff" else "/diff?$params"
        val raw = getJson(baseUrl, token, endpoint)
        return json.decodeFromString(raw)
    }

    suspend fun acceptSessionDiff(
        baseUrl: String,
        token: String,
        conversationId: String?,
        workdir: String?,
        path: String?,
        engine: String? = null,
    ): GitActionResponse {
        val payload = buildJsonObject {
            if (!engine.isNullOrBlank()) put("engine", JsonPrimitive(engine))
            if (!conversationId.isNullOrBlank()) put("conversation_id", JsonPrimitive(conversationId))
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
            if (!path.isNullOrBlank()) put("path", JsonPrimitive(path))
        }.toString()
        val raw = postJson(baseUrl, token, "/diff/accept", payload)
        return json.decodeFromString(raw)
    }

    suspend fun rejectSessionDiff(
        baseUrl: String,
        token: String,
        conversationId: String?,
        workdir: String?,
        path: String,
        engine: String? = null,
    ): GitActionResponse {
        val payload = buildJsonObject {
            if (!engine.isNullOrBlank()) put("engine", JsonPrimitive(engine))
            if (!conversationId.isNullOrBlank()) put("conversation_id", JsonPrimitive(conversationId))
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
            put("path", JsonPrimitive(path))
        }.toString()
        val raw = postJson(baseUrl, token, "/diff/reject", payload)
        return json.decodeFromString(raw)
    }

    suspend fun generateGitCommit(
        baseUrl: String,
        token: String,
        workdir: String?
    ): GitGenerateCommitResponse {
        val payload = buildJsonObject {
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
        }.toString()
        val raw = postJson(baseUrl, token, "/git/generate-commit", payload)
        return json.decodeFromString(raw)
    }

    suspend fun gitCommit(
        baseUrl: String,
        token: String,
        workdir: String?,
        title: String,
        description: String,
        push: Boolean
    ): GitActionResponse {
        val payload = buildJsonObject {
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
            put("title", JsonPrimitive(title))
            if (description.isNotBlank()) put("description", JsonPrimitive(description))
            put("push", JsonPrimitive(push))
        }.toString()
        val raw = postJson(baseUrl, token, "/git/commit", payload)
        return json.decodeFromString(raw)
    }

    suspend fun gitPush(baseUrl: String, token: String, workdir: String?): GitActionResponse {
        val payload = buildJsonObject {
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
        }.toString()
        val raw = postJson(baseUrl, token, "/git/push", payload)
        return json.decodeFromString(raw)
    }

    suspend fun gitRevert(baseUrl: String, token: String, workdir: String?, path: String): GitActionResponse {
        val payload = buildJsonObject {
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
            put("path", JsonPrimitive(path))
        }.toString()
        val raw = postJson(baseUrl, token, "/git/revert", payload)
        return json.decodeFromString(raw)
    }

    suspend fun fetchConversationMessages(
        baseUrl: String,
        token: String,
        conversationId: String,
        limit: Int = 60,
        engine: String? = null,
    ): ConversationMessagesResponse {
        val raw = getJson(baseUrl, token, "/conversations/${Uri.encode(conversationId)}/messages?limit=$limit${engineParam(engine)}")
        return json.decodeFromString(raw)
    }

    suspend fun deleteConversation(baseUrl: String, token: String, conversationId: String, engine: String? = null) =
        withContext(Dispatchers.IO) {
            val url = "${baseUrl.trim().trimEnd('/')}/conversations/$conversationId${engineParam(engine, first = true)}"
            val req = Request.Builder()
                .url(url)
                .header("Authorization", "Bearer $token")
                .delete()
                .build()
            client.newCall(req).executeCancellable().use { resp ->
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${resp.body?.string().orEmpty().take(MAX_ERROR_BODY)}")
                }
            }
        }

    private fun taskStateRequest(baseUrl: String, token: String, engine: String, conversationId: String): Request.Builder =
        Request.Builder()
            .url("${baseUrl.trim().trimEnd('/')}/conversations/${URLEncoder.encode(conversationId, "UTF-8")}/task-state${engineParam(engine, first = true)}")
            .header("Authorization", "Bearer $token")

    /** Where the agent said its task stands, or `null` when there is none (404: forgotten, or older than 30 days). */
    suspend fun taskState(baseUrl: String, token: String, engine: String, conversationId: String): dev.sergiomoral.loro.data.TaskState? =
        withContext(Dispatchers.IO) {
            client.newCall(taskStateRequest(baseUrl, token, engine, conversationId).get().build()).executeCancellable().use { resp ->
                val body = resp.body?.string().orEmpty()
                when {
                    resp.code == HTTP_NOT_FOUND -> null
                    !resp.isSuccessful -> throw IOException("HTTP ${resp.code}: ${body.take(MAX_ERROR_BODY)}")
                    else -> dev.sergiomoral.loro.data.parseTaskState(body)
                }
            }
        }

    /** «Forget this state»: the agent will not get it back. A state that was already gone is not an error. */
    suspend fun forgetTaskState(baseUrl: String, token: String, engine: String, conversationId: String) =
        withContext(Dispatchers.IO) {
            client.newCall(taskStateRequest(baseUrl, token, engine, conversationId).delete().build()).executeCancellable().use { resp ->
                if (!resp.isSuccessful && resp.code != HTTP_NOT_FOUND) {
                    throw IOException("HTTP ${resp.code}: ${resp.body?.string().orEmpty().take(MAX_ERROR_BODY)}")
                }
            }
        }

    suspend fun updateConversationMeta(
        baseUrl: String,
        token: String,
        conversationId: String,
        title: String? = null,
        pinned: Boolean? = null,
        archived: Boolean? = null
    ) = withContext(Dispatchers.IO) {
        val payload = buildJsonObject {
            if (title != null) put("title", JsonPrimitive(title))
            if (pinned != null) put("pinned", JsonPrimitive(pinned))
            if (archived != null) put("archived", JsonPrimitive(archived))
        }.toString()
        val url = "${baseUrl.trim().trimEnd('/')}/conversations/$conversationId"
        val body = payload.toRequestBody("application/json; charset=utf-8".toMediaType())
        val req = Request.Builder()
            .url(url)
            .header("Authorization", "Bearer $token")
            .patch(body)
            .build()
        client.newCall(req).executeCancellable().use { resp ->
            if (!resp.isSuccessful) {
                throw IOException("HTTP ${resp.code}: ${resp.body?.string().orEmpty().take(MAX_ERROR_BODY)}")
            }
        }
    }

    suspend fun updateSession(
        baseUrl: String,
        token: String,
        workdir: String? = null,
        conversationId: String? = null,
        includeConversationId: Boolean = false,
        model: String? = null,
        mode: String? = null,
        effort: String? = null,
        engine: String? = null,
        safeMode: Boolean? = null,
        newSession: Boolean = false
    ): SessionResponse {
        val payload = buildJsonObject {
            if (workdir != null) put("workdir", JsonPrimitive(workdir))
            if (model != null) put("model", JsonPrimitive(model))
            if (mode != null) put("mode", JsonPrimitive(mode))
            if (effort != null) put("effort", JsonPrimitive(effort))
            if (engine != null) put("engine", JsonPrimitive(engine))
            if (safeMode != null) put("safe_mode", JsonPrimitive(safeMode))
            if (newSession) {
                put("new_session", JsonPrimitive(true))
            } else if (includeConversationId) {
                put("conversation_id", JsonPrimitive(conversationId))
            }
        }.toString()
        val raw = postJson(baseUrl, token, "/session", payload)
        return json.decodeFromString(raw)
    }

    suspend fun compactSession(baseUrl: String, token: String, conversationId: String? = null, engine: String? = null): String {
        val payload = buildJsonObject {
            if (conversationId != null) put("conversation_id", JsonPrimitive(conversationId))
            if (!engine.isNullOrBlank()) put("engine", JsonPrimitive(engine))
        }.toString()
        return postJson(baseUrl, token, "/session/compact", payload)
    }

    suspend fun fetchTtsAudioBytes(
        baseUrl: String,
        token: String,
        text: String,
        voice: String = "es-ES-AlvaroNeural",
        rate: String = "+10%",
        pitch: String = "+0Hz"
    ): ByteArray = withContext(Dispatchers.IO) {
        val payload = buildJsonObject {
            put("text", JsonPrimitive(text))
            put("voice", JsonPrimitive(voice))
            put("rate", JsonPrimitive(rate))
            put("pitch", JsonPrimitive(pitch))
        }.toString()
        val url = "${baseUrl.trim().trimEnd('/')}/tts"
        val body = payload.toRequestBody("application/json; charset=utf-8".toMediaType())
        val req = Request.Builder()
            .url(url)
            .header("Authorization", "Bearer $token")
            .post(body)
            .build()
        client.newCall(req).executeCancellable().use { resp ->
            if (!resp.isSuccessful) {
                throw IOException("TTS HTTP ${resp.code}")
            }
            val body = resp.body ?: throw IOException("Empty TTS audio")
            if (body.contentLength() > MAX_TTS_BYTES) throw IOException("TTS audio too large")
            readAtMost(body.byteStream(), MAX_TTS_BYTES)
        }
    }

    /** The words of a WAV recording, written down by Whisper on the server. */
    suspend fun transcribe(baseUrl: String, token: String, wav: ByteArray): String = withContext(Dispatchers.IO) {
        val req = Request.Builder()
            .url("${baseUrl.trim().trimEnd('/')}/speech/transcribe")
            .header("Authorization", "Bearer $token")
            .post(wav.toRequestBody("audio/wav".toMediaType()))
            .build()
        client.newCall(req).executeCancellable().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}: ${body.take(MAX_ERROR_BODY)}")
            json.decodeFromString<Transcription>(body).text
        }
    }

    /** Speech models downloaded on the server (Whisper for dictation, a voice without internet). */
    inner class Speech(private val baseUrl: String, private val token: String) {
        suspend fun status(): SpeechStatus = json.decodeFromString(getJson(baseUrl, token, "/speech"))

        /** The voices of the Mac for the phone's language, as (id, name); empty until the voice is downloaded. */
        suspend fun voices(): List<Pair<String, String>> {
            val list = json.parseToJsonElement(getJson(baseUrl, token, "/tts/voices")).jsonObject["voices"]?.jsonArray.orEmpty()
            return list.mapNotNull { item ->
                val id = item.jsonObject["id"]?.jsonPrimitive?.content ?: return@mapNotNull null
                val name = item.jsonObject["name"]?.jsonPrimitive?.content ?: return@mapNotNull null
                if (id.startsWith("local")) id to name else null
            }
        }

        suspend fun change(model: String, download: Boolean): SpeechStatus = json.decodeFromString(
            postJson(baseUrl, token, "/speech/models/${Uri.encode(model)}", "{}", if (download) "POST" else "DELETE")
        )
    }

    suspend fun browseFs(baseUrl: String, token: String, path: String? = null): FsBrowseResponse =
        withContext(Dispatchers.IO) {
            val apiPath = if (!path.isNullOrBlank()) "/fs/browse?path=${URLEncoder.encode(path, "UTF-8")}" else "/fs/browse"
            json.decodeFromString(getJson(baseUrl, token, apiPath))
        }

    /** Creates a folder for a new project and returns its path. */
    suspend fun createFolder(baseUrl: String, token: String, parent: String, name: String, git: Boolean): String =
        withContext(Dispatchers.IO) {
            val payload = buildJsonObject {
                put("parent", JsonPrimitive(parent))
                put("name", JsonPrimitive(name))
                put("git", JsonPrimitive(git))
            }
            json.decodeFromString<CreatedFolder>(postJson(baseUrl, token, "/fs/folder", payload.toString())).path
        }

    suspend fun fetchProjectFiles(
        baseUrl: String,
        token: String,
        workdir: String?,
        query: String,
        limit: Int = 15
    ): FsFilesResponse = withContext(Dispatchers.IO) {
        val params = buildList {
            if (!workdir.isNullOrBlank()) add("workdir=${URLEncoder.encode(workdir, "UTF-8")}")
            add("q=${URLEncoder.encode(query, "UTF-8")}")
            add("limit=$limit")
        }.joinToString("&")
        json.decodeFromString(getJson(baseUrl, token, "/fs/files?$params"))
    }

    suspend fun fetchArtifact(baseUrl: String, token: String, path: String): ArtifactContentResponse =
        withContext(Dispatchers.IO) {
            val apiPath = "/fs/artifact?path=${URLEncoder.encode(path, "UTF-8")}"
            json.decodeFromString(getJson(baseUrl, token, apiPath))
        }

    /** CAP-23: the artifacts of a project, newest first. */
    suspend fun fetchProjectArtifacts(baseUrl: String, token: String, workdir: String): dev.sergiomoral.loro.data.ProjectArtifactsResponse =
        json.decodeFromString(getJson(baseUrl, token, "/artifacts?workdir=${URLEncoder.encode(workdir, "UTF-8")}"))

    /** CAP-23: takes an artifact off the list; the file stays on the disk. */
    suspend fun removeProjectArtifact(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/artifacts/${URLEncoder.encode(id, "UTF-8")}", "", method = "DELETE")
    }

    suspend fun addProject(baseUrl: String, token: String, path: String): ProjectsResponse =
        withContext(Dispatchers.IO) {
            val body = buildJsonObject { put("path", JsonPrimitive(path)) }.toString()
            json.decodeFromString(postJson(baseUrl, token, "/projects/add", body))
        }

    suspend fun execTerminal(
        baseUrl: String,
        token: String,
        command: String,
        workdir: String? = null
    ): TerminalExecResponse = withContext(Dispatchers.IO) {
        val body = buildJsonObject {
            put("command", JsonPrimitive(command))
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
        }.toString()
        json.decodeFromString(postJson(baseUrl, token, "/terminal/exec", body))
    }

    suspend fun markConversationSeen(baseUrl: String, token: String, conversationId: String) {
        withContext(Dispatchers.IO) {
            val url = "${baseUrl.trim().trimEnd('/')}/conversations/${URLEncoder.encode(conversationId, "UTF-8")}/seen"
            val req = Request.Builder()
                .url(url)
                .header("Authorization", "Bearer $token")
                .post("{}".toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            client.newCall(req).executeCancellable().close()
        }
    }

    /**
     * A file the agent left for download, streamed to [dest] without ever holding it in memory (ADR-10). It goes to a
     * temporary file and is renamed at the end, so a cut connection leaves no half-written file where a good one is
     * expected. More than [maxBytes] is refused.
     */
    suspend fun downloadFileToDisk(
        baseUrl: String, token: String, fileId: String, dest: java.io.File, maxBytes: Long = MAX_DOWNLOAD_BYTES,
    ): java.io.File = withContext(Dispatchers.IO) {
        val url = "${baseUrl.trim().trimEnd('/')}/files/${URLEncoder.encode(fileId, "UTF-8")}"
        val req = Request.Builder().url(url).header("Authorization", "Bearer $token").get().build()
        val partial = java.io.File(dest.parentFile, dest.name + ".part")
        try {
            client.newCall(req).executeCancellable().use { resp ->
                if (!resp.isSuccessful) throw IOException(tr("Could not download the file (HTTP ${resp.code})"))
                val body = resp.body ?: throw IOException(tr("Empty file"))
                if (body.contentLength() > maxBytes) throw IOException(tr("The file is too large to download here"))
                var total = 0L
                partial.outputStream().use { out ->
                    val buffer = ByteArray(64 * 1024)
                    val source = body.byteStream()
                    while (true) {
                        coroutineContext.ensureActive()
                        val read = source.read(buffer)
                        if (read < 0) break
                        total += read
                        if (total > maxBytes) throw IOException(tr("The file is too large to download here"))
                        out.write(buffer, 0, read)
                    }
                }
                if (total == 0L) throw IOException(tr("Empty file"))
            }
            if (!partial.renameTo(dest)) throw IOException(tr("Could not save the file"))
            dest
        } finally {
            partial.delete()  // still there only when something failed
        }
    }

    suspend fun uploadImages(
        context: Context,
        baseUrl: String,
        token: String,
        attachments: List<PendingAttachment>
    ): List<UploadedImage> = withContext(Dispatchers.IO) {
        if (attachments.isEmpty()) return@withContext emptyList()
        val multipart = MultipartBody.Builder().setType(MultipartBody.FORM)
        attachments.forEachIndexed { index, item ->
            val ext = item.filename.substringAfterLast('.', "jpg").lowercase()
            val mime = when (ext) {
                "png" -> "image/png"
                "webp" -> "image/webp"
                else -> "image/jpeg"
            }
            val safeName = if (item.filename.contains('.')) item.filename else "image_$index.jpg"
            // Read as it is sent, not all at once (ADR-10); a file that cannot be opened is told before anything goes.
            context.contentResolver.openInputStream(item.localUri)?.close()
                ?: throw UnreadableAttachmentException(tr("Could not read the image ${item.filename}"))
            multipart.addFormDataPart(
                "files",
                safeName,
                ContentUriBody(context.contentResolver, item.localUri, mime.toMediaType()) { tr("Could not read the image ${item.filename}") },
            )
        }
        val url = "${baseUrl.trim().trimEnd('/')}/upload"
        val req = Request.Builder()
            .url(url)
            .header("Authorization", "Bearer $token")
            .post(multipart.build())
            .build()
        client.newCall(req).executeCancellable().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                throw IOException("Upload HTTP ${resp.code}: $body")
            }
            json.decodeFromString<UploadResponse>(body).images
        }
    }

    /** Everything of [input] up to [limit] bytes; more than that is an error, not a bigger buffer. */
    private fun readAtMost(input: java.io.InputStream, limit: Long): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        val buffer = ByteArray(16 * 1024)
        var total = 0L
        while (true) {
            val read = input.read(buffer)
            if (read < 0) break
            total += read
            if (total > limit) throw IOException("TTS audio too large")
            out.write(buffer, 0, read)
        }
        return out.toByteArray()
    }

    fun evictIdleConnections() {
        runCatching { baseClient.connectionPool.evictAll() }
        val active = client
        if (active !== baseClient) {
            runCatching { active.connectionPool.evictAll() }
        }
    }

    fun connectWebSocket(
        baseUrl: String,
        token: String,
        onEvent: (WsEvent) -> Unit,
        onConnectionChanged: (Boolean, String?) -> Unit
    ) {
        webSocket?.close(1000, "Reconnecting")
        // Each socket knows its own number: a callback that fires before `webSocket` is assigned (a refused connection
        // can) is still recognised as the current one, and an old socket's late messages are dropped (ADR-11).
        val generation = socketGeneration.incrementAndGet()
        val wsUrl = buildWsUrl(baseUrl)
        // A malformed address or key (already saved) must show as a connection error, not crash the app at every start.
        val req = try {
            Request.Builder()
                .url(wsUrl)
                .header("Authorization", "Bearer $token")
                .build()
        } catch (_: IllegalArgumentException) {
            onConnectionChanged(false, "Invalid address or key")
            return
        }

        val newSocket = client.newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (generation != socketGeneration.get()) return
                onConnectionChanged(true, null)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (generation != socketGeneration.get()) return
                lastSocketMessageAtMs = System.currentTimeMillis()
                // A message that cannot be read is logged; a bug in the handler is not swallowed as if it were one (ADR-11).
                val ev = try {
                    json.decodeFromString<WsEvent>(text)
                } catch (e: SerializationException) {
                    LocalDiagnostics.log("WS", "Unreadable message: ${e.message?.take(120)}")
                    return
                }
                onEvent(ev)
            }

            // AND84-09: OkHttp calls onClosing and then onClosed for one close; the connection loss is reported once.
            private val closeReported = java.util.concurrent.atomic.AtomicBoolean(false)

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
                if (generation != socketGeneration.get()) return
                if (this@LoroApiClient.webSocket === webSocket) this@LoroApiClient.webSocket = null
                if (closeReported.compareAndSet(false, true)) onConnectionChanged(false, reason.ifBlank { null })
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (generation != socketGeneration.get()) return
                if (this@LoroApiClient.webSocket === webSocket) this@LoroApiClient.webSocket = null
                if (closeReported.compareAndSet(false, true)) onConnectionChanged(false, reason.ifBlank { null })
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (generation != socketGeneration.get()) return
                if (this@LoroApiClient.webSocket === webSocket) this@LoroApiClient.webSocket = null
                val msg = if (response?.code == 401) {
                    tr("Invalid token (401)")
                } else {
                    t.localizedMessage ?: tr("Connection error")
                }
                onConnectionChanged(false, msg)
            }
        })
        webSocket = newSocket
    }

    /** When the current socket last brought anything: a ping on coming back checks it is alive (UX-4). */
    @Volatile
    var lastSocketMessageAtMs: Long = 0L
        private set

    /** False when there is no socket to send it on. The server answers `{"type": "pong"}`. */
    fun sendPing(): Boolean = webSocket?.send("{\"type\":\"ping\"}") ?: false

    fun sendChat(
        prompt: String,
        model: String? = null,
        mode: String? = null,
        effort: String? = null,
        workdir: String? = null,
        conversationId: String? = null,
        imageIds: List<String> = emptyList(),
        engine: String? = null,
        voiceMode: Boolean = false,
        clientMessageId: String? = null,
        contractId: String = "",
    ): Boolean {
        val ws = webSocket ?: return false
        val payload = JsonObject(
            buildMap {
                put("type", JsonPrimitive("chat"))
                put("prompt", JsonPrimitive(prompt))
                if (engine != null) put("engine", JsonPrimitive(engine))
                if (model != null) put("model", JsonPrimitive(model))
                if (mode != null) put("mode", JsonPrimitive(mode))
                if (effort != null) put("effort", JsonPrimitive(effort))
                if (workdir != null) put("workdir", JsonPrimitive(workdir))
                if (conversationId != null) put("conversation_id", JsonPrimitive(conversationId))
                if (imageIds.isNotEmpty()) {
                    put("image_ids", JsonArray(imageIds.map { JsonPrimitive(it) }))
                }
                // Live: the answer is heard, so the agent keeps it short (VOZ-06).
                if (voiceMode) put("voice_mode", JsonPrimitive(true))
                // CONV-03: the server does not run the same send twice.
                if (clientMessageId != null) put("client_message_id", JsonPrimitive(clientMessageId))
                if (contractId.isNotEmpty()) put("contract_id", JsonPrimitive(contractId))  // the approved task contract
            }
        ).toString()
        return ws.send(payload)
    }

    fun sendCancel(conversationId: String?, workdir: String): Boolean {
        val ws = webSocket ?: return false
        val payload = JsonObject(
            buildMap {
                put("type", JsonPrimitive("cancel"))
                if (!conversationId.isNullOrBlank()) put("conversation_id", JsonPrimitive(conversationId))
                put("workdir", JsonPrimitive(workdir))
            }
        )
        return ws.send(payload.toString())
    }

    suspend fun postPermissionDecision(
        baseUrl: String,
        token: String,
        requestId: String,
        approved: Boolean,
        explanation: String = "",
    ) {
        val payload = buildJsonObject {
            put("request_id", JsonPrimitive(requestId))
            put("approved", JsonPrimitive(approved))
            if (explanation.isNotBlank()) put("explanation", JsonPrimitive(explanation))
        }.toString()
        val answer = postJson(baseUrl, token, "/chat/permission", payload)
        // `ok: false`: nobody was waiting for that request any more.
        check(!answer.replace(" ", "").contains("\"ok\":false")) { tr("The permission request is no longer pending") }
    }

    fun disconnect() {
        socketGeneration.incrementAndGet()  // what the closing socket still reports is not news
        webSocket?.close(1000, "Closed")
        webSocket = null
        disconnectTerminal()
    }

    fun connectTerminal(
        baseUrl: String,
        token: String,
        onChunk: (type: String, text: String, returncode: Int) -> Unit
    ) {
        disconnectTerminal()
        val wsUrl = "${socketBase(baseUrl)}/ws/terminal"
        val req = Request.Builder()
            .url(wsUrl)
            .header("Authorization", "Bearer $token")
            .build()
        termWebSocket = client.newWebSocket(req, object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                if (webSocket !== this@LoroApiClient.termWebSocket) return  // ADV-22: late lines of an earlier command are not this one's
                try {
                    val obj = json.decodeFromString<JsonObject>(text)
                    val type = (obj["type"] as? JsonPrimitive)?.content ?: ""
                    val msgText = (obj["text"] as? JsonPrimitive)?.content ?: ""
                    val rc = (obj["returncode"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 0
                    onChunk(type, msgText, rc)
                } catch (_: Exception) {
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (webSocket !== this@LoroApiClient.termWebSocket) return
                this@LoroApiClient.termWebSocket = null
                onChunk("error", t.localizedMessage ?: tr("Terminal WebSocket error"), -1)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (webSocket !== this@LoroApiClient.termWebSocket) return
                this@LoroApiClient.termWebSocket = null
                onChunk("done", "", 0)  // ADV-22: a clean close without a «done» must not leave the command «running»
            }
        })
    }

    fun sendTerminalExec(command: String, workdir: String?): Boolean {
        val ws = termWebSocket ?: return false
        val payload = buildJsonObject {
            put("type", JsonPrimitive("exec"))
            put("command", JsonPrimitive(command))
            if (!workdir.isNullOrBlank()) put("workdir", JsonPrimitive(workdir))
        }.toString()
        return ws.send(payload)
    }

    fun sendTerminalCancel(): Boolean {
        val ws = termWebSocket ?: return false
        return ws.send("""{"type":"cancel"}""")
    }

    suspend fun fetchPrompts(baseUrl: String, token: String, project: String?): SavedPromptsResponse {
        val q = if (project.isNullOrBlank()) "" else "?project=${URLEncoder.encode(project, "UTF-8")}"
        return json.decodeFromString(getJson(baseUrl, token, "/prompts$q"))
    }

    suspend fun createPrompt(baseUrl: String, token: String, title: String, content: String, project: String): SavedPromptResponse {
        val body = buildJsonObject {
            put("title", JsonPrimitive(title))
            put("content", JsonPrimitive(content))
            put("project", JsonPrimitive(project))
        }.toString()
        return json.decodeFromString(postJson(baseUrl, token, "/prompts", body))
    }

    suspend fun updatePrompt(baseUrl: String, token: String, id: String, title: String, content: String, project: String): SavedPromptResponse {
        val body = buildJsonObject {
            put("title", JsonPrimitive(title))
            put("content", JsonPrimitive(content))
            put("project", JsonPrimitive(project))
        }.toString()
        return json.decodeFromString(postJson(baseUrl, token, "/prompts/${URLEncoder.encode(id, "UTF-8")}", body, method = "PUT"))
    }

    suspend fun deletePrompt(baseUrl: String, token: String, id: String) {
        postJson(baseUrl, token, "/prompts/${URLEncoder.encode(id, "UTF-8")}", "{}", method = "DELETE")
    }

    suspend fun fetchCommands(baseUrl: String, token: String, engine: String, project: String?): SlashCommandsResponse {
        val q = "engine=${URLEncoder.encode(engine, "UTF-8")}" +
            if (project.isNullOrBlank()) "" else "&project=${URLEncoder.encode(project, "UTF-8")}"
        return json.decodeFromString(getJson(baseUrl, token, "/commands?$q"))
    }

    suspend fun cancelLocalCommands(baseUrl: String, token: String) {
        postJson(baseUrl, token, "/commands/cancel", "{}")
    }

    suspend fun dismissInboxItem(baseUrl: String, token: String, runId: String) {
        postJson(baseUrl, token, "/inbox/dismiss", buildJsonObject { put("run_id", JsonPrimitive(runId)) }.toString())
    }

    /** CAP-13: the owner answers a question of the team that reached them as a card. */
    suspend fun answerTeamQuestion(baseUrl: String, token: String, orchestrationId: String, questionId: String, answer: String) {
        postJson(baseUrl, token, "/orchestrations/${Uri.encode(orchestrationId)}/team/questions/${Uri.encode(questionId)}/answer",
            buildJsonObject { put("answer", JsonPrimitive(answer)) }.toString())
    }

    /** C-64: stop ONE running task of an orchestration, with the owner's reason ("" without one). */
    suspend fun stopTask(baseUrl: String, token: String, orchestrationId: String, taskId: String, reason: String) {
        postJson(baseUrl, token, "/orchestrations/${Uri.encode(orchestrationId)}/delegations/${Uri.encode(taskId)}/stop",
            buildJsonObject { put("reason", JsonPrimitive(reason)) }.toString())
    }

    /** «Deliver now» for a background report that did not reach the principal; a failure carries the reason. */
    suspend fun deliverPendingReport(baseUrl: String, token: String, orchestrationId: String, reportId: String) {
        postJson(baseUrl, token, "/orchestrations/${Uri.encode(orchestrationId)}/reports/${Uri.encode(reportId)}/deliver", "{}")
    }

    suspend fun runLocalCommand(baseUrl: String, token: String, command: String, engine: String, workdir: String): LocalCommandResponse {
        val body = buildJsonObject {
            put("command", JsonPrimitive(command))
            put("engine", JsonPrimitive(engine))
            put("workdir", JsonPrimitive(workdir))
        }.toString()
        return json.decodeFromString(postJson(baseUrl, token, "/commands/run", body))
    }

    internal suspend fun getKeepAwake(baseUrl: String, token: String): dev.sergiomoral.loro.data.KeepAwakeSetting? =
        dev.sergiomoral.loro.data.parseKeepAwake(getJson(baseUrl, token, "/config"))

    internal suspend fun setKeepAwake(baseUrl: String, token: String, enabled: Boolean): dev.sergiomoral.loro.data.KeepAwakeSetting? =
        dev.sergiomoral.loro.data.parseKeepAwake(
            postJson(baseUrl, token, "/config", buildJsonObject { put("keep_awake", JsonPrimitive(enabled)) }.toString(), method = "PUT")
        )

    internal suspend fun getAutomation(baseUrl: String, token: String): dev.sergiomoral.loro.data.AutomationSetting? =
        dev.sergiomoral.loro.data.parseAutomation(getJson(baseUrl, token, "/config"))

    /** A partial patch: only the switch that changed. The server answers with the whole settings. */
    internal suspend fun setCaseBank(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "case_bank", JsonPrimitive(enabled))

    internal suspend fun setStaleMemories(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "stale_memories", JsonPrimitive(enabled))

    internal suspend fun setTaskState(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "task_state", JsonPrimitive(enabled))

    internal suspend fun setDayAfter(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "day_after", JsonPrimitive(enabled))

    internal suspend fun setLearnCorrections(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "learn_corrections", JsonPrimitive(enabled))

    internal suspend fun setEngineCanary(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "engine_canary", JsonPrimitive(enabled))

    /** The last result of the compatibility check for each engine, and whether one runs now. */
    internal suspend fun getEngineCanary(baseUrl: String, token: String): dev.sergiomoral.loro.data.CanaryStatus? =
        dev.sergiomoral.loro.data.parseCanaryStatus(getJson(baseUrl, token, "/engine-canary"))

    /** «Check now»: the server runs it in the background. */
    internal suspend fun runEngineCanary(baseUrl: String, token: String) {
        postJson(baseUrl, token, "/engine-canary/run", "{}")
    }

    internal suspend fun setCrossReview(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "cross_review", JsonPrimitive(enabled))

    internal suspend fun setDayAfterEngine(baseUrl: String, token: String, engine: String) =
        patchAutomation(baseUrl, token, "day_after_engine", JsonPrimitive(engine))

    internal suspend fun setDayAfterModel(baseUrl: String, token: String, model: String) =
        patchAutomation(baseUrl, token, "day_after_model", JsonPrimitive(model))

    /** A new helper engine starts with its cheapest model: a model of the old one would not exist there. */
    internal suspend fun setHelperEngine(baseUrl: String, token: String, engine: String): dev.sergiomoral.loro.data.AutomationSetting? =
        dev.sergiomoral.loro.data.parseAutomation(
            postJson(
                baseUrl, token, "/config",
                buildJsonObject {
                    put("automation", buildJsonObject { put("helper_engine", JsonPrimitive(engine)); put("helper_model", JsonPrimitive("")) })
                }.toString(),
                method = "PUT",
            )
        )

    internal suspend fun setHelperModel(baseUrl: String, token: String, model: String) =
        patchAutomation(baseUrl, token, "helper_model", JsonPrimitive(model))

    /** Criteria proposed for a request: by the conversation's engine, or the project's own checks. */
    internal suspend fun draftContract(baseUrl: String, token: String, request: String, workdir: String, engine: String):
        dev.sergiomoral.loro.data.ContractDraft = json.decodeFromString(
            postJson(baseUrl, token, "/contracts/draft", buildJsonObject {
                put("request", JsonPrimitive(request)); put("workdir", JsonPrimitive(workdir)); put("engine", JsonPrimitive(engine))
            }.toString()))

    /** The owner approved these criteria: the id goes with the message that starts the task. */
    internal suspend fun createContract(
        baseUrl: String, token: String, criteria: List<dev.sergiomoral.loro.data.ContractCriterion>, workdir: String,
        engine: String, conversationId: String,
    ): String {
        val body = buildJsonObject {
            put("criteria", JsonArray(criteria.map { buildJsonObject { put("text", JsonPrimitive(it.text)); put("command", JsonPrimitive(it.command)) } }))
            put("workdir", JsonPrimitive(workdir)); put("engine", JsonPrimitive(engine)); put("conversation_id", JsonPrimitive(conversationId))
        }
        val answer = Json.parseToJsonElement(postJson(baseUrl, token, "/contracts", body.toString())).jsonObject
        return answer["contract"]?.jsonObject?.get("id")?.jsonPrimitive?.contentOrNull.orEmpty()
    }

    internal suspend fun setLoopWatch(baseUrl: String, token: String, enabled: Boolean) =
        patchAutomation(baseUrl, token, "loop_watch", JsonPrimitive(enabled))

    internal suspend fun setLoopAttempts(baseUrl: String, token: String, attempts: Int) =
        patchAutomation(baseUrl, token, "loop_attempts", JsonPrimitive(attempts))

    /** One whole number of the Automation section (`big_change_files`, `quota_floor`…): only that one goes to the server. */
    internal suspend fun setAutomationNumber(baseUrl: String, token: String, name: String, value: Int) =
        patchAutomation(baseUrl, token, name, JsonPrimitive(value))

    private suspend fun patchAutomation(baseUrl: String, token: String, name: String, value: JsonPrimitive): dev.sergiomoral.loro.data.AutomationSetting? =
        dev.sergiomoral.loro.data.parseAutomation(
            postJson(
                baseUrl, token, "/config",
                buildJsonObject { put("automation", buildJsonObject { put(name, value) }) }.toString(),
                method = "PUT",
            )
        )

    internal suspend fun getCaseCount(baseUrl: String, token: String, project: String): Int? =
        dev.sergiomoral.loro.data.parseCaseCount(getJson(baseUrl, token, "/cases/summary?project=${Uri.encode(project)}"))

    /** «Ask another engine to try to break it»: who reviews and whether it is of the same maker (the only one). */
    internal suspend fun askCrossReview(baseUrl: String, token: String, conversationId: String, engine: String,
                                        model: String = ""): dev.sergiomoral.loro.data.CrossReviewStart {
        val raw = postJson(baseUrl, token, "/conversations/${Uri.encode(conversationId)}/cross-review",
            buildJsonObject { put("engine", JsonPrimitive(engine)); put("model", JsonPrimitive(model)) }.toString())
        return dev.sergiomoral.loro.data.parseCrossReviewStart(raw)
    }

    internal suspend fun deleteCases(baseUrl: String, token: String, project: String) {
        postJson(baseUrl, token, "/cases?project=${Uri.encode(project)}", "{}", method = "DELETE")
    }

    /** The answer to «it repeats itself»; what the server says `delivered` (`live` or `restarted`; empty for the others). */
    internal suspend fun answerLoop(baseUrl: String, token: String, conversationId: String, action: String, text: String): String {
        val body = buildJsonObject {
            put("conversation_id", JsonPrimitive(conversationId))
            put("action", JsonPrimitive(action))
            put("text", JsonPrimitive(text))
        }.toString()
        return json.parseToJsonElement(postJson(baseUrl, token, "/runs/current/loop", body)).let { reply ->
            (reply as? JsonObject)?.get("delivered")?.let { (it as? JsonPrimitive)?.content }.orEmpty()
        }
    }

    internal suspend fun fetchPerformance(baseUrl: String, token: String): PerformanceSnapshot =
        json.decodeFromString(getJson(baseUrl, token, "/performance"))

    internal suspend fun restartEngine(baseUrl: String, token: String, engine: EngineProcess) {
        postJson(baseUrl, token, "/performance/restart-engine/${engine.pid}?started_at=${engine.startedAt}", "{}")
    }

    suspend fun fetchServerLogs(baseUrl: String, token: String): ServerLogsResponse {
        return json.decodeFromString(getJson(baseUrl, token, "/logs"))
    }

    suspend fun updateServerLogSettings(
        baseUrl: String,
        token: String,
        settings: ServerLogSettings
    ): ServerLogsResponse {
        val body = json.encodeToString(settings)
        return json.decodeFromString(postJson(baseUrl, token, "/logs/config", body, method = "PUT"))
    }

    suspend fun clearServerLogs(baseUrl: String, token: String): ServerLogsResponse {
        return json.decodeFromString(postJson(baseUrl, token, "/logs/clear", "{}"))
    }

    suspend fun downloadServerLogs(baseUrl: String, token: String): ByteArray {
        return getJson(baseUrl, token, "/logs/download").toByteArray(Charsets.UTF_8)
    }

    fun disconnectTerminal() {
        termWebSocket?.close(1000, "Closed")
        termWebSocket = null
    }
}

/** Whether [data] is a knowledge export: «loro_knowledge», or «voxnode_knowledge» from before the rename (compat). */
internal fun isKnowledgeExport(data: JsonObject?): Boolean =
    data != null && ("loro_knowledge" in data || "voxnode_knowledge" in data) // compat: old export key
