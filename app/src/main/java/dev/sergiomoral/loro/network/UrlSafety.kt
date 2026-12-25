package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.ui.i18n.tr
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import java.io.IOException
import java.net.URI
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.Response

private val PIN_FORMAT = Regex("[0-9a-f]{64}")

/** An empty pin means "no pinning"; anything else must be a SHA-256 in lowercase hex (64 characters). */
fun isValidCertPin(pin: String): Boolean = pin.isEmpty() || PIN_FORMAT.matches(pin)

/** An address OkHttp can really open: `https://mi servidor` or a missing scheme would throw when the socket is built. */
fun isWellFormedNodeUrl(url: String): Boolean = url.trim().toHttpUrlOrNull() != null

/** What a header can carry: printable ASCII without spaces. A pasted typographic quote or zero-width space is not (ADR-02). */
fun isHeaderSafeToken(token: String): Boolean = token.all { it.code in 0x21..0x7E }

/** What is wrong with the address and key typed in the node editor (nothing, when both could be used). */
data class NodeFieldCheck(val malformedUrl: Boolean, val badToken: Boolean) {
    val blocksSave: Boolean get() = malformedUrl || badToken

    /** Not in red before anything is written. */
    fun showsBadUrl(url: String, atStart: String): Boolean = malformedUrl && url != atStart

    fun showsBadToken(token: String): Boolean = badToken && token.isNotBlank()
}

fun checkNodeFields(url: String, token: String): NodeFieldCheck =
    NodeFieldCheck(url.isNotBlank() && !isWellFormedNodeUrl(url), !isHeaderSafeToken(token.trim()))

/**
 * Whether the page preview may go on after an SSL error: only when the certificate is exactly the one the node is pinned
 * to, and the page is on that node's own host (ADR-12). Without a pin, nothing is accepted.
 */
fun previewCertificateTrusted(derBytes: ByteArray?, pin: String, errorHost: String?, nodeHost: String?): Boolean {
    if (derBytes == null || pin.isBlank()) return false
    if (errorHost.isNullOrBlank() || !errorHost.equals(nodeHost, ignoreCase = true)) return false
    val actual = java.security.MessageDigest.getInstance("SHA-256").digest(derBytes).joinToString("") { "%02x".format(it) }
    return actual == pin.trim().lowercase()
}

private val NUMERIC_HOST = Regex("(0x[0-9a-f]+|[0-9]+)")
private val LOCAL_SUFFIXES = listOf(".local", ".lan", ".home.arpa", ".internal", ".localdomain")

/**
 * Names that only mean something on the local network (`mimac`, `mac.local`, `nas.lan`): another network, such as mobile
 * data, has nothing to say about them, and some operators answer them with an advertising address (ADR-09).
 */
fun isLocalOnlyName(host: String): Boolean {
    val name = host.lowercase().trim('.', '[', ']')
    if (name.isEmpty() || ':' in name) return false  // an IPv6 literal is not looked up
    if (name.split('.').let { it.size == 4 && it.all { part -> part.toIntOrNull() != null } }) return false  // an IPv4 literal
    return '.' !in name || LOCAL_SUFFIXES.any { name.endsWith(it) }
}

/** True while the phone has a VPN connection up (Tailscale included), even if Android Auto is on Wi-Fi. */
fun isVpnActive(context: Context): Boolean {
    val manager = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return false
    val activeCaps = manager.getNetworkCapabilities(manager.activeNetwork)
    if (activeCaps?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true) return true
    @Suppress("DEPRECATION")
    return manager.allNetworks.any { network ->
        manager.getNetworkCapabilities(network)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true
    }
}

/**
 * Plain HTTP is only acceptable towards this device, the local network or a private overlay (Tailscale):
 * the token travels in clear text, so over the Internet it must be HTTPS. HTTPS is always fine.
 *
 * The 100.64.0.0/10 range (and `.ts.net` names) is Tailscale's, but it is also the carrier-grade NAT range of
 * mobile operators, so it only counts as private while a VPN is actually up ([vpnActive]).
 */
fun isCleartextAllowed(url: String, vpnActive: Boolean = false): Boolean {
    val trimmed = url.trim()
    if (trimmed.startsWith("https://", ignoreCase = true)) return true
    if (!trimmed.startsWith("http://", ignoreCase = true)) return false
    val host = runCatching { URI(trimmed).host }.getOrNull()?.lowercase()?.trim('[', ']') ?: return false
    if (host.isEmpty()) return false
    if (':' in host) { // IPv6 literal: loopback, unique-local (fc00::/7) or link-local (fe80::/10)
        return host == "::1" || host.startsWith("fc") || host.startsWith("fd") || host.startsWith("fe80")
    }
    val octets = host.split('.').map { it.toIntOrNull() }
    if (octets.size == 4 && octets.all { it != null && it in 0..255 }) {
        val (a, b) = octets[0]!! to octets[1]!!
        return a == 10 || a == 127 || (a == 172 && b in 16..31) || (a == 192 && b == 168) ||
            (a == 169 && b == 254) || (a == 100 && b in 64..127 && vpnActive)
    }
    // A single-label name is a local one, unless it is really an address written as a number (134744072).
    if (host.matches(NUMERIC_HOST)) return false
    return '.' !in host || LOCAL_SUFFIXES.any { host.endsWith(it) } || (host.endsWith(".ts.net") && vpnActive)
}

/** Why the app must not talk to [url] (null when it may). Applies to pairing too: it returns a key. */
fun blockedUrlReason(url: String, requireHttps: Boolean, vpnActive: Boolean): String? {
    val https = url.trim().startsWith("https://", ignoreCase = true)
    return when {
        requireHttps && !https -> tr("“Require HTTPS” is on and that address does not use it.")
        !isCleartextAllowed(url, vpnActive) ->
            tr("That address uses HTTP outside your network: the key would travel unencrypted. Use HTTPS or turn on your VPN.")
        else -> null
    }
}

/**
 * True when [url] is plain HTTP that [isCleartextAllowed] refuses. Anything that is not `http://` (HTTPS, `data:`,
 * `blob:`, `about:`) is not this check's business. The network security config cannot express address ranges, so
 * every network path of the app (OkHttp, WebSocket, the preview WebView) asks this before going out.
 * [vpnActive] is only asked when it matters, since it costs a call to the system.
 */
fun isPlainHttpBlocked(url: String, vpnActive: () -> Boolean): Boolean {
    val trimmed = url.trim()
    if (!trimmed.startsWith("http://", ignoreCase = true)) return false
    return !isCleartextAllowed(trimmed, vpnActive = false) && !isCleartextAllowed(trimmed, vpnActive())
}

/**
 * Refuses, before any byte goes out, a plain HTTP request that [isCleartextAllowed] would not allow. Added both as
 * an application interceptor (it also sees the WebSocket handshakes) and as a network one (it sees each redirect).
 */
class CleartextGuard(private val vpnActive: () -> Boolean) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        if (isPlainHttpBlocked(chain.request().url.toString(), vpnActive)) {
            throw IOException(
                tr("That address uses HTTP outside your network: the key would travel unencrypted. Use HTTPS or turn on your VPN.")
            )
        }
        return chain.proceed(chain.request())
    }
}
