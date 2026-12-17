package dev.sergiomoral.loro.util

import kotlin.coroutines.cancellation.CancellationException

/**
 * Like [runCatching], but a [CancellationException] is never turned into a [Result.failure].
 *
 * Use it around calls that suspend. `runCatching` would swallow the cancellation of the
 * surrounding scope, so the code would keep running as if the call had failed (for example
 * showing an error banner after the screen or the scope was already cancelled).
 * Blocks that do not suspend can keep using `runCatching`.
 */
inline fun <T> catchingNonCancellation(block: () -> T): Result<T> =
    try {
        Result.success(block())
    } catch (e: CancellationException) {
        throw e
    } catch (e: Throwable) {
        Result.failure(e)
    }
