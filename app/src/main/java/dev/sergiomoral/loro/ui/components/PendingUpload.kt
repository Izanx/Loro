package dev.sergiomoral.loro.ui.components

import android.net.Uri

/** One file to upload: where it is on the phone, its name and the project folder it goes to. */
internal data class PendingUpload(val source: Uri, val name: String, val folder: String)
