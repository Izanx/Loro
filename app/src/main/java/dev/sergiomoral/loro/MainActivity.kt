package dev.sergiomoral.loro

import dev.sergiomoral.loro.ui.addSharedContent
import dev.sergiomoral.loro.ui.onSystemSpeechResult
import dev.sergiomoral.loro.ui.selectConversationWhenReady
import dev.sergiomoral.loro.ui.startLiveWhenReady
import dev.sergiomoral.loro.ui.i18n.tr
import android.Manifest
import androidx.compose.runtime.setValue
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import android.speech.RecognizerIntent
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.content.IntentCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import dev.sergiomoral.loro.ui.MainScreen
import dev.sergiomoral.loro.ui.MainViewModel
import dev.sergiomoral.loro.ui.components.FullScreenHost
import dev.sergiomoral.loro.ui.theme.LoroTheme
import dev.sergiomoral.loro.util.LiveShortcuts
import dev.sergiomoral.loro.util.NotificationHelper
import java.io.File

class MainActivity : ComponentActivity() {

    private val viewModel: MainViewModel by viewModels()

    private var pendingAudioCallback: (() -> Unit)? = null
    private var pendingCameraUri: Uri? = null
    private var pendingExportBytes: ByteArray? = null

    private val audioPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            pendingAudioCallback?.invoke()
        }
        pendingAudioCallback = null
    }

    private var askNotifications by androidx.compose.runtime.mutableStateOf(false)

    private val notificationPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { _ -> }

    private val cameraPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            launchCameraInternal()
        }
    }

    private val pickMediaLauncher = registerForActivityResult(
        ActivityResultContracts.PickMultipleVisualMedia(maxItems = 4)
    ) { uris ->
        viewModel.reviewImages(uris.map { it to resolveFilename(it) })
    }

    private val pickDocumentLauncher = registerForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri ->
        if (uri != null) {
            viewModel.addAttachment(uri, resolveFilename(uri))
        }
    }

    private val takePictureLauncher = registerForActivityResult(
        ActivityResultContracts.TakePicture()
    ) { success ->
        val uri = pendingCameraUri
        if (success && uri != null) {
            viewModel.reviewImages(listOf(uri to "cam_${System.currentTimeMillis()}.jpg"))
        }
        pendingCameraUri = null
    }

    private val systemSpeechLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == RESULT_OK) {
            val text = result.data
                ?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
                ?.firstOrNull()
                .orEmpty()
            if (text.isNotBlank()) {
                viewModel.onSystemSpeechResult(text)
            }
        }
    }

    private val exportDocumentLauncher = registerForActivityResult(
        ActivityResultContracts.CreateDocument("*/*")
    ) { uri ->
        val bytes = pendingExportBytes
        pendingExportBytes = null
        if (uri != null && bytes != null) {
            val saved = runCatching { contentResolver.openOutputStream(uri)?.use { it.write(bytes) } != null }.getOrDefault(false)
            if (!saved) viewModel.reportExportFailed()  // the user must not believe it was saved
        }
    }

    override fun onStart() {
        super.onStart()
        // A rotation stops and starts the activity but the app never left the screen: no reconnect, no replay (ADV-13).
        if (viewModel.skipNextForeground) viewModel.skipNextForeground = false else viewModel.setAppForeground(true)
    }

    override fun onStop() {
        super.onStop()
        if (isChangingConfigurations) viewModel.skipNextForeground = true else viewModel.setAppForeground(false)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIncomingShare(intent)
        handleNotificationTap(intent)
        handleLiveRequest(intent)
    }

    /** The Quick Settings tile or the shortcut: open Live once the microphone is allowed. */
    private fun handleLiveRequest(intent: Intent?) {
        if (!LiveShortcuts.asksForLive(intent)) return
        setIntent(Intent(this, MainActivity::class.java))
        withMicrophone { viewModel.startLiveWhenReady() }
    }

    private fun withMicrophone(action: () -> Unit) {
        val granted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (granted) {
            action()
        } else {
            pendingAudioCallback = action
            audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
        }
    }

    /** A notice opened the app on its conversation (AVI-04). Read once, so a rotation does not repeat it. */
    private fun handleNotificationTap(intent: Intent?) {
        val conversationId = intent?.getStringExtra(NotificationHelper.EXTRA_OPEN_CONVERSATION)
        if (conversationId.isNullOrBlank()) return
        intent.removeExtra(NotificationHelper.EXTRA_OPEN_CONVERSATION)
        // ADR-17: the activity is exported (the share), so any app can send this extra: only the ids Loro itself writes pass.
        if (!Regex("[A-Za-z0-9._-]{1,128}").matches(conversationId)) return
        viewModel.selectConversationWhenReady(conversationId)
    }

    private fun handleIncomingShare(intent: Intent?) {
        if (intent == null) return
        when (intent.action) {
            Intent.ACTION_SEND -> {
                val text = intent.getStringExtra(Intent.EXTRA_TEXT)
                val subject = intent.getStringExtra(Intent.EXTRA_SUBJECT)
                val combinedText = listOfNotNull(
                    subject?.takeIf { it.isNotBlank() && it != text },
                    text?.takeIf { it.isNotBlank() }
                ).joinToString("\n").takeIf { it.isNotBlank() }
                val streamUri = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
                viewModel.addSharedContent(combinedText, listOfNotNull(streamUri))
            }
            Intent.ACTION_SEND_MULTIPLE -> {
                val text = intent.getStringExtra(Intent.EXTRA_TEXT)
                val uris = IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
                    .orEmpty()
                viewModel.addSharedContent(text, uris)
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        // The camera app may be in front for long: if Android ends this process meanwhile, the photo still has where to go (ADV-12).
        pendingCameraUri?.let { outState.putString(STATE_CAMERA_URI, it.toString()) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        savedInstanceState?.getString(STATE_CAMERA_URI)?.let { pendingCameraUri = Uri.parse(it) }
        dev.sergiomoral.loro.util.StepUp.attach(this)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val hasNotif = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            // UX-18: explain first (with a preview) instead of the bare system question.
            val prefs = getSharedPreferences("loro_ui", MODE_PRIVATE)
            if (!hasNotif && !prefs.getBoolean("notification_primer_seen", false)) askNotifications = true
        }
        LiveShortcuts.publish(this)
        val fresh = isFreshShare(savedInstanceState != null, intent?.flags ?: 0)
        if (fresh) handleIncomingShare(intent)
        handleNotificationTap(intent)
        if (fresh) handleLiveRequest(intent)
        enableEdgeToEdge()
        setContent {
            val uiState by viewModel.uiState.collectAsStateWithLifecycle()
            val allowRotation = uiState.settings.client.allowRotation
            val language = uiState.settings.client.language
            LaunchedEffect(language) { AppLanguage.choose(language) }
            LaunchedEffect(allowRotation) {
                val target = if (allowRotation) {
                    ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                } else {
                    ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                }
                if (requestedOrientation != target) {
                    requestedOrientation = target
                }
            }
            val darkTheme = when (uiState.settings.themeMode) {
                "light" -> false
                "dark" -> true
                else -> isSystemInDarkTheme()
            }
            LoroTheme(
                darkTheme = darkTheme,
                paletteId = uiState.settings.themePalette,
                fontId = uiState.settings.themeFont,
                iconId = uiState.settings.themeIcon
            ) {
                if (askNotifications) {
                    val done = { getSharedPreferences("loro_ui", MODE_PRIVATE).edit().putBoolean("notification_primer_seen", true).apply(); askNotifications = false }
                    dev.sergiomoral.loro.ui.components.NotificationPrimer(
                        onAllow = { done(); notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS) },
                        onLater = { done() },
                    )
                }
                FullScreenHost {
                    MainScreen(
                        viewModel = viewModel,
                        onPickGalleryImage = {
                            pickMediaLauncher.launch(
                                PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
                            )
                        },
                        onPickDocument = {
                            pickDocumentLauncher.launch(
                                arrayOf("text/*", "application/json", "application/pdf", "*/*")
                            )
                        },
                        onTakeCameraPhoto = {
                            val hasCam = ContextCompat.checkSelfPermission(
                                this,
                                Manifest.permission.CAMERA
                            ) == PackageManager.PERMISSION_GRANTED
                            if (hasCam) {
                                launchCameraInternal()
                            } else {
                                cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
                            }
                        },
                        onLaunchSystemSpeech = {
                            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                                putExtra(RecognizerIntent.EXTRA_LANGUAGE, AppLanguage.locale.toLanguageTag())
                                putExtra(RecognizerIntent.EXTRA_PROMPT, tr("Talk to Loro…"))
                            }
                            runCatching { systemSpeechLauncher.launch(intent) }
                        },
                        onExportFile = { name, bytes ->
                            pendingExportBytes = bytes
                            exportDocumentLauncher.launch(name)
                        },
                        onEnsureAudioPermission = { onGranted -> withMicrophone(onGranted) }
                    )
                }
            }
        }
    }

    private fun launchCameraInternal() {
        val dir = File(cacheDir, "images").apply { mkdirs() }
        val file = File(dir, "capture_${System.currentTimeMillis()}.jpg")
        val uri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", file)
        pendingCameraUri = uri
        takePictureLauncher.launch(uri)
    }

    private fun resolveFilename(uri: Uri): String {
        contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (nameIdx >= 0 && cursor.moveToFirst()) {
                val name = cursor.getString(nameIdx)
                if (!name.isNullOrBlank()) return name
            }
        }
        return "image_${System.currentTimeMillis()}.jpg"
    }
}

private const val STATE_CAMERA_URI = "pending_camera_uri"
