package io.nexus.cinema.mobile.ui

import io.nexus.cinema.core.absoluteBackdrop
import io.nexus.cinema.core.absolutePoster
import androidx.compose.foundation.background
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
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.launch

@Composable
fun DetailScreen(
    runtime: CinemaRuntime,
    item: MediaItem,
    targetDeviceId: String?,
    onBack: () -> Unit,
    onPlay: (MediaItem) -> Unit,
    onPlayOnTv: (String) -> Unit,
    onChooseTv: () -> Unit,
) {
    var detail by remember { mutableStateOf(item) }
    var devices by remember { mutableStateOf<List<io.nexus.cinema.core.DeviceInfo>>(emptyList()) }
    var showPicker by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(item.id) {
        runCatching { runtime.api.media(item.id) }.onSuccess { detail = it }
        runCatching { runtime.api.devices() }.onSuccess { devices = it.devices }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        Box(modifier = Modifier.fillMaxWidth().height(220.dp)) {
            AsyncImage(
                model = detail.absoluteBackdrop(runtime.baseUrl)
                    .ifBlank { detail.absolutePoster(runtime.baseUrl) },
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(
                        androidx.compose.ui.graphics.Brush.verticalGradient(
                            0f to Color.Transparent,
                            1f to NexusSurfaceHigh,
                        )
                    )
            )
            TextButton(onClick = onBack, modifier = Modifier.padding(8.dp)) {
                Text("← Back", color = NexusText)
            }
        }

        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            AsyncImage(
                model = detail.absolutePoster(runtime.baseUrl),
                contentDescription = detail.displayTitle,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .width(104.dp)
                    .height(156.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Color(0xFF11141B)),
            )
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    detail.displayTitle,
                    color = NexusText,
                    fontSize = 19.sp,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    listOfNotNull(
                        detail.year?.toString(),
                        detail.durationSeconds?.let { Format.duration(it) },
                        detail.rating?.let { "★ ${Format.rating(it)}" },
                    ).joinToString(" · "),
                    color = NexusMuted,
                    fontSize = 12.sp,
                )
                if (detail.genres.isNotEmpty()) {
                    Spacer(Modifier.height(6.dp))
                    Text(detail.genres.joinToString(" · "), color = NexusAccent, fontSize = 11.sp)
                }
                if (detail.resumePositionSeconds > 1) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Resume from ${Format.position(detail.resumePositionSeconds)}",
                        color = NexusAccent,
                        fontSize = 11.sp,
                    )
                }
            }
        }

        Spacer(Modifier.height(16.dp))
        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (targetDeviceId == null) {
                NexusButton(
                    text = if (detail.resumePositionSeconds > 1) "Resume" else "Play",
                    onClick = { onPlay(detail) },
                    modifier = Modifier.weight(1f),
                )
            }
            NexusButton(
                text = "Play on TV",
                primary = targetDeviceId != null,
                enabled = !busy,
                onClick = {
                    val approvedTvs = devices.filter { it.kind == "tv" && it.status == "approved" }
                    if (targetDeviceId != null) {
                        startOnTv(scope, runtime, detail, targetDeviceId, { busy = it }, { error = it }, onPlayOnTv)
                    } else if (approvedTvs.isEmpty()) {
                        onChooseTv()
                    } else if (approvedTvs.size == 1) {
                        startOnTv(scope, runtime, detail, approvedTvs.first().id, { busy = it }, { error = it }, onPlayOnTv)
                    } else {
                        showPicker = true
                    }
                },
                modifier = Modifier.weight(1f),
            )
        }
        if (error != null) {
            Text(
                error ?: "",
                color = MaterialTheme.colorScheme.error,
                fontSize = 12.sp,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            )
        }

        Spacer(Modifier.height(18.dp))
        Text(
            detail.overview.ifBlank { "No overview available yet." },
            color = NexusText,
            fontSize = 13.sp,
            lineHeight = 20.sp,
            modifier = Modifier.padding(horizontal = 16.dp),
        )

        Spacer(Modifier.height(20.dp))
        Text(
            "Tracks",
            color = NexusText,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
        Spacer(Modifier.height(6.dp))
        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            TrackChip("Audio · ${detail.audioTracks.size}")
            TrackChip("Subtitles · ${detail.subtitles.size}")
            TrackChip(detail.videoCodec?.uppercase() ?: "Video")
        }

        Spacer(Modifier.height(18.dp))
        Text(
            "File",
            color = NexusText,
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
        Spacer(Modifier.height(4.dp))
        Text(
            listOf(
                detail.file.name,
                Format.size(detail.size),
                detail.container?.uppercase().orEmpty(),
                "${detail.width ?: "—"}×${detail.height ?: "—"}",
            ).joinToString(" · "),
            color = NexusMuted,
            fontSize = 11.sp,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
        Spacer(Modifier.height(32.dp))
    }

    if (showPicker) {
        AlertDialog(
            onDismissRequest = { showPicker = false },
            confirmButton = {},
            title = { Text("Choose a TV", color = NexusText) },
            text = {
                Column {
                    devices.filter { it.kind == "tv" && it.status == "approved" }.forEach { device ->
                        TextButton(
                            onClick = {
                                showPicker = false
                                startOnTv(scope, runtime, detail, device.id, { busy = it }, { error = it }, onPlayOnTv)
                            },
                        ) { Text(device.name.ifBlank { "TV" }, color = NexusText) }
                    }
                }
            },
            dismissButton = {
                TextButton(onClick = { showPicker = false }) { Text("Cancel", color = NexusMuted) }
            },
        )
    }
}

private fun startOnTv(
    scope: kotlinx.coroutines.CoroutineScope,
    runtime: CinemaRuntime,
    item: MediaItem,
    deviceId: String,
    setBusy: (Boolean) -> Unit,
    setError: (String?) -> Unit,
    onStarted: (String) -> Unit,
) {
    scope.launch {
        setBusy(true)
        setError(null)
        try {
            runtime.api.createSession(
                mediaId = item.id,
                deviceId = deviceId,
                positionSeconds = item.resumePositionSeconds,
            )
            onStarted(deviceId)
        } catch (e: Exception) {
            setError(e.message ?: "Could not start playback on the TV")
        } finally {
            setBusy(false)
        }
    }
}

@Composable
private fun TrackChip(text: String) {
    Surface(
        shape = RoundedCornerShape(8.dp),
        color = Color(0xFF11141B),
        border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFF222A36)),
    ) {
        Text(
            text,
            color = NexusMuted,
            fontSize = 11.sp,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
        )
    }
}
