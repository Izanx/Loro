package dev.sergiomoral.loro.ui.components

import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import java.io.File
import java.security.MessageDigest
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/** The switches of the editor; everything else is always on. */
internal data class EditorOptions(
    val wrap: Boolean = true,
    val fold: Boolean = true,
    val suggest: Boolean = true,
    val readOnly: Boolean = false,
    val vim: Boolean = false,
) {
    fun json() = JsonObject(
        mapOf(
            "wrap" to JsonPrimitive(wrap), "fold" to JsonPrimitive(fold), "suggest" to JsonPrimitive(suggest),
            "readOnly" to JsonPrimitive(readOnly), "vim" to JsonPrimitive(vim),
        )
    )

    fun save(context: Context) {
        context.getSharedPreferences("editor", Context.MODE_PRIVATE).edit()
            .putBoolean("wrap", wrap).putBoolean("fold", fold).putBoolean("suggest", suggest)
            .putBoolean("readOnly", readOnly).putBoolean("vim", vim).apply()
    }

    companion object {
        fun load(context: Context): EditorOptions {
            val saved = context.getSharedPreferences("editor", Context.MODE_PRIVATE)
            return EditorOptions(
                wrap = saved.getBoolean("wrap", true),
                fold = saved.getBoolean("fold", true),
                suggest = saved.getBoolean("suggest", true),
                readOnly = saved.getBoolean("readOnly", false),
                vim = saved.getBoolean("vim", false),
            )
        }
    }
}

@Composable
internal fun EditorOptionsDialog(options: EditorOptions, onChange: (EditorOptions) -> Unit, onDismiss: () -> Unit) {
    LoroAlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Editor options") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OptionRow("Wrap long lines", options.wrap) { onChange(options.copy(wrap = it)) }
                OptionRow("Fold code blocks", options.fold) { onChange(options.copy(fold = it)) }
                OptionRow("Suggestions while typing", options.suggest) { onChange(options.copy(suggest = it)) }
                OptionRow("Read only", options.readOnly) { onChange(options.copy(readOnly = it)) }
                OptionRow("Vim mode", options.vim) { onChange(options.copy(vim = it)) }
            }
        },
        confirmButton = { LoroTextButton(onClick = onDismiss) { Text("Close") } },
    )
}

@Composable
private fun OptionRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Text(label)
        LoroSwitch(checked, onChange, label = label)
    }
}

private val SENSITIVE = Regex(
    """(^|/)(\.env[^/]*|[^/]*\.(pem|key|p12|jks|keystore)|[^/]*(credential|secret)[^/]*)$""",
    RegexOption.IGNORE_CASE,
)

/** Files that usually hold secrets get no draft on the phone. */
internal fun keepsDraft(path: String): Boolean = !SENSITIVE.containsMatchIn(path)

internal data class Draft(val revision: String, val text: String)

/** Unsaved text, kept in the app's private folder so leaving the app does not lose it. */
internal class DraftStore(private val folder: File) {
    private fun file(project: String, path: String): File {
        val digest = MessageDigest.getInstance("SHA-256").digest("$project\n$path".toByteArray())
        return File(folder, digest.joinToString("") { "%02x".format(it) })
    }

    fun read(project: String, path: String): Draft? {
        val stored = file(project, path).takeIf { it.isFile }?.readText() ?: return null
        return Draft(stored.substringBefore('\n'), stored.substringAfter('\n'))
    }

    fun write(project: String, path: String, draft: Draft) {
        if (!keepsDraft(path)) return
        folder.mkdirs()
        file(project, path).writeText("${draft.revision}\n${draft.text}")
    }

    fun remove(project: String, path: String) {
        file(project, path).delete()
    }
}
