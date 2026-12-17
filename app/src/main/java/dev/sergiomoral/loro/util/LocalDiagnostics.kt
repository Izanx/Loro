package dev.sergiomoral.loro.util

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Lightweight in-memory ring buffer for local Android diagnostic events (network, VPN, WebSocket),
 * copied on demand from Settings -> Diagnostics without sending anything to the server.
 */
object LocalDiagnostics {
    private const val MAX_ENTRIES = 120
    private val entries = ArrayDeque<String>(MAX_ENTRIES)
    private val timeFmt = SimpleDateFormat("HH:mm:ss", Locale.US)

    @Synchronized
    fun log(tag: String, message: String) {
        val ts = timeFmt.format(Date())
        if (entries.size >= MAX_ENTRIES) {
            entries.removeFirst()
        }
        entries.addLast("$ts [$tag] $message")
    }

    @Synchronized
    fun dump(): List<String> = entries.toList()
}
