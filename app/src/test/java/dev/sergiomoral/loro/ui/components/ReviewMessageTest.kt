package dev.sergiomoral.loro.ui.components

import org.junit.Assert.assertEquals
import org.junit.Test

class ReviewMessageTest {

    @Test
    fun each_comment_names_its_file_and_line() {
        val message = reviewMessage(
            listOf(ReviewComment("app/A.kt", 12, "usa otro nombre", "  val x = 1 "), ReviewComment("b.md", 3, "falta un ejemplo", "")),
        )
        assertEquals(
            "Revisión de los cambios. Atiende estos comentarios:\n- app/A.kt:12 (val x = 1): usa otro nombre\n- b.md:3: falta un ejemplo",
            message,
        )
    }
}
