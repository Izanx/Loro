package dev.sergiomoral.loro

import android.content.Intent

/**
 * Whether the intent that created the activity is a share the user has just made. Android hands the same
 * intent over again when it rebuilds the activity (rotation, restored process) or reopens it from recents,
 * which would attach the same picture to the draft once more.
 */
internal fun isFreshShare(restored: Boolean, flags: Int): Boolean =
    !restored && flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0
