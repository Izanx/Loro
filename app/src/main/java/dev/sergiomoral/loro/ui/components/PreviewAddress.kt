package dev.sergiomoral.loro.ui.components

import java.net.URI

/**
 * What the address bar of the project browser means. A page of the Mac («5173», «localhost:5173/docs») goes
 * through the preview tickets; any other web address is opened by the phone itself, never by the server.
 */
sealed interface PreviewAddress {
    data class Local(val port: Int, val path: String) : PreviewAddress
    data class Web(val url: String) : PreviewAddress

    companion object {
        private val LOCAL_HOSTS = setOf("localhost", "127.0.0.1", "0.0.0.0", "[::1]", "::1")
        private val PORT = Regex("^:?(\\d{1,5})(/.*)?$")
        private val SCHEME = Regex("^[a-zA-Z][a-zA-Z0-9+.-]*://")

        fun parse(input: String): PreviewAddress? {
            val text = input.trim()
            if (text.isEmpty()) return null
            PORT.matchEntire(text)?.let { return local(it.groupValues[1].toInt(), it.groupValues[2]) }
            val withScheme = when {
                SCHEME.containsMatchIn(text) -> text
                LOCAL_HOSTS.any { text.startsWith(it) } -> "http://$text"
                else -> "https://$text"
            }
            val uri = runCatching { URI(withScheme) }.getOrNull() ?: return null
            val host = uri.host ?: return null
            if (uri.scheme?.lowercase() !in setOf("http", "https")) return null
            if (host.lowercase() in LOCAL_HOSTS) {
                val rest = (uri.rawPath.orEmpty()) + (uri.rawQuery?.let { "?$it" }.orEmpty()) +
                    (uri.rawFragment?.let { "#$it" }.orEmpty())
                return local(if (uri.port > 0) uri.port else 80, rest)
            }
            return Web(uri.toString())
        }

        private fun local(port: Int, path: String): Local? =
            if (port in 1..65535) Local(port, path.trimStart('/')) else null
    }
}

/** How a tab shows its address: «localhost:5173/docs» or the whole web address. */
fun PreviewAddress.address(): String = when (this) {
    is PreviewAddress.Local -> "localhost:$port" + if (path.isEmpty()) "" else "/$path"
    is PreviewAddress.Web -> url
}

/** The short name on the tab: «:5173/docs» or the host. */
fun PreviewAddress.title(): String = when (this) {
    is PreviewAddress.Local -> ":$port" + if (path.isEmpty()) "" else "/$path"
    is PreviewAddress.Web -> runCatching { URI(url).host }.getOrNull() ?: url
}
