package dev.sergiomoral.loro.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.GitStash
import dev.sergiomoral.loro.data.GitWorkspaceStatus
import dev.sergiomoral.loro.data.GitWorktree
import dev.sergiomoral.loro.network.LoroApiClient
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** Remote, changes set aside and working copies (COD-09, COD-10). `run` does one action and reloads. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun GitSyncSection(
    git: GitWorkspaceStatus,
    workspace: LoroApiClient.Workspace,
    busy: Boolean,
    maxHeight: Dp,
    run: (suspend () -> Unit) -> Unit,
    onOpenWorktree: (String) -> Unit,
) {
    var dropping by remember { mutableStateOf<GitStash?>(null) }
    var removing by remember { mutableStateOf<GitWorktree?>(null) }
    var branch by remember { mutableStateOf("") }
    Column(
        Modifier.fillMaxWidth().heightIn(max = maxHeight).verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Title("Remote")
        Note(
            if (git.ahead == null) "This branch has no remote branch."
            else "To push: ${git.ahead} · to pull: ${git.behind}"
        )
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            LoroTextButton(enabled = !busy, onClick = { run { workspace.remote("fetch") } }) { Text("Fetch") }
            if (git.ahead != null) {
                LoroTextButton(enabled = !busy, onClick = { run { workspace.remote("pull") } }) { Text("Pull") }
            }
        }

        Title("Changes set aside (stash)")
        git.stashes.forEach { saved ->
            androidx.compose.material3.Text(saved.message, style = MaterialTheme.typography.bodySmall, color = GeminiText)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                LoroTextButton(enabled = !busy, onClick = { run { workspace.stash("pop", saved) } }) { Text("Bring back") }
                LoroTextButton(enabled = !busy, style = LoroButtonStyle.Danger, onClick = { dropping = saved }) {
                    Text("Delete")
                }
            }
        }
        LoroTextButton(enabled = !busy, onClick = { run { workspace.stash("push") } }) {
            Text("Set current changes aside")
        }

        Title("Working copies")
        git.worktrees.forEach { tree ->
            androidx.compose.material3.Text(
                tree.branch.ifBlank { "HEAD" } + " · " + tree.path,
                style = MaterialTheme.typography.bodySmall, color = GeminiText,
            )
            if (tree.current) Note("Current")
            else if (tree.managed) Note("Loro copy")
            else FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                LoroTextButton(enabled = !busy, onClick = { onOpenWorktree(tree.path) }) { Text("Open") }
                if (!tree.main) {
                    LoroTextButton(enabled = !busy, style = LoroButtonStyle.Danger, onClick = { removing = tree }) {
                        Text("Remove")
                    }
                }
            }
        }
        LoroTextField(branch, { branch = it }, Modifier.fillMaxWidth(), singleLine = true,
            placeholder = { Text("Branch name") })
        LoroTextButton(enabled = !busy && branch.isNotBlank(), onClick = {
            val name = branch.trim()
            run { workspace.worktree("add", branch = name); branch = "" }
        }) { Text("New copy on a branch") }
    }
    dropping?.let { saved ->
        ConfirmGitDialog("Delete these changes set aside?", saved.message, "Delete", onDismiss = { dropping = null }) {
            dropping = null
            run { workspace.stash("drop", saved) }
        }
    }
    removing?.let { tree ->
        ConfirmGitDialog(
            "Remove this copy?", "Its folder is deleted. The branch and its commits stay.", "Remove",
            onDismiss = { removing = null },
        ) {
            removing = null
            run { workspace.worktree("remove", path = tree.path) }
        }
    }
}

@Composable
private fun Title(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText)

@Composable
private fun Note(text: String) = Text(text, style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
