package dev.sergiomoral.loro.network

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow

internal fun shouldEmitOnCapabilitiesChanged(
    wasOnline: Boolean,
    wasValidated: Boolean,
    hadVpn: Boolean,
    isValidated: Boolean,
    hasVpn: Boolean
): Boolean = (isValidated && (!wasOnline || !wasValidated)) || (hasVpn && !hadVpn)

/**
 * Observes OS network availability and Wi-Fi / cellular transport transitions so
 * the app can immediately reconnect WebSockets and resync active streams.
 */
class NetworkMonitor(context: Context) {
    private val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    private var lastNetworkHandle: Long? = null
    private var lastValidated: Boolean = false
    private var lastHasVpn: Boolean = false

    private val _isOnline = MutableStateFlow(checkCurrentOnline())
    val isOnline: StateFlow<Boolean> = _isOnline.asStateFlow()

    private val _networkRestored = MutableSharedFlow<Unit>(
        replay = 0,
        extraBufferCapacity = 1,
        onBufferOverflow = BufferOverflow.DROP_OLDEST
    )
    val networkRestored: SharedFlow<Unit> = _networkRestored.asSharedFlow()

    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            val handle = network.networkHandle
            val caps = cm.getNetworkCapabilities(network)
            val switched = lastNetworkHandle != null && lastNetworkHandle != handle
            val wasOffline = !_isOnline.value
            lastNetworkHandle = handle
            lastValidated = caps?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true
            lastHasVpn = caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true
            _isOnline.value = true
            if (wasOffline || switched) {
                _networkRestored.tryEmit(Unit)
            }
        }

        override fun onLost(network: Network) {
            val online = checkCurrentOnline()
            _isOnline.value = online
            if (!online) {
                lastNetworkHandle = null
                lastValidated = false
                lastHasVpn = false
            }
        }

        override fun onCapabilitiesChanged(network: Network, capabilities: NetworkCapabilities) {
            val validated = capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            val hasVpn = capabilities.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
            val shouldEmit = shouldEmitOnCapabilitiesChanged(
                wasOnline = _isOnline.value,
                wasValidated = lastValidated,
                hadVpn = lastHasVpn,
                isValidated = validated,
                hasVpn = hasVpn
            )
            lastValidated = validated
            lastHasVpn = hasVpn
            if (validated) {
                _isOnline.value = true
            }
            if (shouldEmit) {
                lastNetworkHandle = network.networkHandle
                _networkRestored.tryEmit(Unit)
            }
        }
    }

    init {
        CarNetwork.init(context)
        // Observe only the OS default internet network so non-internet Wi-Fi links
        // (such as wireless Android Auto dongles) do not trigger spurious reconnects.
        runCatching { cm.registerDefaultNetworkCallback(callback) }
    }

    private fun checkCurrentOnline(): Boolean {
        val active = cm.activeNetwork ?: return false
        val caps = cm.getNetworkCapabilities(active) ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    fun stop() {
        runCatching { cm.unregisterNetworkCallback(callback) }
    }
}
