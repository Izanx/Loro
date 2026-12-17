package dev.sergiomoral.loro.network

import android.content.ContentResolver
import android.net.Uri
import android.provider.OpenableColumns
import java.io.IOException
import okhttp3.MediaType
import okhttp3.RequestBody
import okio.BufferedSink
import okio.source

/**
 * A file of the phone sent as it is read: in pieces, never all in memory (ADR-10). Four photos of 12 MB each used to be
 * read whole and then copied again into the request.
 *
 * If the size is known it is sent as the length of the body; otherwise OkHttp sends it in chunks.
 */
class ContentUriBody(
    private val resolver: ContentResolver,
    private val uri: Uri,
    private val type: MediaType?,
    private val failure: () -> String,
) : RequestBody() {
    override fun contentType(): MediaType? = type

    override fun contentLength(): Long = runCatching {
        resolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use {
            if (it.moveToFirst() && !it.isNull(0)) it.getLong(0) else -1L
        }
    }.getOrNull() ?: -1L

    override fun writeTo(sink: BufferedSink) {
        val input = resolver.openInputStream(uri) ?: throw IOException(failure())
        input.source().use { sink.writeAll(it) }
    }
}
