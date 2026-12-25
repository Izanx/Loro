package dev.sergiomoral.loro.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PagerState
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.qr.QrScannerBridge
import dev.sergiomoral.loro.ui.components.ColorParrot
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.PairingDialogs
import dev.sergiomoral.loro.ui.components.PairingFlow
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiBg
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono
import kotlinx.coroutines.launch

private const val PAGES = 4
private const val INSTALL_UNIX = "curl -fsSL https://raw.githubusercontent.com/Izanx/Loro/main/install.sh | sh"
private const val INSTALL_WINDOWS = "irm https://raw.githubusercontent.com/Izanx/Loro/main/install.ps1 | iex"

/** What a permission row of the tour shows and does; the launchers live in `MainActivity`, which builds these. */
internal data class PermissionRow(val status: PermissionStatus, val onAction: () -> Unit)

/** Opens the tour again (Settings → Overview); provided by the activity, null where there is none. */
internal val LocalWelcomeTourOpener = staticCompositionLocalOf<(() -> Unit)?> { null }

/** The tour with the pairing it can start: a scanned code asks the owner the same question as in Settings (ADR-05). */
@Composable
internal fun WelcomeTourHost(
    nodes: List<ServerNode>,
    activeNodeId: String,
    requireHttps: Boolean,
    onUpsertNode: (ServerNode, Boolean) -> Unit,
    notifications: PermissionRow,
    microphone: PermissionRow,
    camera: PermissionRow,
    onFinish: () -> Unit,
) {
    val context = LocalContext.current
    val pairing = androidx.compose.runtime.remember { PairingFlow() }
    WelcomeTour(
        linked = linkedNode(nodes, activeNodeId),
        notifications = notifications, microphone = microphone, camera = camera,
        onScanQr = {
            QrScannerBridge.launch(
                context = context,
                onScanned = { scanned -> pairing.scan(nodes, scanned) },
                onError = { message -> Toast.makeText(context, message, Toast.LENGTH_LONG).show() },
            )
        },
        onTypeAddress = { pairing.addByHand(requireHttps) },
        onFinish = onFinish,
    )
    PairingDialogs(pairing, nodes, requireHttps, onUpsertNode)
}

@Composable
internal fun WelcomeTour(
    linked: ServerNode?,
    notifications: PermissionRow,
    microphone: PermissionRow,
    camera: PermissionRow,
    onScanQr: () -> Unit,
    onTypeAddress: () -> Unit,
    onFinish: () -> Unit,
) {
    val pager = rememberPagerState(pageCount = { PAGES })  // survives a rotation by itself
    val scope = rememberCoroutineScope()
    BackHandler(enabled = pager.currentPage > 0) { scope.launch { pager.animateScrollToPage(pager.currentPage - 1) } }
    // The server was linked while the third page was open: on to the permissions.
    LaunchedEffect(linked?.id) { if (linked != null && pager.currentPage == 2) pager.animateScrollToPage(3) }
    val go: (Int) -> Unit = { page -> scope.launch { pager.animateScrollToPage(page) } }
    Surface(Modifier.fillMaxSize(), color = GeminiBg) {
        Column(Modifier.fillMaxSize().safeDrawingPadding()) {
            HorizontalPager(state = pager, modifier = Modifier.weight(1f)) { page ->
                Column(
                    Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    when (page) {
                        0 -> IdeaPage()
                        1 -> InstallPage()
                        2 -> LinkPage(linked, onScanQr, onTypeAddress)
                        else -> PermissionsPage(notifications, microphone, camera)
                    }
                }
            }
            TourBar(pager, linked != null, go, onFinish)
        }
    }
}

@Composable
private fun PageTitle(text: String) {
    Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall, color = GeminiText)
}

@Composable
private fun IdeaPage() {
    Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        ColorParrot(state = ParrotState.IDLE, animated = true, modifier = Modifier.size(96.dp))
    }
    PageTitle("Your agents, from your pocket")
    Text("Your agents work on your computer.", style = MaterialTheme.typography.bodyLarge, color = GeminiText)
    Text("This phone is the remote control.", style = MaterialTheme.typography.bodyLarge, color = GeminiText)
    Text("Tasks keep going even if you close the app.", style = MaterialTheme.typography.bodyLarge, color = GeminiText)
}

@Composable
private fun InstallPage() {
    val context = LocalContext.current
    PageTitle("First, Loro on your computer")
    Text("On the computer where your agents are, open a terminal and run:", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
    CommandBox("macOS and Linux", INSTALL_UNIX)
    CommandBox("Windows (PowerShell)", INSTALL_WINDOWS)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        LoroTextButton(onClick = { shareCommands(context) }) { Text("Share") }
        LoroTextButton(onClick = { openProjectPage(context) }) { Text("Open the project page") }
    }
}

@Composable
private fun CommandBox(caption: String, command: String) {
    val clip = loroClipboard()
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(caption, style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
            // The command is not translated: it is typed as it is.
            androidx.compose.material3.Text(command, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono, color = GeminiText)
            LoroTextButton(onClick = { clip.setText(AnnotatedString(command)) }) { Text("Copy") }
        }
    }
}

@Composable
private fun LinkPage(linked: ServerNode?, onScanQr: () -> Unit, onTypeAddress: () -> Unit) {
    PageTitle("Link this phone")
    if (linked != null) {
        // Only the name: never the address or the key.
        Text("Linked to ${linked.displayName}", style = MaterialTheme.typography.titleMedium, color = GeminiBlue)
        return
    }
    Text("On your computer, open Loro's settings page (/setup): it shows a QR code.", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
    LoroTextButton(onClick = onScanQr, style = LoroButtonStyle.Primary, modifier = Modifier.fillMaxWidth()) { Text("Scan the QR") }
    LoroTextButton(onClick = onTypeAddress, modifier = Modifier.fillMaxWidth()) { Text("Type the address by hand") }
    Text(
        "Both devices need to reach each other (same Wi-Fi, Tailscale or your own address)",
        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
    )
}

@Composable
private fun PermissionsPage(notifications: PermissionRow, microphone: PermissionRow, camera: PermissionRow) {
    PageTitle("What Loro asks permission for")
    PermissionLine("Notifications", "Tells you when an agent finishes, needs you or asks something.", notifications, optional = false)
    PermissionLine("Microphone", "To dictate and talk to your agents.", microphone, optional = true)
    PermissionLine("Camera", "To scan the QR and attach photos.", camera, optional = true)
}

@Composable
private fun PermissionLine(name: String, why: String, row: PermissionRow, optional: Boolean) {
    Surface(
        shape = RoundedCornerShape(16.dp), color = GeminiSurfaceLow, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(name, style = MaterialTheme.typography.titleSmall, color = GeminiText)
            Text(why, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            if (optional && row.status != PermissionStatus.Granted) {
                Text("Asked the first time you use it", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
            }
            when (row.status) {
                PermissionStatus.Granted -> Text("On", style = MaterialTheme.typography.labelLarge, color = GeminiBlue)
                PermissionStatus.Askable -> LoroTextButton(onClick = row.onAction) { Text(if (optional) "Allow now" else "Allow") }
                PermissionStatus.NeedsSettings -> LoroTextButton(onClick = row.onAction) { Text("Open settings") }
            }
        }
    }
}

/** The page dots and the buttons of the page on screen. */
@Composable
private fun TourBar(pager: PagerState, linked: Boolean, go: (Int) -> Unit, onFinish: () -> Unit) {
    val page = pager.currentPage
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            Modifier.fillMaxWidth().semantics { contentDescription = tr("Page ${page + 1} of $PAGES") },
            horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
        ) {
            repeat(PAGES) { index ->
                Box(Modifier.size(8.dp).clip(CircleShape).background(if (index == page) GeminiBlue else GeminiOutlineVariant))
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            if (page == 0) LoroTextButton(onClick = onFinish) { Text("Skip") }
            else LoroTextButton(onClick = { go(page - 1) }) { Text("Back") }
            when (page) {
                0, 1 -> LoroTextButton(onClick = { go(page + 1) }, style = LoroButtonStyle.Primary) { Text("Next") }
                2 -> LoroTextButton(onClick = { go(3) }) { Text(if (linked) "Next" else "Skip for now") }
                else -> LoroTextButton(onClick = onFinish, style = LoroButtonStyle.Primary) { Text("Done") }
            }
        }
    }
}

private fun shareCommands(context: Context) {
    val text = "${tr("macOS and Linux")}:\n$INSTALL_UNIX\n\n${tr("Windows (PowerShell)")}:\n$INSTALL_WINDOWS"
    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
    runCatching { context.startActivity(Intent.createChooser(send, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

private fun openProjectPage(context: Context) {
    val view = Intent(Intent.ACTION_VIEW, Uri.parse(PROJECT_URL)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    runCatching { context.startActivity(view) }
}
