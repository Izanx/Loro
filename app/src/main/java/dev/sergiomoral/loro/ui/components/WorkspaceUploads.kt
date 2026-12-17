package dev.sergiomoral.loro.ui.components

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** One file to upload: where it is on the phone, its name and the project folder it goes to. */
internal data class PendingUpload(val source: Uri, val name: String, val folder: String)

/** The folder inside the project for a file found at `relative` inside the one being uploaded. */
internal fun uploadFolder(target: String, relative: String): String =
    listOf(target, relative.substringBeforeLast('/', "")).filter { it.isNotEmpty() }.joinToString("/")

/** Every file of a folder picked on the phone, with its path from that folder (included). */
internal suspend fun filesUnder(context: Context, tree: Uri, target: String): List<PendingUpload> =
    withContext(Dispatchers.IO) {
        val found = mutableListOf<PendingUpload>()
        val columns = arrayOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE)
        fun walk(id: String, prefix: String) {
            val children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id)
            context.contentResolver.query(children, columns, null, null, null)?.use { rows ->
                while (rows.moveToNext()) {
                    val child = rows.getString(0)
                    val name = rows.getString(1) ?: continue
                    if (rows.getString(2) == Document.MIME_TYPE_DIR) walk(child, "$prefix$name/")
                    else found.add(
                        PendingUpload(
                            DocumentsContract.buildDocumentUriUsingTree(tree, child), name,
                            uploadFolder(target, "$prefix$name"),
                        )
                    )
                }
            }
        }
        val root = DocumentsContract.getTreeDocumentId(tree)
        val rootUri = DocumentsContract.buildDocumentUriUsingTree(tree, root)
        val name = context.contentResolver.query(rootUri, columns, null, null, null)?.use {
            if (it.moveToFirst()) it.getString(1) else null
        }.orEmpty()
        walk(root, if (name.isEmpty()) "" else "$name/")
        found
    }
