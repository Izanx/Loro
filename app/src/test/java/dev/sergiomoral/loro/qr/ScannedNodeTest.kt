package dev.sergiomoral.loro.qr

import dev.sergiomoral.loro.data.ServerNode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ScannedNodeTest {
    private val saved = ServerNode(id = "a", name = "Mac", primaryUrl = "https://mac.local:8765", apiToken = "old", certSha256 = "aa".repeat(32))

    @Test fun scanningAgainTakesTheNewPinAndKey() {
        val scanned = ServerNode(name = "Mac", primaryUrl = "https://MAC.local:8765", apiToken = "new", certSha256 = "bb".repeat(32))
        val merged = mergeScannedNode(listOf(saved), scanned)
        assertEquals("a", merged.id)  // it is the same node
        assertEquals("new", merged.apiToken)
        assertEquals("bb".repeat(32), merged.certSha256)
    }

    @Test fun aQrWithoutPinNeverSwitchesPinningOff() {
        val scanned = ServerNode(name = "", primaryUrl = "https://mac.local:8765", apiToken = "new", certSha256 = "")
        val merged = mergeScannedNode(listOf(saved), scanned)
        assertEquals("aa".repeat(32), merged.certSha256)
        assertEquals("Mac", merged.name)
    }

    @Test fun anUnknownAddressIsANewNode() {
        val scanned = ServerNode(name = "Otro", primaryUrl = "https://otro.example.com", apiToken = "t")
        assertEquals(scanned, mergeScannedNode(listOf(saved), scanned))
    }

    @Test fun theConfirmationSaysWhereItGoesAndWhatChangesInTheCertificate() {
        val scanned = ServerNode(primaryUrl = "https://mac.local:8765", certSha256 = "bb".repeat(32))
        val sameHost = confirmationFor(listOf(saved), scanned)
        assertEquals("https://mac.local:8765", sameHost.hostAndPort)
        assertTrue(sameHost.usesPin && sameHost.pinChanged)
        assertFalse(sameHost.isNew)
        val fresh = confirmationFor(listOf(saved), ServerNode(primaryUrl = "http://192.168.1.9:8765"))
        assertTrue(fresh.isNew)
        assertFalse(fresh.usesPin)
        assertEquals("http://192.168.1.9:8765", fresh.hostAndPort)
    }
}
