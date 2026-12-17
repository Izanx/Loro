package dev.sergiomoral.loro.ui

import dev.sergiomoral.loro.ui.components.PreviewAddress
import dev.sergiomoral.loro.ui.components.address
import dev.sergiomoral.loro.ui.components.title
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PreviewAddressTest {
    @Test
    fun aPortOrALocalhostAddressIsAPageOfTheMac() {
        assertEquals(PreviewAddress.Local(5173, ""), PreviewAddress.parse("5173"))
        assertEquals(PreviewAddress.Local(5173, "docs?a=1"), PreviewAddress.parse(":5173/docs?a=1"))
        assertEquals(PreviewAddress.Local(3000, "x"), PreviewAddress.parse("localhost:3000/x"))
        assertEquals(PreviewAddress.Local(8080, ""), PreviewAddress.parse("http://127.0.0.1:8080/"))
        assertEquals(PreviewAddress.Local(80, ""), PreviewAddress.parse("localhost"))
    }

    @Test
    fun anyOtherAddressIsOpenedByThePhone() {
        assertEquals(PreviewAddress.Web("https://loro.dev"), PreviewAddress.parse("loro.dev"))
        assertEquals(PreviewAddress.Web("http://192.168.1.20:8080/app"), PreviewAddress.parse("http://192.168.1.20:8080/app"))
    }

    @Test
    fun whatCannotBeOpenedIsRefused() {
        assertNull(PreviewAddress.parse(""))
        assertNull(PreviewAddress.parse("99999"))
        assertNull(PreviewAddress.parse("file:///etc/passwd"))
        assertNull(PreviewAddress.parse("javascript://alert(1)"))
    }

    @Test
    fun tabsShowTheWholeAddressAndAShortName() {
        val page = PreviewAddress.parse("5173/docs")!!
        assertEquals("localhost:5173/docs", page.address())
        assertEquals(":5173/docs", page.title())
        assertEquals("loro.dev", PreviewAddress.parse("https://loro.dev/precios")!!.title())
    }
}
