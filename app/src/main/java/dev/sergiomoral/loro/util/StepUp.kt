package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.ui.i18n.tr
import android.app.Activity
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import android.widget.Toast
import java.lang.ref.WeakReference

/** Fingerprint, face or screen lock before a risky action (S3). Optional and off by default. */
object StepUp {
    val available = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q

    private var host = WeakReference<Activity>(null)

    fun attach(activity: Activity) {
        host = WeakReference(activity)
    }

    /** Runs [onConfirmed] only after the owner proves who they are; cancelling leaves everything as it was. */
    fun ask(reason: String, onConfirmed: () -> Unit) {
        val activity = host.get() ?: return
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return
        val builder = BiometricPrompt.Builder(activity).setTitle(tr("Confirm it is you")).setDescription(reason)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            builder.setAllowedAuthenticators(
                BiometricManager.Authenticators.BIOMETRIC_WEAK or BiometricManager.Authenticators.DEVICE_CREDENTIAL
            )
        } else {
            @Suppress("DEPRECATION")
            builder.setDeviceCredentialAllowed(true)
        }
        builder.build().authenticate(
            CancellationSignal(),
            activity.mainExecutor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult?) = onConfirmed()

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence?) {
                    Toast.makeText(activity, errString, Toast.LENGTH_LONG).show()
                }
            }
        )
    }
}
