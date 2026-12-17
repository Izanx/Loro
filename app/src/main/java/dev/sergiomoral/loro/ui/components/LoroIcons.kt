package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

/**
 * The orchestrator icon: Lucide «brain-circuit» (ISC licence), the same drawing as the web.
 * Drawn in black so that `Icon(tint = …)` colours it.
 */
val OrchestratorIcon: ImageVector by lazy {
    val line = SolidColor(Color.Black)
    val strokes = listOf(
        "M12 13h4",
        "M12 18h6a2 2 0 0 1 2 2v1",
        "M12 8h8",
        "M12 9a4.17 4.17 0 0 1-3 4",
        "M16 8V5a2 2 0 0 1 2-2",
        "M6 18a4 4 0 0 1-2-7.465",
        "M6.004 5.125a4 4 0 0 0-2.526 5.77",
        "M6.294 6.294A3 3 0 1 1 12 5v13a4 4 0 1 1-7.967-.518",
    )
    // The four small dots are circles of radius 0.5, drawn as two half-circle arcs each.
    val dots = listOf(16f to 13f, 18f to 3f, 20f to 21f, 20f to 8f)
    ImageVector.Builder(
        name = "Orchestrator", defaultWidth = 24.dp, defaultHeight = 24.dp, viewportWidth = 24f, viewportHeight = 24f,
    ).apply {
        for (d in strokes) {
            addPath(
                pathData = PathParser().parsePathString(d).toNodes(),
                stroke = line, strokeLineWidth = 2f, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round,
            )
        }
        for ((x, y) in dots) {
            addPath(
                pathData = PathParser().parsePathString("M${x - 0.5f} $y a0.5 0.5 0 1 0 1 0 a0.5 0.5 0 1 0 -1 0").toNodes(),
                fill = line, stroke = line, strokeLineWidth = 1f,
            )
        }
    }.build()
}
