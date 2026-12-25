package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.AppSettings
import dev.sergiomoral.loro.data.ServerNode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Who sees the welcome tour of the app, and what its permission rows offer. */
class WelcomeTourTest {
    private val fresh = AppSettings().nodes  // what a clean install has: the default node, with no key
    private val linked = ServerNode(id = "mac", name = "Mac", primaryUrl = "https://mac.example.net:8765", apiToken = "key")

    @Test
    fun aCleanInstallSeesIt() {
        assertTrue(shouldShowWelcomeTour(fresh, seen = false, launchedForPairing = false))
    }

    @Test
    fun theDefaultNodeHasAnAddressButNoKey() {
        // The reason a node must have both: a test of «no address» would never be true for the default node.
        assertTrue(fresh.single().primaryUrl.isNotBlank())
        assertFalse(isLinked(fresh.single()))
    }

    @Test
    fun someoneWithALinkedServerNeverSeesIt() {
        assertFalse(shouldShowWelcomeTour(listOf(linked), seen = false, launchedForPairing = false))
        assertFalse(shouldShowWelcomeTour(fresh + linked, seen = false, launchedForPairing = false))  // several nodes, one linked
    }

    @Test
    fun onceFinishedOrSkippedItDoesNotComeBack() {
        assertFalse(shouldShowWelcomeTour(fresh, seen = true, launchedForPairing = false))
    }

    @Test
    fun anAppOpenedByAShareDoesNotShowIt() {
        assertFalse(shouldShowWelcomeTour(fresh, seen = false, launchedForPairing = true))
        assertTrue(launchedForShare("android.intent.action.SEND", fresh = true))
        assertTrue(launchedForShare("android.intent.action.SEND_MULTIPLE", fresh = true))
        assertFalse(launchedForShare("android.intent.action.SEND", fresh = false))  // a rotation does not count
        assertFalse(launchedForShare("android.intent.action.MAIN", fresh = true))
        assertFalse(launchedForShare(null, fresh = true))
    }

    @Test
    fun theThirdPageNamesTheLinkedNodeOnly() {
        assertNull(linkedNode(fresh, "default-node"))
        assertEquals("mac", linkedNode(fresh + linked, "default-node")?.id)
        val other = linked.copy(id = "other")
        assertEquals("other", linkedNode(listOf(linked, other), "other")?.id)
    }

    @Test
    fun notificationsOfferWhatTheSystemStillAllows() {
        assertEquals(PermissionStatus.Granted, notificationStatus(sdk = 32, granted = false, blocked = false))  // no permission before 13
        assertEquals(PermissionStatus.Granted, notificationStatus(sdk = 34, granted = true, blocked = false))
        assertEquals(PermissionStatus.Askable, notificationStatus(sdk = 34, granted = false, blocked = false))
        assertEquals(PermissionStatus.NeedsSettings, notificationStatus(sdk = 34, granted = false, blocked = true))
    }
}
