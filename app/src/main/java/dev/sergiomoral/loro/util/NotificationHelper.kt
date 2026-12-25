package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.ui.i18n.tr
import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import dev.sergiomoral.loro.MainActivity
import dev.sergiomoral.loro.R

object NotificationHelper {
    /** Finished tasks and status. Kept under its old id so existing channel settings survive. */
    private const val CHANNEL_ID = "loro_tasks"
    private const val CHANNEL_NAME = "Loro tasks"

    /** Permissions and questions: they wait for the user, so they sound and show on top (AVI-04). */
    private const val DECISION_CHANNEL_ID = "loro_decisions"
    private const val DECISION_CHANNEL_NAME = "Decision requests"

    /** Intent extra: the conversation a tap should open. */
    const val EXTRA_OPEN_CONVERSATION = "open_conversation_id"
    /** The ongoing notice with several tasks opens «Activity», where the owner picks which one to open or stop. */
    const val EXTRA_OPEN_ACTIVITY = "open_activity"

    // One notice per kind: a new permission replaces the previous one instead of piling up (AVI-03).
    private const val TASK_NOTICE_ID = 3002
    const val DECISION_NOTICE_ID = 3001
    private const val EXTRA_NOTICE_CONVERSATION = "loro_notice_conversation"

    /** Removes the notices about what is now on screen: the user is already looking at it. */
    fun dismissSeen(context: Context, visibleConversationId: String?) {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        runCatching {
            manager.activeNotifications
                .filter { it.id == TASK_NOTICE_ID || it.id == DECISION_NOTICE_ID }
                .filter { isSeen(it.notification.extras.getString(EXTRA_NOTICE_CONVERSATION), visibleConversationId) }
                .forEach { manager.cancel(it.tag, it.id) }
        }
    }

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
            if (mgr.getNotificationChannel(CHANNEL_ID) == null) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    tr(CHANNEL_NAME),
                    NotificationManager.IMPORTANCE_DEFAULT
                ).apply {
                    description = tr("Alerts when the agent finishes a background task")
                }
                mgr.createNotificationChannel(channel)
            }
            if (mgr.getNotificationChannel(DECISION_CHANNEL_ID) == null) {
                val channel = NotificationChannel(
                    DECISION_CHANNEL_ID,
                    tr(DECISION_CHANNEL_NAME),
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = tr("Alerts when an agent needs your approval or an answer")
                }
                mgr.createNotificationChannel(channel)
            }
        }
    }

    /**
     * A notice about a run. `decision = true` for a permission or a question (their own channel, higher importance).
     * A tap opens `conversationId` when given.
     */
    fun notifyTaskFinished(
        context: Context,
        title: String,
        body: String,
        conversationId: String? = null,
        decision: Boolean = false,
        permissionRequestId: String? = null,
        certSha256: String = "",
        nodeId: String = "",
    ) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) return
        }
        ensureChannel(context)

        val launchIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            if (!conversationId.isNullOrBlank()) putExtra(EXTRA_OPEN_CONVERSATION, conversationId)
        }
        // A different request code per conversation, so each tap keeps its own target.
        val requestCode = if (conversationId.isNullOrBlank()) 1001 else conversationId.hashCode()
        val pendingIntent = PendingIntent.getActivity(
            context,
            requestCode,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val cleanBody = tr(body).replace(Regex("\\s+"), " ").trim().take(220)
        val builder = NotificationCompat.Builder(context, if (decision) DECISION_CHANNEL_ID else CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_loro)
            .setColor(0xFF8AB4F8.toInt())
            .setSubText("Loro")
            .setContentTitle(tr(title))
            .setContentText(cleanBody)
            .setStyle(NotificationCompat.BigTextStyle().bigText(cleanBody))
            .setPriority(if (decision) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
            .addExtras(Bundle().apply { putString(EXTRA_NOTICE_CONVERSATION, conversationId.orEmpty()) })
        // Before Android 12 a button cannot require the phone unlocked, so there the app has to be opened.
        if (!permissionRequestId.isNullOrBlank() && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            // Buttons answer the named request only; they ask for an unlocked phone (AVI-03).
            builder.addAction(permissionAction(context, tr("Allow"), PermissionActionReceiver.ACTION_ALLOW, permissionRequestId, certSha256, nodeId, requestCode = 4001))
            builder.addAction(permissionAction(context, tr("Deny"), PermissionActionReceiver.ACTION_DENY, permissionRequestId, certSha256, nodeId, requestCode = 4002))
        }
        val notification = builder.build()

        runCatching {
            NotificationManagerCompat.from(context)
                .notify(noticeTag(decision, conversationId), if (decision) DECISION_NOTICE_ID else TASK_NOTICE_ID, notification)
        }
    }

    /**
     * Two turns that end while the app is away are two notices, each opening its conversation; a new notice about the
     * same conversation replaces its previous one. A decision stays one at a time: the newest replaces it (AVI-03).
     */
    fun noticeTag(decision: Boolean, conversationId: String?): String? =
        if (decision || conversationId.isNullOrBlank()) null else "conversation:$conversationId"

    private fun permissionAction(
        context: Context,
        label: String,
        action: String,
        requestId: String,
        certSha256: String,
        nodeId: String,
        requestCode: Int,
    ): NotificationCompat.Action {
        val intent = Intent(context, PermissionActionReceiver::class.java).apply {
            this.action = action
            putExtra(PermissionActionReceiver.EXTRA_REQUEST_ID, requestId)
            putExtra(PermissionActionReceiver.EXTRA_CERT_SHA256, certSha256)
            putExtra(PermissionActionReceiver.EXTRA_NODE_ID, nodeId)
        }
        val pending = PendingIntent.getBroadcast(
            context, requestCode, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Action.Builder(0, label, pending)
            .setAuthenticationRequired(true)
            .build()
    }
}

/** A notice without a conversation is about whatever the app shows. */
internal fun isSeen(noticeConversationId: String?, visibleConversationId: String?): Boolean =
    noticeConversationId.isNullOrBlank() || noticeConversationId == visibleConversationId
