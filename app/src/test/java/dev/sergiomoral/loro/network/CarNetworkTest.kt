package dev.sergiomoral.loro.network

import java.net.InetAddress
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CarNetworkTest {
    @Test
    fun onlyPublicAddressesAreRememberedOrRerouted() {
        for (private in listOf("127.0.0.1", "192.168.1.20", "10.0.0.5", "172.16.3.4", "100.101.2.3", "169.254.1.1", "fd00::1")) {
            assertFalse(private, isPublicAddress(InetAddress.getByName(private)))
        }
        for (public in listOf("93.184.216.34", "100.200.1.1", "2606:4700::1111")) {
            assertTrue(public, isPublicAddress(InetAddress.getByName(public)))
        }
    }
}
