package dev.sergiomoral.loro.network

import dev.sergiomoral.loro.ui.i18n.AppLanguage
import okhttp3.Request
import okhttp3.Response

/** Header that tells the server which language to answer in. */
internal const val LANG_HEADER = "X-Loro-Lang"

/** Header with the machine-readable reason of an error answer. */
internal const val ERROR_HEADER = "X-Loro-Error"

/** compat: the same header as servers sent it before the app was renamed Loro. */
internal const val LEGACY_ERROR_HEADER = "X-Vox" + "Node-Error" // compat

/** The request with the app's language, so the server answers in it. */
internal fun Request.withLoroLanguage(code: String = AppLanguage.code): Request =
    newBuilder().header(LANG_HEADER, code).build()

/** Why the server refused, from the new header or, on an older server, the old one. */
internal fun Response.loroErrorCode(): String? = header(ERROR_HEADER) ?: header(LEGACY_ERROR_HEADER)
