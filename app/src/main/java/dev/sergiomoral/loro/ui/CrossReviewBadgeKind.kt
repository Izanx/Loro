package dev.sergiomoral.loro.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.HelpOutline
import androidx.compose.material.icons.rounded.RateReview
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import dev.sergiomoral.loro.ui.i18n.Text
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import dev.sergiomoral.loro.ui.theme.GeminiError
import dev.sergiomoral.loro.ui.theme.GeminiOutlineVariant
import dev.sergiomoral.loro.ui.theme.GeminiSuccess
import dev.sergiomoral.loro.ui.theme.GeminiText
import dev.sergiomoral.loro.ui.theme.GeminiTextMuted

/** The kinds of badge an adversarial review leaves, each with its own words and icon (colour is never the only sign). */
internal enum class CrossReviewBadgeKind(val text: String) {
    Passed("Reviewed: no problems"), Notes("Reviewed: notes"), Fixed("Fixed after review"),
    Unresolved("Review found unresolved problems"), NotReviewed("Could not be reviewed"),
}

/** The badge of a review state sent by the server; null for none (the classic final review, or a plain chat). */
internal fun crossReviewBadge(state: String): CrossReviewBadgeKind? = when (state) {
    "passed" -> CrossReviewBadgeKind.Passed
    "notes" -> CrossReviewBadgeKind.Notes
    "fixed" -> CrossReviewBadgeKind.Fixed
    "unresolved" -> CrossReviewBadgeKind.Unresolved
    "not_reviewed" -> CrossReviewBadgeKind.NotReviewed
    else -> null
}

@Composable
internal fun CrossReviewBadge(state: String) {
    val kind = crossReviewBadge(state) ?: return
    val (icon: ImageVector, tint: Color) = when (kind) {
        CrossReviewBadgeKind.Passed -> Icons.Rounded.CheckCircle to GeminiSuccess
        CrossReviewBadgeKind.Notes -> Icons.Rounded.RateReview to GeminiTextMuted
        CrossReviewBadgeKind.Fixed -> Icons.Rounded.Build to GeminiSuccess
        CrossReviewBadgeKind.Unresolved -> Icons.Rounded.ErrorOutline to GeminiError
        CrossReviewBadgeKind.NotReviewed -> @Suppress("DEPRECATION") Icons.Rounded.HelpOutline to GeminiTextMuted
    }
    Surface(shape = CircleShape, color = Color.Transparent, border = BorderStroke(1.dp, GeminiOutlineVariant),
        modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(16.dp))
            Text(kind.text, style = MaterialTheme.typography.labelMedium, color = GeminiText)
        }
    }
}

/** The `detail` a refused request carried («HTTP 409: {"detail": "…"}»), or null when the message has none. */
internal fun refusalDetail(message: String?): String? {
    val body = message?.substringAfter(": ", "")?.takeIf { it.startsWith("{") } ?: return null
    return runCatching {
        kotlinx.serialization.json.Json.parseToJsonElement(body).jsonObject["detail"]?.jsonPrimitive?.contentOrNull
    }.getOrNull()?.takeIf { it.isNotBlank() }
}
