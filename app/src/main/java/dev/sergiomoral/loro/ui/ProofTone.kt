package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.FactCheck
import androidx.compose.material.icons.rounded.HelpOutline
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Rule
import androidx.compose.material.icons.rounded.Verified
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTag
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.data.ProofBook
import dev.sergiomoral.loro.ui.i18n.tr
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiSurfaceContainer
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted
import dev.sergiomoral.loro.ui.theme.GeminiWarning

/** How a claim of the proof book reads: its icon and the tone of it (the words always say it too). */
internal enum class ProofTone { Good, Bad, Doubt, Unknown }

internal fun proofTone(state: String): ProofTone? = when (state) {
    "verified" -> ProofTone.Good
    "failed" -> ProofTone.Bad
    "masked", "partial", "stale" -> ProofTone.Doubt
    "unverified" -> ProofTone.Unknown
    else -> null
}

/** The heading: how many claims are proven and how many are not; just «Proof book» when there are only warnings. */
internal fun proofHeading(book: ProofBook): String {
    val claims = book.claims.filter { proofTone(it.state) != null }
    if (claims.isEmpty()) return tr("Proof book")
    val proven = claims.count { it.state == "verified" }
    return tr("Proof book · proven: {} · not proven: {}").replaceFirst("{}", proven.toString())
        .replaceFirst("{}", (claims.size - proven).toString())
}

@Suppress("DEPRECATION")
private fun proofIcon(state: String): ImageVector = when (state) {
    "verified" -> Icons.Rounded.Verified
    "failed" -> Icons.Rounded.Cancel
    "partial" -> Icons.Rounded.Rule
    "stale" -> Icons.Rounded.History
    else -> Icons.Rounded.HelpOutline
}

@Composable
private fun toneColor(tone: ProofTone): Color = when (tone) {
    ProofTone.Good -> GeminiSuccess
    ProofTone.Bad -> GeminiError
    ProofTone.Doubt -> GeminiWarning
    ProofTone.Unknown -> GeminiTextMuted
}

/** Under an answer: each check the agent claimed with what proves it; nothing when the answer claimed none. */
@Composable
internal fun ProofBookCard(book: ProofBook?) {
    if (book == null) return
    val claims = book.claims.filter { proofTone(it.state) != null }
    if (claims.isEmpty() && book.warnings.isEmpty()) return
    val allGood = claims.all { it.state == "verified" } && book.warnings.isEmpty()
    Surface(shape = RoundedCornerShape(12.dp), color = GeminiSurfaceContainer, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.semantics { testTag = "proof_book" }) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            @Suppress("DEPRECATION")
            ProofLine(if (allGood) Icons.Rounded.FactCheck else Icons.Rounded.Rule,
                if (allGood) GeminiSuccess else GeminiWarning, proofHeading(book), null, heading = true)
            claims.forEach { claim ->
                ProofLine(proofIcon(claim.state), toneColor(proofTone(claim.state) ?: ProofTone.Unknown), claim.label,
                    claim.text.takeIf { it.isNotBlank() })
            }
            book.warnings.forEach { ProofLine(Icons.Rounded.WarningAmber, GeminiWarning, it.label, null) }
        }
    }
}

@Composable
private fun ProofLine(icon: ImageVector, tint: Color, label: String, quote: String?, heading: Boolean = false) {
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(16.dp).padding(top = 1.dp))
        Column {
            androidx.compose.material3.Text(label, color = GeminiText,
                style = if (heading) MaterialTheme.typography.labelLarge else MaterialTheme.typography.bodySmall)
            if (quote != null) {
                androidx.compose.material3.Text("«$quote»", color = GeminiTextMuted, style = MaterialTheme.typography.labelSmall)
            }
        }
    }
}
