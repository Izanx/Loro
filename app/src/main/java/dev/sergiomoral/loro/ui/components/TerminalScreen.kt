package dev.sergiomoral.loro.ui.components

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle

/**
 * Minimal terminal screen model. It applies cursor and erase controls (carriage return,
 * backspace, `ESC[K`, `ESC[J`, cursor moves) so shell redraws and progress bars render
 * correctly instead of piling up as raw text.
 *
 * [columns] must match the server PTY width (terminal_workspace.py opens it at 80 columns):
 * shells such as zsh rely on the terminal wrapping long lines at that width.
 */
class TerminalScreen(private val maxLines: Int = 2000, private val columns: Int = 80) {
    /** A colour is a palette number (0-255), or RGB flagged with [RGB]. */
    private data class Style(val fg: Int? = null, val bg: Int? = null, val bold: Boolean = false, val inverse: Boolean = false)

    private class Cell(val ch: Char, val style: Style)

    private var lines = mutableListOf(mutableListOf<Cell>())
    private var row = 0
    private var col = 0
    private var style = Style()
    private var carry = ""

    fun clear() {
        lines = mutableListOf(mutableListOf())
        row = 0
        col = 0
        style = Style()
        carry = ""
    }

    private fun rowAt(index: Int): MutableList<Cell> {
        while (lines.size <= index) lines.add(mutableListOf())
        return lines[index]
    }

    private fun put(ch: Char) {
        if (col >= columns) lineFeed() // deferred auto-wrap, as in xterm
        val line = rowAt(row)
        while (line.size < col) line.add(Cell(' ', Style()))
        val cell = Cell(ch, style)
        if (col < line.size) line[col] = cell else line.add(cell)
        col++
    }

    private fun lineFeed() {
        row++
        col = 0
        rowAt(row)
        if (lines.size > maxLines) {
            lines.removeAt(0)
            row--
        }
    }

    private fun blank(line: MutableList<Cell>, from: Int, to: Int) {
        for (i in from until minOf(to, line.size)) line[i] = Cell(' ', Style())
    }

    private fun sgr(params: List<Int>) {
        var i = 0
        while (i < params.size) {
            when (val n = params[i]) {
                0 -> style = Style()
                1 -> style = style.copy(bold = true)
                22 -> style = style.copy(bold = false)
                7 -> style = style.copy(inverse = true)
                27 -> style = style.copy(inverse = false)
                39 -> style = style.copy(fg = null)
                49 -> style = style.copy(bg = null)
                in 30..37 -> style = style.copy(fg = n - 30)
                in 90..97 -> style = style.copy(fg = n - 82)
                in 40..47 -> style = style.copy(bg = n - 40)
                in 100..107 -> style = style.copy(bg = n - 92)
                38, 48 -> {
                    val (color, used) = extended(params, i + 1)
                    if (color != null) style = if (n == 38) style.copy(fg = color) else style.copy(bg = color)
                    i += used
                }
            }
            i++
        }
    }

    /** «5;n» or «2;r;g;b» after 38/48: the colour and how many parameters it took. */
    private fun extended(params: List<Int>, at: Int): Pair<Int?, Int> {
        fun part(offset: Int) = (params.getOrNull(at + offset) ?: 0).coerceIn(0, 255)
        return when (params.getOrNull(at)) {
            5 -> part(1) to 2
            2 -> (RGB or (part(1) shl 16) or (part(2) shl 8) or part(3)) to 4
            else -> null to 0
        }
    }

    private fun csi(params: List<Int>, final: Char) {
        // Hostile output can say «move 2 000 000 000 rows»: every count is capped, or it fills the memory or overflows (ADU-04).
        val n = (params.firstOrNull() ?: 0).coerceIn(1, MAX_MOVE)
        val mode = (params.firstOrNull() ?: 0).coerceIn(0, MAX_MOVE)
        val line = rowAt(row)
        when (final) {
            'm' -> sgr(if (params.isEmpty()) listOf(0) else params)
            'K' -> when (mode) {
                0 -> while (line.size > col) line.removeAt(line.size - 1)
                1 -> blank(line, 0, col + 1)
                else -> lines[row] = mutableListOf()
            }
            'J' -> if (mode == 0) {
                while (line.size > col) line.removeAt(line.size - 1)
                while (lines.size > row + 1) lines.removeAt(lines.size - 1)
            } else clear()
            'C' -> col = minOf(columns - 1, col + n)
            'D' -> col = maxOf(0, col - n)
            'G' -> col = minOf(columns - 1, maxOf(0, (if (mode == 0) 1 else mode) - 1))
            'H', 'f' -> col = minOf(columns - 1, maxOf(0, (params.getOrNull(1)?.takeIf { it > 0 } ?: 1) - 1))
            'A' -> row = maxOf(0, row - n)
            'B' -> { row = minOf(row + n, maxLines - 1); rowAt(row) }
            'P' -> repeat(minOf(n, maxOf(0, line.size - col))) { line.removeAt(col) }
            'X' -> blank(line, col, col + n)
        }
    }

    fun write(input: String) {
        val text = carry + input
        carry = ""
        var i = 0
        while (i < text.length) {
            val ch = text[i]
            if (ch == ESC) {
                val rest = text.substring(i, minOf(text.length, i + MAX_SEQUENCE))
                val csi = CSI.find(rest)
                val other = if (csi == null) OSC.find(rest) ?: OTHER.find(rest) else null
                when {
                    csi != null -> {
                        if (!csi.groupValues[1].startsWith("?")) {
                            csi(csi.groupValues[1].split(';').map { it.toIntOrNull() ?: 0 }, csi.groupValues[3][0])
                        }
                        i += csi.value.length
                    }
                    other != null -> i += other.value.length
                    text.length - i < MAX_SEQUENCE && (rest.length == 1 || rest[1] in "[]()#") -> {
                        carry = text.substring(i)
                        return
                    }
                    else -> i++
                }
                continue
            }
            when {
                ch == '\r' -> col = 0
                ch == '\n' -> lineFeed()
                ch == '\b' -> col = maxOf(0, minOf(col, columns - 1) - 1)
                ch == '\t' -> col = minOf(columns - 1, col + 8 - col % 8)
                ch >= ' ' -> put(ch)
            }
            i++
        }
    }

    /** Which lines the program coloured itself: the highlighting leaves those alone. */
    fun colouredLines(): List<Boolean> = lines.map { line -> line.any { it.style.fg != null || it.style.bg != null } }

    internal fun render(theme: TerminalTheme): AnnotatedString = buildAnnotatedString {
        lines.forEachIndexed { index, line ->
            var i = 0
            while (i < line.size) {
                val shared = line[i].style
                val run = StringBuilder()
                while (i < line.size && line[i].style == shared) run.append(line[i++].ch)
                if (shared == Style()) append(run.toString())
                else withStyle(span(shared, theme)) { append(run.toString()) }
            }
            if (index < lines.lastIndex) append('\n')
        }
    }

    private fun span(style: Style, theme: TerminalTheme): SpanStyle {
        val front = style.fg?.let { colour(it, theme) }
        val back = style.bg?.let { colour(it, theme) }
        return SpanStyle(
            color = if (style.inverse) back ?: theme.background else front ?: Color.Unspecified,
            background = if (style.inverse) front ?: theme.foreground else back ?: Color.Unspecified,
            fontWeight = if (style.bold) FontWeight.Bold else null,
        )
    }

    private fun colour(value: Int, theme: TerminalTheme): Color = when {
        value >= RGB -> Color(0xFF000000L or (value - RGB).toLong())
        value < 16 -> theme.ansi[value]
        value >= 232 -> (8 + 10 * (value - 232)).let { Color(it, it, it) }
        else -> (value - 16).let { Color(CUBE[it / 36], CUBE[it / 6 % 6], CUBE[it % 6]) }
    }

    private companion object {
        const val ESC = '\u001b'

        /** OSC titles/paths (e.g. zsh's `ESC]7;file://…`) can be long. */
        const val MAX_SEQUENCE = 4096
        val CSI = Regex("^\u001b\\[([0-9;?]*)([ -/]*)([@-~])")
        val OSC = Regex("^\u001b\\][^\u0007\u001b]*(?:\u0007|\u001b\\\\)")
        val OTHER = Regex("^\u001b(?:[()#][0-9A-Za-z]|[=>78MDEHc])")
        const val RGB = 0x1000000
        val CUBE = intArrayOf(0, 95, 135, 175, 215, 255)
    }
}

private const val MAX_MOVE = 1000
