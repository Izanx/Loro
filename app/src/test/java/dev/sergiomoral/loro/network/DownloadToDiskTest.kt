package dev.sergiomoral.loro.network

import java.io.File
import java.net.ServerSocket
import kotlin.concurrent.thread
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** ADR-10: a download goes to disk in pieces, is capped, and never leaves a half file where a good one is expected. */
class DownloadToDiskTest {
    private fun serve(body: ByteArray, cutAfter: Int = -1, status: String = "200 OK"): ServerSocket {
        val server = ServerSocket(0)
        thread(isDaemon = true) {
            runCatching {
                server.accept().use { socket ->
                    val input = socket.getInputStream().bufferedReader()
                    while (input.readLine().orEmpty().isNotEmpty()) { /* the request headers */ }
                    val out = socket.getOutputStream()
                    out.write("HTTP/1.1 $status\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray())
                    out.write(if (cutAfter >= 0) body.copyOf(cutAfter) else body)
                    out.flush()
                }
            }
        }
        return server
    }

    private fun tempDir(): File = File.createTempFile("download", "").let { it.delete(); it.mkdirs(); it }

    @Test fun theFileArrivesWholeAndNoPartialIsLeft() = runBlocking {
        val body = ByteArray(300_000) { (it % 251).toByte() }
        serve(body).use { server ->
            val dir = tempDir()
            val dest = File(dir, "a.bin")
            LoroApiClient().downloadFileToDisk("http://127.0.0.1:${server.localPort}", "t", "id", dest)
            assertArrayEquals(body, dest.readBytes())
            assertEquals(listOf("a.bin"), dir.list()!!.toList())
        }
    }

    @Test fun aCutConnectionLeavesNothing() = runBlocking {
        serve(ByteArray(100_000), cutAfter = 10_000).use { server ->
            val dir = tempDir()
            val dest = File(dir, "a.bin")
            val failed = runCatching { LoroApiClient().downloadFileToDisk("http://127.0.0.1:${server.localPort}", "t", "id", dest) }.isFailure
            assertTrue(failed)
            assertFalse(dest.exists())
            assertEquals(emptyList<String>(), dir.list()!!.toList())
        }
    }

    @Test fun aFileOverTheCapIsRefused() = runBlocking {
        serve(ByteArray(50_000)).use { server ->
            val dir = tempDir()
            val dest = File(dir, "a.bin")
            val failed = runCatching {
                LoroApiClient().downloadFileToDisk("http://127.0.0.1:${server.localPort}", "t", "id", dest, maxBytes = 10_000)
            }.isFailure
            assertTrue(failed)
            assertEquals(emptyList<String>(), dir.list()!!.toList())
        }
    }
}
