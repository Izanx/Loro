package dev.sergiomoral.loro.util

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ThumbnailCacheTest {
    @Test fun theLeastRecentlyUsedGoesFirst() {
        val cache = ThumbnailCache<String>(limit = 2)
        cache.put("a", "1")
        cache.put("b", "2")
        cache.get("a")  // a is fresh again
        cache.put("c", "3")
        assertEquals("1", cache.get("a"))
        assertNull(cache.get("b"))
        assertEquals(2, cache.size())
    }

    @Test fun bigImagesAreSampledDownAndSmallOnesAreNot() {
        assertEquals(1, sampleSizeFor(300, 200))
        assertEquals(1, sampleSizeFor(800, 600))
        assertEquals(4, sampleSizeFor(4000, 3000))
        assertEquals(16, sampleSizeFor(9000, 6000))
    }
}
