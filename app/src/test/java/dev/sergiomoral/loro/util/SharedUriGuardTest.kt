package dev.sergiomoral.loro.util

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SharedUriGuardTest {
    private val own = "dev.sergiomoral.loro.fileprovider"

    @Test fun aFileFromAnotherAppThroughItsProviderIsAccepted() {
        assertTrue(isSharedUriAllowed("content", "com.android.providers.media.documents", own))
        assertTrue(isSharedUriAllowed("CONTENT", "media", own))
    }

    @Test fun filePathsAndLorosOwnProviderAreRefused() {
        assertFalse(isSharedUriAllowed("file", "", own))
        assertFalse(isSharedUriAllowed("file", null, own))
        assertFalse(isSharedUriAllowed("content", own, own))
        assertFalse(isSharedUriAllowed("content", null, own))
        assertFalse(isSharedUriAllowed("http", "evil.example", own))
        assertFalse(isSharedUriAllowed(null, null, own))
    }
}
