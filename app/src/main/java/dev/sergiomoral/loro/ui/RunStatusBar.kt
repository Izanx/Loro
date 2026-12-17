package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.ProjectChanges
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.Role
import dev.sergiomoral.loro.ui.components.NamedIconButton
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import androidx.compose.material3.CircularProgressIndicator
import dev.sergiomoral.loro.ui.theme.LoroMono
import dev.sergiomoral.loro.ui.components.LoroTextButton
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.background
import androidx.compose.ui.draw.drawBehind
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.verticalScroll
import dev.sergiomoral.loro.ui.components.LoroTextField
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.automirrored.rounded.Reply
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.Star
import dev.sergiomoral.loro.ui.components.FullScreenLayer
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import dev.sergiomoral.loro.ui.i18n.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.data.MessageRole
import dev.sergiomoral.loro.ui.theme.GeminiBlue
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiWarning
import dev.sergiomoral.loro.ui.theme.GeminiOnPrimaryContainer
import dev.sergiomoral.loro.data.QuestionItem
import dev.sergiomoral.loro.ui.components.combinedAnswers
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiPrimaryContainer
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceHigh
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceLow
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

// The bar above the input: the agent's questions and permission requests, and the diff viewers.
// Moved out of MainScreen.kt (tarea 19).

/**
 * The agent's questions. One plain question: an option is the answer. Several, or one that takes several options:
 * pick, then «Send answers» sends them all in one message, each next to its question, so none is lost.
 */
@Composable
internal fun QuestionCard(
    messageId: String,
    questions: List<QuestionItem>,
    onAnswer: (String) -> Unit,
    onWriteAnswer: (String) -> Unit,
) {
    val together = questions.size > 1 || questions.any { it.isMultiSelect }
    var picks by remember(messageId, questions) { mutableStateOf(mapOf<Int, List<String>>()) }
    questions.forEachIndexed { qi, q ->
        Text(
            if (q.isMultiSelect) "${q.question} · ${tr("choose one or more")}" else q.question,
            style = MaterialTheme.typography.labelLarge, color = GeminiText,
        )
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            q.options.forEach { opt ->
                val on = opt in picks[qi].orEmpty()
                val best = q.recommended.isNotBlank() && q.recommended == opt
                Surface(
                    shape = CircleShape,
                    color = if (on) GeminiPrimaryContainer else GeminiSurfaceHigh,
                    border = BorderStroke(1.dp, if (on || best) GeminiBlue else GeminiOutlineVariant),
                    modifier = Modifier.clip(CircleShape)
                        .then(if (together) Modifier.semantics { selected = on } else Modifier)
                        .clickable(role = Role.Button) {
                            if (!together) {
                                onAnswer(opt)
                            } else {
                                val chosen = picks[qi].orEmpty()
                                picks = picks + (qi to when {
                                    q.isMultiSelect && on -> chosen - opt
                                    q.isMultiSelect -> chosen + opt
                                    on -> emptyList()
                                    else -> listOf(opt)
                                })
                            }
                        }
                ) {
                    Row(
                        Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        // The agent's own words: never translated.
                        androidx.compose.material3.Text(
                            if (on) "✓ $opt" else opt,
                            style = MaterialTheme.typography.labelMedium,
                            color = if (on) GeminiOnPrimaryContainer else GeminiText,
                        )
                        if (best) RecommendedMark()
                    }
                }
            }
            // CAP-10: answer in the user's own words; the composer then says «Replying to».
            if (q.allowFreeText) WriteAnswerChip { onWriteAnswer(q.question) }
        }
    }
    if (together) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            LoroTextButton(
                style = LoroButtonStyle.Primary,
                enabled = picks.values.any { it.isNotEmpty() },
                onClick = { onAnswer(combinedAnswers(questions, picks)) },
            ) { Text("Send answers") }
        }
    }
}

/** CAP-10: «Write your answer», after the options of a question that takes an answer in the user's own words. */
@Composable
private fun WriteAnswerChip(onClick: () -> Unit) {
    Surface(
        shape = CircleShape,
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.clip(CircleShape).clickable(role = Role.Button, onClick = onClick),
    ) {
        Row(
            Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Icon(Icons.Rounded.Edit, contentDescription = null, tint = GeminiTextMuted, modifier = Modifier.size(14.dp))
            Text("Write your answer", style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted)
        }
    }
}

/** CAP-10: «Replying to: <question>» over the composer, with ✕ to send the next message as a plain one. */
@Composable
internal fun ReplyToBar(question: String, onClear: () -> Unit, plan: Boolean = false) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiBlue.copy(alpha = 0.4f)),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
    ) {
        Row(
            Modifier.padding(start = 14.dp, end = 4.dp, top = 2.dp, bottom = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Icon(Icons.AutoMirrored.Rounded.Reply, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(16.dp))
            if (plan) {  // 73: «Change» on a plan: what is written next is the change
                androidx.compose.material3.Text(question, style = MaterialTheme.typography.labelMedium, color = GeminiText)
                Text("Write or say what to change.", Modifier.weight(1f), style = MaterialTheme.typography.labelMedium,
                    color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            } else {
                Text("Replying to:", style = MaterialTheme.typography.labelMedium, color = GeminiText)
                // The agent's own words: never translated.
                androidx.compose.material3.Text(
                    question, Modifier.weight(1f), style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
            val clear = tr(if (plan) "Do not change the plan" else "Stop replying to this question")
            NamedIconButton(name = clear, onClick = onClear) {
                Icon(Icons.Rounded.Close, contentDescription = clear, tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
            }
        }
    }
}

/** A quoted message over the composer: a side bar, the first lines of it, and ✕ to drop the quote. */
@Composable
internal fun QuoteBar(quote: String, onClear: () -> Unit) {
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceLow,
        border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
    ) {
        Row(
            Modifier.padding(start = 14.dp, end = 4.dp, top = 8.dp, bottom = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(Modifier.width(3.dp).height(36.dp).background(GeminiBlue.copy(alpha = 0.6f), RoundedCornerShape(2.dp)))
            // The quoted words are the message's own: never translated.
            androidx.compose.material3.Text(
                quote, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted,
                maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
            val clear = tr("Remove the quote")
            NamedIconButton(name = clear, onClick = onClear) {
                Icon(Icons.Rounded.Close, contentDescription = clear, tint = GeminiTextMuted, modifier = Modifier.size(18.dp))
            }
        }
    }
}

/** C-44: the mark of the option the agent recommends. */
@Composable
private fun RecommendedMark() {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        Icon(Icons.Rounded.Star, contentDescription = null, tint = GeminiBlue, modifier = Modifier.size(14.dp))
        Text("Recommended", style = MaterialTheme.typography.labelSmall, color = GeminiBlue)
    }
}

/** Approve and Reject; while the answer travels both wait, with a spinner, until the Mac confirms it. */
@Composable
internal fun PermissionButtons(sending: Boolean, onApprove: () -> Unit, onReject: () -> Unit) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        LoroTextButton(style = LoroButtonStyle.Primary, enabled = !sending, onClick = onApprove) { Text("Approve") }
        LoroTextButton(style = LoroButtonStyle.Danger, enabled = !sending, onClick = onReject) { Text("Reject") }
        if (sending) {
            CircularProgressIndicator(
                modifier = Modifier.size(18.dp).semantics { contentDescription = tr("Sending the answer…") },
                strokeWidth = 2.dp, color = GeminiTextMuted,
            )
        }
    }
}

/**
 * UX-1: Approve and a plain (not red) Reject, «Details» (why it asks, the paths and the whole command) and, with
 * an engine that hears it, «Reject and say what to do» with a note that reaches the agent.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PermissionActions(
    pr: dev.sergiomoral.loro.data.PermissionRequestInfo,
    onApprove: () -> Unit,
    onReject: (String) -> Unit,
) {
    var showDetails by rememberSaveable(pr.requestId) { mutableStateOf(false) }
    var noting by rememberSaveable(pr.requestId) { mutableStateOf(false) }
    var note by rememberSaveable(pr.requestId) { mutableStateOf("") }
    val hasMore = pr.reason.isNotBlank() || pr.paths.isNotEmpty() || (pr.full.isNotBlank() && pr.full != pr.detail)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            LoroTextButton(style = LoroButtonStyle.Primary, enabled = !pr.sending, onClick = onApprove) { Text("Approve") }
            LoroTextButton(style = LoroButtonStyle.Tonal, enabled = !pr.sending, onClick = { onReject("") }) { Text("Reject") }
            if (pr.canExplain) {
                LoroTextButton(style = LoroButtonStyle.Tonal, enabled = !pr.sending, onClick = { noting = !noting }) {
                    Text("Reject and say what to do")
                }
            }
            if (hasMore) {
                LoroTextButton(onClick = { showDetails = !showDetails }) { Text(if (showDetails) "Hide details" else "Details") }
            }
            if (pr.sending) {
                CircularProgressIndicator(
                    modifier = Modifier.size(18.dp).semantics { contentDescription = tr("Sending the answer…") },
                    strokeWidth = 2.dp, color = GeminiTextMuted,
                )
            }
        }
        if (showDetails) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (pr.reason.isNotBlank()) {
                    androidx.compose.material3.Text("${tr("Why")}: ${pr.reason}", style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                }
                if (pr.paths.isNotEmpty()) {
                    androidx.compose.material3.Text(
                        "${tr("Paths")}: ${pr.paths.joinToString(", ")}", style = MaterialTheme.typography.bodySmall,
                        fontFamily = LoroMono, color = GeminiTextMuted,
                    )
                }
                if (pr.full.isNotBlank()) {
                    androidx.compose.material3.Text(
                        pr.full, style = MaterialTheme.typography.labelSmall, fontFamily = LoroMono, color = GeminiText,
                        modifier = Modifier.heightIn(max = 220.dp).verticalScroll(rememberScrollState()),
                    )
                }
            }
        }
        if (noting) {
            LoroTextField(
                value = note, onValueChange = { note = it.take(NOTE_MAX_CHARS) },
                placeholder = { Text("Tell it what to do instead") },
                modifier = Modifier.fillMaxWidth(),
            )
            LoroTextButton(
                style = LoroButtonStyle.Primary, enabled = !pr.sending && note.isNotBlank(),
                onClick = { onReject(note.trim()) },
            ) { Text("Reject and send") }
        }
    }
}

private const val NOTE_MAX_CHARS = 1000

/** 72: «The Codex executor asks for permission» over an executor's request, and how many more wait behind it. */
@Composable
internal fun PermissionAskerLine(pr: dev.sergiomoral.loro.data.PermissionRequestInfo, waitingBehind: Int) {
    val parts = listOfNotNull(
        pr.asker.takeIf { it.isNotBlank() }?.let { tr("The $it executor asks for permission") },
        waitingBehind.takeIf { it > 0 }?.let { tr("$it more waiting") },
    )
    if (parts.isEmpty()) return
    // Already translated with the engine's name inside: shown as it is.
    androidx.compose.material3.Text(
        parts.joinToString(" · "), style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
    )
}

/** MOV-05: what the agent is doing, for how long, and what it waits for, right above the input. */
@Composable
internal fun RunStatusBar(
    message: ChatMessage?,
    onApprove: (ChatMessage, dev.sergiomoral.loro.data.PermissionRequestInfo) -> Unit,
    onReject: (ChatMessage, dev.sergiomoral.loro.data.PermissionRequestInfo, String) -> Unit,
    onAnswer: (String) -> Unit,
    onWriteAnswer: (messageId: String, question: String) -> Unit,
) {
    if (message == null || message.role != MessageRole.ASSISTANT) return
    val waiting = message.permissionRequest?.takeIf { it.resolved == null }
    val asking = message.questions.takeIf { !message.isStreaming && waiting == null && it.isNotEmpty() }
    // Only when the agent needs something from the user; progress shows in the message itself.
    if (waiting == null && asking == null) return
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = GeminiSurfaceContainer,
        border = BorderStroke(1.dp, if (waiting != null) GeminiWarning.copy(alpha = 0.6f) else GeminiOutlineVariant),
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp).semantics { liveRegion = LiveRegionMode.Polite }  // ADU-06: said when it appears
    ) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when {
                waiting != null -> {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Icon(Icons.Rounded.Shield, contentDescription = null, tint = GeminiWarning, modifier = Modifier.size(20.dp))
                        Column(Modifier.weight(1f)) {
                            PermissionAskerLine(waiting, message.permissionQueue.size)
                            Text(waiting.title.ifBlank { tr("Confirm action") }, style = MaterialTheme.typography.labelLarge, color = GeminiText)
                            if (waiting.detail.isNotBlank()) {
                                Text(
                                    waiting.detail.lineSequence().first(),
                                    style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                    PermissionActions(
                        pr = waiting,
                        onApprove = { onApprove(message, waiting) },
                        onReject = { note -> onReject(message, waiting, note) },
                    )
                }
                asking != null -> QuestionCard(message.id, asking, onAnswer) { onWriteAnswer(message.id, it) }
            }
        }
    }
}


/** What a tool was given or returned: a label, a copy button and the text (the expanded card of a step). */
@Composable
internal fun StepBlock(label: String, text: String, color: Color, prose: Boolean = false, onCopy: () -> Unit) {
    // A prose block (the full text of an event) is a card of readable text with a side bar; the rest is code or output.
    val bar = GeminiBlue.copy(alpha = 0.65f)
    val card = if (prose) {
        Modifier
            .background(GeminiSurfaceContainer, RoundedCornerShape(topEnd = 12.dp, bottomEnd = 12.dp))
            .drawBehind { drawRect(bar, size = androidx.compose.ui.geometry.Size(3.dp.toPx(), size.height)) }
            .padding(start = 14.dp, end = 4.dp, top = 4.dp, bottom = 8.dp)
    } else Modifier
    Column(card, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(tr(label), Modifier.weight(1f), style = if (prose) MaterialTheme.typography.labelMedium else MaterialTheme.typography.labelSmall,
                color = if (prose) GeminiBlue else GeminiTextMuted)
            NamedIconButton(name = "${tr("Copy")} ${tr(label)}", onClick = onCopy, modifier = Modifier.size(32.dp)) {
                Icon(Icons.Rounded.ContentCopy, contentDescription = "${tr("Copy")} ${tr(label)}", tint = GeminiTextMuted, modifier = Modifier.size(14.dp))
            }
        }
        // UX-10: a huge output shows its first part, says how much is left and offers the rest.
        var all by rememberSaveable(text) { mutableStateOf(false) }
        val cut = text.length > STEP_OUTPUT_SHOWN && !all
        Text(
            if (cut) text.take(STEP_OUTPUT_SHOWN) else text,
            Modifier.heightIn(max = 240.dp).verticalScroll(rememberScrollState()),
            style = if (prose) MaterialTheme.typography.bodyMedium else MaterialTheme.typography.labelSmall,
            fontFamily = if (prose) null else LoroMono, color = color,
        )
        if (cut) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    tr("Showing {} of {} characters").replaceFirst("{}", STEP_OUTPUT_SHOWN.toString()).replaceFirst("{}", text.length.toString()),
                    style = MaterialTheme.typography.labelSmall, color = GeminiTextMuted,
                )
                LoroTextButton(onClick = { all = true }) { Text(tr("Show all")) }
            }
        }
    }
}

private const val STEP_OUTPUT_SHOWN = 6000


/** A diff as coloured text: added lines green, removed red, block headers blue, file headers muted. */
@Composable
internal fun ColoredDiffText(diff: String, modifier: Modifier = Modifier) {
    val muted = GeminiTextMuted
    val blue = GeminiBlue
    val green = GeminiSuccess
    val red = GeminiError
    val plain = GeminiText
    val text = remember(diff) {
        buildAnnotatedString {
            var inHunk = false
            diff.lines().forEachIndexed { index, line ->
                if (index > 0) append("\n")
                val color = when {
                    line.startsWith("diff --git") -> { inHunk = false; muted }
                    !inHunk && (line.startsWith("+++") || line.startsWith("---")) -> muted
                    line.startsWith("@@") -> { inHunk = true; blue }
                    line.startsWith("+") -> green
                    line.startsWith("-") -> red
                    else -> plain
                }
                withStyle(SpanStyle(color = color)) { append(line) }
            }
        }
    }
    Text(text, modifier, style = MaterialTheme.typography.bodySmall, fontFamily = LoroMono)
}

/** The diff on the whole screen, coloured, with line numbers and wrapped lines. */
@Composable
internal fun FullScreenDiff(diff: String, onDismiss: () -> Unit) {
    // A layer over the whole app, not a `Dialog` (whose window draws under the navigation bar, UI-03).
    FullScreenLayer(GeminiSurfaceLow, onDismiss) {
        Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
            Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(tr("Changes of the draft"), Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleMedium, color = GeminiText)
                NamedIconButton(name = tr("Close"), onClick = onDismiss) {
                    Icon(Icons.Rounded.Close, contentDescription = tr("Close"), tint = GeminiTextMuted)
                }
            }
            dev.sergiomoral.loro.ui.components.UnifiedDiffView(diff, Modifier.weight(1f), wrap = true)
        }
    }
}

/**
 * CAP-4: «branch · 3 files +10 −2» over the composer; tapping it opens the Diffs. [changes] is null when the project
 * has none; [extra] are the chips that go next to it (SUB-1: «Subagents · N»).
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
internal fun ChangesChip(
    changes: ProjectChanges?,
    onClick: () -> Unit,
    onCheckpoints: () -> Unit = {},
    extra: @Composable () -> Unit = {},
) {
    // The pills are 28 dp tall: Material's 48 dp minimum touch size made this row (and the dark strip behind it)
    // almost three times as tall as what it draws. The popups that open from a chip bring the 48 dp back.
    androidx.compose.runtime.CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides 0.dp) {
        androidx.compose.foundation.layout.FlowRow(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            if (changes != null) {
                val label = buildString {
                    if (changes.branch.isNotBlank()) append("${changes.branch} · ")
                    append(tr("{} files").replace("{}", changes.files.toString()))
                    append(" +${changes.additions} −${changes.deletions}")
                }
                Surface(
                    onClick = onClick,
                    shape = RoundedCornerShape(50),
                    color = GeminiSurfaceLow,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                ) {
                    androidx.compose.material3.Text(
                        label, Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
                        style = MaterialTheme.typography.labelMedium, color = GeminiTextMuted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                }
                Surface(
                    onClick = onCheckpoints,
                    shape = RoundedCornerShape(50),
                    color = GeminiSurfaceLow,
                    border = BorderStroke(1.dp, GeminiOutlineVariant),
                ) {
                    Icon(
                        Icons.Rounded.History, contentDescription = tr("Checkpoints"), tint = GeminiTextMuted,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp).size(18.dp),
                    )
                }
            }
            extra()
        }
    }
}
