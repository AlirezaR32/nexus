package io.nexus.cinema.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaybackReducerTest {
    private fun session(revision: Long, position: Double = 0.0, status: String = "playing") =
        SessionState(
            id = "s1", mediaId = 7, deviceId = "tv", status = status,
            positionSeconds = position, durationSeconds = 100.0,
            volume = 80, muted = false, subtitleIndex = -1, audioIndex = 0,
            revision = revision,
        )

    @Test
    fun `first state is accepted`() {
        val state = PlaybackReducer.reduce(null, session(1), "phone")
        assertEquals("s1", state!!.sessionId)
        assertEquals(7, state.mediaId)
        assertEquals("phone", state.originDeviceId)
    }

    @Test
    fun `older revision is ignored`() {
        val current = PlaybackReducer.reduce(null, session(5, position = 50.0), "phone")
        val stale = PlaybackReducer.reduce(current, session(4, position = 10.0), "phone")
        assertEquals(50.0, stale!!.positionSeconds, 0.001)
        assertEquals(5, stale.revision)
    }

    @Test
    fun `same revision is ignored`() {
        val current = PlaybackReducer.reduce(null, session(5), "phone")
        val same = PlaybackReducer.reduce(current, session(5, position = 90.0), "phone")
        assertEquals(0.0, same!!.positionSeconds, 0.001)
    }

    @Test
    fun `newer revision replaces state`() {
        val current = PlaybackReducer.reduce(null, session(1), "phone")
        val next = PlaybackReducer.reduce(current, session(2, position = 42.0), "tv")
        assertEquals(42.0, next!!.positionSeconds, 0.001)
        assertEquals("tv", next.originDeviceId)
    }

    @Test
    fun `origin detection distinguishes remote control`() {
        val state = PlaybackReducer.reduce(null, session(1), "phone")!!
        assertTrue(PlaybackReducer.fromAnotherDevice(state, "tv"))
        assertFalse(PlaybackReducer.fromAnotherDevice(state, "phone"))
        assertFalse(PlaybackReducer.fromAnotherDevice(state.copy(originDeviceId = null), "tv"))
    }

    @Test
    fun `status helpers`() {
        assertTrue(PlaybackReducer.isPlaying("playing"))
        assertFalse(PlaybackReducer.isPlaying("paused"))
        assertTrue(PlaybackReducer.isStopped("stopped"))
        assertTrue(PlaybackReducer.isStopped("ended"))
        assertFalse(PlaybackReducer.isStopped("paused"))
    }

    @Test
    fun `null current accepts any revision`() {
        assertNull(PlaybackReducer.reduce(null, session(0), null)!!.media)
    }
}
