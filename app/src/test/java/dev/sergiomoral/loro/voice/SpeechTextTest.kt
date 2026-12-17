package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class SpeechTextTest {
    @Test
    fun fileMarkersAreNeverRead() {
        assertEquals("Te paso el APK.", speakableText("Te paso el APK.\n\n[[SEND_FILE:/Users/a/app-play-debug.apk]]"))
        assertEquals("", speakableText("[[SEND_FILE:/tmp/a_medias"))
    }

    @Test
    fun proposalBlocksAreNeverRead() {
        val answer = "Hecho.\n[[LORO:memory turn=abc scope=project category=entorno]]\nregla interna\n[[/LORO]]"
        assertEquals("Hecho.", speakableText(answer))
        assertFalse(speakableText("[[LORO:skill turn=a scope=project name=x]]\ndescription: y").contains("description"))
        assertEquals("", speakableText("[[/LORO]]"))
    }

    @Test
    fun linksAreReadByTheirName() {
        assertEquals(
            "Está en Models.kt (línea 3).",
            speakableText("Está en [Models.kt](file:///Users/a/b/c/Models.kt#L3) (línea 3)."),
        )
    }

    @Test
    fun codeLinksAndPathsAreSummarised() {
        assertEquals(
            "Mira: bloque de código kotlin de 2 líneas en pantalla.",
            speakableText("Mira:\n```kotlin\nval a = 1\nval b = 2\n```"),
        )
        assertEquals("Ve a enlace en pantalla y a ruta en pantalla", speakableText("Ve a https://x.y/z y a /Users/a/b/c"))
        assertEquals("título uno dos", speakableText("## título\n- uno\n- **dos**"))
    }

    @Test
    fun progressSaysTheActionAsASentence() {
        assertEquals("estoy leyendo", spokenAction("Leyendo"))
        assertEquals("estoy lanzando un subagente", spokenAction("Lanzando un subagente"))
        assertEquals("uso git seguro", spokenAction("Loro: Git seguro"))
        assertEquals("uso git seguro", spokenAction("Vox" + "Node: Git seguro")) // compat: label prefix before the rename
    }

    @Test
    fun emphasis_is_dropped_but_multiplications_globs_and_identifiers_are_read_as_written() {
        assertEquals("Usa el filtro y listo", speakableText("Usa el **filtro** y listo"))
        assertEquals("Esto es importante", speakableText("Esto es *importante*"))
        assertEquals("cuenta 2 * 3 vale 6", speakableText("cuenta 2 * 3 vale 6"))
        assertEquals("busca *.kt en el proyecto", speakableText("busca *.kt en el proyecto"))
        assertEquals("el valor snake_case de max_size", speakableText("el valor snake_case de max_size"))
        assertEquals("guarda privado aquí", speakableText("guarda _privado_ aquí"))
    }
}
