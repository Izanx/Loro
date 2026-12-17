package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.theme.LoroMono
import android.annotation.SuppressLint
import androidx.compose.ui.semantics.Role
import android.content.Context
import android.net.http.SslError
import android.view.ViewGroup
import android.webkit.SslErrorHandler
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Language
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.network.isPlainHttpBlocked
import dev.sergiomoral.loro.network.isVpnActive
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.network.previewCertificateTrusted
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import java.io.ByteArrayInputStream
import kotlinx.coroutines.CancellationException

private const val PLAIN_HTTP_BLOCKED =
    "This page uses HTTP outside your network, so it would travel unencrypted. Use https or open it in the browser."

/** Sizes to see the page at; zero is the phone's own width. */
private val SIZES = listOf(0 to "Mobile", 820 to "Tablet", 1280 to "Desktop")

/** The tabs of each project's browser, kept on the phone: the active index, then one address per line. */
private class PreviewTabs(context: Context, private val project: String) {
    private val prefs = context.getSharedPreferences("loro_preview_tabs", Context.MODE_PRIVATE)

    fun load(): Pair<List<String>, Int> {
        val lines = prefs.getString(project, null)?.split('\n').orEmpty()
        val tabs = lines.drop(1).ifEmpty { listOf("") }
        return tabs to (lines.firstOrNull()?.toIntOrNull() ?: 0).coerceIn(0, tabs.size - 1)
    }

    fun save(tabs: List<String>, active: Int) {
        prefs.edit().putString(project, (listOf(active.toString()) + tabs).joinToString("\n")).apply()
    }
}

/**
 * A small browser for the project, full screen: tabs, an address bar and screen sizes. With a [port], that page
 * shows in its tab (a new one if no tab has it); without, the tabs left open last time come back.
 */
@Composable
fun WebPreviewScreen(
    workspace: LoroApiClient.Workspace,
    port: Int?,
    path: String,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    val store = remember(workspace.project) { PreviewTabs(context, workspace.project) }
    val start = remember { initialTabs(store.load(), port, path) }
    var tabs by remember { mutableStateOf(start.first) }
    var active by remember { mutableIntStateOf(start.second) }
    var input by remember { mutableStateOf(tabs[active]) }
    var width by remember { mutableIntStateOf(0) }
    var round by remember { mutableIntStateOf(0) }
    var address by remember { mutableStateOf("") }
    var loadId by remember { mutableIntStateOf(0) } // ADF-07: what a link in the page led to is shown and kept on Reload
    var previewBase by remember { mutableStateOf("") }
    var skipLoadOf by remember { mutableStateOf<String?>(null) }
    var lastRound by remember { mutableIntStateOf(0) }
    var error by remember { mutableStateOf("") }
    var ports by remember { mutableStateOf(emptyList<Int>()) }
    val browser = LocalUriHandler.current
    val focus = LocalFocusManager.current
    val target = PreviewAddress.parse(tabs[active])

    fun go(text: String) {
        val parsed = PreviewAddress.parse(text)
        tabs = tabs.toMutableList().also { it[active] = parsed?.address() ?: text.trim() }
        input = tabs[active]
        round++
        focus.clearFocus()
    }

    fun select(index: Int) {
        active = index
        input = tabs[index]
    }

    fun navigated(url: String) {
        if (url == address) return
        val logical = logicalAddressOf(url, previewBase, target) ?: return
        address = url
        if (logical == tabs[active]) return
        skipLoadOf = logical
        tabs = tabs.toMutableList().also { it[active] = logical }
        input = logical
    }

    // Each load of a page of the Mac takes a new ticket, so a reload reuses nothing.
    LaunchedEffect(tabs[active], active, round) {
        store.save(tabs, active)
        val skip = skipLoadOf == tabs[active] && round == lastRound // the page itself navigated here: it is on screen
        lastRound = round
        skipLoadOf = null
        if (skip) return@LaunchedEffect
        error = ""
        address = ""
        try {
            val page = when (target) {
                is PreviewAddress.Local -> workspace.preview(target.port).also { previewBase = it } + target.path
                is PreviewAddress.Web -> target.url
                null -> null.also { if (tabs[active].isNotBlank()) error = tr("That address cannot be opened here.") }
            }
            // The app allows plain HTTP to everything, so the preview filters it like the rest of the app does.
            if (page != null && isPlainHttpBlocked(page) { isVpnActive(context) }) error = tr(PLAIN_HTTP_BLOCKED)
            else if (page != null) { address = page; loadId++ }
            ports = workspace.previewPorts()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = e.message.orEmpty()
        }
    }

    FullScreenLayer(GeminiSurfaceLow, onDismiss) {
        Column(Modifier.fillMaxSize()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Row(
                    Modifier.weight(1f).horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    tabs.forEachIndexed { index, tab ->
                        BrowserTab(
                            title = PreviewAddress.parse(tab)?.title() ?: tab.ifBlank { tr("New tab") },
                            current = index == active,
                            onSelect = { select(index) },
                            onClose = if (tabs.size > 1) ({
                                val next = if (active >= index && active > 0) active - 1 else active
                                tabs = tabs.filterIndexed { i, _ -> i != index }
                                select(next.coerceAtMost(tabs.size - 1))
                            }) else null,
                        )
                    }
                    NamedIconButton(name = tr("New tab"), onClick = { tabs = tabs + ""; select(tabs.size - 1) }) {
                        Icon(Icons.Rounded.Add, contentDescription = tr("New tab"), tint = GeminiText)
                    }
                }
                NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiText)
                }
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                NamedIconButton(name = tr("Reload"), onClick = { round++ }) {
                    Icon(Icons.Rounded.Refresh, contentDescription = tr("Reload"), tint = GeminiText)
                }
                LoroTextField(
                    input, { input = it }, Modifier.weight(1f), singleLine = true,
                    textStyle = MaterialTheme.typography.bodyMedium.copy(fontFamily = LoroMono),
                    placeholder = { Text("Port, localhost:5173 or an address") },
                    leadingIcon = { Icon(Icons.Rounded.Language, null, Modifier.size(18.dp), tint = GeminiTextMuted) },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go, autoCorrectEnabled = false),
                    keyboardActions = KeyboardActions(onGo = { go(input) }),
                )
                NamedIconButton(name = tr("Open in the browser"), onClick = {
                    // A page refused for plain HTTP can still be opened in the browser, which warns about it itself.
                    val page = address.ifEmpty { (target as? PreviewAddress.Web)?.url.orEmpty() }
                    if (page.isNotEmpty()) browser.openUri(page)
                }) {
                    Icon(Icons.AutoMirrored.Rounded.OpenInNew, contentDescription = tr("Open in the browser"), tint = GeminiText)
                }
            }
            LoroSegmented(SIZES, width, { width = it }, Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
            if (ports.isNotEmpty()) Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Ports", color = GeminiTextMuted, style = MaterialTheme.typography.labelMedium)
                ports.forEach { item ->
                    val on = (target as? PreviewAddress.Local)?.port == item
                    LoroTextButton(onClick = { go(item.toString()) }, style = if (on) LoroButtonStyle.Primary else LoroButtonStyle.Tonal) {
                        androidx.compose.material3.Text(":$item")
                    }
                }
            }
            when {
                error.isNotEmpty() -> Text(error, Modifier.padding(12.dp), color = MaterialTheme.colorScheme.error)
                tabs[active].isBlank() -> Text(
                    "Write a port of the Mac (5173), a localhost address or any web address.",
                    Modifier.padding(12.dp), color = GeminiTextMuted, style = MaterialTheme.typography.bodySmall,
                )
            }
            if (address.isNotEmpty()) key(loadId, width) {
                PageView(
                    address, width, workspace.certPin, workspace.host, onError = { error = it },
                    onNavigated = { navigated(it) }, Modifier.weight(1f).fillMaxWidth(),
                )
            }
        }
    }
}

/** The tabs saved last time, with the address asked for now opened (or selected if already there). */
internal fun initialTabs(saved: Pair<List<String>, Int>, port: Int?, path: String): Pair<List<String>, Int> {
    val (tabs, active) = saved
    val wanted = port?.let { PreviewAddress.Local(it, path.trimStart('/')).address() }
    return when {
        wanted == null -> tabs to active
        tabs.contains(wanted) -> tabs to tabs.indexOf(wanted)
        tabs[active].isEmpty() -> tabs.toMutableList().also { it[active] = wanted } to active
        else -> (tabs + wanted) to tabs.size
    }
}

/** The address of the tab for a URL the page navigated to: a path of the Mac under [base], or any web address. */
internal fun logicalAddressOf(url: String, base: String, current: PreviewAddress?): String? {
    if (url.isBlank() || url == "about:blank") return null
    if (base.isNotEmpty() && url.startsWith(base)) {
        return (current as? PreviewAddress.Local)?.let { PreviewAddress.Local(it.port, url.removePrefix(base).trimStart('/')).address() }
    }
    return PreviewAddress.parse(url)?.address()
}

@Composable
private fun BrowserTab(title: String, current: Boolean, onSelect: () -> Unit, onClose: (() -> Unit)?) {
    Surface(
        shape = CircleShape,
        color = if (current) GeminiPrimaryContainer else GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (current) MaterialTheme.colorScheme.primary else GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).semantics { selected = current },
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            androidx.compose.material3.Text(
                title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.labelMedium.copy(fontFamily = LoroMono),
                color = if (current) GeminiOnPrimaryContainer else GeminiText,
                modifier = Modifier.widthIn(max = 180.dp).clickable(role = Role.Button, onClick = onSelect)
                    .padding(start = 12.dp, end = if (onClose == null) 12.dp else 4.dp, top = 8.dp, bottom = 8.dp),
            )
            if (onClose != null) NamedIconButton(name = tr("Close {}").replace("{}", title), onClick = onClose, modifier = Modifier.size(32.dp)) {
                Icon(Icons.Rounded.Close, contentDescription = null, Modifier.size(16.dp), tint = GeminiTextMuted)
            }
        }
    }
}

/** One page in a WebView; with a [width], the page is laid out as on a screen that wide. */
@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun PageView(
    address: String, width: Int, certPin: String, nodeHost: String?, onError: (String) -> Unit,
    onNavigated: (String) -> Unit, modifier: Modifier,
) {
    AndroidView(
        modifier = modifier,
        factory = { context ->
            WebView(context).apply {
                layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                settings.javaScriptEnabled = true
                settings.domStorageEnabled = true
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.useWideViewPort = true
                settings.loadWithOverviewMode = true
                settings.builtInZoomControls = true
                settings.displayZoomControls = false
                webViewClient = object : WebViewClient() {
                    override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
                        if (!isReload) onNavigated(url)
                    }

                    override fun onPageFinished(view: WebView, url: String) {
                        if (width > 0) view.evaluateJavascript(
                            "(()=>{let m=document.querySelector('meta[name=viewport]');" +
                                "if(!m){m=document.createElement('meta');m.name='viewport';document.head.append(m)}" +
                                "m.content='width=$width'})()",
                            null,
                        )
                    }

                    // Links and redirects of the page to plain HTTP outside the network stay where they are.
                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                        if (!isPlainHttpBlocked(request.url.toString()) { isVpnActive(context) }) return false
                        if (request.isForMainFrame) onError(tr(PLAIN_HTTP_BLOCKED))
                        return true
                    }

                    // Every other load (scripts, images, frames, fetch) gets an empty answer instead of going out.
                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                        if (!isPlainHttpBlocked(request.url.toString()) { isVpnActive(context) }) return null
                        if (request.isForMainFrame) view.post { onError(tr(PLAIN_HTTP_BLOCKED)) }
                        return WebResourceResponse(
                            "text/plain", "utf-8", 403, "Blocked", emptyMap(), ByteArrayInputStream(ByteArray(0)),
                        )
                    }

                    // Accepted only when it is the very certificate this node is pinned to, on the node's own host
                    // (a self-signed server is what pinning is for); anything else is refused (ADR-12).
                    override fun onReceivedSslError(view: WebView, handler: SslErrorHandler, e: SslError) {
                        val der = android.net.http.SslCertificate.saveState(e.certificate)?.getByteArray("x509-certificate")
                        val host = runCatching { android.net.Uri.parse(e.url).host }.getOrNull()
                        if (previewCertificateTrusted(der, certPin, host, nodeHost)) {
                            handler.proceed()
                        } else {
                            handler.cancel()
                            onError(tr("The certificate is not trusted here. Open it in the browser."))
                        }
                    }

                    override fun onReceivedError(view: WebView, request: WebResourceRequest, failure: WebResourceError) {
                        if (request.isForMainFrame) onError(failure.description.toString())
                    }
                }
                loadUrl(address)
            }
        },
        onRelease = { it.destroy() },
    )
}
