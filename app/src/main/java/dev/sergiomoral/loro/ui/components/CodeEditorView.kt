package dev.sergiomoral.loro.ui.components

import android.annotation.SuppressLint
import android.view.ViewGroup
import android.webkit.ConsoleMessage
import android.webkit.WebChromeClient
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.ui.Alignment
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import kotlinx.coroutines.delay
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.viewinterop.AndroidView
import dev.sergiomoral.loro.ui.i18n.tr
import kotlinx.serialization.json.JsonObject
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

private fun css(color: Color, alpha: Float = 1f): String {
    val argb = color.copy(alpha = alpha).toArgb()
    return "#%06x%02x".format(argb and 0xFFFFFF, argb ushr 24)
}

/** CodeMirror in a WebView that only reaches the app's own files. */
@SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
@Composable
internal fun CodeEditorView(
    controller: CodeEditorController,
    text: String,
    name: String,
    options: EditorOptions,
    fontSize: Float,
    line: Int,
    onChange: (String) -> Unit,
    onSave: () -> Unit,
    onZoom: (Float) -> Unit,
    modifier: Modifier = Modifier,
) {
    val scheme = MaterialTheme.colorScheme
    val colors = JsonObject(
        mapOf(
            "light" to JsonPrimitive(scheme.surface.luminance() > 0.5f),
            "bg" to JsonPrimitive(css(scheme.surface)),
            "fg" to JsonPrimitive(css(scheme.onSurface)),
            "muted" to JsonPrimitive(css(scheme.onSurface, 0.45f)),
            "line" to JsonPrimitive(css(scheme.onSurface, 0.14f)),
            "accent" to JsonPrimitive(css(scheme.primary)),
            "active" to JsonPrimitive(css(scheme.onSurface, 0.06f)),
            "selection" to JsonPrimitive(css(scheme.primary, 0.30f)),
            "match" to JsonPrimitive(css(scheme.tertiary, 0.35f)),
        )
    )
    val change by rememberUpdatedState(onChange)
    val save by rememberUpdatedState(onSave)
    val zoom by rememberUpdatedState(onZoom)
    var ready by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf("") }
    var view by remember { mutableStateOf<WebView?>(null) }
    val open by rememberUpdatedState {
        controller.text = text
        val config = JsonObject(
            mapOf(
                "doc" to JsonPrimitive(text), "name" to JsonPrimitive(name), "colors" to colors,
                "spanish" to JsonPrimitive(tr("Cancel") == "Cancelar"), "options" to options.json(),
                "fontSize" to JsonPrimitive(fontSize), "line" to JsonPrimitive(line),
            )
        )
        controller.web?.evaluateJavascript("window.vox.open($config)", null)
    }

    Box(modifier) {
    AndroidView(
        modifier = Modifier.fillMaxSize(),
        factory = { context ->
            WebView(context).apply {
                // Without this the WebView is «wrap content», where the page measures zero tall and
                // an editor that fills it shows nothing.
                layoutParams = ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT,
                )
                settings.javaScriptEnabled = true
                settings.blockNetworkLoads = true
                settings.allowContentAccess = false
                setBackgroundColor(scheme.surface.toArgb())
                webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
                }
                webChromeClient = object : WebChromeClient() {
                    override fun onConsoleMessage(message: ConsoleMessage): Boolean {
                        if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR) failure = message.message()
                        return true
                    }
                }
                addJavascriptInterface(
                    object {
                        @JavascriptInterface
                        fun ready() {
                            post { ready = true; open() }
                        }

                        @JavascriptInterface
                        fun changed(value: String) {
                            post { controller.text = value; change(value) }
                        }

                        @JavascriptInterface
                        fun save() {
                            post { save() }
                        }

                        @JavascriptInterface
                        fun zoom(factor: Float) {
                            post { zoom(factor) }
                        }
                    },
                    "LoroHost", // Bridge name used by the shared editor asset (editor.html also accepts the old VoxHost, compat).
                )
                controller.web = this
                view = this
                loadUrl("file:///android_asset/editor.html")
            }
        },
        update = {
            if (ready && controller.text != text) controller.replaceText(text)
        },
        onRelease = { it.destroy() },
    )
    if (failure.isNotEmpty()) {
        Text(failure, Modifier.align(Alignment.Center).padding(16.dp), color = MaterialTheme.colorScheme.error)
    }
    }
    // Another tab's editor may already have taken the controller: only let go of our own.
    DisposableEffect(controller) { onDispose { if (controller.web === view) controller.web = null } }
    val notLoaded = tr("The editor could not be loaded.")
    androidx.compose.runtime.LaunchedEffect(Unit) {
        delay(5000)
        if (!ready && failure.isEmpty()) failure = notLoaded
    }
    androidx.compose.runtime.LaunchedEffect(ready, options) { if (ready) controller.configure(options) }
    androidx.compose.runtime.LaunchedEffect(ready, colors, fontSize) {
        if (ready) controller.web?.evaluateJavascript("window.vox.theme($colors, $fontSize)", null)
    }
}

/** HTML or SVG as it would look, with no scripts and no network. */
@Composable
internal fun StaticPreview(content: String, svg: Boolean, modifier: Modifier = Modifier) {
    AndroidView(
        modifier = modifier,
        factory = { context ->
            WebView(context).apply {
                settings.javaScriptEnabled = false
                settings.blockNetworkLoads = true
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
                }
            }
        },
        update = { it.loadDataWithBaseURL(null, content, if (svg) "image/svg+xml" else "text/html", "utf-8", null) },
        onRelease = { it.destroy() },
    )
}
