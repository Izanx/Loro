package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Menu
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.SlashCommandItem
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.LoroMono

/** Slash commands, saved prompts and @file suggestions over the composer. */
private val fallbackSlashCommands = listOf(
    dev.sergiomoral.loro.data.SlashCommandItem("/estado", "See branch and Git changes (no turn used)", "local"),
    dev.sergiomoral.loro.data.SlashCommandItem("/tests", "Run project tests (no turn used)", "local"),
    dev.sergiomoral.loro.data.SlashCommandItem("/lint", "Run lint (no turn used)", "local"),
    dev.sergiomoral.loro.data.SlashCommandItem("/run", "Run the project (no turn used)", "local"),
    dev.sergiomoral.loro.data.SlashCommandItem("/diffs", "Open pending changes", "ui"),
    dev.sergiomoral.loro.data.SlashCommandItem("/prompts", "Open prompt library", "ui"),
    dev.sergiomoral.loro.data.SlashCommandItem("/ayuda", "List available commands", "local"),
)

@Composable
internal fun SlashMentionMenu(
    inputText: String,
    slashCommands: List<SlashCommandItem>,
    mentionFiles: List<String>,
    viewModel: MainViewModel,
    ui: MainScreenUi,
) {
    val orchestrating = viewModel.isOrchestrating()
    val slashCmds = slashCommands.ifEmpty { fallbackSlashCommands }.let { base ->
        // C-101: the orchestrator has its own /compact (it shortens the principal's conversation).
        if (orchestrating && base.none { it.cmd == "/compact" }) {
            base + dev.sergiomoral.loro.data.SlashCommandItem("/compact", tr("Shorten the principal's conversation"), "engine", "motor")
        } else base
    }
    val slashSuggestions = remember(inputText, slashCmds) {
        val t = inputText
        if (t.startsWith("/") && !t.contains(" ") && !t.contains("\n")) {
            slashCmds
                .filter { it.cmd.startsWith(t.lowercase()) }
                .sortedWith(
                    compareBy<dev.sergiomoral.loro.data.SlashCommandItem> {
                        it.kind == "prompt" || it.kind == "skill"
                    }.thenBy { it.cmd.lowercase() }
                )
        } else emptyList()
    }
    if (slashSuggestions.isNotEmpty() || mentionFiles.isNotEmpty()) {
        val maxMenuHeight = (androidx.compose.ui.platform.LocalConfiguration.current.screenHeightDp * 0.45f).dp
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = GeminiSurfaceLow,
            border = BorderStroke(1.dp, GeminiOutlineVariant),
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(max = maxMenuHeight)
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(6.dp),
                verticalArrangement = Arrangement.spacedBy(2.dp)
            ) {
                slashSuggestions.forEach { item ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .clickable(role = Role.Button) {
                                when {
                                    item.kind == "prompt" && item.content.isNotBlank() -> {
                                        viewModel.onInputTextChange("")
                                        ui.templateState.value = item.content
                                    }
                                    item.cmd == "/prompts" -> {
                                        viewModel.onInputTextChange("")
                                        ui.showPromptsSheetState.value = true
                                    }
                                    item.cmd == "/diffs" -> {
                                        viewModel.onInputTextChange("")
                                        viewModel.files.openDiffViewer()
                                    }
                                    else -> viewModel.onInputTextChange("${item.cmd} ")
                                }
                            }
                            .padding(horizontal = 10.dp, vertical = 7.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            item.cmd,
                            fontFamily = LoroMono,
                            style = MaterialTheme.typography.labelMedium,
                            color = GeminiBlue,
                            maxLines = 1,
                            softWrap = false,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.widthIn(max = 150.dp)
                        )
                        Text(
                            item.desc,
                            style = MaterialTheme.typography.labelSmall,
                            color = GeminiTextMuted,
                            textAlign = TextAlign.End,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                mentionFiles.take(8).forEach { relPath ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .clickable(role = Role.Button) {
                                val updated = inputText.replace(Regex("@[^\\s@]*$"), "@$relPath ")
                                viewModel.onInputTextChange(updated)
                                viewModel.files.clearMentionFiles()
                            }
                            .padding(horizontal = 10.dp, vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Icon(Icons.Rounded.Description, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(14.dp))
                        Text(relPath, fontFamily = LoroMono, style = MaterialTheme.typography.labelSmall, color = GeminiText, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}
