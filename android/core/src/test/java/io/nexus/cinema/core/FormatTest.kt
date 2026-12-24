package io.nexus.cinema.core

import org.junit.Assert.assertEquals
import org.junit.Test

class FormatTest {
    @Test
    fun `duration formats hours and minutes`() {
        assertEquals("—", Format.duration(null))
        assertEquals("—", Format.duration(0.0))
        assertEquals("45m", Format.duration(45 * 60.0))
        assertEquals("2h 10m", Format.duration(2 * 3600.0 + 10 * 60.0))
    }

    @Test
    fun `position always shows seconds`() {
        assertEquals("00:05", Format.position(5.0))
        assertEquals("1:02:03", Format.position(3723.0))
        assertEquals("00:00", Format.position(-4.0))
    }

    @Test
    fun `size picks a readable unit`() {
        assertEquals("—", Format.size(0))
        assertEquals("512 B", Format.size(512))
        assertEquals("1.5 MB", Format.size(1536 * 1024))
        assertEquals("2 GB", Format.size(2L * 1024 * 1024 * 1024))
    }

    @Test
    fun `rating is trimmed`() {
        assertEquals("—", Format.rating(null))
        assertEquals("8.5", Format.rating(8.46))
    }
}
