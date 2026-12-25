package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.ui.i18n.tr
import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import dev.sergiomoral.loro.util.LocalDiagnostics
import java.net.InetAddress
import java.net.Socket
import java.net.SocketAddress
import java.net.UnknownHostException
import javax.net.SocketFactory
import okhttp3.Dns

/**
 * With wireless Android Auto the phone is joined to a Wi-Fi with no internet, and looking up the server's name
 * can fail even though mobile data works. Names are then looked up on a network that does have internet, or
 * taken from the last good answer; connections to public addresses are sent through that network too.
 * TLS still checks the certificate, so a stale address cannot impersonate the server.
 */
object CarNetwork {
    @Volatile
    private var context: Context? = null

    fun init(appContext: Context) {
        context = appContext.applicationContext
    }

    /** Whether a VPN (Tailscale) is up, for the plain HTTP check of every request; false before [init]. */
    fun vpnActive(): Boolean = context?.let(::isVpnActive) ?: false

    private fun manager() = context?.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager

    private fun cache() = context?.getSharedPreferences("loro_dns", Context.MODE_PRIVATE)

    @Suppress("DEPRECATION")
    private fun internetNetworks(cm: ConnectivityManager): List<Network> = cm.allNetworks.filter {
        val caps = cm.getNetworkCapabilities(it)
        caps?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true &&
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    }

    val dns = object : Dns {
        override fun lookup(hostname: String): List<InetAddress> = try {
            Dns.SYSTEM.lookup(hostname).also { remember(hostname, it) }
        } catch (error: UnknownHostException) {
            // A local-only name is never looked up on mobile data or from memory: the answer could be anybody's (ADR-09).
            if (isLocalOnlyName(hostname)) throw error
            val elsewhere = manager()?.let { cm ->
                internetNetworks(cm).firstNotNullOfOrNull { network ->
                    runCatching { network.getAllByName(hostname).toList() }.getOrNull()?.takeIf { it.isNotEmpty() }
                }
            }
            val fallback = elsewhere ?: remembered(hostname)
            LocalDiagnostics.log(
                tr("Network"),
                tr("$hostname not found on the active network (${describeActive()});") +
                    when {
                        elsewhere != null -> tr("resolved on another network")
                        fallback.isNotEmpty() -> tr("using the last known address")
                        else -> tr("no alternative")
                    }
            )
            fallback.ifEmpty { throw error }
        }
    }

    private fun remember(host: String, addresses: List<InetAddress>) {
        val public = addresses.filter(::isPublicAddress).mapNotNull { it.hostAddress }
        if (public.isNotEmpty()) cache()?.edit()?.putString(host, public.joinToString(","))?.apply()
    }

    private fun remembered(host: String): List<InetAddress> =
        cache()?.getString(host, null)?.split(",").orEmpty().mapNotNull { ip ->
            runCatching { InetAddress.getByAddress(host, InetAddress.getByName(ip).address) }.getOrNull()
        }

    private fun describeActive(): String {
        val cm = manager() ?: return tr("unknown")
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return tr("none")
        val kind = when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) -> "VPN"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "Wi-Fi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> tr("mobile data")
            else -> tr("other")
        }
        return if (caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) "$kind with internet" else "$kind without internet"
    }

    /** The network a public address must go through, only when the active one has no internet (and is no VPN). */
    private fun detour(): Network? {
        val cm = manager() ?: return null
        val caps = cm.getNetworkCapabilities(cm.activeNetwork)
        if (caps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true) return null
        if (caps?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true) return null
        return internetNetworks(cm).firstOrNull()
    }

    val socketFactory: SocketFactory = object : SocketFactory() {
        override fun createSocket(): Socket = object : Socket() {
            override fun connect(endpoint: SocketAddress?, timeout: Int) {
                val address = (endpoint as? java.net.InetSocketAddress)?.address
                if (address != null && isPublicAddress(address)) runCatching { detour()?.bindSocket(this) }
                super.connect(endpoint, timeout)
            }
        }

        override fun createSocket(host: String, port: Int): Socket = getDefault().createSocket(host, port)
        override fun createSocket(host: String, port: Int, localHost: InetAddress, localPort: Int): Socket =
            getDefault().createSocket(host, port, localHost, localPort)
        override fun createSocket(host: InetAddress, port: Int): Socket = getDefault().createSocket(host, port)
        override fun createSocket(address: InetAddress, port: Int, localAddress: InetAddress, localPort: Int): Socket =
            getDefault().createSocket(address, port, localAddress, localPort)
    }
}

/** Reachable from anywhere: not this phone, a home network or a Tailscale address (100.64.0.0/10). */
internal fun isPublicAddress(address: InetAddress): Boolean {
    val local = listOf(address.isLoopbackAddress, address.isLinkLocalAddress, address.isSiteLocalAddress, address.isAnyLocalAddress)
    if (true in local) return false
    val bytes = address.address
    val first = bytes[0].toInt() and 0xFF
    if (bytes.size == 16) return first and 0xFE != 0xFC // fc00::/7 is private
    return !(first == 100 && (bytes[1].toInt() and 0xFF) in 64..127)
}
