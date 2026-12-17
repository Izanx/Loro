package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Test

/** ADU-09: the path a file:// link in a message opens. */
class FileLinkTest {
    @Test fun schemeAndFragmentGo() {
        assertEquals("/a/b.kt", filePathOfLink("file:///a/b.kt#L10"))
        assertEquals("/a/b.kt", filePathOfLink("FILE:///a/b.kt"))
    }

    @Test fun escapesAreDecoded() {
        assertEquals("/a/mi archivo.kt", filePathOfLink("file:///a/mi%20archivo.kt"))
        assertEquals("/a/canción.txt", filePathOfLink("file:///a/canci%C3%B3n.txt"))
    }

    @Test fun aLiteralPercentOrPlusSurvives() {
        assertEquals("/a/100%.txt", filePathOfLink("file:///a/100%.txt"))
        assertEquals("/a/c++.cpp", filePathOfLink("file:///a/c++.cpp"))
    }
}
