package dev.sergiomoral.loro.ui.components

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

internal enum class MarkTool(val label: String) {
    Crop("Crop"), Pen("Pen"), Arrow("Arrow"), Box("Box"), Text("Text"), Hide("Hide an area"),
}

/** A point of the image, in its own pixels. */
internal data class Point(val x: Float, val y: Float)

internal data class Mark(val tool: MarkTool, val color: Int, val points: List<Point>, val text: String = "")

internal data class Area(val left: Int, val top: Int, val width: Int, val height: Int)

/** The rectangle between the first and last point, inside an image of that size; null when too small. */
internal fun areaOf(points: List<Point>, width: Int, height: Int): Area? {
    val a = points.firstOrNull() ?: return null
    val b = points.last()
    val left = min(a.x, b.x).toInt().coerceIn(0, width)
    val top = min(a.y, b.y).toInt().coerceIn(0, height)
    val right = max(a.x, b.x).toInt().coerceIn(0, width)
    val bottom = max(a.y, b.y).toInt().coerceIn(0, height)
    return if (right - left > 8 && bottom - top > 8) Area(left, top, right - left, bottom - top) else null
}

/** The same drawing serves the screen and the saved file. */
internal fun drawMarks(canvas: Canvas, marks: List<Mark>, size: Float) {
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        strokeWidth = size
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    marks.forEach { mark ->
        val start = mark.points.first()
        val end = mark.points.last()
        paint.color = mark.color
        paint.style = Paint.Style.STROKE
        when (mark.tool) {
            MarkTool.Pen -> canvas.drawPath(
                Path().apply {
                    moveTo(start.x, start.y)
                    mark.points.drop(1).forEach { lineTo(it.x, it.y) }
                },
                paint,
            )
            MarkTool.Box -> canvas.drawRect(min(start.x, end.x), min(start.y, end.y), max(start.x, end.x), max(start.y, end.y), paint)
            MarkTool.Hide -> {
                // Opaque, never blurred: a blur can be undone.
                paint.color = android.graphics.Color.BLACK
                paint.style = Paint.Style.FILL
                canvas.drawRect(min(start.x, end.x), min(start.y, end.y), max(start.x, end.x), max(start.y, end.y), paint)
            }
            MarkTool.Arrow -> {
                canvas.drawLine(start.x, start.y, end.x, end.y, paint)
                val angle = atan2(end.y - start.y, end.x - start.x)
                for (side in listOf(-0.5f, 0.5f)) {
                    canvas.drawLine(
                        end.x, end.y, end.x - size * 5 * cos(angle + side), end.y - size * 5 * sin(angle + side), paint,
                    )
                }
            }
            MarkTool.Text -> {
                paint.style = Paint.Style.FILL
                paint.textSize = size * 6
                paint.isFakeBoldText = true
                canvas.drawText(mark.text, start.x, start.y, paint)
            }
            MarkTool.Crop -> Unit
        }
    }
}

/** The image with its marks, cut to `crop` when given. */
internal fun composeImage(source: Bitmap, marks: List<Mark>, crop: Area?, size: Float): Bitmap {
    val full = source.copy(Bitmap.Config.ARGB_8888, true)
    drawMarks(Canvas(full), marks, size)
    return if (crop == null) full else Bitmap.createBitmap(full, crop.left, crop.top, crop.width, crop.height)
}
