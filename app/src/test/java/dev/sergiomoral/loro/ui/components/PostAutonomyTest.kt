package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.PostHistory
import dev.sergiomoral.loro.data.PostMandate
import dev.sergiomoral.loro.data.PostReport
import dev.sergiomoral.loro.data.ScheduledTask
import dev.sergiomoral.loro.data.ScheduledTasks
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PostAutonomyTest {
    private val json = Json { ignoreUnknownKeys = true }
    private val draft = TaskDraft("cuida la doc", "/p", "agy", "m1", "", "auto", "daily", "09:00", 0, "", "1", false, false)

    @Test
    fun aPostIsReadWithItsAutonomyAndItsProposal() {
        val task = json.decodeFromString<ScheduledTasks>(
            """{"tasks":[{"id":"a","name":"Doc","model":"m1","mandate":{"write":"copy","apply_zones":["docs"],"apply_model":"m1"},
                "proposal":{"zone":"app/res","runs":5,"at":"2026-12-22T10:00","model":"m1"}}]}""",
        ).tasks.single()
        assertEquals(listOf("docs"), task.mandate?.applyZones)
        assertEquals("app/res", task.proposal?.zone)
        assertEquals("Aplica sus cambios solo en docs", autonomyText(task))
        assertTrue(autonomyText(task.copy(model = "m2")).startsWith("En pausa"))
        assertEquals("", autonomyText(ScheduledTask(id = "b", name = "R", mandate = PostMandate())))
    }

    @Test
    fun theFoldersAreSentOnlyWhenItMayChangeFiles() {
        assertEquals(listOf("docs", "app/res"), zonesOf(" docs/, app/res ,, docs"))
        val sent = taskFields(draft, PostDraft("Doc", PostMandate(write = "copy", applyZones = listOf("docs")), PostReport()))
        assertEquals(listOf("docs"), sent["mandate"]!!.jsonObject["apply_zones"]!!.jsonArray.map { it.jsonPrimitive.content })
        val reader = taskFields(draft, PostDraft("Doc", PostMandate(write = "none", applyZones = listOf("docs")), PostReport()))
        assertTrue(reader["mandate"]!!.jsonObject["apply_zones"]!!.jsonArray.isEmpty())
    }

    @Test
    fun theThreeHistoriesAreRead() {
        val history = json.decodeFromString<PostHistory>(
            """{"experience":[{"at":"2026-12-22T10:00","model":"","outcome":"discarded","files":2,"zones":["docs"],
                "verified":true,"summary":"x","reason":"no"}],"models":{"m1":{"runs":3,"applied":2,"discarded":1,"failed":0,
                "verified":2,"minutes":1.5}},"autonomy":[{"at":"2026-12-22T11:00","zones":["docs"],"model":"m1","by":"proposal",
                "added":["docs"],"removed":[]}],"proposal":null}""",
        )
        assertEquals("Lo descartaste · 2026-12-22 10:00 · Predeterminado · 2 archivos · docs · probado", runLine(history.experience.single()))
        assertEquals(3, history.models["m1"]?.runs)
        assertEquals("proposal", history.autonomy.single().by)
    }
}
