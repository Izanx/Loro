package dev.sergiomoral.loro.qr

import dev.sergiomoral.loro.ui.i18n.tr
import android.content.Context
import android.content.Intent
import dev.sergiomoral.loro.data.ServerNode

/** Pure-FOSS CameraX + ZXing QR scanner bridge for the `foss` flavor. */
object QrScannerBridge {
    internal var pendingOnResult: ((String) -> Unit)? = null
    internal var pendingOnError: ((String) -> Unit)? = null

    fun launch(
        context: Context,
        onScanned: (ServerNode) -> Unit,
        onError: (String) -> Unit
    ) {
        pendingOnResult = { raw ->
            val node = parseQrPairing(raw)
            if (node != null) {
                onScanned(node)
            } else {
                onError(tr("Not a valid Loro QR code"))
            }
        }
        pendingOnError = onError
        val intent = Intent(context, FossQrScannerActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
    }
}
