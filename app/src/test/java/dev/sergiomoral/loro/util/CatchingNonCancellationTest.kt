package dev.sergiomoral.loro.util

import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.yield
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import kotlin.coroutines.cancellation.CancellationException

class CatchingNonCancellationTest {

    @Test
    fun a_normal_result_is_a_success_like_runCatching() {
        val result = catchingNonCancellation { 42 }
        assertTrue(result.isSuccess)
        assertEquals(42, result.getOrNull())
    }

    @Test
    fun an_ordinary_exception_is_a_failure_like_runCatching() {
        val boom = IllegalStateException("boom")
        val result = catchingNonCancellation<Int> { throw boom }
        assertTrue(result.isFailure)
        assertSame(boom, result.exceptionOrNull())
        assertEquals(runCatching<Int> { throw boom }.exceptionOrNull(), result.exceptionOrNull())
    }

    @Test
    fun an_error_is_a_failure_like_runCatching() {
        val error = AssertionError("not a cancellation")
        val result = catchingNonCancellation<Unit> { throw error }
        assertSame(error, result.exceptionOrNull())
    }

    @Test
    fun a_cancellation_is_rethrown_and_not_turned_into_a_failure() {
        val cancellation = CancellationException("scope cancelled")
        try {
            catchingNonCancellation<Unit> { throw cancellation }
            fail("CancellationException must be rethrown")
        } catch (e: CancellationException) {
            assertSame(cancellation, e)
        }
    }

    @Test
    fun a_cancelled_suspending_call_stops_the_coroutine() = runBlocking {
        var reachedAfterCall = false
        val job = launch {
            catchingNonCancellation { delay(60_000) }
            reachedAfterCall = true
        }
        yield()
        job.cancelAndJoin()
        assertFalse(reachedAfterCall)
    }
}
