package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.ui.lastOutcome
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
    private var watchedUrl = ""
    private var watchedToken = ""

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
        if (intent?.action == ACTION_CANCEL_RUN) {
            // «Stop» on the notice: the watch goes on and tells when the task ends.
            val conversation = intent.getStringExtra(EXTRA_CONV_ID)
            val folder = intent.getStringExtra(EXTRA_WORKDIR).orEmpty()
            val url = watchedUrl
            val key = watchedToken
            if (url.isNotBlank() && key.isNotBlank()) scope.launch {
                catchingNonCancellation { api.cancelRun(url, key, conversation?.takeIf { it.isNotBlank() }, folder) }
            }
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
        val notifyError = intent?.getBooleanExtra(EXTRA_ERROR, true) ?: true
        val notifyQuota = intent?.getBooleanExtra(EXTRA_QUOTA, true) ?: true
        val project = intent?.getStringExtra(EXTRA_PROJECT).orEmpty()
        val private = intent?.getBooleanExtra(EXTRA_PRIVATE, false) ?: false
        val certSha256 = intent?.getStringExtra(EXTRA_CERT_SHA256).orEmpty()
        certPin = certSha256
        nodeId = intent?.getStringExtra(EXTRA_NODE_ID).orEmpty()
        if (baseUrl.isBlank() || token.isBlank()) {
            stopSelf()
            return START_NOT_STICKY
        }
        watchedUrl = baseUrl
        watchedToken = token
        dev.sergiomoral.loro.network.CarNetwork.init(this)
        api.configureTlsPinning(certSha256)

        NotificationHelper.ensureChannel(this)
        // The time starts when the turn started (the app says it), not when the service woke up: no jump at the first check.
        val serviceStartMs = intent?.getLongExtra(EXTRA_TURN_START, 0L)?.takeIf { it > 0 } ?: System.currentTimeMillis()
        // Until the first reading, the task the owner left running, «Thinking…».
        val first = LiveTask(key = conversationId.ifBlank { "session" }, conversationId = conversationId, workdir = "",
            project = project, engine = "", model = "", step = "", waiting = "", startedMs = serviceStartMs)
        val ongoing = liveNotification(listOf(first), emptyMap())
        val notifier = getSystemService(android.app.NotificationManager::class.java)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(ONGOING_ID, ongoing, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(ONGOING_ID, ongoing)
        }

        monitorJob?.cancel()
        watching = true
        monitorJob = scope.launch {
            var seen = emptyMap<String, LiveTask>()  // the tasks of the last reading, to tell which one ended
            val notices = mutableMapOf<String, String>()  // what each task was last announced as waiting for
            val quotas = mutableMapOf<String, QuotaReading?>()
            var quotaReadMs = 0L
            var shown = ""
            var failedChecks = 0
            val startedMs = System.currentTimeMillis()
            while (isActive) {
                delay(3000)
                // A long run keeps being watched (AVI-02): only a whole-run ceiling ends the watch.
                if (System.currentTimeMillis() - startedMs > MAX_WATCH_MS) {
                    stopWatching()
                    break
                }
                val status = catchingNonCancellation { api.fetchStatus(baseUrl, token) }.getOrNull()
                if (status == null) {
                    failedChecks++
                    if (failedChecks >= MAX_FAILED_CHECKS) { stopWatching(); break }
                    continue
                }
                failedChecks = 0
                // The app may have come back while the request was in flight: then nothing is announced.
                ensureActive()
                val now = liveTasks(status, private).associateBy { it.key }.toMutableMap()
                // An orchestration whose principal answered while its delegations still work has not finished.
                for ((key, task) in seen) {
                    if (key !in now && task.conversationId.isNotBlank() && stillWorkingInBackground(status.background, task.conversationId)) {
                        now[key] = task.copy(step = tr("Working in the background"), waiting = "", permissionId = "")
                    }
                }
                if (notifyApproval) announceWaiting(now.values, notices, status) else notices.clear()
                // Each task that ended is told on its own, with how many still work.
                for (task in LiveNotice.ended(seen, now)) {
                    notices.remove(task.key)
                    announceEnded(task, status, now.size, startedMs, EndNotices(notifyCompleted, notifyError, notifyQuota))
                }
                // A turn the server has not listed yet (it just started) is waited for a few seconds before giving up.
                if (now.isEmpty() && (seen.isNotEmpty() || System.currentTimeMillis() - startedMs > 6000)) {
                    // The turn the owner left running ended before the first reading listed it.
                    if (seen.isEmpty()) announceEnded(first, status, 0, startedMs, EndNotices(notifyCompleted, notifyError, notifyQuota))
                    stopSelf()
                    break
                }
                seen = now
                if (now.isEmpty()) continue
                // The quota of the engines in use, once a minute (the server keeps the reading: this costs no quota).
                if (System.currentTimeMillis() - quotaReadMs > QUOTA_EVERY_MS) {
                    quotaReadMs = System.currentTimeMillis()
                    readQuotas(baseUrl, token, now.values.toList(), quotas)
                }
                val tasks = now.values.toList()
                val signature = listOf(LiveNotice.title(tasks), LiveNotice.lines(tasks).joinToString("\n"),
                    LiveNotice.quotaLine(tasks, quotas), tasks.size.toString(), tasks.minOf { it.startedMs }.toString()).joinToString("|")
                if (signature != shown) {
                    shown = signature
                    notifier.notify(ONGOING_ID, liveNotification(tasks, quotas))
                }
            }
        }

        return START_NOT_STICKY
    }

    /** What a task waits for is told once per request: a second permission replaces the buttons of the first. */
    private fun announceWaiting(tasks: Collection<LiveTask>, notices: MutableMap<String, String>,
                                status: dev.sergiomoral.loro.data.StatusResponse) {
        for (task in tasks) {
            val waitingFor = if (task.waiting == "loop") loopWaitNotice(status.activeRun?.loopNotice) else pendingNotice(task.waiting)
            val key = waitingFor?.let { "${task.waiting}:${task.permissionId}" }
            if (waitingFor != null && key != notices[task.key]) {
                NotificationHelper.notifyTaskFinished(
                    this, waitingFor.first, withProject(task, waitingFor.second),
                    conversationId = task.conversationId.takeIf { it.isNotBlank() },
                    decision = true,
                    permissionRequestId = task.permissionId.takeIf { task.waiting == "permission" && it.isNotBlank() },
                    certSha256 = certPin,
                    nodeId = nodeId,
                )
            }
            if (key == null) {
                // It was answered somewhere else: its notice, with its buttons, is no longer true (B6).
                if (notices.remove(task.key) != null) NotificationHelper.dismissSeen(this, task.conversationId)
            } else notices[task.key] = key
        }
    }

    /** The quota that counts for each engine in use (the server keeps the reading: asking costs no quota). */
    private suspend fun readQuotas(baseUrl: String, token: String, tasks: List<LiveTask>, quotas: MutableMap<String, QuotaReading?>) {
        for ((engine, model) in LiveNotice.enginesInUse(tasks)) {
            quotas[engine] = catchingNonCancellation { api.fetchUsage(baseUrl, token, engine, model) }.getOrNull()?.let { usage ->
                (usage.availablePercent ?: usage.quotas.minOfOrNull { it.remainingPercent })
                    ?.let { QuotaReading(it, usage.limiting?.resetAt.orEmpty()) }
            }
        }
    }

    /** It gives up (no answer for long, or the longest watch): it is said, so silence is not taken for «still working» (B3). */
    private fun stopWatching() {
        NotificationHelper.notifyTaskFinished(
            this, tr("Loro stopped watching the task"), tr("It may go on in the computer. Open Loro to see how it is going."),
        )
        stopSelf()
    }

    private class EndNotices(val completed: Boolean, val error: Boolean, val quota: Boolean)

    private fun withProject(task: LiveTask, message: String): String =
        if (task.project.isBlank()) message else "${task.project} · $message"

    /** C-59: a task that ended out of quota says so, with the reset time; any other, that it finished and how long it took. */
    private fun announceEnded(task: LiveTask, status: dev.sergiomoral.loro.data.StatusResponse, stillRunning: Int,
                              watchStartedMs: Long, wanted: EndNotices) {
        // Phone and Mac clocks may differ: only a run of no known conversation is told apart by time.
        val since = if (task.conversationId.isBlank()) watchStartedMs - CLOCK_SLACK_MS else 0L
        val quota = endedOutOfQuota(status.recentRuns, task.conversationId, since)
        val remaining = when (stillRunning) {
            0 -> ""
            1 -> " · " + tr("1 still running")
            else -> " · " + tr("$stillRunning still running")
        }
        if (quota != null) {
            if (wanted.quota) NotificationHelper.notifyTaskFinished(
                this, quotaNoticeText(quota.quotaEngineName.ifBlank { quota.quotaEngine.ifBlank { quota.engine } }, quota.resetAt),
                withProject(task, tr("Open Loro to continue with another agent.")) + remaining,
                conversationId = quota.conversationId ?: task.conversationId.takeIf { it.isNotBlank() },
            )
            return
        }
        val seconds = if (task.startedMs > 0) (System.currentTimeMillis() - task.startedMs) / 1000 else null
        val outcome = lastOutcome(status.recentRuns, task.conversationId, since)
        if (outcome == "error") {
            if (wanted.error) NotificationHelper.notifyTaskFinished(
                this, tr("Loro — Error"), withProject(task, tr("The task ended with an error.")) + remaining,
                conversationId = task.conversationId.takeIf { it.isNotBlank() },
            )
        } else if (outcome == "cancelled") {
            if (wanted.completed) NotificationHelper.notifyTaskFinished(
                this, tr("Task stopped"), withProject(task, tr("The task was stopped.")) + remaining,
                conversationId = task.conversationId.takeIf { it.isNotBlank() },
            )
        } else if (wanted.completed) {
            NotificationHelper.notifyTaskFinished(
                this, tr("Loro finished"),
                withProject(task, finishedMessage(tr("The task has finished."), tr("It took"), seconds)) + remaining,
                conversationId = task.conversationId.takeIf { it.isNotBlank() },
            )
        }
    }

    /**
     * The ongoing notice. With one task: its project, what it does, the engine with its quota, «Open» and «Stop». With
     * several: how many, one line each (what waits for the owner first), the quota of each engine and «Open activity».
     * On Android 16 it asks to be a Live Update: a chip in the status bar with a few characters and the time. It keeps
     * the plain form (no text style, an indeterminate bar): with the big text style the island of a vivo X300 Pro
     * (OriginOS) only showed the time and opened the app instead of the notice.
     */
    private fun liveNotification(tasks: List<LiveTask>, quotas: Map<String, QuotaReading?>): android.app.Notification {
        val single = tasks.singleOrNull()
        val withStep = pillDetail == "Step"
        val title = LiveNotice.title(tasks)
        // No big text style: the island of some phones only opens the plain notice (title, text and an indeterminate
        // bar), as the one before 0.8.7 was. The engine and its quota go in the small text of the header.
        val text: String
        val quota = if (tasks.all { it.engine.isBlank() }) "" else LiveNotice.quotaLine(tasks, quotas)
        if (single != null) {
            text = LiveNotice.doing(single, withStep && pillDetail != "Project").ifBlank { quota }
        } else {
            text = LiveNotice.lines(tasks, withStep).joinToString("  ·  ")
        }
        val startedMs = tasks.minOfOrNull { it.startedMs }?.takeIf { it > 0 } ?: 0L
        val open = if (single != null) openIntent(single.conversationId, activity = false) else openIntent("", activity = true)
        val builder = NotificationCompat.Builder(this, "loro_tasks")
            .setSmallIcon(R.drawable.ic_stat_loro)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .setProgress(0, 0, true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setContentIntent(open)
        if (startedMs > 0) builder.setWhen(startedMs).setShowWhen(true).setUsesChronometer(true)
        if (quota.isNotBlank() && quota != text) builder.setSubText(quota)
        if (single != null) {
            builder.addAction(0, tr("Open"), open)
            // An orchestration is stopped from its own screen (its delegations too); a chat turn can be stopped from here.
            if (single.engine.isNotBlank() && single.engine != "orchestrator") builder.addAction(0, tr("Stop"), stopIntent(single))
        } else {
            builder.addAction(0, tr("Open activity"), open)
        }
        // On the lock screen only «Loro working» (or how many tasks) and the time: what it does shows after unlocking.
        val lockScreen = NotificationCompat.Builder(this, "loro_tasks")
            .setSmallIcon(R.drawable.ic_stat_loro)
            .setContentTitle(if (tasks.size > 1) tr("Loro: ${tasks.size} tasks running") else tr("Loro working"))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .apply { if (startedMs > 0) setWhen(startedMs).setShowWhen(true).setUsesChronometer(true) }
            .build()
        if (lockScreenNotice) builder.setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setPublicVersion(lockScreen)
        else builder.setVisibility(NotificationCompat.VISIBILITY_SECRET)
        if (livePill && Build.VERSION.SDK_INT >= 36) {
            builder.addExtras(android.os.Bundle().apply {
                putBoolean("android.requestPromotedOngoing", true)
                // Notification.EXTRA_SHORT_CRITICAL_TEXT (API 36): a few characters in the status bar chip.
                LiveNotice.chipText(tasks).takeIf { it.isNotBlank() }?.let { putString("android.shortCriticalText", it.take(10)) }
            })
        }
        return builder.build()
    }

    private fun openIntent(conversationId: String, activity: Boolean): PendingIntent {
        val launch = Intent(this, MainActivity::class.java).apply {
            this.flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            if (conversationId.isNotBlank()) putExtra(NotificationHelper.EXTRA_OPEN_CONVERSATION, conversationId)
            if (activity) putExtra(NotificationHelper.EXTRA_OPEN_ACTIVITY, true)
        }
        val code = when {
            activity -> 1003
            conversationId.isBlank() -> 1002
            else -> 1002 + conversationId.hashCode()
        }
        return PendingIntent.getActivity(this, code, launch, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    private fun stopIntent(task: LiveTask): PendingIntent {
        val stop = Intent(this, TaskMonitorService::class.java).apply {
            action = ACTION_CANCEL_RUN
            putExtra(EXTRA_CONV_ID, task.conversationId)
            putExtra(EXTRA_WORKDIR, task.workdir)
        }
        return PendingIntent.getService(this, 1004, stop, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    }

    override fun onDestroy() {
        watching = false
        monitorJob?.cancel()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        /** The background watch is running: it tells what happens, and the socket keeps quiet. */
        @Volatile
        var watching = false
            private set

        private const val ONGOING_ID = 2001
        private const val MAX_WATCH_MS = 2 * 60 * 60_000L
        private const val CLOCK_SLACK_MS = 60_000L
        private const val MAX_FAILED_CHECKS = 40  // about two minutes without reaching the server
        private const val ACTION_STOP = "dev.sergiomoral.loro.ACTION_STOP_MONITOR"
        private const val ACTION_CANCEL_RUN = "dev.sergiomoral.loro.ACTION_CANCEL_RUN"
        private const val QUOTA_EVERY_MS = 60_000L
        private const val EXTRA_WORKDIR = "workdir"
        private const val EXTRA_PRIVATE = "private_notices"
        private const val EXTRA_BASE_URL = "base_url"
        private const val EXTRA_TOKEN = "token"
        private const val EXTRA_CONV_ID = "conv_id"
        private const val EXTRA_CERT_SHA256 = "cert_sha256"
        private const val EXTRA_NODE_ID = "node_id"

        private const val EXTRA_COMPLETED = "notify_completed"
        private const val EXTRA_APPROVAL = "notify_approval"
        private const val EXTRA_QUOTA = "notify_quota"
        private const val EXTRA_ERROR = "notify_error"
        private const val EXTRA_PILL = "live_pill"
        private const val EXTRA_LOCK = "lock_screen_notice"
        private const val EXTRA_DETAIL = "pill_detail"
        private const val EXTRA_TURN_START = "turn_start_ms"
        private const val EXTRA_PROJECT = "project_label"

        fun start(
            context: Context, baseUrl: String, token: String, conversationId: String?,
            certSha256: String, preferences: ClientPreferences, project: String, nodeId: String = "", turnStartedMs: Long = 0L,
        ) {
            val anyNotice = preferences.notifyCompleted || preferences.notifyApproval || preferences.notifyQuota || preferences.notifyError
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
                putExtra(EXTRA_ERROR, preferences.notifyError)
                putExtra(EXTRA_PILL, preferences.livePill)
                putExtra(EXTRA_LOCK, preferences.lockScreenNotice)
                putExtra(EXTRA_DETAIL, preferences.pillDetail.name)
                putExtra(EXTRA_TURN_START, turnStartedMs)
                putExtra(EXTRA_PROJECT, project.takeUnless { preferences.privateNotifications }.orEmpty())
                putExtra(EXTRA_PRIVATE, preferences.privateNotifications)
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

/** The loop detective's notice, told like a question: «Loro may be going in circles» (null when there is none). */
internal fun loopWaitNotice(notice: dev.sergiomoral.loro.data.LoopNotice?): Pair<String, String>? =
    notice?.let { tr("Loro may be going in circles") to tr("The agent keeps failing the same way. Open Loro to choose what to do.") }

internal fun pendingNotice(pendingKind: String): Pair<String, String>? = when {
    isPermissionWait(pendingKind) -> tr("Loro needs approval") to tr("The agent is waiting for your decision.")
    pendingKind == "question" -> tr("Loro has a question") to tr("The agent is waiting for your answer.")
    else -> null
}

/** A permission is named by the server with a code, whatever language its status sentence is in. */
private fun isPermissionWait(pendingKind: String): Boolean = pendingKind == "permission"
