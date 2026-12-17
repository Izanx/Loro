package dev.sergiomoral.loro.qr

import dev.sergiomoral.loro.ui.i18n.tr
import android.content.Context
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import dev.sergiomoral.loro.data.ServerNode

/** Google Play Services ML Kit QR scanner implementation for the `play` flavor. */
object QrScannerBridge {
    fun launch(
        context: Context,
        onScanned: (ServerNode) -> Unit,
        onError: (String) -> Unit
    ) {
        val options = GmsBarcodeScannerOptions.Builder()
            .setBarcodeFormats(Barcode.FORMAT_QR_CODE)
            .enableAutoZoom()
            .build()
        val scanner = GmsBarcodeScanning.getClient(context, options)
        scanner.startScan()
            .addOnSuccessListener { barcode ->
                val raw = barcode.rawValue.orEmpty()
                val node = parseQrPairing(raw)
                if (node != null) {
                    onScanned(node)
                } else {
                    onError(tr("Not a valid Loro QR code"))
                }
            }
            .addOnFailureListener { exc ->
                onError(exc.localizedMessage ?: tr("The QR scanner could not be opened"))
            }
    }
}
