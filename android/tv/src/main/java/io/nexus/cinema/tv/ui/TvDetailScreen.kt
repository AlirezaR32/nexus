package io.nexus.cinema.tv.ui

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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.tv.TvRuntime

@Composable
fun TvDetailScreen(
    runtime: TvRuntime,
    item: MediaItem,
    onBack: () -> Unit,
    onPlay: (MediaItem) -> Unit,
) {
    var detail by remember { mutableStateOf(item) }
    val focusRequester = remember { FocusRequester() }

    LaunchedEffect(item.id) {
        runCatching { runtime.api.media(item.id) }.onSuccess { detail = it }
    }
    LaunchedEffect(Unit) {
        runCatching { focusRequester.requestFocus() }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        Box(modifier = Modifier.fillMaxWidth().height(300.dp)) {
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
                        Brush.verticalGradient(
                            0f to Color.Transparent,
                            1f to NexusSurfaceHigh,
                        )
                    )
            )
        }

        Row(
            modifier = Modifier.padding(horizontal = 48.dp),
            horizontalArrangement = Arrangement.spacedBy(24.dp),
        ) {
            AsyncImage(
                model = detail.absolutePoster(runtime.baseUrl),
                contentDescription = detail.displayTitle,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .width(150.dp)
                    .height(225.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(Color(0xFF11141B)),
            )
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    detail.displayTitle,
                    color = NexusText,
                    fontSize = 28.sp,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    listOfNotNull(
                        detail.year?.toString(),
                        detail.durationSeconds?.let { Format.duration(it) },
                        detail.rating?.let { "★ ${Format.rating(it)}" },
                        detail.genres.take(3).joinToString(" · ").ifBlank { null },
                    ).joinToString("   ·   "),
                    color = NexusMuted,
                    fontSize = 14.sp,
                )
                if (detail.resumePositionSeconds > 1) {
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "Resume from ${Format.position(detail.resumePositionSeconds)}",
                        color = NexusAccent,
                        fontSize = 14.sp,
                    )
                }
                Spacer(Modifier.height(22.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    Box(Modifier.focusRequester(focusRequester)) {
                        TvButton(
                            text = if (detail.resumePositionSeconds > 1) "Resume" else "Play",
                            primary = true,
                            onClick = { onPlay(detail) },
                        )
                    }
                    TvButton(text = "Back", primary = false, onClick = onBack)
                }
            }
        }

        Spacer(Modifier.height(28.dp))
        Text(
            detail.overview.ifBlank { "No overview available yet." },
            color = NexusText,
            fontSize = 16.sp,
            lineHeight = 25.sp,
            modifier = Modifier.padding(horizontal = 48.dp),
        )

        Spacer(Modifier.height(22.dp))
        Text(
            "Audio ${detail.audioTracks.size} · Subtitles ${detail.subtitles.size} · " +
                "${detail.videoCodec?.uppercase() ?: "video"} · ${detail.container?.uppercase() ?: ""}",
            color = NexusMuted,
            fontSize = 13.sp,
            modifier = Modifier.padding(horizontal = 48.dp),
        )
        Spacer(Modifier.height(40.dp))
    }
}
