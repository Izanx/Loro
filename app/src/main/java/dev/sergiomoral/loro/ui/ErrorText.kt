package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.i18n.tr

private val SERVER_ERROR = Regex("""HTTP \d{3}:\s*\{\s*"detail"\s*:\s*"((?:\\.|[^"\\])*)"\s*\}""")

/** Technical failures and what to tell instead: what happened and what to do. The first that matches wins. */
private val KNOWN = listOf(
    Regex("(?i)unable to resolve host.*") to "Cannot find the server: check its address and your connection.",
    Regex("(?i)(failed to connect|connection refused|ECONNREFUSED|software caused connection abort|network is unreachable).*") to
        "The server does not answer: check that Loro is open on the computer and that you share the network or Tailscale.",
    Regex("(?i)(SSLHandshake|SSLPeerUnverified|CertPathValidator|trust anchor|certificate).*") to
        "The server's certificate is not the expected one: if you changed it, pair this phone again.",
    Regex("(?i)(unexpected end of stream|stream was reset|connection reset|broken pipe|socket closed|connection closed|stream closed|\\bEOF\\b).*") to
        "The connection with the server was cut. Loro tries again by itself.",
    Regex("(?i)(sockettimeout|timeout|timed out).*") to "The server took too long to answer. Check the connection and try again.",
    Regex("HTTP 401.*") to "The key is no longer valid: pair this phone again.",
    Regex("HTTP 403.*") to "This phone is not allowed to do that.",
    Regex("HTTP 5\\d\\d.*") to "The server had a problem. Try again, and if it goes on look at its log.",
)

/** The one place where an error becomes what the user reads (N9). */
fun readableError(message: String): String {
    val server = SERVER_ERROR.find(message)
    if (server != null) {
        val detail = server.groupValues[1].replace("\\\"", "\"").replace("\\n", "\n").replace("\\\\", "\\")
        return message.substring(0, server.range.first).removeSuffix("Error: ") + detail
    }
    for ((technical, friendly) in KNOWN) {
        val found = technical.find(message) ?: continue
        // Keep what Loro was doing ("Could not save: "), drop a bare "Error: " or an exception's class name.
        val before = message.substring(0, found.range.first).removeSuffix("Error: ")
        return (if (before.endsWith(": ")) before else "") + tr(friendly)
    }
    return message
}
