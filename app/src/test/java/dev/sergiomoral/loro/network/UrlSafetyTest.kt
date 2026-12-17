package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.qr.parseQrPairing
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UrlSafetyTest {
    @Test fun httpsIsAlwaysAllowed() {
        assertTrue(isCleartextAllowed("https://loro.example.com"))
        assertTrue(isCleartextAllowed("HTTPS://203.0.113.9:8765"))
    }

    @Test fun plainHttpIsAllowedTowardsThePrivateNetwork() {
        for (url in listOf(
            "http://127.0.0.1:8765", "http://localhost:8765", "http://192.168.1.10:8765", "http://10.0.0.5",
            "http://172.16.0.1", "http://172.31.255.254", "http://169.254.10.1",
            "http://mac-mini.local:8765", "http://miservidor:8765", "http://nas.home.arpa",
            "http://[::1]:8765", "http://[fd12:3456::1]:8765", "http://[fe80::1]:8765",
        )) assertTrue(url, isCleartextAllowed(url))
    }

    @Test fun tailscaleAddressesNeedAnActiveVpn() {
        // 100.64.0.0/10 is also the carrier-grade NAT range of mobile operators: not private by itself.
        for (url in listOf("http://100.100.1.2:8765", "http://mac.tail1234.ts.net:8765")) {
            assertFalse(url, isCleartextAllowed(url))
            assertFalse(url, isCleartextAllowed(url, vpnActive = false))
            assertTrue(url, isCleartextAllowed(url, vpnActive = true))
        }
        assertFalse(isCleartextAllowed("http://100.128.0.1", vpnActive = true)) // outside 100.64/10
    }

    @Test fun plainHttpOverTheInternetIsRefused() {
        for (url in listOf(
            "http://203.0.113.9:8765", "http://8.8.8.8", "http://172.32.0.1", "http://192.169.0.1", "http://100.128.0.1",
            "http://loro.example.com", "http://evil.com:8765", "http://[2001:db8::1]:8765",
        )) assertFalse(url, isCleartextAllowed(url))
    }

    @Test fun otherSchemesAndGarbageAreRefused() {
        for (url in listOf("ftp://192.168.1.10", "192.168.1.10:8765", "", "http://")) assertFalse(url, isCleartextAllowed(url))
    }

    @Test fun certPinMustBeEmptyOr64LowercaseHex() {
        assertTrue(isValidCertPin(""))
        assertTrue(isValidCertPin("a".repeat(64)))
        assertFalse(isValidCertPin("a".repeat(63)))
        assertFalse(isValidCertPin("A".repeat(64)))
        assertFalse(isValidCertPin("g".repeat(64)))
    }

    @Test fun aQrWithAMalformedPinIsRejectedInsteadOfPairingWithoutPinning() {
        val good = """{"name":"Mac","url":"https://192.168.1.10:8765","token":"t","cert_sha256":"${"b".repeat(64)}"}"""
        val node = parseQrPairing(good)
        assertNotNull(node)
        assertEquals("b".repeat(64), node!!.certSha256)
        assertNull(parseQrPairing(good.replace("b".repeat(64), "no-es-un-hash")))
        assertNotNull(parseQrPairing("""{"name":"Mac","url":"http://192.168.1.10:8765","token":"t"}"""))
    }

    @Test
    fun numericHostsAreNotTreatedAsLocalNames() {
        assertFalse(isCleartextAllowed("http://134744072")) // 8.8.8.8
        assertFalse(isCleartextAllowed("http://0x08080808"))
        assertTrue(isCleartextAllowed("http://mimac"))
    }

    @Test
    fun pairingFollowsTheSameRulesAsConnecting() {
        assertNotNull(blockedUrlReason("http://loro.example.com:8765", requireHttps = false, vpnActive = false))
        assertNotNull(blockedUrlReason("http://192.168.1.10:8765", requireHttps = true, vpnActive = false))
        assertNull(blockedUrlReason("http://192.168.1.10:8765", requireHttps = false, vpnActive = false))
        assertNull(blockedUrlReason("https://loro.example.com", requireHttps = true, vpnActive = false))
    }

    @Test fun aNodeAddressMustBeOneOkHttpCanOpen() {
        assertTrue(isWellFormedNodeUrl("https://loro.example.com"))
        assertTrue(isWellFormedNodeUrl(" http://192.168.1.10:8765 "))
        assertFalse(isWellFormedNodeUrl("https://mi servidor"))
        assertFalse(isWellFormedNodeUrl("loro.example.com"))
        assertFalse(isWellFormedNodeUrl("http://"))
    }

    @Test fun aKeyThatCannotTravelInAHeaderIsRefusedBeforeItIsSaved() {
        assertTrue(isHeaderSafeToken(""))
        assertTrue(isHeaderSafeToken("abcDEF123_-"))
        assertFalse(isHeaderSafeToken("clave con espacio"))
        assertFalse(isHeaderSafeToken("clave\u200Boculta"))  // zero-width space pasted from a chat
        assertFalse(isHeaderSafeToken("\u201Cclave\u201D"))  // typographic quotes
        assertFalse(isHeaderSafeToken("línea\nsalto"))
    }

    @Test fun localOnlyNamesAreNeverLookedUpElsewhere() {
        for (host in listOf("mimac", "mac.local", "nas.lan", "router.home.arpa", "Mi-Mac.")) assertTrue(host, isLocalOnlyName(host))
        for (host in listOf("loro.example.com", "mac.ts.net", "192.168.1.5", "[::1]", "")) assertFalse(host, isLocalOnlyName(host))
    }

    @Test fun thePreviewAcceptsOnlyTheCertificateTheNodeIsPinnedTo() {
        val der = ByteArray(64) { it.toByte() }
        val pin = java.security.MessageDigest.getInstance("SHA-256").digest(der).joinToString("") { "%02x".format(it) }
        assertTrue(previewCertificateTrusted(der, pin, "mac.local", "MAC.local"))
        assertFalse(previewCertificateTrusted(der, "00".repeat(32), "mac.local", "mac.local"))  // another certificate
        assertFalse(previewCertificateTrusted(der, pin, "evil.example", "mac.local"))  // another host
        assertFalse(previewCertificateTrusted(der, "", "mac.local", "mac.local"))  // no pin: nothing is accepted
        assertFalse(previewCertificateTrusted(null, pin, "mac.local", "mac.local"))
    }
}
