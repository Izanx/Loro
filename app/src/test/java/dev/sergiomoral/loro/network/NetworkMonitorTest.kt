package dev.sergiomoral.loro.network

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NetworkMonitorTest {

    @Test
    fun emitsWhenOnlineNetworkBecomesValidatedOrVpnAttaches() {
        // onAvailable already marked online=true before validation finished
        assertTrue(
            shouldEmitOnCapabilitiesChanged(
                wasOnline = true,
                wasValidated = false,
                hadVpn = false,
                isValidated = true,
                hasVpn = false
            )
        )
        // Tailscale/VPN attaches after cellular is already validated
        assertTrue(
            shouldEmitOnCapabilitiesChanged(
                wasOnline = true,
                wasValidated = true,
                hadVpn = false,
                isValidated = true,
                hasVpn = true
            )
        )
        // No transition -> no spurious reconnect
        assertFalse(
            shouldEmitOnCapabilitiesChanged(
                wasOnline = true,
                wasValidated = true,
                hadVpn = true,
                isValidated = true,
                hasVpn = true
            )
        )
    }
}
