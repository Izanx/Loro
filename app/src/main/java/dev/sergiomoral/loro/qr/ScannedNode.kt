package dev.sergiomoral.loro.qr

import dev.sergiomoral.loro.data.ServerNode
import java.net.URI

/**
 * The node a scanned QR stands for: the one already saved with that address, updated with what the QR says
 * (its name, key and certificate pin), or the scanned one as it is (ADR-06).
 *
 * A pin the QR does not carry is not removed from a saved node: dropping it would silently turn pinning off.
 */
fun mergeScannedNode(nodes: List<ServerNode>, scanned: ServerNode): ServerNode {
    val existing = nodes.firstOrNull { it.primaryUrl.equals(scanned.primaryUrl, ignoreCase = true) } ?: return scanned
    return existing.copy(
        name = scanned.name.ifBlank { existing.name },
        primaryUrl = scanned.primaryUrl,
        apiToken = scanned.apiToken,
        certSha256 = scanned.certSha256.ifBlank { existing.certSha256 },
    )
}

/** What the owner is asked before the phone talks to a scanned address: where, and what about the certificate (ADR-05). */
data class ScanConfirmation(val hostAndPort: String, val usesPin: Boolean, val pinChanged: Boolean, val isNew: Boolean)

fun confirmationFor(nodes: List<ServerNode>, candidate: ServerNode): ScanConfirmation {
    val existing = nodes.firstOrNull { it.primaryUrl.equals(candidate.primaryUrl, ignoreCase = true) }
    val uri = runCatching { URI(candidate.primaryUrl.trim()) }.getOrNull()
    val host = uri?.host ?: candidate.primaryUrl
    val shown = if (uri != null && uri.port > 0) "$host:${uri.port}" else host
    return ScanConfirmation(
        hostAndPort = "${uri?.scheme ?: "?"}://$shown",
        usesPin = candidate.certSha256.isNotBlank(),
        pinChanged = existing != null && existing.certSha256 != candidate.certSha256,
        isNew = existing == null,
    )
}
