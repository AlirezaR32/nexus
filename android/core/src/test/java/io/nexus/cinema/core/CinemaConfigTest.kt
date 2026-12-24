package io.nexus.cinema.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CinemaConfigTest {
    @Test
    fun `normalises trailing slash`() {
        val config = CinemaConfig("http://192.168.1.200:8787/")
        assertEquals("http://192.168.1.200:8787", config.httpBase)
        assertEquals(
            "ws://192.168.1.200:8787/api/cinema/v1/ws",
            config.wsUrl,
        )
    }

    @Test
    fun `https becomes wss`() {
        val config = CinemaConfig("https://cinema.lan")
        assertEquals("wss://cinema.lan/api/cinema/v1/ws", config.wsUrl)
    }

    @Test
    fun `adds http scheme when missing`() {
        assertEquals("http://10.0.0.5:8787", CinemaConfig("10.0.0.5:8787").httpBase)
    }

    @Test
    fun `media endpoints are derived from base`() {
        val config = CinemaConfig("http://nas:8787")
        assertEquals("http://nas:8787/api/cinema/v1/media/9/stream", config.mediaStream(9))
        assertEquals("http://nas:8787/api/cinema/v1/media/9/poster", config.mediaPoster(9))
        assertEquals(
            "http://nas:8787/api/cinema/v1/media/9/subtitles/2",
            config.subtitle(9, 2),
        )
        assertEquals("http://nas:8787/api/cinema/v1/health", config.healthUrl)
    }

    @Test
    fun `valid rejects empty and garbage`() {
        assertFalse(CinemaConfig.valid(""))
        assertFalse(CinemaConfig.valid("nas"))
        assertTrue(CinemaConfig.valid("http://nas:8787"))
    }

    @Test
    fun `relative media urls are absolutized`() {
        val item = MediaItem(id = 1, title = "Movie", posterUrl = "/api/cinema/v1/media/1/poster")
        assertEquals(
            "http://nas:8787/api/cinema/v1/media/1/poster",
            item.absolutePoster("http://nas:8787/"),
        )
    }
}
