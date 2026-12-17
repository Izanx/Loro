package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.ui.i18n.tr
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationManagerCompat
import dev.sergiomoral.loro.data.SettingsRepository
import dev.sergiomoral.loro.network.LoroApiClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

/**
 * Allow / Deny buttons of a permission notice (AVI-03). They answer the exact request the notice names, from
 * the saved sign-in, without opening the app. The button asks the phone to be unlocked first.
 * The token is read from the app's settings; it is never put in the notice.
 */
class PermissionActionReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        val approved = when (intent.action) {
            ACTION_ALLOW -> true
            ACTION_DENY -> false
            else -> return
        }
        val requestId = intent.getStringExtra(EXTRA_REQUEST_ID).orEmpty()
        if (requestId.isBlank()) return
        val certSha256 = intent.getStringExtra(EXTRA_CERT_SHA256).orEmpty()
        val nodeId = intent.getStringExtra(EXTRA_NODE_ID).orEmpty()
        val pending = goAsync()
        val appContext = context.applicationContext
        dev.sergiomoral.loro.network.CarNetwork.init(appContext)
        CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            try {
                val settings = SettingsRepository(appContext).settingsFlow.first()
                // ADR-16: the decision goes to the server that asked, not to whichever node is active at the tap.
                val node = if (nodeId.isBlank()) settings.activeNode else settings.nodes.firstOrNull { it.id == nodeId }
                    ?: error("The node of this notice is gone")
                val api = LoroApiClient()
                api.configureTlsPinning(if (nodeId.isBlank()) certSha256 else node.certSha256)
                // A receiver has about ten seconds: a dead connection must end in the «could not be sent» notice.
                kotlinx.coroutines.withTimeout(8_000) {
                    api.postPermissionDecision(node.primaryUrl, node.apiToken, requestId, approved)
                }
                NotificationManagerCompat.from(appContext).cancel(NotificationHelper.DECISION_NOTICE_ID)
            } catch (_: Exception) {
                NotificationHelper.notifyTaskFinished(
                    appContext,
                    tr("Your answer could not be sent"),
                    tr("Open Loro to decide."),
                )
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        const val ACTION_ALLOW = "dev.sergiomoral.loro.PERMISSION_ALLOW"
        const val ACTION_DENY = "dev.sergiomoral.loro.PERMISSION_DENY"
        const val EXTRA_REQUEST_ID = "request_id"
        const val EXTRA_CERT_SHA256 = "cert_sha256"
        const val EXTRA_NODE_ID = "node_id"
    }
}
