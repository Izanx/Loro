package dev.sergiomoral.loro.ui

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** C-81: a dropped orchestrator stream is followed again while the turn runs, instead of failing at once. */
class OrchestratorReattachTest {
    @Test
    fun waitsGrowThenSettleEveryThirtySeconds() {
        assertEquals(listOf(1_000L, 2_000L, 4_000L, 8_000L, 15_000L, 30_000L, 30_000L, 30_000L), (0..7).map(::reattachDelayMs))
    }

    @Test
    fun aRunningTurnIsReattached() {
        assertEquals(ReattachStep.REATTACH, reattachStep(running = true, unreachableMs = 0))
        // Reaching the server again resets the clock: it re-attaches even after a long outage.
        assertEquals(ReattachStep.REATTACH, reattachStep(running = true, unreachableMs = 10 * 60_000L))
    }

    @Test
    fun aTurnThatEndedMeanwhileIsReloadedFromTheHistory() {
        assertEquals(ReattachStep.RELOAD, reattachStep(running = false, unreachableMs = 0))
    }

    @Test
    fun anUnreachableServerIsRetriedForAboutTwoMinutesBeforeTheNotice() {
        assertEquals(ReattachStep.WAIT, reattachStep(running = null, unreachableMs = 0))
        assertEquals(ReattachStep.WAIT, reattachStep(running = null, unreachableMs = REATTACH_GIVE_UP_MS - 1))
        assertEquals(ReattachStep.GIVE_UP, reattachStep(running = null, unreachableMs = REATTACH_GIVE_UP_MS))
        assertEquals(120_000L, REATTACH_GIVE_UP_MS)
    }

    @Test
    fun theWaitsBeforeGivingUpCoverTheFastAttempts() {
        // The five growing waits (30 s) fit well inside the two minutes: the notice never comes before them.
        assertTrue(REATTACH_DELAYS_MS.sum() < REATTACH_GIVE_UP_MS)
    }

    @Test
    fun onReconnectARunningTurnIsReattachedEvenWithMessagesOnScreen() {
        assertTrue(reopenOnReconnect(running = true, following = false, hasMessages = true, lastAnswerBroken = false))
    }

    @Test
    fun onReconnectABrokenAnswerIsReloadedEvenWhenTheTurnEnded() {
        assertTrue(reopenOnReconnect(running = false, following = false, hasMessages = true, lastAnswerBroken = true))
        assertTrue(reopenOnReconnect(running = false, following = false, hasMessages = false, lastAnswerBroken = false))
    }

    @Test
    fun onReconnectNothingIsDoneWhileFollowingOrWithAQuietCompleteChat() {
        // Never two followers of the same orchestration.
        assertFalse(reopenOnReconnect(running = true, following = true, hasMessages = true, lastAnswerBroken = true))
        // A finished, intact conversation is left as it is (no reload, the draft and scroll stay).
        assertFalse(reopenOnReconnect(running = false, following = false, hasMessages = true, lastAnswerBroken = false))
        // Back after a while away: reports that arrived meanwhile are read again, unless a turn is already followed.
        assertTrue(reopenOnReconnect(running = false, following = false, hasMessages = true, lastAnswerBroken = false, awayLong = true))
        assertFalse(reopenOnReconnect(running = false, following = true, hasMessages = true, lastAnswerBroken = false, awayLong = true))
    }

    @Test
    fun theEventsOfATurnAreAppliedInOrder() = runBlocking {
        val applied = mutableListOf<String>()
        relayInOrder(this, { applied += it }) { send -> send("a"); send("b"); send("c") }
        assertEquals(listOf("a", "b", "c"), applied)
    }

    @Test
    fun whatIsStillQueuedWhenTheTurnIsCancelledIsNeverApplied() = runBlocking {
        val applied = java.util.Collections.synchronizedList(mutableListOf<String>())
        val busy = java.util.concurrent.CountDownLatch(1)
        val release = java.util.concurrent.CountDownLatch(1)
        val consumers = CoroutineScope(Dispatchers.Default)
        val follower = launch(start = CoroutineStart.UNDISPATCHED) {
            relayInOrder(consumers, { raw ->
                if (raw == "a") { busy.countDown(); release.await() }  // the screen is busy with the first one
                applied += raw
            }) { send -> send("a"); send("b"); send("c"); awaitCancellation() }
        }
        withContext(Dispatchers.IO) { busy.await() }
        follower.cancelAndJoin()  // another conversation took the screen
        release.countDown()
        delay(200)
        assertEquals(listOf("a"), applied.toList())  // the one in flight ends; the queued ones never apply
    }
}
