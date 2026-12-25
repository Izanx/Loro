package dev.sergiomoral.loro.qr

import dev.sergiomoral.loro.ui.i18n.tr
import android.net.Uri
import dev.sergiomoral.loro.data.ServerNode
import dev.sergiomoral.loro.network.isValidCertPin
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
private data class QrPairingPayload(
    val name: String = "",
    val url: String = "",
    val token: String = "",
    val code: String = "",
    val cert_sha256: String = ""
)

private val qrJson = Json {
    ignoreUnknownKeys = true
    isLenient = true
}

/** Schemes of a pairing link (compat: the second one is from servers before the rename). */
internal val PAIRING_SCHEMES = listOf("loro://", "voxnode://") // compat: voxnode:// is the scheme before the rename

/** Whether [text] is a pairing link rather than the JSON payload. */
internal fun isPairingLink(text: String): Boolean = PAIRING_SCHEMES.any { text.startsWith(it, ignoreCase = true) }

/** Parses a Loro QR payload (JSON or `loro://` URI) into a [ServerNode]. */
fun parseQrPairing(raw: String): ServerNode? {
    val trimmed = raw.trim()
    if (trimmed.startsWith("{")) {
        val parsed = runCatching { qrJson.decodeFromString<QrPairingPayload>(trimmed) }.getOrNull()
        if (parsed != null && parsed.url.isNotBlank()) {
            // A malformed pin must not silently turn into "no pinning".
            if (!isValidCertPin(parsed.cert_sha256.trim().lowercase())) return null
            val resolvedToken = parsed.token.trim().ifBlank {
                parsed.code.trim().takeIf { it.isNotBlank() }?.let { "pair:$it" }.orEmpty()
            }
            return ServerNode(
                name = parsed.name.trim().ifBlank { tr("Node") },
                primaryUrl = parsed.url.trim().trimEnd('/'),
                apiToken = resolvedToken,
                certSha256 = parsed.cert_sha256.trim().lowercase()
            )
        }
    }
    if (isPairingLink(trimmed)) {
        val uri = runCatching { Uri.parse(trimmed) }.getOrNull() ?: return null
        val url = uri.getQueryParameter("url").orEmpty().trim().trimEnd('/')
        val token = uri.getQueryParameter("token").orEmpty().trim()
        val code = uri.getQueryParameter("code").orEmpty().trim()
        val name = uri.getQueryParameter("name").orEmpty().trim().ifBlank { tr("Node") }
        val certSha = uri.getQueryParameter("cert_sha256").orEmpty().trim().lowercase()
        val resolvedToken = token.ifBlank { code.takeIf { it.isNotBlank() }?.let { "pair:$it" }.orEmpty() }
        if (url.isNotBlank() && isValidCertPin(certSha)) {
            return ServerNode(name = name, primaryUrl = url, apiToken = resolvedToken, certSha256 = certSha)
        }
    }
    return null
}
