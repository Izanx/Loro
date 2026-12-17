package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MermaidDiagramTest {

    @Test
    fun `buildMermaidHtml uses local asset strict security and escapes script tags`() {
        val html = buildMermaidHtml(
            code = "graph TD\nA[\"x</script><script>alert(1)</script>\"] --> B",
            darkTheme = true,
            bgHex = "#10141D",
        )
        assertTrue(html.contains("file:///android_asset/mermaid.min.js"))
        assertTrue(html.contains("securityLevel: 'strict'"))
        assertTrue(html.contains("theme: 'dark'"))
        assertFalse(html.contains("https://"))
        assertFalse(html.contains("alert(1)</script>\""))
    }
}
