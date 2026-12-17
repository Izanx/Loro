package dev.sergiomoral.loro.network

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

/** Background polling and long streams: counting them would keep the loading bar on all the time. */
private val QUIET_PATHS = Regex("/(status|health|chat/stream|orchestrations/stream|tts|auth/session|terminal/sessions/[^/]+|ws/.*)")

fun isQuietRequest(path: String): Boolean = QUIET_PATHS.matches(path)

/** How many requests the user is waiting for right now (drives the app's loading bar). */
class RequestActivity {
    private val count = MutableStateFlow(0)
    val pending: StateFlow<Int> = count.asStateFlow()

    fun <T> track(path: String, block: () -> T): T {
        if (isQuietRequest(path)) return block()
        count.update { it + 1 }
        try {
            return block()
        } finally {
            count.update { (it - 1).coerceAtLeast(0) }
        }
    }
}
