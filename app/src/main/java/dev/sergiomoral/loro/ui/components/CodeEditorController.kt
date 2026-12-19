package dev.sergiomoral.loro.ui.components

import android.webkit.WebView
import kotlinx.serialization.json.JsonPrimitive

/** What the toolbar asks of the editor. */
class CodeEditorController {
    internal var web: WebView? = null

    /** The text the editor last had, to tell its own edits from changes made outside it. */
    internal var text: String = ""

    private fun call(name: String, vararg args: JsonPrimitive) {
        val all = listOf(JsonPrimitive(name), *args).joinToString(",")
        web?.evaluateJavascript("window.vox && window.vox.call($all)", null)
    }

    fun undo() = call("undo")
    fun redo() = call("redo")
    fun search() = call("search")
    fun askLine() = call("askLine")
    fun goToLine(line: Int) = call("goToLine", JsonPrimitive(line))
    fun insert(value: String) = call("insert", JsonPrimitive(value))

    internal fun replaceText(value: String) {
        text = value
        call("setText", JsonPrimitive(value))
    }

    internal fun configure(options: EditorOptions) {
        web?.evaluateJavascript("window.vox && window.vox.call('configure', ${options.json()})", null)
    }
}
