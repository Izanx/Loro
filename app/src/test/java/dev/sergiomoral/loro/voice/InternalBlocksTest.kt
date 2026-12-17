package dev.sergiomoral.loro.voice

import org.junit.Assert.assertEquals
import org.junit.Test

class InternalBlocksTest {
    @Test
    fun theNameBlockIsHiddenWhetherItIsClosedOrStillBeingWritten() {
        assertEquals("OK", withoutInternalBlocks("OK\n\n[[LORO:title turn=abc]]\nNombre\n[[/LORO]]"))
        assertEquals("OK", withoutInternalBlocks("OK\n\n[[LORO:title turn=abc]]\nNomb"))
        assertEquals("Antes\n\nDespués", withoutInternalBlocks("Antes\n\n[[LORO:title turn=abc]]\nN\n[[/LORO]]\nDespués").replace("\n\n\n", "\n\n"))
        assertEquals("sin bloques", withoutInternalBlocks("sin bloques"))
    }

    /** C-47: what the orchestrator's principal ends its answer with, as the web hides it (09-message-format.js). */
    @Test
    fun memoryAndSkillProposalsAreHiddenToo() {
        val answer = "Hecho: he revisado el informe.\n" +
            "[[LORO:title turn=abc]]\nRevisión\n[[/LORO]]\n" +
            "[[LORO:memory turn=abc scope=project category=entorno]]\nlos tests van con unittest\n[[/LORO]]\n" +
            "[[LORO:skill turn=abc scope=project name=probar]]\ndescription: cómo probar\n# Probar\n- paso\n[[/LORO]]\n"
        assertEquals("Hecho: he revisado el informe.", withoutInternalBlocks(answer))
        // Still being written: the open block is hidden as it arrives.
        assertEquals("Hecho.", withoutInternalBlocks("Hecho.\n[[LORO:memory turn=abc scope=general category=otro]]\nlos te"))
    }

    @Test
    fun aBlockQuotedInsideALineStaysVisible() {
        val prose = "Escribe [[LORO:memory …]] al final y ciérralo."
        assertEquals(prose, withoutInternalBlocks(prose))
    }

    /** C-72b: answers saved before the rename end with VOXNODE marks; they are hidden and not read aloud (compat). */
    @Test
    fun theOldMarksAreHiddenToo() {
        val saved = "Hecho.\n[[VOXNODE:title turn=abc]]\nNombre\n[[/VOXNODE]]" // compat
        assertEquals("Hecho.", withoutInternalBlocks(saved))
        assertEquals("Hecho.", speakableText(saved))
        assertEquals("", speakableText("[[/VOXNODE]]")) // compat
        assertEquals(6, proposalStart("Hecho.[[VOXNODE:memory]]")) // compat
        assertEquals(6, proposalStart("Hecho.[[LORO:memory]] [[VOXNODE:x]]")) // compat
        assertEquals(-1, proposalStart("Hecho."))
    }
}
