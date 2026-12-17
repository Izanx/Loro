package dev.sergiomoral.loro.util

import android.net.Uri

/**
 * Whether a file another app shares with Loro may be attached (ADR-08). Only `content://` ones: a `file://` path from
 * outside would be opened with Loro's own permissions, which reach its private folders. Loro's own provider is
 * refused too: that is how its internal files are handed out, not something the user shared.
 */
fun isSharedUriAllowed(scheme: String?, authority: String?, ownAuthority: String): Boolean =
    scheme.equals("content", ignoreCase = true) && !authority.isNullOrBlank() && !authority.equals(ownAuthority, ignoreCase = true)

fun List<Uri>.allowedShared(ownAuthority: String): List<Uri> = filter { isSharedUriAllowed(it.scheme, it.authority, ownAuthority) }
