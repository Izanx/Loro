package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ServerNode

/** The preferences file of the interface and the key that says the welcome tour was finished or skipped. */
internal const val UI_PREFS = "loro_ui"
internal const val WELCOME_SEEN_KEY = "welcome_tour_seen"
internal const val PROJECT_URL = "https://github.com/Izanx/Loro"

/**
 * A node counts as linked when it has an address and a key. The node a fresh install comes with has an address (this
 * very phone's `127.0.0.1`) but no key, so «has an address» alone would hide the tour from everybody.
 */
internal fun isLinked(node: ServerNode): Boolean = node.primaryUrl.isNotBlank() && node.apiToken.isNotBlank()

/**
 * Whether the welcome tour opens: never seen, not opened by something that brings its own purpose (a share), and no
 * server linked yet (someone who updates from an older version already has one).
 */
internal fun shouldShowWelcomeTour(nodes: List<ServerNode>, seen: Boolean, launchedForPairing: Boolean): Boolean =
    !seen && !launchedForPairing && nodes.none(::isLinked)

/**
 * The app was opened to do something else: a text or file shared into it (the manifest has no `loro://` link, a
 * pairing code arrives only through the scanner). A rotation or a reopening from recents is not a launch.
 */
internal fun launchedForShare(action: String?, fresh: Boolean): Boolean =
    fresh && (action == "android.intent.action.SEND" || action == "android.intent.action.SEND_MULTIPLE")

/** The node the tour names on its third page: the active one if it is linked, else any that is. */
internal fun linkedNode(nodes: List<ServerNode>, activeNodeId: String): ServerNode? =
    nodes.firstOrNull { it.id == activeNodeId && isLinked(it) } ?: nodes.firstOrNull(::isLinked)

/** What the permission row of the tour offers. */
internal enum class PermissionStatus { Granted, Askable, NeedsSettings }

/** Notifications: before Android 13 there is no permission («On»); denied twice, the system no longer asks. */
internal fun notificationStatus(sdk: Int, granted: Boolean, blocked: Boolean): PermissionStatus = when {
    sdk < 33 || granted -> PermissionStatus.Granted
    blocked -> PermissionStatus.NeedsSettings
    else -> PermissionStatus.Askable
}
