package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class CodeHighlighterTest {
    private fun kinds(code: String, language: String): List<Pair<String, CodeKind>> =
        CodeHighlighter.tokens(code, language).map { code.substring(it.start, it.end) to it.kind }

    @Test
    fun colorsNginxDirectivesVariablesAndComments() {
        val code = "location /api/ {\n    # note\n    proxy_set_header Host \$host;\n}"
        val found = kinds(code, "nginx")
        assertTrue("location" to CodeKind.PROPERTY in found)
        assertTrue("# note" to CodeKind.COMMENT in found)
        assertTrue("proxy_set_header" to CodeKind.PROPERTY in found)
        assertTrue("\$host" to CodeKind.TYPE in found)
    }

    @Test
    fun colorsKeywordsStringsNumbersAndComments() {
        val found = kinds("const a = 'x' + 3; // end", "js")
        assertTrue("const" to CodeKind.KEYWORD in found)
        assertTrue("'x'" to CodeKind.STRING in found)
        assertTrue("3" to CodeKind.NUMBER in found)
        assertTrue("// end" to CodeKind.COMMENT in found)
    }

    @Test
    fun jsonKeysAreProperties() {
        val found = kinds("{\"name\": \"vox\", \"n\": 2, \"ok\": true}", "json")
        assertTrue("\"name\"" to CodeKind.PROPERTY in found)
        assertTrue("\"vox\"" to CodeKind.STRING in found)
        assertTrue("true" to CodeKind.KEYWORD in found)
    }

    @Test
    fun yamlKeysAndListItems() {
        val found = kinds("services:\n  - name: web # c\n    port: 80", "yaml")
        assertTrue("services" to CodeKind.PROPERTY in found)
        assertTrue("name" to CodeKind.PROPERTY in found)
        assertTrue("port" to CodeKind.PROPERTY in found)
        assertTrue("80" to CodeKind.NUMBER in found)
    }

    @Test
    fun diffLines() {
        val found = kinds("@@ -1 +1 @@\n-old\n+new\n same", "diff")
        assertEquals(
            listOf("@@ -1 +1 @@" to CodeKind.FUNCTION, "-old" to CodeKind.REMOVED, "+new" to CodeKind.ADDED),
            found,
        )
    }

    @Test
    fun htmlTagsAndAttributes() {
        val found = kinds("<a href=\"x\">t</a>", "html")
        assertTrue("a" to CodeKind.KEYWORD in found)
        assertTrue("href" to CodeKind.PROPERTY in found)
        assertTrue("\"x\"" to CodeKind.STRING in found)
    }

    @Test
    fun unknownLanguageAndHugeBlocksStayPlain() {
        assertTrue(CodeHighlighter.tokens("foo bar", "nope").isEmpty())
        assertTrue(CodeHighlighter.tokens("a".repeat(70_000), "js").isEmpty())
        assertEquals("foo", CodeHighlighter.annotated("foo", "").text)
    }

    @Test
    fun unterminatedStringAndCommentDoNotCrash() {
        assertTrue(kinds("x = \"abc", "python").isNotEmpty())
        assertTrue(kinds("/* open", "js").isNotEmpty())
        assertTrue(kinds("<!-- open", "html").isNotEmpty())
    }

    @Test
    fun colorsMoreLanguages() {
        assertTrue("function" to CodeKind.KEYWORD in kinds("function f() return 'a' end -- c", "lua"))
        assertTrue("\$x" to CodeKind.TYPE in kinds("Get-Item \$x # c", "powershell"))
        assertTrue("-- c" to CodeKind.COMMENT in kinds("main = putStrLn \"hi\" -- c", "haskell"))
        assertTrue("message" to CodeKind.KEYWORD in kinds("message A { string x = 1; }", "proto"))
        assertTrue("resource" to CodeKind.KEYWORD in kinds("resource \"a\" \"b\" {}", "terraform"))
        assertTrue(CodeHighlighter.tokens("SELECT 1", "terraform-x").isEmpty())
    }

    @Test
    fun noLanguageStaysPlain() {
        assertTrue(CodeHighlighter.tokens("x = 1", "code").isEmpty())
        assertTrue(CodeHighlighter.tokens("", "kotlin").isEmpty())
    }

    @Test
    fun aBlockJustUnderTheLimitIsColouredQuickly() {
        val code = "val answer = 42 // note\n".repeat(2_400) // about 57,600 characters
        val started = System.nanoTime()
        val tokens = CodeHighlighter.tokens(code, "kotlin")
        val millis = (System.nanoTime() - started) / 1_000_000
        assertTrue(tokens.isNotEmpty())
        assertTrue("took $millis ms", millis < 2_000)
    }
}
