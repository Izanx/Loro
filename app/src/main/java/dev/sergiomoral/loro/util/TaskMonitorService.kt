package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.ui.endedOutOfQuota
import dev.sergiomoral.loro.ui.finishedMessage
import dev.sergiomoral.loro.ui.quotaNoticeText
import dev.sergiomoral.loro.ui.i18n.tr
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import dev.sergiomoral.loro.MainActivity
import dev.sergiomoral.loro.R
import dev.sergiomoral.loro.data.ClientPreferences
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.util.catchingNonCancellation
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

class TaskMonitorService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var monitorJob: Job? = null
    private val api = LoroApiClient()
    private var certPin = ""
    private var nodeId = ""

    /** Whether the ongoing notice asks to be a Live Update (the owner can turn the pill off). */
    private var livePill = true
    private var lockScreenNotice = true
    private var pillDetail = "Step"

    override fun onBind(intent: Intent?): IBinder? = null

    /** Android 15 cuts a data-sync service after about six hours: stop it ourselves or the app is closed. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        stopSelf(startId)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            monitorJob?.cancel()
            stopSelf()
            return START_NOT_STICKY
        }

        val baseUrl = intent?.getStringExtra(EXTRA_BASE_URL).orEmpty()
        val token = intent?.getStringExtra(EXTRA_TOKEN).orEmpty()
        val conversationId = intent?.getStringExtra(EXTRA_CONV_ID).orEmpty()
        val notifyCompleted = intent?.getBooleanExtra(EXTRA_COMPLETED, true) ?: true
        val notifyApproval = intent?.getBooleanExtra(EXTRA_APPROVAL, true) ?: true
        livePill = intent?.getBooleanExtra(EXTRA_PILL, true) ?: true
        lockScreenNotice = intent?.getBooleanExtra(EXTRA_LOCK, true) ?: true
        pillDetail = intent?.getStringExtra(EXTRA_DETAIL) ?: "Step"
        val notifyQuota = intent?.getBooleanExtra(EXTRA_QUOTA, true) ?: true
        val project = intent?.getStringExtra(EXTRA_PROJECT).orEmpty()
        fun body(message: String): String = if (project.isBlank()) message else "$project · $message"
        val certSha256 = intent?.getStringExtra(EXTRA_CERT_SHA256).orEmpty()
        certPin = certSha256
        nodeId = intent?.getStringExtra(EXTRA_NODE_ID).orEmpty()
        if (baseUrl.isBlank() || token.isBlank()) {
            stopSelf()
            return START_NOT_STICKY
        }
        dev.sergiomoral.loro.network.CarNetwork.init(this)
        api.configureTlsPinning(certSha256)

        NotificationHelper.ensureChannel(this)
        val launchIntent = Intent(this, MainActivity::class.java).apply {
            this.flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pi = PendingIntent.getActivity(
            this,
            1002,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        // The pill says only the state («Thinking…» / «Working…»); the project and the last step go in the text.
        val thinking = tr("Thinking…")
        fun detailOf(line: String): String = when {
            pillDetail == "State" -> ""
            pillDetail == "Project" || line == thinking -> project.ifBlank { if (pillDetail == "Project") "" else tr("Following the server task") }
            else -> body(line)
        }
        // The time starts when the turn started (the app says it), not when the service woke up: no jump at the first check.
        val serviceStartMs = intent?.getLongExtra(EXTRA_TURN_START, 0L)?.takeIf { it > 0 } ?: System.currentTimeMillis()
        // The time runs from the first moment (thinking included), not only once the first command shows.
        val ongoing = liveNotification(thinking, detailOf(thinking), serviceStartMs, pi)
        val notifier = getSystemService(android.app.NotificationManager::class.java)
        var shownText = ""

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(ONGOING_ID, ongoing, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(ONGOING_ID, ongoing)
        }

        monitorJob?.cancel()
        monitorJob = scope.launch {
            var sawRunning = false
            var lastNotice: Pair<Pair<String, String>, String?>? = null
            var failedChecks = 0
            var runStartedMs = serviceStartMs
            val startedMs = System.currentTimeMillis()
            while (isActive) {
                delay(3000)
                // A long run keeps being watched (AVI-02): only a whole-run ceiling ends the watch.
                if (System.currentTimeMillis() - startedMs > MAX_WATCH_MS) {
                    stopSelf()
                    break
                }
                val status = catchingNonCancellation { api.fetchStatus(baseUrl, token) }.getOrNull()
                if (status == null) {
                    failedChecks++
                    if (failedChecks >= MAX_FAILED_CHECKS) { stopSelf(); break }
                    continue
                }
                failedChecks = 0
                // The app may have come back while the request was in flight: then nothing is announced.
                ensureActive()
                val run = status.activeRun
                if (run != null && run.running) {
                    if (conversationId.isNotBlank() && run.conversationId != conversationId) continue
                    sawRunning = true
                    run.startedAt?.let { stamp ->
                        runStartedMs = runCatching { java.time.OffsetDateTime.parse(stamp).toInstant().toEpochMilli() }.getOrDefault(runStartedMs)
                    }
                    // The notice of the running task says what it does now, with the time it has been working.
                    val line = runLine(run)
                    if (line != shownText) {
                        shownText = line
                        notifier.notify(ONGOING_ID, liveNotification(if (line == thinking) thinking else tr("Working…"), detailOf(line), runStartedMs, pi))
                    }
                    val waitingFor = pendingNotice(run.pendingKind, run.status)
                    // The request id is part of the notice: a second permission must replace the buttons of the first.
                    val noticeKey = waitingFor?.let { it to run.pendingPermissionId }
                    if (notifyApproval && waitingFor != null && noticeKey != lastNotice) {
                        NotificationHelper.notifyTaskFinished(
                            this@TaskMonitorService, waitingFor.first, body(waitingFor.second),
                            conversationId = run.conversationId ?: conversationId.takeIf { it.isNotBlank() },
                            decision = true,
                            permissionRequestId = run.pendingPermissionId?.takeIf { run.pendingKind == "permission" },
                            certSha256 = certPin,
                            nodeId = nodeId,
                        )
                    }
                    lastNotice = noticeKey
                } else if (stillWorkingInBackground(status.background, conversationId)) {
                    // The principal answered but its delegations keep working: the task has not finished.
                    sawRunning = true
                } else if (sawRunning || (System.currentTimeMillis() - startedMs > 6000)) {
                    // C-59: a run that ended out of quota says so, with the reset time when the server knew it.
                    // Phone and Mac clocks may differ: only a run of no known conversation is told apart by time.
                    val since = if (conversationId.isBlank()) startedMs - CLOCK_SLACK_MS else 0L
                    val quota = endedOutOfQuota(status.recentRuns, conversationId, since)
                    if (quota != null) {
                        if (notifyQuota) NotificationHelper.notifyTaskFinished(
                            this@TaskMonitorService,
                            quotaNoticeText(quota.quotaEngineName.ifBlank { quota.quotaEngine.ifBlank { quota.engine } }, quota.resetAt),
                            body(tr("Open Loro to continue with another agent.")),
                            conversationId = quota.conversationId ?: conversationId.takeIf { it.isNotBlank() },
                        )
                    } else if (notifyCompleted) NotificationHelper.notifyTaskFinished(
                        this@TaskMonitorService, tr("Loro finished"),
                        body(finishedMessage(
                            tr("The task has finished."), tr("It took"),
                            if (runStartedMs > 0) (System.currentTimeMillis() - runStartedMs) / 1000 else null,
                        )),
                        conversationId = conversationId.takeIf { it.isNotBlank() },
                    )
                    stopSelf()
                    break
                }
            }
        }

        return START_NOT_STICKY
    }

    /**
     * The ongoing notice of the task. On Android 16 it asks to be promoted to a Live Update: a chip in the status bar (and
     * the island of the phones that show those) with the time the task has been working. Elsewhere it is an ordinary
     * notice that stays while the task lasts.
     */
    private fun liveNotification(title: String, text: String, startedMs: Long, pi: PendingIntent): android.app.Notification {
        val builder = NotificationCompat.Builder(this, "loro_tasks")
            .setSmallIcon(R.drawable.ic_stat_loro)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .setProgress(0, 0, true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setContentIntent(pi)
        if (startedMs > 0) builder.setWhen(startedMs).setShowWhen(true).setUsesChronometer(true)
        // On the lock screen only «Loro working» and the time: what it is doing (commands, paths) shows after unlocking.
        val lockScreen = NotificationCompat.Builder(this, "loro_tasks")
            .setSmallIcon(R.drawable.ic_stat_loro)
            .setContentTitle(title)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .apply { if (startedMs > 0) setWhen(startedMs).setShowWhen(true).setUsesChronometer(true) }
            .build()
        if (lockScreenNotice) builder.setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setPublicVersion(lockScreen)
        else builder.setVisibility(NotificationCompat.VISIBILITY_SECRET)
        if (livePill && Build.VERSION.SDK_INT >= 36) {
            builder.addExtras(android.os.Bundle().apply { putBoolean("android.requestPromotedOngoing", true) })
        }
        return builder.build()
    }

    /** What the run is doing, in a few words: waiting for the owner, or its last step. */
    private fun runLine(run: dev.sergiomoral.loro.data.ActiveRunInfo): String {
        pendingNotice(run.pendingKind, run.status)?.let { return it.first }
        val step = run.steps.lastOrNull { it.kind != "thought" } ?: return tr("Thinking…")
        val what = (step.label.ifBlank { step.toolName }).trim()
        val detail = tidyCommand(step.command.ifBlank { step.detail })
        return listOf(what, detail).filter { it.isNotBlank() }.joinToString(" · ").take(70).ifBlank { tr("Following the server task") }
    }

    /** A command in a few words: without the `cd folder &&` it starts with, and the home folder as «~». */
    private fun tidyCommand(raw: String): String = raw.trim().replace('\n', ' ')
        .replace(Regex("""^cd\s+\S+\s*&&\s*"""), "")
        .replace(Regex("""/Users/[^/\s]+/"""), "~/")
        .take(48)

    override fun onDestroy() {
        monitorJob?.cancel()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        private const val ONGOING_ID = 2001
        private const val MAX_WATCH_MS = 2 * 60 * 60_000L
        private const val CLOCK_SLACK_MS = 60_000L
        private const val MAX_FAILED_CHECKS = 40  // about two minutes without reaching the server
        private const val ACTION_STOP = "dev.sergiomoral.loro.ACTION_STOP_MONITOR"
        private const val EXTRA_BASE_URL = "base_url"
        private const val EXTRA_TOKEN = "token"
        private const val EXTRA_CONV_ID = "conv_id"
        private const val EXTRA_CERT_SHA256 = "cert_sha256"
        private const val EXTRA_NODE_ID = "node_id"

        private const val EXTRA_COMPLETED = "notify_completed"
        private const val EXTRA_APPROVAL = "notify_approval"
        private const val EXTRA_QUOTA = "notify_quota"
        private const val EXTRA_PILL = "live_pill"
        private const val EXTRA_LOCK = "lock_screen_notice"
        private const val EXTRA_DETAIL = "pill_detail"
        private const val EXTRA_TURN_START = "turn_start_ms"
        private const val EXTRA_PROJECT = "project_label"

        fun start(
            context: Context, baseUrl: String, token: String, conversationId: String?,
            certSha256: String, preferences: ClientPreferences, project: String, nodeId: String = "", turnStartedMs: Long = 0L,
        ) {
            val anyNotice = preferences.notifyCompleted || preferences.notifyApproval || preferences.notifyQuota
            if (baseUrl.isBlank() || token.isBlank() || !anyNotice) return
            val intent = Intent(context, TaskMonitorService::class.java).apply {
                putExtra(EXTRA_BASE_URL, baseUrl)
                putExtra(EXTRA_TOKEN, token)
                putExtra(EXTRA_CONV_ID, conversationId.orEmpty())
                putExtra(EXTRA_CERT_SHA256, certSha256)
                putExtra(EXTRA_NODE_ID, nodeId)
                putExtra(EXTRA_COMPLETED, preferences.notifyCompleted)
                putExtra(EXTRA_APPROVAL, preferences.notifyApproval)
                putExtra(EXTRA_QUOTA, preferences.notifyQuota)
                putExtra(EXTRA_PILL, preferences.livePill)
                putExtra(EXTRA_LOCK, preferences.lockScreenNotice)
                putExtra(EXTRA_DETAIL, preferences.pillDetail.name)
                putExtra(EXTRA_TURN_START, turnStartedMs)
                putExtra(EXTRA_PROJECT, project.takeUnless { preferences.privateNotifications }.orEmpty())
            }
            runCatching {
                ContextCompat.startForegroundService(context, intent)
            }
        }

        fun stop(context: Context) {
            val intent = Intent(context, TaskMonitorService::class.java).apply {
                action = ACTION_STOP
            }
            runCatching {
                context.startService(intent)
            }
        }
    }
}

/** Title and text of the notice for what the run waits for, or null when nothing needs the user. */
/** True while delegations of this conversation (any, if the watch has none) still work after the principal answered. */
internal fun stillWorkingInBackground(background: List<String>, conversationId: String): Boolean =
    if (conversationId.isBlank()) background.isNotEmpty() else conversationId in background

internal fun pendingNotice(pendingKind: String, status: String): Pair<String, String>? = when {
    isPermissionWait(pendingKind) -> tr("Loro needs approval") to tr("The agent is waiting for your decision.")
    pendingKind == "question" -> tr("Loro has a question") to tr("The agent is waiting for your answer.")
    else -> null
}

/** A permission is named by the server with a code, whatever language its status sentence is in. */
private fun isPermissionWait(pendingKind: String): Boolean = pendingKind == "permission"
