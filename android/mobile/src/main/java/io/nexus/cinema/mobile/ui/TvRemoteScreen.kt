package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.CommandRequest
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusCard
import io.nexus.cinema.core.NexusDanger
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.PlaybackReducer
import io.nexus.cinema.core.PlayerState
import io.nexus.cinema.core.SessionState
import io.nexus.cinema.core.WsEvent
import io.nexus.cinema.core.WsStatus
import io.nexus.cinema.core.absolutePoster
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
    var tvOnline by remember { mutableStateOf<Boolean?>(null) }
    var tvPlaying by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    // Slider expects 0..1; the session volume is 0..100. A raw 0..100 value
    // crashes Material3's Slider (IllegalArgumentException) the moment a TV
    // session appears on screen.
    var volume by remember { mutableStateOf(1f) }
    var dragging by remember { mutableStateOf(false) }
    var dragValue by remember { mutableStateOf(0f) }
    var showSubtitles by remember { mutableStateOf(false) }
    var showAudio by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val wsStatus by runtime.ws.status.collectAsState()

    fun applySession(session: SessionState) {
        if (session.deviceId != deviceId) return
        val next = PlaybackReducer.reduce(state, session, null)
        if (next !== null && next !== state) {
            state = next
            volume = (next.volume.coerceIn(0, 100)) / 100f
        }
    }

    fun refreshSession() {
        scope.launch {
            runCatching { runtime.api.sessions() }.onSuccess { response ->
                response.sessions.firstOrNull { it.deviceId == deviceId && it.status != "stopped" }
                    ?.let { applySession(it) }
            }
        }
    }

    fun command(
        name: String,
        position: Double? = null,
        vol: Int? = null,
        subtitleIndex: Int? = null,
        audioIndex: Int? = null,
    ) {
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
                    ),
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

    LaunchedEffect(deviceId) {
        runtime.startRealtime()
        runCatching { runtime.api.devices() }.onSuccess { list ->
            list.devices.firstOrNull { it.id == deviceId }?.let { device ->
                tvName = device.name
                tvOnline = device.online
                tvPlaying = device.playing
            }
        }
        refreshSession()
        while (true) {
            delay(5000)
            // Refresh presence AND session state continuously: the phone must
            // know whether the TV app is actually running right now.
            runCatching { runtime.api.devices() }.onSuccess { list ->
                list.devices.firstOrNull { it.id == deviceId }?.let { device ->
                    tvName = device.name
                    tvOnline = device.online
                    tvPlaying = device.playing
                }
            }
            if (state == null || state?.status == "stopped") refreshSession()
        }
    }

    LaunchedEffect(deviceId) {
        runtime.ws.events.collect { event ->
            when (event) {
                is WsEvent.Playback -> applySession(event.session)
                is WsEvent.DeviceChanged -> {
                    if (event.deviceId == deviceId && event.status == "revoked") {
                        error = "This TV was revoked."
                    }
                }
                is WsEvent.Failure -> error = event.message
                else -> Unit
            }
        }
    }

    LaunchedEffect(state?.mediaId) {
        val id = state?.mediaId ?: return@LaunchedEffect
        if (id > 0) runCatching { runtime.api.media(id) }.onSuccess { media = it }
    }

    val current = state
    val active = current != null && current.status != "stopped"
    val phoneChannel = wsStatus == WsStatus.Open
    // The dot reports the TV's own presence, not this phone's socket.
    val tvReachable = tvOnline == true
    val statusLabel = when {
        tvReachable && (active) -> if (current?.status == "playing") "TV connected · playing" else "TV connected · paused"
        tvReachable -> "TV connected"
        tvOnline == false -> "TV app is not running"
        else -> "Checking TV…"
    }
    val statusColor = when {
        tvReachable && current?.status == "playing" -> Color(0xFF2EE6A6)
        tvReachable -> NexusAccent
        tvOnline == false -> NexusDanger
        else -> NexusDim
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        // Header
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier = Modifier
                    .size(38.dp)
                    .clip(CircleShape)
                    .background(NexusCard)
                    .clickable(onClick = onBack),
                contentAlignment = Alignment.Center,
            ) {
                Text("←", color = NexusText, fontSize = 17.sp, fontWeight = FontWeight.Bold)
            }
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text("Remote", color = NexusText, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                Text(
                    tvName.ifBlank { "Android TV" },
                    color = NexusMuted,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(statusColor)
                )
                Spacer(Modifier.width(6.dp))
                Text(
                    statusLabel,
                    color = if (tvReachable) NexusText else NexusMuted,
                    fontSize = 11.sp,
                )
            }
        }

        if (!tvReachable && tvOnline != null) {
            Text(
                "The NEXUS app on this TV is closed. Start it (or reconnect the TV) and commands will work again.",
                color = NexusDanger,
                fontSize = 12.sp,
                lineHeight = 17.sp,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 18.dp, vertical = 6.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(Color(0x26FF5F6D))
                    .padding(12.dp),
            )
        }
        if (!phoneChannel) {
            Text(
                "This phone lost its realtime link to NEXUS. Reconnecting…",
                color = NexusMuted, fontSize = 11.sp,
                modifier = Modifier.padding(horizontal = 18.dp),
            )
        }

        if (!active) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 40.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    if (current?.status == "stopped") "The last session ended" else "Nothing is playing on this TV",
                    color = NexusText,
                    fontSize = 17.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    "Choose a title to start it on the TV. The TV streams the file directly from NEXUS.",
                    color = NexusMuted,
                    fontSize = 12.sp,
                    lineHeight = 18.sp,
                )
                Spacer(Modifier.height(16.dp))
                NexusButton("Choose a title", onClick = onChooseTitle)
                Spacer(Modifier.height(10.dp))
                NexusButton("Check again", primary = false, onClick = { refreshSession() })
                if (error != null) {
                    Spacer(Modifier.height(10.dp))
                    Text(error ?: "", color = NexusDanger, fontSize = 12.sp)
                }
            }
        } else {
        val s = current!!
        // Now-playing card
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(NexusCard)
                .padding(14.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                val poster = when {
                    s.onlineUrl.isNotBlank() -> ""
                    media != null -> media!!.absolutePoster(runtime.baseUrl)
                    else -> runtime.baseUrl.trimEnd('/') + (s.media?.posterUrl ?: "")
                }
                Box(
                    modifier = Modifier
                        .width(72.dp)
                        .height(108.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .background(NexusSurfaceHigh),
                ) {
                    if (poster.isNotBlank()) {
                        AsyncImage(
                            model = poster,
                            contentDescription = null,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize(),
                        )
                    }
                }
                Spacer(Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        when {
                            s.onlineUrl.isNotBlank() -> s.onlineTitle.ifBlank { "Online stream" }
                            s.media != null -> s.media?.displayTitle ?: "Now playing"
                            media != null -> media!!.displayTitle
                            else -> "Now playing"
                        },
                        color = NexusText,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Spacer(Modifier.height(6.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(8.dp))
                                .background(if (s.status == "playing") Color(0xFF0E2B2B) else Color(0xFF2A2312))
                                .padding(horizontal = 8.dp, vertical = 3.dp),
                        ) {
                            Text(
                                if (s.status == "playing") "Playing" else "Paused",
                                color = if (s.status == "playing") NexusAccent else Color(0xFFF5B94A),
                                fontSize = 10.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        Text(
                            "Vol ${s.volume}%" + if (s.muted) " · muted" else "",
                            color = NexusMuted,
                            fontSize = 11.sp,
                        )
                    }
                    if (s.speed != 1.0) {
                        Text("Speed ${s.speed}x", color = NexusMuted, fontSize = 11.sp, modifier = Modifier.padding(top = 2.dp))
                    }
                }
            }

            Spacer(Modifier.height(14.dp))
            val duration = s.durationSeconds
            if (duration > 0) {
                val totalMs = (duration * 1000).toLong()
                val shown = if (dragging) dragValue else (s.positionSeconds * 1000).toFloat()
                Slider(
                    value = shown.coerceIn(0f, totalMs.toFloat()),
                    onValueChange = { dragging = true; dragValue = it },
                    onValueChangeFinished = {
                        dragging = false
                        command("SEEK", position = dragValue / 1000.0)
                    },
                    valueRange = 0f..totalMs.toFloat(),
                    colors = SliderDefaults.colors(
                        thumbColor = NexusAccent,
                        activeTrackColor = NexusAccent,
                        inactiveTrackColor = NexusOutlineColor,
                    ),
                )
                Row(modifier = Modifier.fillMaxWidth()) {
                    Text(Format.position(shown / 1000.0), color = NexusText, fontSize = 11.sp)
                    Spacer(Modifier.weight(1f))
                    Text(
                        "-" + Format.position(((totalMs - shown).coerceAtLeast(0f)) / 1000.0),
                        color = NexusMuted,
                        fontSize = 11.sp,
                    )
                }
            } else if (s.onlineUrl.isNotBlank()) {
                Text(
                    "Live stream · ${s.onlineKind.uppercase()}",
                    color = NexusMuted,
                    fontSize = 11.sp,
                )
            }
        }

        if (error != null) {
            Text(
                error ?: "",
                color = NexusDanger,
                fontSize = 12.sp,
                modifier = Modifier.padding(horizontal = 18.dp, vertical = 8.dp),
            )
        }

        // Main transport controls: big and easy to reach with one thumb.
        Spacer(Modifier.height(18.dp))
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            RemoteCircle("−10") {
                command("SEEK", position = (s.positionSeconds - 10).coerceAtLeast(0.0))
            }
            Box(
                modifier = Modifier
                    .size(78.dp)
                    .clip(CircleShape)
                    .background(NexusAccent)
                    .clickable(enabled = !busy) {
                        if (s.status == "playing") {
                            command("PAUSE", position = s.positionSeconds)
                        } else {
                            command("PLAY", position = s.positionSeconds)
                        }
                    },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    if (s.status == "playing") "❚❚" else "▶",
                    color = Color(0xFF04100F),
                    fontSize = 25.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            RemoteCircle("+10") {
                command("SEEK", position = s.positionSeconds + 10)
            }
        }

        Spacer(Modifier.height(16.dp))
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            RemoteAction("Subtitles", modifier = Modifier.weight(1f)) { showSubtitles = true }
            RemoteAction("Audio", modifier = Modifier.weight(1f)) { showAudio = true }
            val nextId = s.nextMediaId
            if (nextId != null) {
                RemoteAction("Next ▸", modifier = Modifier.weight(1f)) {
                    scope.launch {
                        try {
                            val next = runtime.api.createSession(
                                mediaId = nextId,
                                deviceId = deviceId,
                                positionSeconds = 0.0,
                            )
                            applySession(next)
                        } catch (e: Exception) {
                            error = e.message
                        }
                    }
                }
            }
        }

        Spacer(Modifier.height(16.dp))
        Column(modifier = Modifier.padding(horizontal = 18.dp)) {
            Text("TV volume", color = NexusMuted, fontSize = 11.sp)
            Slider(
                value = volume.coerceIn(0f, 1f),
                onValueChange = { volume = it.coerceIn(0f, 1f) },
                onValueChangeFinished = { command("SET_VOLUME", vol = (volume * 100).toInt()) },
                colors = SliderDefaults.colors(
                    thumbColor = NexusAccent,
                    activeTrackColor = NexusAccent,
                    inactiveTrackColor = NexusOutlineColor,
                ),
            )
        }

        Spacer(Modifier.height(8.dp))
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            RemoteAction("Stop", modifier = Modifier.weight(1f), danger = true) {
                command("STOP", position = s.positionSeconds)
            }
            RemoteAction("Close remote", modifier = Modifier.weight(1f)) { onBack() }
        }

        Text(
            "The TV streams the file directly from NEXUS. This phone only sends commands. " +
                "If you close this screen, playback keeps going on the TV and you can return from the TV tab.",
            color = NexusDim,
            fontSize = 11.sp,
            lineHeight = 16.sp,
            modifier = Modifier.padding(horizontal = 18.dp, vertical = 18.dp),
        )
        }
    }

    if (showSubtitles) {
        AlertDialog(
            onDismissRequest = { showSubtitles = false },
            containerColor = NexusSurfaceHigh,
            confirmButton = { TextButton(onClick = { showSubtitles = false }) { Text("Close", color = NexusMuted) } },
            title = { Text("Subtitles", color = NexusText) },
            text = {
                Column {
                    TextButton(onClick = { command("SET_SUBTITLE", subtitleIndex = -1); showSubtitles = false }) {
                        Text("Off", color = NexusText)
                    }
                    media?.subtitles?.forEachIndexed { index, track ->
                        TextButton(onClick = { command("SET_SUBTITLE", subtitleIndex = index); showSubtitles = false }) {
                            Text(
                                (if (track.external) "Online · " else if (track.embedded) "Embedded · " else "")
                                    + "${track.language ?: "und"} · ${track.codec ?: "sub"}",
                                color = NexusText,
                            )
                        }
                    }
                    if (media?.subtitles.isNullOrEmpty()) {
                        Text("No subtitles in this title. Add one from the title page.", color = NexusMuted, fontSize = 12.sp)
                    }
                }
            },
        )
    }

    if (showAudio) {
        AlertDialog(
            onDismissRequest = { showAudio = false },
            containerColor = NexusSurfaceHigh,
            confirmButton = { TextButton(onClick = { showAudio = false }) { Text("Close", color = NexusMuted) } },
            title = { Text("Audio track", color = NexusText) },
            text = {
                Column {
                    media?.audioTracks?.forEachIndexed { index, track ->
                        TextButton(onClick = { command("SET_AUDIO_TRACK", audioIndex = index); showAudio = false }) {
                            Text("#${index + 1} ${track.language ?: "und"} · ${track.codec ?: "audio"}", color = NexusText)
                        }
                    }
                    if (media?.audioTracks.isNullOrEmpty()) {
                        Text("No audio track list is available.", color = NexusMuted, fontSize = 12.sp)
                    }
                }
            },
        )
    }
}

private val NexusOutlineColor = Color(0x33FFFFFF)

@Composable
private fun RemoteCircle(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(60.dp)
            .clip(CircleShape)
            .background(NexusCard)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = NexusText, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun RemoteAction(
    text: String,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
    onClick: () -> Unit,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(NexusCard)
            .clickable(onClick = onClick)
            .padding(vertical = 13.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text,
            color = if (danger) NexusDanger else NexusText,
            fontSize = 13.sp,
            fontWeight = FontWeight.Medium,
        )
    }
}
