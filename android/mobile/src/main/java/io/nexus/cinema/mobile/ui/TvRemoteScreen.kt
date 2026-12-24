package io.nexus.cinema.mobile.ui

import io.nexus.cinema.core.absolutePoster
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.CommandRequest
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.PlaybackReducer
import io.nexus.cinema.core.PlayerState
import io.nexus.cinema.core.SessionState
import io.nexus.cinema.core.WsEvent
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun TvRemoteScreen(
    runtime: CinemaRuntime,
    deviceId: String,
    onBack: () -> Unit,
    onChooseTitle: () -> Unit,
) {
    var state by remember { mutableStateOf<PlayerState?>(null) }
    var media by remember { mutableStateOf<MediaItem?>(null) }
    var tvName by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var volume by remember { mutableStateOf(1f) }
    var showSubtitles by remember { mutableStateOf(false) }
    var showAudio by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun applySession(session: SessionState) {
        if (session.deviceId != deviceId) return
        val next = PlaybackReducer.reduce(state, session, null)
        if (next !== state) {
            state = next
            // Slider expects 0..1; the session volume is 0..100.
            volume = (next?.volume ?: 100) / 100f
        }
    }

    LaunchedEffect(deviceId) {
        runtime.startRealtime()
        runCatching { runtime.api.devices() }.onSuccess { list ->
            tvName = list.devices.firstOrNull { it.id == deviceId }?.name ?: ""
        }
        while (true) {
            runCatching { runtime.api.sessions() }.onSuccess { response ->
                response.sessions.firstOrNull { it.deviceId == deviceId && it.status != "stopped" }
                    ?.let { applySession(it) }
            }
            delay(5000)
        }
    }

    LaunchedEffect(deviceId) {
        runtime.ws.events.collect { event ->
            when (event) {
                is WsEvent.Playback -> applySession(event.session)
                is WsEvent.DeviceChanged -> {
                    if (event.deviceId == deviceId && event.status == "revoked") {
                        error = "This TV was revoked"
                    }
                }
                else -> Unit
            }
        }
    }

    LaunchedEffect(state?.mediaId) {
        val id = state?.mediaId ?: return@LaunchedEffect
        runCatching { runtime.api.media(id) }.onSuccess { media = it }
    }

    fun command(name: String, position: Double? = null, vol: Int? = null,
                subtitleIndex: Int? = null, audioIndex: Int? = null) {
        val id = state?.sessionId ?: return
        busy = true
        scope.launch {
            try {
                val updated = runtime.api.command(
                    id,
                    CommandRequest(
                        command = name,
                        positionSeconds = position,
                        volume = vol,
                        subtitleIndex = subtitleIndex,
                        audioIndex = audioIndex,
                    )
                )
                applySession(updated)
                error = null
            } catch (e: Exception) {
                error = e.message
            } finally {
                busy = false
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("TV remote", color = NexusText, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                Text(tvName.ifBlank { "Television" }, color = NexusMuted, fontSize = 11.sp)
            }
            TextButton(onClick = onBack) { Text("Devices", color = NexusMuted) }
        }

        val current = state
        if (current == null || current.status == "stopped") {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(24.dp),
                contentAlignment = Alignment.Center,
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("Nothing is playing", color = NexusText, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                    Text(
                        if (current?.status == "stopped") "The last session ended." else "Choose a title to start watching on this TV.",
                        color = NexusMuted,
                        fontSize = 12.sp,
                        modifier = Modifier.padding(vertical = 8.dp),
                    )
                    NexusButton("Choose a title", onClick = onChooseTitle)
                }
            }
        } else {
            Row(modifier = Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                AsyncImage(
                    model = media?.absolutePoster(runtime.baseUrl),
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .size(width = 78.dp, height = 112.dp)
                        .padding(end = 0.dp),
                )
                Spacer(Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        current.media?.title ?: media?.displayTitle ?: "Now playing",
                        color = NexusText,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        "${current.status} · ${Format.position(current.positionSeconds)} / ${Format.position(current.durationSeconds)}",
                        color = if (current.status == "playing") NexusAccent else NexusMuted,
                        fontSize = 12.sp,
                        modifier = Modifier.padding(top = 4.dp),
                    )
                    Text(
                        "Volume ${current.volume}%" + if (current.muted) " · muted" else "",
                        color = NexusMuted,
                        fontSize = 11.sp,
                    )
                }
            }

            Spacer(Modifier.height(18.dp))
            Row(
                modifier = Modifier.padding(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                RemoteButton("⏮ −10s") { command("SEEK", position = (current.positionSeconds - 10).coerceAtLeast(0.0)) }
                RemoteButton(if (current.status == "playing") "Pause" else "Play") {
                    command(if (current.status == "playing") "PAUSE" else "PLAY", position = current.positionSeconds)
                }
                RemoteButton("Stop") { command("STOP", position = current.positionSeconds) }
                RemoteButton("+10s ⏭") { command("SEEK", position = current.positionSeconds + 10) }
            }

            Spacer(Modifier.height(14.dp))
            Text("Volume", color = NexusMuted, fontSize = 11.sp, modifier = Modifier.padding(horizontal = 16.dp))
            Slider(
                value = volume.coerceIn(0f, 1f),
                onValueChange = { volume = it.coerceIn(0f, 1f) },
                onValueChangeFinished = { command("SET_VOLUME", vol = (volume * 100).toInt()) },
                modifier = Modifier.padding(horizontal = 16.dp),
            )

            Row(
                modifier = Modifier.padding(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                RemoteButton("Subtitles") { showSubtitles = true }
                RemoteButton("Audio") { showAudio = true }
            }

            if (error != null) {
                Text(
                    error ?: "",
                    color = androidx.compose.material3.MaterialTheme.colorScheme.error,
                    fontSize = 12.sp,
                    modifier = Modifier.padding(16.dp),
                )
            }
        }

        Spacer(Modifier.height(24.dp))
        Text(
            "The TV streams the file directly from NEXUS. This phone only sends commands and shows the state the TV reports.",
            color = NexusMuted,
            fontSize = 11.sp,
            lineHeight = 16.sp,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
    }

    if (showSubtitles) {
        AlertDialog(
            onDismissRequest = { showSubtitles = false },
            confirmButton = {
                TextButton(onClick = { showSubtitles = false }) { Text("Close", color = NexusMuted) }
            },
            title = { Text("Subtitles", color = NexusText) },
            text = {
                Column {
                    TextButton(onClick = { command("SET_SUBTITLE", subtitleIndex = -1); showSubtitles = false }) {
                        Text("Off", color = NexusText)
                    }
                    media?.subtitles?.forEachIndexed { index, track ->
                        TextButton(onClick = { command("SET_SUBTITLE", subtitleIndex = index); showSubtitles = false }) {
                            Text("${track.language ?: "und"} · ${track.codec}", color = NexusText)
                        }
                    }
                }
            },
        )
    }

    if (showAudio) {
        AlertDialog(
            onDismissRequest = { showAudio = false },
            confirmButton = {
                TextButton(onClick = { showAudio = false }) { Text("Close", color = NexusMuted) }
            },
            title = { Text("Audio track", color = NexusText) },
            text = {
                Column {
                    media?.audioTracks?.forEachIndexed { index, track ->
                        TextButton(onClick = { command("SET_AUDIO_TRACK", audioIndex = index); showAudio = false }) {
                            Text("#${index + 1} ${track.language ?: "und"} · ${track.codec}", color = NexusText)
                        }
                    }
                }
            },
        )
    }
}

@Composable
private fun RemoteButton(text: String, onClick: () -> Unit) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(10.dp),
        color = NexusSurfaceHigh,
        border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFF243040)),
    ) {
        Text(
            text,
            color = NexusText,
            fontSize = 12.sp,
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
        )
    }
}
