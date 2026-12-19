package dev.sergiomoral.loro.ui.components

import dev.sergiomoral.loro.data.ProjectItem
import org.junit.Assert.assertEquals
import org.junit.Test

class ProjectOfFolderTest {
    private val projects = listOf(
        ProjectItem(label = "Loro", path = "/Users/me/Loro"),
        ProjectItem(label = "Server", path = "/Users/me/Loro/server"),
        ProjectItem(label = "Other", path = "/Users/me/Other"),
    )

    @Test
    fun aChatInASubfolderBelongsToTheProjectThatHoldsIt() {
        assertEquals("/Users/me/Loro", projectPathOf("/Users/me/Loro/app/src", projects))
    }

    @Test
    fun theMostSpecificProjectWins() {
        assertEquals("/Users/me/Loro/server", projectPathOf("/Users/me/Loro/server/loro_api/web", projects))
    }

    @Test
    fun theProjectFolderItselfAndAnUnknownFolderKeepTheirOwnPath() {
        assertEquals("/Users/me/Loro", projectPathOf("/Users/me/Loro", projects))
        assertEquals("/tmp/scratch", projectPathOf("/tmp/scratch", projects))
    }

    @Test
    fun aSiblingWhoseNameStartsTheSameIsNotInsideIt() {
        assertEquals("/Users/me/LoroOld/x", projectPathOf("/Users/me/LoroOld/x", projects))
    }
}
