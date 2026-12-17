package dev.sergiomoral.loro.ui.components

import android.annotation.SuppressLint
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AccountTree
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.OpenInFull
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import kotlinx.coroutines.delay
import java.util.Locale
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr

internal fun quoteJsString(value: String): String {
    val sb = StringBuilder(value.length + 16)
    sb.append('"')
    for (ch in value) {
        when (ch) {
            '\\' -> sb.append("\\\\")
            '"' -> sb.append("\\\"")
            '\n' -> sb.append("\\n")
            '\r' -> sb.append("\\r")
            '\t' -> sb.append("\\t")
            '<' -> sb.append("\\u003C")
            '>' -> sb.append("\\u003E")
            else -> if (ch.code < 0x20) {
                sb.append("\\u%04x".format(Locale.US, ch.code))
            } else {
                sb.append(ch)
            }
        }
    }
    sb.append('"')
    return sb.toString()
}

internal fun buildMermaidHtml(code: String, darkTheme: Boolean, bgHex: String): String {
    val quotedCode = quoteJsString(code)
    val themeName = if (darkTheme) "dark" else "default"
    return """
        <!doctype html>
        <html>
        <head>
          <meta charset="utf-8"/>
          <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=5.0, user-scalable=yes"/>
          <style>
            html, body {
              margin: 0;
              padding: 8px;
              background: $bgHex;
              overflow-x: auto;
            }
            #diagram {
              display: flex;
              justify-content: center;
              align-items: flex-start;
              width: 100%;
            }
            #diagram svg {
              max-width: 100%;
              height: auto;
            }
          </style>
          <script src="file:///android_asset/mermaid.min.js"></script>
        </head>
        <body>
          <div id="diagram"></div>
          <script>
            (async function () {
              try {
                if (typeof mermaid === 'undefined') {
                  if (window.LoroMermaid) window.LoroMermaid.onError();
                  return;
                }
                mermaid.initialize({
                  startOnLoad: false,
                  theme: '$themeName',
                  securityLevel: 'strict'
                });
                const src = $quotedCode;
                const res = await mermaid.render('loro_m_' + Math.random().toString(36).slice(2), src);
                const el = document.getElementById('diagram');
                el.innerHTML = res.svg;
                requestAnimationFrame(() => {
                  const h = Math.ceil(document.body.scrollHeight || el.getBoundingClientRect().height || 220);
                  if (window.LoroMermaid) window.LoroMermaid.onRendered(h);
                });
              } catch (e) {
                if (window.LoroMermaid) window.LoroMermaid.onError();
              }
            })();
          </script>
        </body>
        </html>
    """.trimIndent()
}

private class MermaidJsBridge(
    private val onHeightPx: (Int) -> Unit,
    private val onRenderError: () -> Unit,
) {
    @JavascriptInterface
    fun onRendered(heightCssPx: Int) {
        onHeightPx(heightCssPx)
    }

    @JavascriptInterface
    fun onError() {
        onRenderError()
    }
}

@Composable
internal fun MermaidDiagramCard(code: String) {
    val clipboard = loroClipboard()
    var copied by remember { mutableStateOf(false) }
    var showSource by remember { mutableStateOf(false) }
    var renderFailed by remember(code) { mutableStateOf(false) }
    var fullscreenOpen by remember { mutableStateOf(false) }
    var heightDp by remember(code) { mutableIntStateOf(220) }

    val surfaceColor = GeminiSurfaceContainer
    val bgHex = remember(surfaceColor) {
        String.format(Locale.US, "#%06X", 0xFFFFFF and surfaceColor.toArgb())
    }
    val isDark = GeminiBg.let {
        (it.red * 0.299f + it.green * 0.587f + it.blue * 0.114f) < 0.5f
    }

    LaunchedEffect(copied) {
        if (copied) {
            delay(1500)
            copied = false
        }
    }

    Surface(
        shape = RoundedCornerShape(14.dp),
        color = surfaceColor,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = 12.dp, end = 4.dp, top = 4.dp, bottom = 2.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "mermaid",
                    style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted,
                    fontFamily = LoroMono
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (!renderFailed) {
                        NamedIconButton(
                            name = if (showSource) "View diagram" else "View code",
                            onClick = { showSource = !showSource },
                            modifier = Modifier.size(48.dp)
                        ) {
                            Icon(
                                imageVector = if (showSource) Icons.Rounded.AccountTree else Icons.Rounded.Code,
                                contentDescription = tr(if (showSource) "View diagram" else "View code"),
                                tint = GeminiTextMuted,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                        NamedIconButton(
                            name = tr("Expand diagram"),
                            onClick = { fullscreenOpen = true },
                            modifier = Modifier.size(48.dp)
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.OpenInFull,
                                contentDescription = tr("Expand diagram"),
                                tint = GeminiBlue,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                    }
                    NamedIconButton(
                        name = tr("Copy code"),
                        onClick = {
                            clipboard.setText(AnnotatedString(code))
                            copied = true
                        },
                        modifier = Modifier.size(48.dp)
                    ) {
                        Icon(
                            imageVector = if (copied) Icons.Rounded.Check else Icons.Rounded.ContentCopy,
                            contentDescription = tr("Copy code"),
                            tint = if (copied) GeminiSuccess else GeminiTextMuted,
                            modifier = Modifier.size(18.dp)
                        )
                    }
                }
            }

            if (showSource || renderFailed) {
                Surface(
                    color = GeminiSurfaceHigh,
                    shape = RoundedCornerShape(bottomStart = 14.dp, bottomEnd = 14.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    SelectionContainer {
                        androidx.compose.material3.Text(
                            text = code,
                            fontFamily = LoroMono,
                            fontSize = 13.sp,
                            lineHeight = 19.sp,
                            color = GeminiText,
                            modifier = Modifier
                                .horizontalScroll(rememberScrollState())
                                .padding(12.dp)
                        )
                    }
                }
            } else {
                MermaidWebView(
                    code = code,
                    darkTheme = isDark,
                    bgHex = bgHex,
                    zoomEnabled = false,
                    onHeightDp = { h -> heightDp = h.coerceIn(140, 460) },
                    onError = { renderFailed = true },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(heightDp.dp)
                )
            }
        }
    }

    if (fullscreenOpen) {
        MermaidFullscreenDialog(
            code = code,
            darkTheme = isDark,
            bgHex = bgHex,
            onDismiss = { fullscreenOpen = false }
        )
    }
}

@SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
@Composable
private fun MermaidWebView(
    code: String,
    darkTheme: Boolean,
    bgHex: String,
    zoomEnabled: Boolean,
    onHeightDp: (Int) -> Unit,
    onError: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val html = remember(code, darkTheme, bgHex) { buildMermaidHtml(code, darkTheme, bgHex) }
    // The WebView is created once: its bridge must call whatever the card holds now, not the first composition's (ADU-03).
    val latestHeight by rememberUpdatedState(onHeightDp)
    val latestError by rememberUpdatedState(onError)
    AndroidView(
        modifier = modifier,
        factory = { ctx ->
            WebView(ctx).apply {
                setBackgroundColor(android.graphics.Color.TRANSPARENT)
                webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean = true
                }
                settings.apply {
                    javaScriptEnabled = true
                    // The diagram and mermaid.min.js are local: nothing may go out to the network (REV-078).
                    blockNetworkLoads = true
                    domStorageEnabled = false
                    allowFileAccess = false
                    allowContentAccess = false
                    @Suppress("DEPRECATION")
                    allowFileAccessFromFileURLs = false
                    @Suppress("DEPRECATION")
                    allowUniversalAccessFromFileURLs = false
                    mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                    builtInZoomControls = zoomEnabled
                    displayZoomControls = false
                    setSupportZoom(zoomEnabled)
                }
                addJavascriptInterface(
                    MermaidJsBridge(
                        onHeightPx = { h -> post { latestHeight(h) } },
                        onRenderError = { post { latestError() } }
                    ),
                    "LoroMermaid"
                )
                loadDataWithBaseURL("file:///android_asset/", html, "text/html", "UTF-8", null)
            }
        },
        update = { webView ->
            if (webView.tag != html) {
                webView.tag = html
                webView.loadDataWithBaseURL("file:///android_asset/", html, "text/html", "UTF-8", null)
            }
        },
        onRelease = { webView ->
            webView.stopLoading()
            webView.removeJavascriptInterface("LoroMermaid")
            webView.destroy()
        }
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MermaidFullscreenDialog(
    code: String,
    darkTheme: Boolean,
    bgHex: String,
    onDismiss: () -> Unit,
) {
    FullScreenLayer(GeminiBg, onDismiss) {
        Scaffold(
            containerColor = GeminiBg,
            topBar = {
                TopAppBar(
                    colors = TopAppBarDefaults.topAppBarColors(containerColor = GeminiSurfaceLow),
                    navigationIcon = {
                        NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                            Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiText)
                        }
                    },
                    title = {
                        Text("Mermaid diagram", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                    }
                )
            }
        ) { innerPadding ->
            var failed by remember(code) { mutableStateOf(false) }
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
            ) {
                if (failed) {
                    // A diagram that cannot be drawn shows its text instead of a blank screen (ADU-03).
                    Text(
                        code,
                        color = GeminiText,
                        style = MaterialTheme.typography.bodySmall.copy(fontFamily = androidx.compose.ui.text.font.FontFamily.Monospace),
                        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
                    )
                } else {
                    MermaidWebView(
                        code = code,
                        darkTheme = darkTheme,
                        bgHex = bgHex,
                        zoomEnabled = true,
                        onHeightDp = {},
                        onError = { failed = true },
                        modifier = Modifier.fillMaxSize()
                    )
                }
            }
        }
    }
}
