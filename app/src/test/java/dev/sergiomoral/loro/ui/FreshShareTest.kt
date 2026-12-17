package dev.sergiomoral.loro.ui

import android.content.Intent
import dev.sergiomoral.loro.isFreshShare
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FreshShareTest {
    @Test
    fun `a share is attached once, not again when the activity comes back`() {
        assertTrue(isFreshShare(restored = false, flags = Intent.FLAG_ACTIVITY_NEW_TASK))
        assertFalse(isFreshShare(restored = true, flags = 0))
        assertFalse(isFreshShare(restored = false, flags = Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY))
    }
}
