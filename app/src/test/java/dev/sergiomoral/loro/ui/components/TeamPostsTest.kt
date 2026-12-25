package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.PostMandate
import dev.sergiomoral.loro.data.PostReport
import dev.sergiomoral.loro.data.ScheduledTasks
import dev.sergiomoral.loro.data.TeamTemplates
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.boolean
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TeamPostsTest {
    private val draft = TaskDraft("revisa", "/p", "claude", "", "", "auto", "daily", "09:00", 0, "", "1", false, false)

    @Test
    fun aPostIsReadWithItsMandateAndAPlainTaskIsNot() {
        val json = Json { ignoreUnknownKeys = true }
        val tasks = json.decodeFromString<ScheduledTasks>(
            """{"tasks":[{"id":"a","name":"Guardián","mandate":{"write":"copy","max_runs_hour":1,"max_runs_day":4,"max_minutes":30,"max_files":9},"report":{"notify":false,"voice":true}},
                {"id":"b","name":"","mandate":null,"report":null,"future_field":1}]}""",
        ).tasks
        assertTrue(tasks[0].isPost)
        assertEquals(PostMandate("copy", 1, 4, 30, 9), tasks[0].mandate)
        assertEquals(PostReport(notify = false, voice = true), tasks[0].report)
        assertFalse(tasks[1].isPost)
        assertNull(tasks[1].mandate)
    }

    @Test
    fun aPostSendsItsMandateAndAPlainTaskSendsAnEmptyName() {
        val post = taskFields(draft, PostDraft(" Secretario ", PostMandate(maxMinutes = 45), PostReport()))
        assertEquals("Secretario", post["name"]!!.jsonPrimitive.content)
        assertEquals(45, post["mandate"]!!.jsonObject["max_minutes"]!!.jsonPrimitive.int)
        assertEquals("none", post["mandate"]!!.jsonObject["write"]!!.jsonPrimitive.content)
        val plain = taskFields(draft, null)
        assertEquals("", plain["name"]!!.jsonPrimitive.content)
        assertFalse(plain.containsKey("mandate"))
    }

    @Test
    fun theSecretaryIsReadWithItsLastReportAndSendsItsTemplate() {
        val json = Json { ignoreUnknownKeys = true }
        val task = json.decodeFromString<ScheduledTasks>(
            """{"tasks":[{"id":"s","name":"Secretario","template":"secretary","last_report":{"at":"2026-12-21T08:30","text":"Nada nuevo."}}]}""",
        ).tasks.single()
        assertTrue(task.isSecretary)
        assertEquals("Nada nuevo.", task.lastReport?.text)
        val preset = secretaryPreset("claude")
        assertTrue(preset.isSecretary)
        assertEquals("none", preset.mandate?.write)
        val sent = taskFields(draft, PostDraft("Secretario", preset.mandate!!, preset.report!!, preset.template))
        assertEquals("secretary", sent["template"]!!.jsonPrimitive.content)
    }

    @Test
    fun aPostWokenByEventsIsReadAndSendsThem() {
        val json = Json { ignoreUnknownKeys = true }
        val tasks = json.decodeFromString<ScheduledTasks>(
            """{"tasks":[{"id":"e","name":"Revisor","kind":"event","next_run":"","events":["commit","check_failed"]},
                {"id":"p","name":"","kind":"daily"}]}""",
        ).tasks
        assertEquals(listOf("commit", "check_failed"), tasks[0].events)
        assertTrue(eventsText(tasks[0]).isNotEmpty())
        assertTrue(tasks[1].events.isEmpty())
        assertEquals("", eventsText(tasks[1]))
        val sent = taskFields(draft.copy(kind = "event"), PostDraft("Revisor", PostMandate(), PostReport(), events = listOf("commit")))
        assertEquals(listOf("commit"), sent["events"]!!.jsonArray.map { it.jsonPrimitive.content })
        assertEquals("event", sent["kind"]!!.jsonPrimitive.content)
        assertFalse(taskFields(draft, null).containsKey("events"))
    }

    @Test
    fun aTemplateIsReadWithItsDescriptionAndIsCreatedPaused() {
        val json = Json { ignoreUnknownKeys = true }
        val template = json.decodeFromString<TeamTemplates>(
            """{"templates":[{"id":"quality","template":"quality","name":"Guardián de calidad","description":"Tras cada commit…",
                "prompt":"Mira el último commit","kind":"event","events":["commit","check_failed"],"enabled":false,
                "mandate":{"write":"none","max_runs_hour":2,"max_runs_day":6,"max_minutes":15,"max_files":1}}]}""",
        ).templates.single()
        assertEquals("Tras cada commit…", template.description)
        assertFalse(template.enabled)
        assertEquals(listOf("commit", "check_failed"), template.events)
        val sent = taskFields(draft.copy(kind = "event", paused = true),
            PostDraft(template.name, template.mandate!!, PostReport(), template.template, template.events))
        assertFalse(sent["enabled"]!!.jsonPrimitive.boolean)
        assertEquals("quality", sent["template"]!!.jsonPrimitive.content)
        assertFalse(taskFields(draft, null).containsKey("enabled"))
    }
}
