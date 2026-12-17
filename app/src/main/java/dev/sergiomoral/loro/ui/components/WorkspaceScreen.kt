package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.ui.rememberPersistentFloat
import dev.sergiomoral.loro.ui.loroClipboard
import androidx.compose.ui.semantics.Role

import dev.sergiomoral.loro.ui.isImagePath
import dev.sergiomoral.loro.ui.readableError
import dev.sergiomoral.loro.ui.theme.LoroMono
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.material.icons.rounded.Movie
import androidx.compose.material.icons.rounded.Terminal
import androidx.compose.material.icons.rounded.FileCopy
import androidx.compose.material.icons.rounded.Link
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.DriveFolderUpload
import androidx.compose.material.icons.automirrored.rounded.DriveFileMove
import androidx.compose.material.icons.automirrored.rounded.Sort
import androidx.compose.material.icons.rounded.Computer
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.rounded.Pin
import androidx.compose.material.icons.automirrored.rounded.Undo
import androidx.compose.material.icons.automirrored.rounded.Redo
import androidx.compose.material.icons.rounded.AttachFile
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.CheckBox
import androidx.compose.material.icons.automirrored.rounded.InsertDriveFile
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.Code
import androidx.compose.material.icons.rounded.CreateNewFolder
import androidx.compose.material.icons.rounded.DataObject
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Folder
import androidx.compose.material.icons.rounded.FolderZip
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.NoteAdd
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.Search
import androidx.compose.ui.draw.clip
import dev.sergiomoral.loro.ui.openDownloadedFile
import dev.sergiomoral.loro.util.catchingNonCancellation
import java.io.File
import androidx.compose.material.icons.rounded.Upload
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material.icons.rounded.ZoomIn
import androidx.compose.material.icons.rounded.ZoomOut
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiViolet
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.input.OffsetMapping
import androidx.compose.ui.text.input.TransformedText
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.sergiomoral.loro.data.UploadedImage
import dev.sergiomoral.loro.data.ProjectMatch
import dev.sergiomoral.loro.data.ProjectSearch
import dev.sergiomoral.loro.data.WorkspaceEntry
import dev.sergiomoral.loro.network.LoroApiClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.i18n.tr

internal data class WorkspaceTab(
    val path: String,
    val value: TextFieldValue,
    val saved: String,
    val revision: String,
    val scroll: Int = 0,
    /** "modified" or "deleted" when the file changed on disk under unsaved work. */
    val changed: String = "",
    val diskRevision: String = "",
    /** Line to show when the editor opens. */
    val line: Int = 0,
)

private data class WorkspaceTransfer(val paths: List<String>, val archive: Boolean)

internal class WorkspaceFilesState {
    val directory = mutableStateOf("")
    val entries = mutableStateOf(emptyList<WorkspaceEntry>())
    val nextOffset = mutableStateOf<Int?>(null)
    val filter = mutableStateOf("")
    val searchScope = mutableStateOf(SearchScope.Folder)
    val sort = mutableStateOf("name")
    val selected = mutableStateOf(emptySet<String>())
    val selecting = mutableStateOf(false)
    val hidden = mutableStateOf(false)
    val tabs = mutableStateMapOf<String, WorkspaceTab>()
    val tabOrder = mutableStateListOf<String>()
    val activePath = mutableStateOf<String?>(null)
}

internal enum class SearchScope { Folder, Names, Text }

private enum class NameAction(val title: String) { NewFile("New file"), NewFolder("New folder"), Rename("Rename") }

@Composable
internal fun WorkspaceScreen(
    visible: Boolean,
    workspace: LoroApiClient.Workspace,
    filesState: WorkspaceFilesState,
    onDismiss: () -> Unit,
    onAttach: (UploadedImage) -> Unit,
    requestedFile: String? = null,
    onFileRequestHandled: () -> Unit = {},
    onOpenOutsideProject: (String) -> Unit = {},
    onViewImage: (String) -> Unit = {},
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var directory by filesState.directory
    var entries by filesState.entries
    var nextOffset by filesState.nextOffset
    var filter by filesState.filter
    var searchScope by filesState.searchScope
    var sort by filesState.sort
    var sortMenu by remember { mutableStateOf(false) }
    var moving by remember { mutableStateOf<WorkspaceEntry?>(null) }
    var taken by remember { mutableStateOf(emptyList<PendingUpload>()) }
    var folderUpload by remember { mutableStateOf(emptyList<PendingUpload>()) }
    val clipboard = loroClipboard()
    var found by remember(workspace) { mutableStateOf<ProjectSearch?>(null) }
    var selected by filesState.selected
    var selecting by filesState.selecting
    var hidden by filesState.hidden
    var loading by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var status by remember { mutableStateOf("") }
    // A failure is told in a dialog with the server's words, never as "HTTP 404: {json}" over the list (C-57).
    var problem by remember { mutableStateOf<String?>(null) }
    fun fail(e: Exception) {
        problem = readableError(e.message.orEmpty()).ifBlank { tr("The operation could not be completed.") }
    }
    val tabs = filesState.tabs
    val tabOrder = filesState.tabOrder
    var activePath by filesState.activePath
    var actionsFor by remember { mutableStateOf<WorkspaceEntry?>(null) }
    var nameAction by remember { mutableStateOf<NameAction?>(null) }
    var name by remember { mutableStateOf("") }
    var confirmDelete by remember { mutableStateOf<WorkspaceEntry?>(null) }
    var confirmClose by remember { mutableStateOf<String?>(null) }
    var transfer by remember { mutableStateOf<WorkspaceTransfer?>(null) }
    val drafts = remember { DraftStore(File(context.filesDir, "drafts")) }
    val editor = remember { CodeEditorController() }
    var options by remember { mutableStateOf(EditorOptions.load(context)) }
    var showOptions by remember { mutableStateOf(false) }
    var previewing by remember(activePath) { mutableStateOf(false) }
    // Back closes the open file first (back to the list), and only then the whole panel.
    androidx.activity.compose.BackHandler(enabled = visible && activePath != null) { activePath = null }
    var openingOnComputer by remember { mutableStateOf<String?>(null) }

    fun launchOperation(block: suspend () -> Unit) {
        scope.launch {
            try {
                status = ""
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fail(e)
            }
        }
    }

    val saveFile = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val pending = transfer
        transfer = null
        if (uri != null && pending != null) launchOperation {
            workspace.download(context, uri, pending.paths, pending.archive)
            status = "Download complete."
        }
    }
    // Names already taken are asked about once, for all of them.
    fun send(items: List<PendingUpload>, conflict: String = "fail", parents: Boolean = false) {
        launchOperation {
            val refused = mutableListOf<PendingUpload>()
            items.forEachIndexed { index, item ->
                if (items.size > 1) status = tr("Uploading…") + " ${index + 1}/${items.size}"
                if (!workspace.upload(context, item.source, item.name, item.folder, conflict, parents)) refused.add(item)
            }
            status = ""
            taken = refused
            refresh++
        }
    }

    val uploadFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        val target = directory
        send(uris.map { PendingUpload(it, displayName(context, it), target) })
    }
    val pickFolder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { tree ->
        val target = directory
        if (tree != null) launchOperation { folderUpload = filesUnder(context, tree, target) }
    }

    /** Opens a tab with what is on disk, or with the unsaved text kept from before. */
    suspend fun openTab(path: String, line: Int) {
        if (!tabs.containsKey(path)) {
            val disk = workspace.text(path)
            val draft = drafts.read(workspace.project, path)?.takeIf { it.text != disk.content }
            tabs[path] = WorkspaceTab(
                path, TextFieldValue(draft?.text ?: disk.content), disk.content, draft?.revision ?: disk.revision,
            )
            tabOrder.add(path)
            if (draft != null) status = "Your unsaved changes were recovered."
        }
        if (line > 0) {
            tabs[path]?.let { tabs[path] = it.copy(line = line) }
            if (activePath == path) editor.goToLine(line)
        }
        activePath = path
    }

    suspend fun reload(path: String) {
        val disk = try {
            workspace.text(path)
        } catch (e: java.io.IOException) {
            // Gone from this copy: the tab stays, marked as deleted, so its unsaved text is not lost.
            if (e.message.orEmpty().startsWith("HTTP 404")) tabs[path]?.let { tabs[path] = it.copy(changed = "deleted") }
            throw e
        }
        val tab = tabs[path] ?: return
        tabs[path] = tab.copy(
            value = TextFieldValue(disk.content), saved = disk.content, revision = disk.revision,
            changed = "", diskRevision = "",
        )
        drafts.remove(workspace.project, path)
        status = "Updated from disk."
    }

    // Keeps the unsaved text of the open file, shortly after it stops changing.
    val current = activePath?.let(tabs::get)
    LaunchedEffect(workspace, current?.path, current?.value?.text, current?.saved) {
        val tab = current ?: return@LaunchedEffect
        suspend fun keep() = kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) {
            if (tab.value.text == tab.saved) drafts.remove(workspace.project, tab.path)
            else drafts.write(workspace.project, tab.path, Draft(tab.revision, tab.value.text))
        }
        try {
            delay(500)
        } catch (e: kotlinx.coroutines.CancellationException) {
            if (activePath != tab.path) keep()  // ADF-02: leaving the tab cancels this wait; what was typed must not be lost with it
            throw e
        }
        keep()
    }

    // Notices that the open file changed on disk, typically because the agent edited it (COD-12).
    LaunchedEffect(visible, workspace, activePath) {
        val path = activePath ?: return@LaunchedEffect
        while (visible) {
            delay(3000)
            val before = tabs[path] ?: break
            if (before.changed == "deleted") continue
            val disk = catchingNonCancellation { workspace.revision(path) }.getOrNull() ?: continue
            val tab = tabs[path] ?: break
            if (tab.revision != before.revision) continue
            if (disk.missing) tabs[path] = tab.copy(changed = "deleted")
            else if (disk.revision != tab.revision && disk.revision != tab.diskRevision) {
                if (tab.value.text == tab.saved) catchingNonCancellation { reload(path) }
                else tabs[path] = tab.copy(changed = "modified", diskRevision = disk.revision)
            }
        }
    }

    LaunchedEffect(visible, workspace, filter, searchScope, refresh) {
        found = null
        if (!visible || workspace.project.isBlank() || searchScope == SearchScope.Folder || filter.trim().length < 2) {
            return@LaunchedEffect
        }
        delay(350)
        loading = true
        try {
            found = workspace.search(filter.trim(), searchScope == SearchScope.Text)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            status = readableError(e.message.orEmpty())
        } finally {
            loading = false
        }
    }

    val folderFilter = if (searchScope == SearchScope.Folder) filter else ""
    LaunchedEffect(visible, workspace, directory, folderFilter, hidden, sort, refresh) {
        if (!visible || workspace.project.isBlank()) return@LaunchedEffect
        loading = true
        try {
            if (folderFilter.isNotEmpty()) delay(200)
            val listing = workspace.list(directory, folderFilter, hidden, sort = sort)
            entries = listing.entries
            nextOffset = listing.nextOffset
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            entries = emptyList()
            nextOffset = null
            fail(e)
        } finally {
            loading = false
        }
    }

    LaunchedEffect(visible, requestedFile, workspace) {
        if (!visible || requestedFile.isNullOrBlank()) return@LaunchedEffect
        val match = Regex("(?::|#L)([0-9]+)$").find(requestedFile)
        val rawPath = (if (match != null) requestedFile.substring(0, match.range.first) else requestedFile)
            .removePrefix("file://")
        val path = rawPath.removePrefix(workspace.project.trimEnd('/') + "/")
        if (path.startsWith('/') || path.split('/').contains("..")) {
            onFileRequestHandled()
            onOpenOutsideProject(rawPath)
            return@LaunchedEffect
        }
        if (isImagePath(path)) {
            onFileRequestHandled()
            onViewImage(path)
            return@LaunchedEffect
        }
        try {
            openTab(path, match?.groupValues?.getOrNull(1)?.toIntOrNull()?.coerceAtLeast(1) ?: 0)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (rawPath.startsWith('/')) {
                onFileRequestHandled()
                onOpenOutsideProject(rawPath)
                return@LaunchedEffect
            }
            fail(e)
        }
        onFileRequestHandled()
    }

    if (!visible) return

    fun navigate(path: String) {
        directory = path
        entries = emptyList()
        selected = emptySet()
        selecting = false
        actionsFor = null
        filter = ""
        activePath = null
    }

    fun download(paths: List<String>, archive: Boolean) {
        transfer = WorkspaceTransfer(paths, archive)
        saveFile.launch(if (archive) "loro-archivos.zip" else paths.single().substringAfterLast('/'))
    }

    fun openExternal(path: String) {
        launchOperation {
            val fileName = path.substringAfterLast('/').ifBlank { tr("file") }
            val cacheDir = File(context.cacheDir, "workspace_open").apply { mkdirs() }
            val targetFile = File(cacheDir, fileName)
            workspace.download(context, Uri.fromFile(targetFile), listOf(path), false)
            openDownloadedFile(context, targetFile, forceChooser = true)
        }
    }

    fun open(entry: WorkspaceEntry, line: Int = 0) {
        if (entry.directory) {
            navigate(entry.path)
            return
        }
        if (isImagePath(entry.path)) {
            onViewImage("${workspace.project.trimEnd('/')}/${entry.path}")
            return
        }
        launchOperation { openTab(entry.path, line) }
    }

    fun close(path: String) {
        drafts.remove(workspace.project, path)
        tabs.remove(path)
        tabOrder.remove(path)
        if (activePath == path) activePath = null
        confirmClose = null
    }

    Column(Modifier.fillMaxSize()) {
        if (tabOrder.isNotEmpty()) {
            Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                PathChip(Icons.Rounded.Folder, tr("Browse"), activePath == null) { activePath = null }
                for (path in tabOrder) {
                    val tab = tabs[path] ?: continue
                    val current = activePath == path
                    Surface(
                        shape = CircleShape,
                        color = if (current) GeminiPrimaryContainer else GeminiSurfaceContainer,
                        border = BorderStroke(1.dp, if (current) GeminiBlue else GeminiOutlineVariant),
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            androidx.compose.material3.Text(
                                path.substringAfterLast('/') + if (tab.saved != tab.value.text) " •" else "",
                                Modifier.widthIn(max = 170.dp).clickable(role = Role.Button) { activePath = path }.padding(start = 10.dp, top = 7.dp, bottom = 7.dp),
                                maxLines = 1, overflow = TextOverflow.Ellipsis,
                                style = MaterialTheme.typography.labelMedium, color = GeminiText,
                            )
                            Box(
                                contentAlignment = Alignment.Center,
                                modifier = Modifier
                                    .padding(start = 2.dp, end = 6.dp)
                                    .size(22.dp)
                                    .clip(CircleShape)
                                    .clickable(role = Role.Button) { if (tab.saved != tab.value.text) confirmClose = path else close(path) }
                            ) {
                                Icon(Icons.Rounded.Close, "Close tab ${path.substringAfterLast('/')}", Modifier.size(14.dp), tint = GeminiTextMuted)
                            }
                        }
                    }
                }
            }
        }
        if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.bodySmall)
        if (loading) LinearProgressIndicator(Modifier.fillMaxWidth(), color = GeminiBlue)
        val tab = activePath?.let(tabs::get)
        if (tab == null) {
            if (workspace.project.isBlank()) {
                Text("Select a project to open its files.")
                return@Column
            }
            val segments = directory.split('/').filter { it.isNotEmpty() }
            val pathScroll = key(directory) { rememberScrollState() }
            Row(
                Modifier.fillMaxWidth()
                    .horizontalScroll(pathScroll, reverseScrolling = true)
                    .padding(top = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                PathChip(Icons.Rounded.Home, tr("Project"), segments.isEmpty()) { navigate("") }
                segments.forEachIndexed { index, segment ->
                    Icon(Icons.AutoMirrored.Rounded.KeyboardArrowRight, null, Modifier.size(16.dp), tint = GeminiTextMuted)
                    PathChip(Icons.Rounded.Folder, segment, index == segments.lastIndex) {
                        navigate(segments.take(index + 1).joinToString("/"))
                    }
                }
            }
            Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp, Alignment.End),
            ) {
                ToolbarIcon(Icons.Rounded.CheckBox, if (selecting) "Leave selection" else "Select files", active = selecting) {
                    selecting = !selecting
                    if (!selecting) selected = emptySet()
                }
                ToolbarIcon(Icons.Rounded.NoteAdd, "New file") { name = ""; nameAction = NameAction.NewFile }
                ToolbarIcon(Icons.Rounded.CreateNewFolder, "New folder") { name = ""; nameAction = NameAction.NewFolder }
                ToolbarIcon(Icons.Rounded.Upload, "Upload file") { uploadFile.launch(arrayOf("*/*")) }
                ToolbarIcon(Icons.Rounded.DriveFolderUpload, "Upload a folder") { pickFolder.launch(null) }
                ToolbarIcon(Icons.Rounded.Refresh, "Refresh") { refresh++ }
                Box {
                    ToolbarIcon(Icons.AutoMirrored.Rounded.Sort, "Order") { sortMenu = true }
                    LoroDropdownMenu(expanded = sortMenu, onDismissRequest = { sortMenu = false }) {
                        listOf("name" to "By name", "date" to "By date", "size" to "By size").forEach { (value, label) ->
                            LoroMenuItem(
                                text = label, icon = Icons.AutoMirrored.Rounded.Sort, accent = sort == value,
                                onClick = { sort = value; sortMenu = false },
                            )
                        }
                    }
                }
                ToolbarIcon(
                    if (hidden) Icons.Rounded.Visibility else Icons.Rounded.VisibilityOff,
                    if (hidden) "Hide hidden files" else "Show hidden files",
                    active = hidden,
                ) { hidden = !hidden }
            }
            LoroTextField(filter, { filter = it }, Modifier.fillMaxWidth(), singleLine = true,
                placeholder = { Text("Search…", maxLines = 1) },
                leadingIcon = { Icon(Icons.Rounded.Search, null, tint = GeminiTextMuted) })
            LoroSegmented(
                listOf(SearchScope.Folder to "This folder", SearchScope.Names to "Names", SearchScope.Text to "Text"),
                searchScope, { searchScope = it }, Modifier.padding(top = 8.dp),
            )
            Spacer(Modifier.height(8.dp))
            Surface(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                shape = RoundedCornerShape(16.dp),
                color = GeminiSurfaceLow,
                border = BorderStroke(1.dp, GeminiOutlineVariant)
            ) {
            if (searchScope != SearchScope.Folder) {
                ProjectSearchResults(found, filter, loading) { match ->
                    open(WorkspaceEntry(match.path.substringAfterLast('/'), match.path, false), match.line)
                }
            } else LazyColumn(contentPadding = PaddingValues(vertical = 3.dp)) {
                if (directory.isNotEmpty()) item {
                    Row(
                        Modifier.fillMaxWidth().clickable(role = Role.Button) { navigate(directory.substringBeforeLast('/', "")) }.padding(vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(Icons.Rounded.ArrowUpward, null, Modifier.padding(horizontal = 12.dp).size(20.dp), tint = GeminiTextMuted)
                        Text("Parent folder", style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
                    }
                }
                if (!loading && entries.isEmpty()) item {
                    Text("No files to show.", Modifier.padding(16.dp), color = GeminiTextMuted)
                }
                items(entries, key = { it.path }) { entry ->
                    val checked = entry.path in selected
                    val expanded = actionsFor?.path == entry.path && nameAction == null
                    Column {
                        Row(Modifier.fillMaxWidth().padding(start = 8.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                            if (selecting) {
                                LoroCheckbox(checked, onCheckedChange = { value ->
                                    selected = if (value) selected + entry.path else selected - entry.path
                                })
                            }
                            Row(
                                Modifier.weight(1f).heightIn(min = 44.dp).clickable(role = Role.Button) {
                                    actionsFor = null
                                    open(entry)
                                }.padding(start = 4.dp, end = 4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(9.dp)
                            ) {
                                val (icon, tint) = fileIcon(entry.name, entry.directory)
                                Icon(icon, if (entry.directory) tr("Folder") else null, Modifier.size(20.dp), tint = tint)
                                androidx.compose.material3.Text(
                                    entry.name, Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    style = MaterialTheme.typography.bodyMedium, color = GeminiText
                                )
                                if (entry.git.isNotEmpty()) androidx.compose.material3.Text(
                                    if (entry.git == "new") "N" else "M",
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (entry.git == "new") GeminiSuccess else GeminiWarning,
                                )
                                entry.size?.takeUnless { entry.directory }?.let {
                                    Text(readableSize(it), style = MaterialTheme.typography.labelSmall,
                                        color = GeminiTextMuted, maxLines = 1)
                                }
                            }
                            NamedIconButton(
                                name = if (expanded) "Close actions for ${entry.name}" else "Actions for ${entry.name}",
                                onClick = { actionsFor = if (expanded) null else entry },
                                modifier = Modifier.size(40.dp)
                            ) {
                                Icon(
                                    if (expanded) Icons.Rounded.Close else Icons.Rounded.MoreVert,
                                    contentDescription = tr(if (expanded) "Close actions for ${entry.name}" else "Actions for ${entry.name}"),
                                    modifier = Modifier.size(19.dp), tint = if (expanded) GeminiBlue else GeminiTextMuted
                                )
                            }
                        }
                        if (expanded) {
                            WorkspaceFileActions(
                                entry,
                                onOpenExternal = { actionsFor = null; openExternal(entry.path) },
                                onDownload = { actionsFor = null; download(listOf(entry.path), entry.directory) },
                                onAttach = { actionsFor = null; launchOperation { onAttach(workspace.attach(entry.path)); onDismiss() } },
                                onRename = { name = entry.name; nameAction = NameAction.Rename },
                                onCopyPath = { full ->
                                    actionsFor = null
                                    val root = workspace.project.trimEnd('/')
                                    clipboard.setText(AnnotatedString(if (full) "$root/${entry.path}" else entry.path))
                                    status = "Path copied."
                                },
                                onDuplicate = { actionsFor = null; launchOperation { workspace.duplicate(entry.path); refresh++ } },
                                onMove = { actionsFor = null; name = entry.path.substringBeforeLast('/', ""); moving = entry },
                                onOpenOnComputer = { actionsFor = null; openingOnComputer = entry.path },
                                onDelete = { actionsFor = null; confirmDelete = entry }
                            )
                        }
                        HorizontalDivider(Modifier.padding(horizontal = 12.dp), color = GeminiOutlineVariant.copy(alpha = 0.45f))
                    }
                }
                nextOffset?.let { offset -> item {
                    LoroTextButton(onClick = {
                        val path = directory
                        val query = filter
                        val includeHidden = hidden
                        launchOperation {
                            val result = workspace.list(path, query, includeHidden, offset, sort)
                            if (directory == path && filter == query && hidden == includeHidden) {
                                entries = (entries + result.entries).distinctBy { it.path }
                                nextOffset = result.nextOffset
                            }
                        }
                    }) { Text("Load more") }
                } }
            }
            }
            if (selecting) Row(
                Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                LoroTextButton(
                    onClick = { download(selected.toList(), true) },
                    style = LoroButtonStyle.Primary, enabled = selected.isNotEmpty()
                ) { Text("Download ZIP (${selected.size})") }
                LoroTextButton(onClick = { selected = emptySet(); selecting = false }) { Text("Cancel") }
            }
        } else {
            var fontSizeSp by rememberPersistentFloat("editor_font_sp", 13f)
            val dirty = tab.value.text != tab.saved
            val extension = tab.path.substringAfterLast('.').lowercase()
            val previewable = extension in setOf("html", "htm", "svg", "md", "markdown")
            fun save() {
                val now = tabs[tab.path] ?: return
                if (now.value.text == now.saved) return
                launchOperation {
                    val content = now.value.text
                    val result = workspace.save(now.path, content, now.revision)
                    val latest = tabs[now.path] ?: return@launchOperation
                    tabs[now.path] = latest.copy(revision = result.revision, saved = content, changed = "")
                    status = "Saved."
                }
            }
            Row(
                Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(bottom = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(2.dp, Alignment.Start),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                ToolbarIcon(Icons.Rounded.Save, "Save", active = dirty, enabled = dirty, onClick = ::save)
                ToolbarIcon(Icons.AutoMirrored.Rounded.Undo, "Undo", onClick = editor::undo)
                ToolbarIcon(Icons.AutoMirrored.Rounded.Redo, "Redo", onClick = editor::redo)
                ToolbarIcon(Icons.Rounded.Search, "Search and replace", onClick = editor::search)
                ToolbarIcon(Icons.Rounded.Pin, "Go to line", onClick = editor::askLine)
                if (previewable) ToolbarIcon(Icons.Rounded.Visibility, "Preview", active = previewing) {
                    previewing = !previewing
                }
                ToolbarIcon(Icons.Rounded.Tune, "Editor options") { showOptions = true }
                ToolbarIcon(
                    Icons.Rounded.ZoomOut, "Smaller text", enabled = fontSizeSp > CODE_ZOOM_MIN_SP,
                ) { fontSizeSp = stepCodeFontSp(fontSizeSp, -CODE_ZOOM_STEP_SP) }
                ToolbarIcon(
                    Icons.Rounded.ZoomIn, "Bigger text", enabled = fontSizeSp < CODE_ZOOM_MAX_SP,
                ) { fontSizeSp = stepCodeFontSp(fontSizeSp, CODE_ZOOM_STEP_SP) }
                ToolbarIcon(Icons.Rounded.Computer, "Open on the computer") { openingOnComputer = tab.path }
                ToolbarIcon(Icons.AutoMirrored.Rounded.OpenInNew, "Open in…") { openExternal(tab.path) }
                ToolbarIcon(Icons.Rounded.Download, "Download") { download(listOf(tab.path), false) }
                ToolbarIcon(Icons.Rounded.AttachFile, "Attach to chat") {
                    launchOperation { onAttach(workspace.attach(tab.path)); onDismiss() }
                }
            }
            if (tab.changed.isNotEmpty()) {
                Column(Modifier.fillMaxWidth().padding(bottom = 6.dp)) {
                    Text(
                        if (tab.changed == "deleted") "This file was deleted on disk."
                        else "This file changed on disk while you were editing it.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
                    )
                    if (tab.changed != "deleted") Row {
                        LoroTextButton(onClick = { launchOperation { reload(tab.path) } }) { Text("Reload") }
                        LoroTextButton(onClick = { tabs[tab.path] = tab.copy(revision = tab.diskRevision, changed = "") }) {
                            Text("Keep mine")
                        }
                    }
                }
            }
            if (previewing && extension in setOf("md", "markdown")) {
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                    MarkdownText(tab.value.text, Modifier.fillMaxWidth().padding(8.dp))
                }
            } else if (previewing) {
                StaticPreview(tab.value.text, tab.path.endsWith(".svg", true), Modifier.weight(1f).fillMaxWidth())
            } else key(tab.path) {
                CodeEditorView(
                    editor, tab.value.text, tab.path, options, fontSizeSp, tab.line,
                    onChange = { new -> tabs[tab.path]?.let { tabs[tab.path] = it.copy(value = TextFieldValue(new), line = 0) } },
                    onSave = ::save,
                    onZoom = { fontSizeSp = scaleCodeFontSp(fontSizeSp, it) },
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                )
            }
            if (!previewing && !options.readOnly) Row(Modifier.imePadding().horizontalScroll(rememberScrollState())) {
                for (symbol in listOf("{", "}", "(", ")", "[", "]", "\"", "'", "/", "\t")) {
                    LoroTextButton(onClick = { editor.insert(symbol) }, contentPadding = PaddingValues(horizontal = 8.dp)) {
                        Text(if (symbol == "\t") "Tab" else symbol)
                    }
                }
            }
        }
    }

    moving?.let { entry ->
        LoroAlertDialog(
            onDismissRequest = { moving = null },
            title = { Text("Move") },
            text = {
                LoroTextField(name, { name = it }, singleLine = true,
                    label = { Text("Folder inside the project (empty for its root)") })
            },
            dismissButton = { LoroTextButton(onClick = { moving = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    moving = null
                    val destination = listOf(name.trim().trim('/'), entry.name).filter { it.isNotEmpty() }.joinToString("/")
                    if (destination != entry.path) launchOperation {
                        workspace.rename(entry.path, destination)
                        close(entry.path)
                        refresh++
                    }
                }) { Text("Move") }
            },
        )
    }
    if (folderUpload.isNotEmpty()) {
        val items = folderUpload
        LoroAlertDialog(
            onDismissRequest = { folderUpload = emptyList() },
            title = { Text("Upload a folder") },
            text = { Text("Files to upload: ${items.size}") },
            dismissButton = { LoroTextButton(onClick = { folderUpload = emptyList() }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    folderUpload = emptyList()
                    send(items, parents = true)
                }) { Text("Upload") }
            },
        )
    }
    if (taken.isNotEmpty()) {
        val items = taken
        LoroAlertDialog(
            onDismissRequest = { taken = emptyList() },
            title = { Text("Some names already exist") },
            text = { androidx.compose.material3.Text(items.take(8).joinToString(", ") { it.name }) },
            dismissButton = {
                LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
                    taken = emptyList()
                    send(items, "replace", true)
                }) { Text("Replace") }
            },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, onClick = {
                    taken = emptyList()
                    send(items, "rename", true)
                }) { Text("Keep both") }
            },
        )
    }

    problem?.let { message ->
        LoroAlertDialog(
            onDismissRequest = { problem = null },
            title = { Text("Files") },
            text = { androidx.compose.material3.Text(message) },
            confirmButton = { LoroTextButton(style = LoroButtonStyle.Primary, onClick = { problem = null }) { Text("OK") } },
        )
    }
    if (showOptions) EditorOptionsDialog(options, { options = it; it.save(context) }) { showOptions = false }
    openingOnComputer?.let { path ->
        fun openThere(how: String) {
            openingOnComputer = null
            launchOperation { workspace.openOnComputer(path, how); status = "Opened on the computer." }
        }
        LoroAlertDialog(
            onDismissRequest = { openingOnComputer = null },
            title = { Text("Open on the computer") },
            confirmButton = { LoroTextButton(style = LoroButtonStyle.Primary, onClick = { openThere("edit") }) { Text("Open as text") } },
            dismissButton = { LoroTextButton(onClick = { openThere("reveal") }) { Text("Show in its folder") } },
        )
    }

    nameAction?.let { action ->
        LoroAlertDialog(
            onDismissRequest = { nameAction = null; actionsFor = null },
            title = { Text(action.title) },
            text = { LoroTextField(name, { name = it }, singleLine = true, label = { Text("Name") }) },
            dismissButton = { LoroTextButton(onClick = { nameAction = null; actionsFor = null }) { Text("Cancel") } },
            confirmButton = {
                LoroTextButton(style = LoroButtonStyle.Primary, enabled = name.isNotBlank() && '/' !in name && '\\' !in name, onClick = {
                    val destination = listOf(directory, name.trim()).filter { it.isNotEmpty() }.joinToString("/")
                    val original = actionsFor
                    nameAction = null
                    actionsFor = null
                    launchOperation {
                        if (action == NameAction.Rename && original != null) {
                            workspace.rename(original.path, destination)
                            tabs.remove(original.path)?.let { tabs[destination] = it.copy(path = destination) }
                            if (activePath == original.path) activePath = destination
                            val index = tabOrder.indexOf(original.path)
                            if (index >= 0) tabOrder[index] = destination
                        } else workspace.create(destination, action == NameAction.NewFolder)
                        refresh++
                    }
                }) { Text("Save") }
            },
        )
    }

    confirmDelete?.let { entry ->
        LoroAlertDialog(
            onDismissRequest = { confirmDelete = null },
            title = { Text("Delete ${entry.name}?") },
            text = { Text("It goes to the Trash of the computer, when it has one.") },
            dismissButton = { LoroTextButton(onClick = { confirmDelete = null }) { Text("Cancel") } },
            confirmButton = { LoroTextButton(style = LoroButtonStyle.Danger, onClick = {
                confirmDelete = null
                launchOperation {
                    val trashed = workspace.delete(entry.path)
                    close(entry.path); refresh++
                    if (!trashed) status = "It was removed for good: there is no Trash here."
                }
            }) { Text("Delete") } },
        )
    }

    confirmClose?.let { path ->
        LoroAlertDialog(
            onDismissRequest = { confirmClose = null },
            title = { Text("Close without saving?") },
            dismissButton = { LoroTextButton(onClick = { confirmClose = null }) { Text("Keep editing") } },
            confirmButton = { LoroTextButton(style = LoroButtonStyle.Danger, onClick = { close(path) }) { Text("Close") } },
        )
    }
}

internal fun displayName(context: android.content.Context, uri: Uri): String =
    context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
        ?.use { cursor -> if (cursor.moveToFirst()) cursor.getString(0) else null }
        ?: tr("file")



@Composable
private fun PathChip(icon: ImageVector, label: String, current: Boolean, onClick: () -> Unit) {
    Surface(
        shape = CircleShape,
        color = if (current) GeminiPrimaryContainer else GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (current) GeminiBlue else GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, null, Modifier.size(15.dp), tint = if (current) GeminiOnPrimaryContainer else GeminiTextMuted)
            Spacer(Modifier.width(5.dp))
            androidx.compose.material3.Text(
                label,
                modifier = Modifier.widthIn(max = 200.dp),
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.labelMedium,
                color = if (current) GeminiOnPrimaryContainer else GeminiText,
            )
        }
    }
}

/** Icon and tint by file type so code, images and documents are easy to tell apart. */
@Composable
private fun fileIcon(name: String, directory: Boolean): Pair<ImageVector, Color> {
    if (directory) return Icons.Rounded.Folder to GeminiBlue
    return when (name.substringAfterLast('.', "").lowercase()) {
        "kt", "kts", "java", "py", "js", "ts", "tsx", "jsx", "swift", "go", "rs", "c", "cpp", "h", "rb", "php",
        "html", "htm", "css", "sql", "dart", "cs", "vue" -> Icons.Rounded.Code to GeminiViolet
        "sh", "bash", "zsh", "command" -> Icons.Rounded.Terminal to GeminiSuccess
        "mp3", "wav", "m4a", "ogg", "mp4", "mov", "webm" -> Icons.Rounded.Movie to GeminiViolet
        "png", "jpg", "jpeg", "gif", "webp", "svg", "ico" -> Icons.Rounded.Image to GeminiSuccess
        "md", "txt", "pdf", "doc", "docx", "rtf" -> Icons.Rounded.Description to GeminiTextMuted
        "json", "yml", "yaml", "toml", "xml", "gradle", "properties", "env", "ini" -> Icons.Rounded.DataObject to GeminiWarning
        "zip", "tar", "gz", "jar", "apk" -> Icons.Rounded.FolderZip to GeminiTextMuted
        else -> Icons.AutoMirrored.Rounded.InsertDriveFile to GeminiTextMuted
    }
}

private fun readableSize(bytes: Long): String = when {
    bytes < 1024 -> "$bytes B"
    bytes < 1024 * 1024 -> "%.1f KB".format(bytes / 1024.0)
    else -> "%.1f MB".format(bytes / (1024.0 * 1024.0))
}

@Composable
private fun WorkspaceFileActions(
    entry: WorkspaceEntry,
    onOpenExternal: () -> Unit,
    onDownload: () -> Unit,
    onAttach: () -> Unit,
    onRename: () -> Unit,
    onDelete: () -> Unit,
    onCopyPath: (Boolean) -> Unit,
    onDuplicate: () -> Unit,
    onMove: () -> Unit,
    onOpenOnComputer: () -> Unit,
) {
    Surface(
        modifier = Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 6.dp),
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        color = GeminiSurfaceContainer
    ) {
        Column(Modifier.padding(vertical = 2.dp)) {
            if (!entry.directory) WorkspaceFileAction(Icons.AutoMirrored.Rounded.OpenInNew, "Open in…", onClick = onOpenExternal)
            WorkspaceFileAction(Icons.Rounded.Download, if (entry.directory) "Download ZIP" else "Download", onClick = onDownload)
            if (!entry.directory) WorkspaceFileAction(Icons.Rounded.AttachFile, "Attach to chat", onClick = onAttach)
            WorkspaceFileAction(Icons.Rounded.ContentCopy, "Copy path") { onCopyPath(false) }
            WorkspaceFileAction(Icons.Rounded.Link, "Copy full path") { onCopyPath(true) }
            WorkspaceFileAction(Icons.Rounded.FileCopy, "Duplicate", onClick = onDuplicate)
            WorkspaceFileAction(Icons.AutoMirrored.Rounded.DriveFileMove, "Move", onClick = onMove)
            WorkspaceFileAction(Icons.Rounded.Computer, "Open on the computer", onClick = onOpenOnComputer)
            WorkspaceFileAction(Icons.Rounded.Edit, "Rename", onClick = onRename)
            WorkspaceFileAction(Icons.Rounded.DeleteOutline, "Delete", color = GeminiError, onClick = onDelete)
        }
    }
}

@Composable
private fun WorkspaceFileAction(icon: ImageVector, label: String, color: Color = GeminiText, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 42.dp).clickable(role = Role.Button, onClick = onClick).padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Icon(icon, null, Modifier.size(17.dp), tint = color)
        Text(label, style = MaterialTheme.typography.labelLarge, color = color)
    }
}

@Composable
private fun ToolbarIcon(
    icon: ImageVector,
    description: String,
    active: Boolean = false,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    NamedIconButton(
        name = description,
        onClick = onClick,
        enabled = enabled,
        modifier = Modifier
            .height(48.dp)
            .width(42.dp)
            .then(
                if (active) Modifier.clip(CircleShape).background(GeminiPrimaryContainer)
                else Modifier
            )
    ) {
        Icon(
            icon,
            contentDescription = tr(description),
            modifier = Modifier.size(20.dp),
            tint = when {
                !enabled -> GeminiTextMuted.copy(alpha = 0.38f)
                active -> GeminiOnPrimaryContainer
                else -> GeminiTextMuted
            }
        )
    }
}

@Composable
private fun ProjectSearchResults(found: ProjectSearch?, query: String, loading: Boolean, onOpen: (ProjectMatch) -> Unit) {
    LazyColumn(contentPadding = PaddingValues(vertical = 3.dp)) {
        val note = when {
            query.trim().length < 2 -> "Write at least two letters."
            found == null -> if (loading) "" else "Nothing found."
            found.matches.isEmpty() -> "Nothing found."
            found.truncated -> "There are more: narrow the search."
            else -> ""
        }
        if (note.isNotEmpty()) item { Text(note, Modifier.padding(16.dp), color = GeminiTextMuted) }
        items(found?.matches.orEmpty()) { match ->
            Column(Modifier.fillMaxWidth().clickable(role = Role.Button) { onOpen(match) }.padding(horizontal = 12.dp, vertical = 8.dp)) {
                androidx.compose.material3.Text(
                    if (match.line > 0) "${match.path}:${match.line}" else match.path,
                    style = MaterialTheme.typography.bodyMedium, color = GeminiText,
                )
                if (match.text.isNotEmpty()) androidx.compose.material3.Text(
                    match.text, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                )
            }
        }
    }
}
