package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.data.InboxItem
import dev.sergiomoral.loro.data.LiveMessage
import dev.sergiomoral.loro.data.LiveTaskTeam
import dev.sergiomoral.loro.data.LiveTeamLimits
import dev.sergiomoral.loro.data.OrchestrationEvent
import dev.sergiomoral.loro.data.OrchestrationLiveView
import dev.sergiomoral.loro.data.OrchestrationMessageMeta
import dev.sergiomoral.loro.ui.i18n.AppLanguage
import kotlinx.serialization.json.Json
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** CAP-13: the team's messages, decisions and owner cards, as the server sends them and as the app words them. */
class TeamTalkTest {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private var next = 0
    private val lines = OrchestratorEventLines { next++ }

    @After
    fun reset() = AppLanguage.choose("es")

    @Test
    fun theLiveViewDecodesTheTeam() {
        val view = json.decodeFromString(OrchestrationLiveView.serializer(), """
            {"orchestration_id": "o1", "tasks": [{"id": "d1", "executor_id": "codex-1",
              "team": {"questions": 2, "writes": 1, "notes": 0, "pending_review": 1,
                       "decisions": [{"id": "daaaaaaaaaa", "task_id": "d1", "executor_id": "codex-1", "question": "Drop it?",
                                      "chosen": "Keep it", "files": ["a.py:3"], "status": "pending_review", "note": "",
                                      "closed_at": null, "at": null}]}}],
             "messages": [{"kind": "owner_card", "from": "principal", "to": "owner", "to_owner": true,
                           "options": ["Yes", "No"], "question_id": "qbbbbbbbbbb", "text": "Ship?", "at": null},
                          {"kind": "team_notice", "from": "loro", "to": "codex-1", "detail": "board_closed", "text": ""}],
             "team": {"pending_review": 1, "open_questions": 0, "decisions": [],
                      "owner_questions": [{"id": "qbbbbbbbbbb", "task_id": "d1", "executor_id": "codex-1", "question": "Ship?",
                                           "options": ["Yes", "No"], "at": null, "stopped": true}],
                      "rounds": [{"round": 1, "messages": 3, "closed": false}],
                      "limits": {"questions": 5, "writes": 5, "notes": 5, "round_messages": 20}}}
        """.trimIndent())
        val team = view.tasks.single().team!!
        assertEquals(2, team.questions)
        assertTrue(team.decisions.single().pending)
        assertEquals("Ship?", view.team.ownerQuestions.single().question)
        assertTrue(view.team.ownerQuestions.single().stopped)
        val card = view.messages.first()
        assertTrue(card.toOwner)
        assertEquals(listOf("Yes", "No"), card.options)
    }

    @Test
    fun teamLinesAreWordedAndAgentsTextsKept() {
        AppLanguage.choose("en")
        assertEquals("The team board closed for this round", liveMessageText(LiveMessage(kind = "team_notice", detail = "board_closed")))
        assertEquals("Drop it? → (not stated)\na.py:3",
            liveMessageText(LiveMessage(kind = "decision", text = "", question = "Drop it?", files = listOf("a.py:3"))))
        // The server already ends a clipped text with «…»: no second one (C-67).
        assertEquals("<b>raw</b>…", liveMessageText(LiveMessage(kind = "board_note", text = "<b>raw</b>…", truncated = true)))
        assertEquals(listOf("Card for you", "Heard while working"),
            liveMessageTags(LiveMessage(kind = "team_answer", toOwner = true, delivered = "injected")))
        assertEquals("Pending review", liveDecisionState("pending_review").words)
        assertTrue(liveDecisionState("closed").finished)
        assertEquals("Questions: 2/5 · Messages from the principal: 1/5 · Board notes: 0/5",
            liveTeamCounts(LiveTaskTeam(questions = 2, writes = 1), LiveTeamLimits()))
    }

    @Test
    fun theChatShowsOneShortLinePerTeamMessage() {
        AppLanguage.choose("en")
        val asked = lines.team(TeamLineFacts("question", "codex-1", "Change the API?\nDetails…", options = listOf("Yes", "No"),
            delegationId = "d1"))
        assertEquals("codex-1 asks the principal · Change the API?", asked.title)
        assertEquals("Change the API?\nDetails…\n\nYes / No", asked.rawDetail)
        assertEquals("d1", asked.delegationId)
        assertEquals(EVENT_KIND, asked.kind)
        assertEquals("You answered codex-1 · Yes", lines.team(TeamLineFacts("answer", "codex-1", "Yes", by = "owner")).title)
        assertEquals("The principal answers codex-1 · Keep it", lines.team(TeamLineFacts("answer", "codex-1", "Keep it")).title)
        val card = lines.team(TeamLineFacts("owner_question", "codex-1", "Ship?"))
        assertEquals("Question for you · Ship?", card.title)
        assertEquals("warning", card.tone)
        val decided = lines.team(TeamLineFacts("decision", "codex-1", "", question = "Drop it?", files = listOf("a.py:3")))
        assertEquals("codex-1 decided without an answer", decided.title)
        assertEquals("Drop it? → (not stated)\na.py:3", decided.rawDetail)
        assertEquals("The team board closed for this round", lines.team(TeamLineFacts("board_closed", "", "")).title)
    }

    @Test
    fun theSavedRowAndTheLiveEventCarryTheSameFields() {
        val meta = json.decodeFromString(OrchestrationMessageMeta.serializer(),
            """{"kind": "answer", "by": "owner", "options": ["a"], "question": "q?", "executor_id": "codex-1", "delegation_id": "d1",
                "id": "eaaaaaaaaaa", "round": 1, "delivered": "inbox"}""")
        assertEquals(listOf("answer", "owner", "q?"), listOf(meta.kind, meta.by, meta.question))
        val event = json.decodeFromString(OrchestrationEvent.serializer(),
            """{"type": "team_message", "kind": "note", "text": "hi", "executor_id": "codex-1", "files": [], "to_owner": false}""")
        assertEquals("note", event.kind)
        val item = json.decodeFromString(InboxItem.serializer(),
            """{"kind": "team_question", "title": "t", "question_id": "qaaaaaaaaaa", "question": "Ship?", "options": ["Yes"]}""")
        assertEquals("qaaaaaaaaaa", item.questionId)
        assertEquals(listOf("Yes"), item.options)
        assertFalse(item.options.isEmpty())
    }
}
