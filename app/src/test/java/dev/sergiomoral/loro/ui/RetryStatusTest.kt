package dev.sergiomoral.loro.ui

import org.junit.Assert.assertEquals
import org.junit.Test

/** UX-5: the turn's status line while Claude Code retries a request. */
class RetryStatusTest {
    @Test
    fun aRateLimitSaysSoWithTheAttempt() {
        assertEquals("Límite de peticiones · reintentando (intento 2 de 10)", retryStatusHint("rate_limit", 429, 2, 10))
        assertEquals("Límite de peticiones · reintentando (intento 3)", retryStatusHint("overloaded", null, 3, null))
    }

    @Test
    fun otherFailuresAndMissingCountersStillRead() {
        assertEquals("La API no responde · reintentando", retryStatusHint("server_error", 500, null, null))
        assertEquals("Límite de peticiones · reintentando", retryStatusHint(null, 529, 0, 10))
    }
}
