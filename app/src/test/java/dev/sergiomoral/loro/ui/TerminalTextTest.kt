package dev.sergiomoral.loro.ui

import androidx.compose.ui.graphics.Color
import dev.sergiomoral.loro.ui.components.LineLevel
import dev.sergiomoral.loro.ui.components.TerminalScreen
import dev.sergiomoral.loro.ui.components.commandHistory
import dev.sergiomoral.loro.ui.components.controlChar
import dev.sergiomoral.loro.ui.components.findInOutput
import dev.sergiomoral.loro.ui.components.lineLevel
import dev.sergiomoral.loro.ui.components.terminalLinks
import dev.sergiomoral.loro.ui.components.terminalTheme
import dev.sergiomoral.loro.ui.components.typedChar
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TerminalTextTest {
    @Test
    fun `links to pages and to file lines`() {
        val text = "see http://localhost:5173/x. at src/a.py:3:7 and File \"/p/b.py\", line 9"
        assertEquals(
            listOf("http://localhost:5173/x", "src/a.py:3", "/p/b.py:9"),
            terminalLinks(text).map { it.target },
        )
    }

    @Test
    fun `levels, search and keys`() {
        assertEquals(LineLevel.Error, lineLevel("error: boom"))
        assertEquals(LineLevel.Success, lineLevel("BUILD SUCCESSFUL in 2s"))
        assertNull(lineLevel("0 errors"))
        assertEquals(listOf(0, 4), findInOutput("abc Abc", "ab"))
        assertEquals("\u0003", controlChar('c'))
        assertEquals('x', typedChar("ab", "axb"))
    }

    @Test
    fun `the history skips secrets and what starts with a space`() {
        var history = commandHistory(emptyList(), "ls")
        history = commandHistory(history, " hidden")
        history = commandHistory(history, "export API_KEY=1")
        assertEquals(listOf("pwd", "ls"), commandHistory(history, "pwd"))
    }

    @Test
    fun `256 and true colour are rendered`() {
        val screen = TerminalScreen()
        screen.write("\u001b[38;5;196mrojo\u001b[0m \u001b[48;2;1;2;3mfondo")
        val theme = terminalTheme(Color.Black, Color.White, light = false)
        val styles = screen.render(theme).spanStyles.map { it.item }
        assertEquals(Color(255, 0, 0), styles.first().color)
        assertEquals(Color(1, 2, 3), styles.last().background)
    }

    @Test
    fun `huge cursor movements are capped instead of filling the memory`() {
        val screen = TerminalScreen(maxLines = 2000, columns = 80)
        screen.write("a\u001b[2000000000B")
        screen.write("\u001b[2147483647C")
        screen.write("\u001b[2147483647Gx")
        screen.write("\u001b[99999999;99999999Hy")
        screen.write("fin")
        assertEquals(true, screen.render(terminalTheme(Color.Black, Color.White, false)).text.length < 10_000)
    }

    @Test fun commandsWithCredentialsAreNotKept() {
        val risky = listOf(
            "curl -H 'Authorization: Bearer abc123' https://x.test",
            "git clone https://user:clave@host/repo.git",
            "export AWS_SECRET_ACCESS_KEY=abc",
            "mysql -u root -pCLAVE",
            "deploy --token abc",
            "TOKEN=abc ./run",
        )
        risky.forEach { assertEquals(it, emptyList<String>(), commandHistory(emptyList(), it)) }
        assertEquals(listOf("ls -la"), commandHistory(emptyList(), "ls -la"))
        assertEquals(listOf("git push origin main"), commandHistory(emptyList(), "git push origin main"))
    }
}
