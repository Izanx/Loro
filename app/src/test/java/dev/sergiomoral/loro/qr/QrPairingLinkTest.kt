package dev.sergiomoral.loro.qr

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-72b: the QR link uses `loro://`, and the `voxnode://` of older servers still pairs (compat). */
class QrPairingLinkTest {
    @Test
    fun theLoroSchemeIsAPairingLink() {
        assertTrue(isPairingLink("loro://pair?url=http://10.0.0.2:8775&code=123456"))
        assertTrue(isPairingLink("LORO://pair?url=http://10.0.0.2:8775"))
    }

    @Test
    fun theOldSchemeIsStillAccepted() {
        assertTrue(isPairingLink("voxnode://pair?url=http://10.0.0.2:8775&code=123456")) // compat
        assertTrue(isPairingLink("Vox" + "Node://pair?url=http://10.0.0.2:8775")) // compat
    }

    @Test
    fun otherTextIsNotAPairingLink() {
        assertFalse(isPairingLink("""{"url": "http://10.0.0.2:8775"}"""))
        assertFalse(isPairingLink("https://loro.example.com"))
        assertFalse(isPairingLink("parrot://pair"))
    }
}
