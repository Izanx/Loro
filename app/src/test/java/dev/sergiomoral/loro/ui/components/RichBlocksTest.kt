package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RichBlocksTest {
    private fun chart(json: String) = (parseRichBlock("loro-chart", json) as? RichBlock.Chart)?.spec
    private fun actions(json: String) = (parseRichBlock("LORO-ACTIONS", json) as? RichBlock.Actions)?.actions

    @Test fun otherLanguagesAreNotOurs() {
        assertNull(parseRichBlock("kotlin", "{}"))
        assertNull(parseRichBlock("mermaid", "graph TD"))
        assertTrue(isRichBlockLanguage("Loro-Chart"))
    }

    @Test fun validBarChart() {
        val spec = chart("""{"type":"bar","title":"Sales","labels":["a",2],"series":[{"name":"S","values":[1,2.5]}]}""")
        assertNotNull(spec)
        assertEquals(ChartKind.Bar, spec!!.kind)
        assertEquals(listOf("a", "2"), spec.labels)
        assertEquals(listOf(1.0, 2.5), spec.series[0].values)
    }

    @Test fun chartTypeIsCaseSensitiveAndClosed() {
        assertNull(chart("""{"type":"radar","labels":["a"],"series":[{"values":[1]}]}"""))
        assertNull(chart("""{"type":"Bar","labels":["a"],"series":[{"values":[1]}]}"""))
    }

    @Test fun chartLimits() {
        val l13 = (1..13).joinToString(",") { "\"l$it\"" }
        assertNull(chart("""{"type":"line","labels":[$l13],"series":[{"values":[${(1..13).joinToString(",")}]}]}"""))
        assertNull(chart("""{"type":"line","labels":[],"series":[{"values":[]}]}"""))
        val five = (1..5).joinToString(",") { """{"values":[1]}""" }
        assertNull(chart("""{"type":"line","labels":["a"],"series":[$five]}"""))
        val four = (1..4).joinToString(",") { """{"values":[1]}""" }
        assertNotNull(chart("""{"type":"line","labels":["a"],"series":[$four]}"""))
    }

    @Test fun chartValuesMustMatchAndBeFiniteNumbers() {
        assertNull(chart("""{"type":"bar","labels":["a","b"],"series":[{"values":[1]}]}"""))
        assertNull(chart("""{"type":"bar","labels":["a"],"series":[{"values":["1"]}]}"""))
        assertNull(chart("""{"type":"bar","labels":["a"],"series":[{"values":[null]}]}"""))
        assertNull(chart("""{"type":"bar","labels":["a"],"series":[{"values":[1e999]}]}"""))
        assertNull(chart("""{"type":"bar","labels":[true],"series":[{"values":[1]}]}"""))
    }

    @Test fun pieRules() {
        assertNull(chart("""{"type":"pie","labels":["a","b"],"series":[{"values":[1,-1]}]}"""))
        assertNull(chart("""{"type":"pie","labels":["a","b"],"series":[{"values":[0,0]}]}"""))
        val spec = chart("""{"type":"pie","labels":["a","b"],"series":[{"values":[1,3]},{"values":[5,5]}]}""")
        assertEquals(1, spec!!.series.size)
    }

    @Test fun textsAreClipped() {
        val long = "x".repeat(100)
        val spec = chart("""{"type":"bar","title":"$long","labels":["$long"],"series":[{"name":"$long","values":[1]}]}""")!!
        assertEquals(60, spec.title.length)
        assertTrue(spec.title.endsWith("…"))
        assertEquals(60, spec.labels[0].length)
        assertEquals(60, spec.series[0].name.length)
    }

    @Test fun invalidJsonIsInvalidBlock() {
        assertTrue(parseRichBlock("loro-chart", "{not json") is RichBlock.Invalid)
        assertTrue(parseRichBlock("loro-chart", "[1,2]") is RichBlock.Invalid)
        assertTrue(parseRichBlock("loro-actions", "") is RichBlock.Invalid)
    }

    @Test fun commandsOnlyFromTheList() {
        val list = actions(
            """{"actions":[
            {"label":"a","do":"command","value":"/estado"},
            {"label":"b","do":"command","value":"/tests"},
            {"label":"c","do":"command","value":"/lint"},
            {"label":"d","do":"command","value":"/run"},
            {"label":"e","do":"command","value":"/diffs"},
            {"label":"f","do":"command","value":"/tests -v"},
            {"label":"g","do":"command","value":"/ESTADO"},
            {"label":"h","do":"command","value":"rm -rf /"}]}"""
        )!!
        assertEquals(listOf("/estado", "/tests", "/lint", "/run", "/diffs"), list.map { it.value })
    }

    @Test fun pathsAreRelativeAndSafe() {
        assertEquals("src/a.kt", safeRelativePath(" src/a.kt "))
        listOf("/etc/passwd", "~/x", "../x", "a/../b", "a\\b", "C:/x", "file:x", "http://x", "a\u0007b", "", "x".repeat(301))
            .forEach { assertNull(it, safeRelativePath(it)) }
        assertNotNull(safeRelativePath("x".repeat(300)))
        assertEquals("a..b/c", safeRelativePath("a..b/c"))
    }

    @Test fun openFileAndPromptLimits() {
        val p = "p".repeat(2001)
        val list = actions(
            """{"actions":[
            {"label":"ok","do":"open_file","value":"README.md"},
            {"label":"bad","do":"open_file","value":"../x"},
            {"label":"long","do":"prompt","value":"$p"},
            {"label":"fine","do":"prompt","value":"Explain this"},
            {"label":"","do":"prompt","value":"x"},
            {"label":"u","do":"unknown","value":"x"}]}"""
        )!!
        assertEquals(listOf("ok", "fine"), list.map { it.label })
        assertEquals(RichActionKind.Prompt, list[1].kind)
    }

    @Test fun atMostSixButtonsAndLabelsAreClipped() {
        val items = (1..9).joinToString(",") { """{"label":"${"L".repeat(50)}","do":"prompt","value":"v$it"}""" }
        val list = actions("""{"actions":[$items]}""")!!
        assertEquals(6, list.size)
        assertEquals(40, list[0].label.length)
    }

    @Test fun noValidActionMeansCode() {
        assertTrue(parseRichBlock("loro-actions", """{"actions":[{"label":"x","do":"command","value":"/foo"}]}""") is RichBlock.Invalid)
        assertTrue(parseRichBlock("loro-actions", """{"actions":[]}""") is RichBlock.Invalid)
    }

    @Test fun numberFormat() {
        assertEquals("1200", formatChartNumber(1200.0))
        assertEquals("0.1235", formatChartNumber(0.12345678))
        assertEquals("-2.5", formatChartNumber(-2.5))
    }
}
