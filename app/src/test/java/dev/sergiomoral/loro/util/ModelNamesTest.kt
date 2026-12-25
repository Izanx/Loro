package dev.sergiomoral.loro.util

import dev.sergiomoral.loro.data.ModelItem
import org.junit.Assert.assertEquals
import org.junit.Test

class ModelNamesTest {
    private val list = listOf(ModelItem(id = "claude-opus-5-6@high", name = "Opus 5.6", alias = "opus@high"))

    /** Review 0.9.0, M-01: a list that came short blanked the model of a post when its form was opened. */
    @Test fun theSavedModelStaysWhenTheListDoesNotHaveIt() {
        assertEquals("claude-opus-5-6@high", ModelNames.kept(emptyList(), "claude-opus-5-6@high", sameEngine = true))
        assertEquals("claude-opus-5-6@high", ModelNames.kept(null, "claude-opus-5-6@high", sameEngine = true))
        assertEquals("claude-retired", ModelNames.kept(list, "claude-retired", sameEngine = true))
    }

    @Test fun anAliasBecomesTheExactModel() {
        assertEquals("claude-opus-5-6@high", ModelNames.kept(list, "opus@high", sameEngine = true))
    }

    @Test fun anotherEnginesModelIsNotKept() {
        assertEquals("", ModelNames.kept(list, "gpt-9", sameEngine = false))
        assertEquals("", ModelNames.kept(null, "gpt-9", sameEngine = false))
    }
}
