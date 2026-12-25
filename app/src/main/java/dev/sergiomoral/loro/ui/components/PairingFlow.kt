package dev.sergiomoral.loro.ui.components

import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.network.isCleartextAllowed
import dev.sergiomoral.loro.network.isVpnActive
import dev.sergiomoral.loro.qr.confirmationFor
import dev.sergiomoral.loro.qr.mergeScannedNode
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/**
 * Pairing a server by QR or by hand: what was scanned waits for the owner's confirmation (ADR-05) and a node that
 * fails the address checks goes to the editor. Settings and the welcome tour share it, so a QR is never saved
 * without the same question.
 */
internal class PairingFlow {
    /** A scanned node waiting for the owner to confirm where it leads. */
    var scanned by mutableStateOf<ServerNode?>(null)

    /** The node in the editor sheet, if any. */
    var editing by mutableStateOf<ServerNode?>(null)
    var isNew by mutableStateOf(false)

    /** A QR can come from anywhere: it is only a candidate until [PairingDialogs] gets the owner's yes (ADR-05). */
    fun scan(nodes: List<ServerNode>, node: ServerNode) {
        scanned = mergeScannedNode(nodes, node)
    }

    fun addByHand(requireHttps: Boolean) {
        isNew = true
        editing = ServerNode(name = "", primaryUrl = if (requireHttps) "https://" else "http://", apiToken = "")
    }

    fun edit(node: ServerNode) {
        isNew = false
        editing = node
    }
}

/** The confirmation of a scanned server and the node editor: the dialogs of [flow]. */
@Composable
internal fun PairingDialogs(
    flow: PairingFlow,
    nodes: List<ServerNode>,
    requireHttps: Boolean,
    onUpsertNode: (ServerNode, Boolean) -> Unit,
) {
    val context = LocalContext.current
    flow.scanned?.let { candidate ->
        val ask = confirmationFor(nodes, candidate)
        LoroAlertDialog(
            onDismissRequest = { flow.scanned = null },
            title = { Text("Pair with this server?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(ask.hostAndPort, fontWeight = FontWeight.Bold)
                    Text(
                        if (ask.usesPin) "It will only be trusted with this certificate fingerprint." else "No certificate fingerprint: it relies on the system's.",
                        style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                    )
                    if (ask.pinChanged) {
                        Text("The certificate fingerprint is different from the one saved.", style = MaterialTheme.typography.bodySmall, color = GeminiError)
                    }
                    Text("Everything you write afterwards will be sent there. Scan only QR codes you trust.", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
            },
            dismissButton = { LoroTextButton(onClick = { flow.scanned = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(onClick = {
                    flow.scanned = null
                    if ((requireHttps && !candidate.primaryUrl.startsWith("https://", ignoreCase = true)) ||
                        !isCleartextAllowed(candidate.primaryUrl, isVpnActive(context))) {
                        flow.isNew = ask.isNew
                        flow.editing = candidate
                    } else {
                        onUpsertNode(candidate, true)
                        Toast.makeText(context, tr("Node '${candidate.name}' paired"), Toast.LENGTH_SHORT).show()
                    }
                }) { Text("Pair") }
            },
        )
    }
    flow.editing?.let { node ->
        PairingNodeEditor(
            initial = node,
            isNew = flow.isNew,
            requireHttps = requireHttps,
            onDismiss = { flow.editing = null },
            onSave = { saved ->
                onUpsertNode(saved, true)
                flow.editing = null
            },
        )
    }
}
