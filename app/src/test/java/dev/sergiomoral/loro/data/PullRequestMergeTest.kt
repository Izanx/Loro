package dev.sergiomoral.loro.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** ADR-32: «Merge» is offered only for a pull request that GitHub says merges cleanly with its checks done. */
class PullRequestMergeTest {
    private fun pr(mergeable: String, checks: String, draft: Boolean = false) =
        PullRequestInfo(state = "open", mergeable = mergeable, checksState = checks, draft = draft)

    @Test fun cleanAndGreenCanMerge() {
        assertTrue(pr("mergeable", "passed").canMerge)
        assertTrue(pr("mergeable", "none").canMerge)
    }

    @Test fun unknownPendingFailedConflictingAndDraftWait() {
        assertFalse(pr("unknown", "passed").canMerge)
        assertFalse(pr("mergeable", "pending").canMerge)
        assertFalse(pr("mergeable", "failed").canMerge)
        assertFalse(pr("conflicting", "passed").canMerge)
        assertFalse(pr("mergeable", "passed", draft = true).canMerge)
    }
}
