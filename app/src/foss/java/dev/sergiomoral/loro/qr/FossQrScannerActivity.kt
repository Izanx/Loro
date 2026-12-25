package dev.sergiomoral.loro.qr

import dev.sergiomoral.loro.ui.i18n.tr
import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.util.Size
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** Pure-FOSS CameraX + ZXing QR code scanner activity. */
class FossQrScannerActivity : ComponentActivity() {
    private val cameraExecutor = Executors.newSingleThreadExecutor()
    private val handled = AtomicBoolean(false)

    private val requestPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            renderScanner()
        } else {
            QrScannerBridge.pendingOnError?.invoke(tr("Camera permission denied"))
            clearCallbacks()
            finish()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            renderScanner()
        } else {
            requestPermission.launch(Manifest.permission.CAMERA)
        }
    }

    private fun renderScanner() {
        setContent {
            MaterialTheme {
                ScannerScreen(onClose = {
                    clearCallbacks()
                    finish()
                })
            }
        }
    }

    @Composable
    private fun ScannerScreen(onClose: () -> Unit) {
        Box(modifier = Modifier.fillMaxSize().background(Color.Black)) {
            AndroidView(
                modifier = Modifier.fillMaxSize(),
                factory = { ctx ->
                    val previewView = PreviewView(ctx)
                    startCamera(previewView)
                    previewView
                }
            )
            IconButton(
                onClick = onClose,
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(16.dp)
            ) {
                Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = Color.White)
            }
            Text(
                text = tr("Point at the Loro /setup QR code"),
                color = Color.White,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(bottom = 40.dp)
            )
        }
    }

    private fun startCamera(previewView: PreviewView) {
        val providerFuture = ProcessCameraProvider.getInstance(this)
        providerFuture.addListener({
            val provider = providerFuture.get()
            val preview = Preview.Builder().build().also {
                it.surfaceProvider = previewView.surfaceProvider
            }
            val reader = MultiFormatReader().apply {
                setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE)))
            }
            val analysis = ImageAnalysis.Builder()
                .setTargetResolution(Size(1280, 720))
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
                .also { imageAnalysis ->
                    imageAnalysis.setAnalyzer(cameraExecutor) { proxy ->
                        decodeImageProxy(reader, proxy)
                    }
                }
            runCatching {
                provider.unbindAll()
                provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
            }.onFailure { exc ->
                QrScannerBridge.pendingOnError?.invoke(
                    exc.localizedMessage ?: tr("The camera could not be started")
                )
                clearCallbacks()
                finish()
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun decodeImageProxy(reader: MultiFormatReader, proxy: ImageProxy) {
        try {
            if (handled.get()) return
            val plane = proxy.planes.firstOrNull() ?: return
            val buffer = plane.buffer
            val data = ByteArray(buffer.remaining())
            buffer.get(data)
            val source = PlanarYUVLuminanceSource(
                data,
                plane.rowStride,
                proxy.height,
                0,
                0,
                proxy.width,
                proxy.height,
                false
            )
            val bitmap = BinaryBitmap(HybridBinarizer(source))
            val result = reader.decodeWithState(bitmap)
            if (handled.compareAndSet(false, true)) {
                val text = result.text.orEmpty()
                runOnUiThread {
                    QrScannerBridge.pendingOnResult?.invoke(text)
                    clearCallbacks()
                    finish()
                }
            }
        } catch (_: Exception) {
            // Frame without QR code; continue scanning.
        } finally {
            reader.reset()
            proxy.close()
        }
    }

    private fun clearCallbacks() {
        QrScannerBridge.pendingOnResult = null
        QrScannerBridge.pendingOnError = null
    }

    override fun onDestroy() {
        super.onDestroy()
        cameraExecutor.shutdown()
        // Closed with «back» or by the system: do not keep the screen's callbacks until the next scan (ADR-23).
        if (isFinishing) clearCallbacks()
    }
}
