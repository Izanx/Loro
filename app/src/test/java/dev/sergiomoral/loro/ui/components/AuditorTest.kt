package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.CrossReviewStart
import dev.sergiomoral.loro.data.PostHistory
import dev.sergiomoral.loro.data.PostMandate
import dev.sergiomoral.loro.data.PostReport
import dev.sergiomoral.loro.data.crossReviewBanner
import dev.sergiomoral.loro.data.parseCrossReviewStart
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Block 14: the auditor of another maker, on a post and in «Ask another engine to try to break it». */
class AuditorTest {
    private val json = Json { ignoreUnknownKeys = true }
    private val draft = TaskDraft("cuida la doc", "/p", "agy", "", "", "auto", "daily", "09:00", 0, "", "1", false, false)

    @Test
    fun theAuditorIsSentOnlyForAPostThatMayChangeFiles() {
        val copy = taskFields(draft, PostDraft("Guardián", PostMandate(write = "copy", audit = true), PostReport()))
        assertEquals("true", copy["mandate"]!!.jsonObject["audit"]!!.jsonPrimitive.content)
        val reads = taskFields(draft, PostDraft("Guardián", PostMandate(write = "none", audit = true), PostReport()))
        assertEquals("false", reads["mandate"]!!.jsonObject["audit"]!!.jsonPrimitive.content)
    }

    @Test
    fun theCardSaysItIsAudited() {
        assertTrue(mandateText(PostMandate(write = "copy", audit = true))
            .endsWith("Auditado por otro fabricante"))
        assertFalse(mandateText(PostMandate(write = "copy"))
            .contains("Auditado"))
    }

    @Test
    fun eachRunSaysWhatTheAuditorFound() {
        val history = json.decodeFromString<PostHistory>(
            """{"experience":[
                {"outcome":"waiting","audit":{"state":"unresolved","engine":"codex","maker":"OpenAI","same_maker":false}},
                {"outcome":"applied_alone","audit":{"state":"passed","engine":"agy","maker":"Google","same_maker":true}},
                {"outcome":"waiting","audit":{"state":"not_reviewed","engine":"","maker":""}},
                {"outcome":"reported"}]}""",
        )
        val lines = history.experience.map { auditLine(it) }
        assertEquals("Auditoría: encontró problemas (OpenAI)", lines[0])
        assertEquals("Auditoría: sin problemas (Google, mismo fabricante)", lines[1])
        assertEquals("Auditoría: no se pudo revisar", lines[2])
        assertEquals("", lines[3])
    }

    @Test
    fun theCrossReviewAnswerOfANewAndAnOldServer() {
        assertEquals(CrossReviewStart("OpenAI", false), parseCrossReviewStart("""{"maker":"OpenAI","same_maker":false,"same_engine":false}"""))
        assertEquals(CrossReviewStart("", true), parseCrossReviewStart("""{"started":true,"same_engine":true}"""))
        assertEquals(CrossReviewStart(), parseCrossReviewStart("not json"))
        assertEquals("OpenAI", crossReviewBanner(CrossReviewStart("OpenAI", false)).second)
        assertTrue(crossReviewBanner(CrossReviewStart("Anthropic", true)).first.startsWith("Only one maker"))
        assertTrue(crossReviewBanner(CrossReviewStart()).first.startsWith("Another engine"))
    }
}
