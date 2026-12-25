package dev.sergiomoral.loro.ui.components

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.automirrored.rounded.Assignment
import androidx.compose.material.icons.automirrored.rounded.CallMerge
import androidx.compose.material.icons.automirrored.rounded.Logout
import androidx.compose.material.icons.automirrored.rounded.CallSplit
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.automirrored.rounded.Reply
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.automirrored.rounded.Undo
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AddComment
import androidx.compose.material.icons.rounded.AttachFile
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.Block
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckBox
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.CloudDownload
import androidx.compose.material.icons.rounded.Compare
import androidx.compose.material.icons.rounded.CompareArrows
import androidx.compose.material.icons.rounded.Compress
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.CreateNewFolder
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.Fullscreen
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.HourglassTop
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Link
import androidx.compose.material.icons.rounded.NoteAdd
import androidx.compose.material.icons.rounded.PersonAdd
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.RateReview
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Remove
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.SkipNext
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material.icons.rounded.Upload
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.vector.ImageVector

/**
 * Design rule (same as the web, button-icons.js): every action button carries an icon before its word. A Loro button
 * whose label is in this list gets its icon by itself (the i18n `Text` draws it); add the label here when you create a
 * new button. Buttons that already draw their own icon pass `autoIcon = false` to LoroTextButton.
 */
object ButtonIcons {
    private val icons: Map<String, ImageVector> by lazy {
        mapOf(
            "Allow now" to Icons.Rounded.Check, "Skip for now" to Icons.Rounded.SkipNext, "Create" to Icons.Rounded.Add,
            "How to install it" to Icons.AutoMirrored.Rounded.OpenInNew, "Copy diagnostics" to Icons.Rounded.ContentCopy,
            "Update" to Icons.Rounded.Download, "Leave" to Icons.AutoMirrored.Rounded.Logout,
            "Add" to Icons.Rounded.Add, "Add criterion" to Icons.Rounded.Add, "Add executor" to Icons.Rounded.PersonAdd,
            "Add output to draft" to Icons.Rounded.NoteAdd, "Add to message" to Icons.Rounded.NoteAdd,
            "Allow" to Icons.Rounded.Check, "Allow notices" to Icons.Rounded.Check, "Another agent" to Icons.Rounded.SwapHoriz,
            "Apply" to Icons.Rounded.CheckCircle, "Apply this one" to Icons.Rounded.Check, "Approve" to Icons.Rounded.CheckCircle,
            "Attach" to Icons.Rounded.AttachFile, "Back" to Icons.AutoMirrored.Rounded.ArrowBack,
            "Back to results" to Icons.AutoMirrored.Rounded.ArrowBack, "Back to the previous copy" to Icons.AutoMirrored.Rounded.Undo,
            "Bring back" to Icons.AutoMirrored.Rounded.Undo, "Cancel" to Icons.Rounded.Close,
            "Carry on when it is back" to Icons.Rounded.HourglassTop, "Change" to Icons.Rounded.SwapHoriz,
            "Change and continue" to Icons.Rounded.SwapHoriz, "Change approach" to Icons.AutoMirrored.Rounded.CallSplit,
            "Check again" to Icons.Rounded.Refresh, "Check connection" to Icons.Rounded.Refresh, "Check now" to Icons.Rounded.Refresh,
            "Clear" to Icons.Rounded.Delete, "Close" to Icons.Rounded.Close, "Compact" to Icons.Rounded.Compress,
            "Compare" to Icons.Rounded.CompareArrows, "Compare versions" to Icons.Rounded.Compare,
            "Connection settings" to Icons.Rounded.Settings, "Continue" to Icons.AutoMirrored.Rounded.ArrowForward,
            "Continue in a copy" to Icons.AutoMirrored.Rounded.CallSplit, "Continue in a new conversation" to Icons.Rounded.AddComment,
            "Continue with another agent" to Icons.Rounded.SwapHoriz, "Copy" to Icons.Rounded.ContentCopy,
            "Copy command" to Icons.Rounded.ContentCopy, "Copy summary" to Icons.Rounded.ContentCopy,
            "Copy the detail" to Icons.Rounded.ContentCopy, "Delete" to Icons.Rounded.Delete, "Delete local copy" to Icons.Rounded.Delete,
            "Delete them" to Icons.Rounded.Delete, "Deliver now" to Icons.AutoMirrored.Rounded.Send, "Discard" to Icons.Rounded.Delete,
            "Discard all" to Icons.Rounded.Delete, "Done" to Icons.Rounded.Check, "Download" to Icons.Rounded.Download,
            "Duplicate" to Icons.Rounded.ContentCopy, "Edit" to Icons.Rounded.Edit, "Export" to Icons.Rounded.Share,
            "Fetch" to Icons.Rounded.CloudDownload, "Follow" to Icons.Rounded.Visibility, "Forget this state" to Icons.Rounded.Delete,
            "Full screen" to Icons.Rounded.Fullscreen, "Go ahead" to Icons.Rounded.PlayArrow, "Go back" to Icons.AutoMirrored.Rounded.Undo,
            "Got it" to Icons.Rounded.Check, "Ignore" to Icons.Rounded.Block, "Import" to Icons.Rounded.Upload,
            "Keep" to Icons.Rounded.Check, "Keep both" to Icons.Rounded.ContentCopy, "Keep current file" to Icons.Rounded.Description,
            "Keep editing" to Icons.Rounded.Edit, "Keep going" to Icons.Rounded.PlayArrow, "Keep mine" to Icons.Rounded.Check,
            "Keep waiting" to Icons.Rounded.HourglassTop, "Listen" to Icons.AutoMirrored.Rounded.VolumeUp,
            "Load more commits" to Icons.Rounded.ExpandMore, "Mark «Yes»" to Icons.Rounded.CheckBox,
            "Merge" to Icons.AutoMirrored.Rounded.CallMerge, "New" to Icons.Rounded.Add,
            "New copy on a branch" to Icons.AutoMirrored.Rounded.CallSplit, "New folder" to Icons.Rounded.CreateNewFolder,
            "New memory" to Icons.Rounded.Add, "New prompt" to Icons.Rounded.Add, "Next" to Icons.AutoMirrored.Rounded.ArrowForward,
            "Not now" to Icons.Rounded.Close, "OK" to Icons.Rounded.Check, "Open" to Icons.AutoMirrored.Rounded.OpenInNew,
            "Open as text" to Icons.Rounded.Description, "Open settings" to Icons.Rounded.Settings,
            "Open Android notifications" to Icons.Rounded.Settings, "Open terminal" to Icons.Rounded.Terminal,
            "Open the orchestrator settings" to Icons.Rounded.Settings, "Open the project page" to Icons.AutoMirrored.Rounded.OpenInNew,
            "Orchestrator settings" to Icons.Rounded.Settings, "Pull" to Icons.Rounded.Download, "Refresh" to Icons.Rounded.Refresh,
            "Reject" to Icons.Rounded.Close, "Reject and say what to do" to Icons.Rounded.RateReview,
            "Reject and send" to Icons.AutoMirrored.Rounded.Send, "Reload" to Icons.Rounded.Refresh, "Remove" to Icons.Rounded.Remove,
            "Replace" to Icons.Rounded.SwapHoriz, "Reply" to Icons.AutoMirrored.Rounded.Reply,
            "Reset chat settings" to Icons.Rounded.RestartAlt, "Restart" to Icons.Rounded.RestartAlt,
            "Restore" to Icons.AutoMirrored.Rounded.Undo, "Retire" to Icons.Rounded.Delete, "Review" to Icons.Rounded.RateReview,
            "Review and create" to Icons.Rounded.RateReview, "Run" to Icons.Rounded.PlayArrow, "Save" to Icons.Rounded.Save,
            "Save as new profile" to Icons.Rounded.Save, "Save diagnostic report" to Icons.Rounded.Download,
            "Scan the QR" to Icons.Rounded.QrCodeScanner, "See activity" to Icons.AutoMirrored.Rounded.Assignment,
            "See detail" to Icons.Rounded.Info, "See the welcome tour" to Icons.Rounded.Info, "Send" to Icons.AutoMirrored.Rounded.Send,
            "Send answers" to Icons.AutoMirrored.Rounded.Send, "Set current changes aside" to Icons.Rounded.Save,
            "Share" to Icons.Rounded.Share, "Show all" to Icons.Rounded.ExpandMore, "Show in its folder" to Icons.Rounded.FolderOpen,
            "Show older" to Icons.Rounded.History, "Skip" to Icons.Rounded.SkipNext, "Start with this contract" to Icons.Rounded.PlayArrow,
            "Still valid" to Icons.Rounded.Check, "Stop" to Icons.Rounded.Stop, "Stop and continue" to Icons.Rounded.Stop,
            "Stop and send" to Icons.Rounded.Stop, "Stop the commands" to Icons.Rounded.Stop, "Stop the other work" to Icons.Rounded.Stop,
            "Summarize here (free)" to Icons.Rounded.Compress, "Summarize with the agent" to Icons.Rounded.AutoAwesome,
            "Test voice" to Icons.AutoMirrored.Rounded.VolumeUp, "Try again" to Icons.Rounded.Refresh,
            "Type the address by hand" to Icons.Rounded.Edit, "Update the existing one" to Icons.Rounded.Refresh,
            "Upload" to Icons.Rounded.Upload, "Use" to Icons.Rounded.Check, "Use this folder" to Icons.Rounded.FolderOpen,
            "View" to Icons.Rounded.Visibility, "View full screen" to Icons.Rounded.Fullscreen,
            "View task" to Icons.AutoMirrored.Rounded.Assignment, "Wait" to Icons.Rounded.HourglassTop,
            "Wait in the queue" to Icons.Rounded.HourglassTop, "What is new" to Icons.Rounded.Info,
            "Search" to Icons.Rounded.Search, "Copied" to Icons.Rounded.Check,
            "Copy prompt" to Icons.Rounded.ContentCopy, "Create skill" to Icons.Rounded.AutoAwesome,
            "Creating…" to Icons.Rounded.HourglassTop, "Loading…" to Icons.Rounded.HourglassTop,
            "Saving…" to Icons.Rounded.HourglassTop, "Details" to Icons.Rounded.Info,
            "Hide details" to Icons.Rounded.ExpandLess, "Export task" to Icons.Rounded.Share,
            "Hide" to Icons.Rounded.ExpandLess, "Hide diff" to Icons.Rounded.ExpandLess,
            "Hide difference" to Icons.Rounded.ExpandLess, "Hide help" to Icons.Rounded.ExpandLess,
            "Hide its diff" to Icons.Rounded.ExpandLess, "Hide its report" to Icons.Rounded.ExpandLess,
            "Its diff" to Icons.Rounded.Compare, "Its report" to Icons.Rounded.Description,
            "View diff" to Icons.Rounded.Compare, "View difference" to Icons.Rounded.Compare,
            "Leave for later" to Icons.Rounded.HourglassTop, "Make the versions" to Icons.Rounded.PlayArrow,
            "New conversation" to Icons.Rounded.AddComment, "Not connecting?" to Icons.Rounded.Info,
            "Propose installation" to Icons.Rounded.Download, "Replace skill" to Icons.Rounded.SwapHoriz,
            "Show less" to Icons.Rounded.ExpandLess, "Show more" to Icons.Rounded.ExpandMore,
            "View tasks" to Icons.AutoMirrored.Rounded.Assignment,
            "Ask" to Icons.AutoMirrored.Rounded.Send,
            "With another agent" to Icons.Rounded.SwapHoriz, "Connect" to Icons.Rounded.Link,
        )
    }

    fun of(label: String): ImageVector? = icons[label.trim()]
}

/** True inside a Loro button that draws its icon from its label (see ButtonIcons). */
val LocalButtonAutoIcon = staticCompositionLocalOf { false }
