package dev.sergiomoral.loro.ui

import android.net.Uri
import androidx.compose.runtime.Stable
import androidx.compose.runtime.mutableStateOf
import java.io.File

/** Shared state for transient chat controls. Each property has its own snapshot read scope. */
@Stable
internal class MainScreenUi {
    val workspaceReferenceState = mutableStateOf<String?>(null)
    val showAttachmentSheetState = mutableStateOf(false)
    val showPromptsSheetState = mutableStateOf(false)
    val prefillPromptTextState = mutableStateOf<String?>(null)
    val showModelAgentSheetState = mutableStateOf(false)
    val retryPromptTargetState = mutableStateOf<String?>(null)
    val editingMessageTargetState = mutableStateOf<Pair<String, String>?>(null)
    val codeViewerTargetState = mutableStateOf<Pair<File, String>?>(null)
    val showInChatSearchState = mutableStateOf(false)
    val inChatSearchQueryState = mutableStateOf("")
    val inChatSearchIdxState = mutableStateOf(0)
    val showChatActionsSheetState = mutableStateOf(false)
    val showServerConnectionSheetState = mutableStateOf(false)
    val showSettingsScreenState = mutableStateOf(false)
    /** The tab Settings opens on: the server card of the drawer goes straight to «Nodes and connection». */
    val settingsStartSectionState = mutableStateOf(dev.sergiomoral.loro.ui.components.SettingsSection.Home)
    val showExitConfirmState = mutableStateOf(false)
    val autoFollowState = mutableStateOf(true)
    val templateState = mutableStateOf<String?>(null)
    val editingImageState = mutableStateOf<Uri?>(null)
    val editingQueuedState = mutableStateOf<WaitingMessage?>(null)
    val showSchedulesState = mutableStateOf(false)
    val showMaintenanceState = mutableStateOf(false)
    val previewImageSourceState = mutableStateOf<Pair<Any, String>?>(null)

    /**
     * What survives a rotation or a change of theme, language or font size (the activity is recreated): the sheets and
     * searches that are open and the text typed in them (ADU-05). What cannot be written down (files, images, queued
     * messages) is left out and closes, as before.
     */
    fun toSaved(): List<Any?> = listOf(
        workspaceReferenceState.value, showAttachmentSheetState.value, showPromptsSheetState.value, prefillPromptTextState.value,
        showModelAgentSheetState.value, retryPromptTargetState.value,
        editingMessageTargetState.value?.first, editingMessageTargetState.value?.second,
        showInChatSearchState.value, inChatSearchQueryState.value, inChatSearchIdxState.value,
        showChatActionsSheetState.value, showServerConnectionSheetState.value, showSettingsScreenState.value,
        showExitConfirmState.value, autoFollowState.value, templateState.value, showSchedulesState.value, showMaintenanceState.value,
    )

    companion object {
        @Suppress("UNCHECKED_CAST", "MagicNumber")
        fun fromSaved(saved: List<Any?>): MainScreenUi = MainScreenUi().also { ui ->
            if (saved.size < 19) return@also
            ui.workspaceReferenceState.value = saved[0] as String?
            ui.showAttachmentSheetState.value = saved[1] as Boolean
            ui.showPromptsSheetState.value = saved[2] as Boolean
            ui.prefillPromptTextState.value = saved[3] as String?
            ui.showModelAgentSheetState.value = saved[4] as Boolean
            ui.retryPromptTargetState.value = saved[5] as String?
            val editId = saved[6] as String?
            val editText = saved[7] as String?
            ui.editingMessageTargetState.value = if (editId != null && editText != null) editId to editText else null
            ui.showInChatSearchState.value = saved[8] as Boolean
            ui.inChatSearchQueryState.value = saved[9] as String
            ui.inChatSearchIdxState.value = saved[10] as Int
            ui.showChatActionsSheetState.value = saved[11] as Boolean
            ui.showServerConnectionSheetState.value = saved[12] as Boolean
            ui.showSettingsScreenState.value = saved[13] as Boolean
            ui.showExitConfirmState.value = saved[14] as Boolean
            ui.autoFollowState.value = saved[15] as Boolean
            ui.templateState.value = saved[16] as String?
            ui.showSchedulesState.value = saved[17] as Boolean
            ui.showMaintenanceState.value = saved[18] as Boolean
        }
    }
}
