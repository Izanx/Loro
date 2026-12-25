package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ChatMessage
import dev.sergiomoral.loro.ui.components.LoroButtonStyle
import dev.sergiomoral.loro.ui.components.LoroTextButton
import dev.sergiomoral.loro.ui.components.LoroTextField
import dev.sergiomoral.loro.ui.i18n.Text
import dev.sergiomoral.loro.ui.theme.LoroMono
import dev.sergiomoral.loro.ui.i18n.tr
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.runtime.remember
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** The owner's answer to the card (continue, redirect with their words, stop); given by the activity, so the row keeps its signature. */
internal val LocalLoopAnswer = staticCompositionLocalOf<(String, String) -> Unit> { { _, _ -> } }

/**
 * «Looks like it is repeating itself»: the card inside the answer at work, under its steps. It only asks (the turn goes on
 * by itself); it goes when the owner answers or the turn ends.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun LoopNoticeCard(msg: ChatMessage) {
    var editing by rememberSaveable(msg.id) { mutableStateOf(false) }
    var draft by rememberSaveable(msg.id) { mutableStateOf("") }
    val notice = msg.loopNotice
    val mode = loopCardMode(notice, msg.loopSent, editing, msg.isStreaming) ?: return
    val answer = LocalLoopAnswer.current
    Surface(
        shape = RoundedCornerShape(16.dp), color = androidx.compose.ui.graphics.Color.Transparent,
        border = BorderStroke(1.dp, GeminiWarning.copy(alpha = 0.6f)), modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(LOOP_TITLE, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall, color = GeminiText)
            // The command shows as code, like on the web: the sentence is translated first, then cut at its backticks.
            val mono = LoroMono
            val sentence = remember(notice, mono) {
                buildAnnotatedString {
                    splitCode(tr(loopSentence(requireNotNull(notice)))).forEach { (part, code) ->
                        if (code) withStyle(SpanStyle(fontFamily = mono)) { append(part) } else append(part)
                    }
                }
            }
            androidx.compose.material3.Text(sentence, style = MaterialTheme.typography.bodyMedium, color = GeminiTextMuted)
            when (mode) {
                LoopCardMode.Sent -> Text(msg.loopSent.orEmpty(), style = MaterialTheme.typography.bodySmall, color = GeminiTextMuted)
                LoopCardMode.Editing -> {
                    LoroTextField(draft, { draft = it.take(2000) }, Modifier.fillMaxWidth(), placeholder = { Text("Tell it what to try instead") })
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        LoroTextButton(
                            onClick = { answer("redirect", draft.trim()); editing = false },
                            style = LoroButtonStyle.Primary, enabled = draft.isNotBlank(),
                        ) { Text("Send") }
                        LoroTextButton(onClick = { editing = false }) { Text("Cancel") }
                    }
                }
                LoopCardMode.Asking -> FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    LoroTextButton(onClick = { answer("continue", "") }) { Text("Keep going") }
                    LoroTextButton(onClick = { editing = true }, style = LoroButtonStyle.Primary) { Text("Change approach") }
                    LoroTextButton(onClick = { answer("stop", "") }, style = LoroButtonStyle.Danger) { Text("Stop") }
                }
            }
        }
    }
}
