package io.nexus.cinema.tv.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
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
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusCard
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusGold
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.absoluteBackdrop
import io.nexus.cinema.core.absolutePoster
import io.nexus.cinema.tv.TvRuntime

@Composable
fun TvDetailScreen(
    runtime: TvRuntime,
    item: MediaItem,
    onBack: () -> Unit,
    onPlay: (MediaItem) -> Unit,
    onOpenItem: (MediaItem) -> Unit = {},
) {
    var detail by remember(item.id) { mutableStateOf(item) }
    val focusRequester = remember { FocusRequester() }

    LaunchedEffect(item.id) {
        runCatching { runtime.api.media(item.id) }.onSuccess { detail = it }
    }
    LaunchedEffect(item.id) {
        runCatching { focusRequester.requestFocus() }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(io.nexus.cinema.core.NexusBackground)
            .verticalScroll(rememberScrollState()),
    ) {
        Box(modifier = Modifier.fillMaxWidth().height(290.dp)) {
            val image = detail.absoluteBackdrop(runtime.baseUrl).ifBlank { detail.absolutePoster(runtime.baseUrl) }
            if (image.isNotBlank()) {
                AsyncImage(
                    model = image,
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            }
            Box(
                modifier = Modifier.fillMaxSize().background(
                    Brush.verticalGradient(
                        0f to Color(0x22000000),
                        0.55f to Color(0x88050608),
                        1f to io.nexus.cinema.core.NexusBackground,
                    )
                )
            )
        }

        Row(
            modifier = Modifier.padding(horizontal = 48.dp),
            horizontalArrangement = Arrangement.spacedBy(26.dp),
        ) {
            AsyncImage(
                model = detail.absolutePoster(runtime.baseUrl),
                contentDescription = detail.displayTitle,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .width(156.dp)
                    .height(234.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(NexusCard),
            )
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    if (detail.kind == "episode" && detail.seriesName.isNotBlank()) detail.seriesName else detail.title,
                    color = NexusText,
                    fontSize = 30.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (detail.kind == "episode") {
                    Spacer(Modifier.height(4.dp))
                    Text(detail.episodeLabel, color = NexusText, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    detail.year?.let { Text("$it", color = NexusMuted, fontSize = 14.sp) }
                    detail.durationSeconds?.takeIf { it > 0 }?.let {
                        Text(Format.duration(it), color = NexusMuted, fontSize = 14.sp)
                    }
                    detail.rating?.let { Text("★ ${Format.rating(it)}", color = NexusGold, fontSize = 14.sp) }
                    detail.height?.takeIf { it >= 1000 }?.let {
                        Text(if (it >= 2000) "4K" else "HD", color = NexusAccent, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                    }
                }
                if (detail.genres.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    Text(
                        detail.genres.joinToString(" · ") { it.replaceFirstChar { c -> c.uppercase() } },
                        color = NexusAccent,
                        fontSize = 14.sp,
                    )
                }
                if (detail.countries.isNotEmpty() || detail.director.isNotBlank()) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        listOfNotNull(
                            detail.countries.takeIf { it.isNotEmpty() }?.joinToString(", ") { c -> c.replaceFirstChar { it.uppercase() } },
                            detail.director.takeIf { it.isNotBlank() }?.let { "Director: $it" },
                        ).joinToString("  ·  "),
                        color = NexusMuted,
                        fontSize = 13.sp,
                    )
                }
                if (detail.resumePositionSeconds > 1) {
                    Spacer(Modifier.height(8.dp))
                    Text("Resume from ${Format.position(detail.resumePositionSeconds)}", color = NexusAccent, fontSize = 14.sp)
                }
                Spacer(Modifier.height(20.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    Box(Modifier.focusRequester(focusRequester)) {
                        TvButton(
                            text = if (detail.resumePositionSeconds > 1) "▶ Resume" else "▶ Play",
                            primary = true,
                            onClick = { onPlay(detail) },
                        )
                    }
                    if (detail.nextEpisode != null) {
                        TvButton(
                            text = "Next episode",
                            primary = false,
                            onClick = { detail.nextEpisode?.let(onOpenItem) },
                        )
                    }
                    TvButton(text = "Back", primary = false, onClick = onBack)
                }
            }
        }

        Spacer(Modifier.height(24.dp))
        if (detail.overview.isNotBlank()) {
            Text(
                detail.overview,
                color = NexusText,
                fontSize = 16.sp,
                lineHeight = 25.sp,
                modifier = Modifier.padding(horizontal = 48.dp),
            )
        }

        if (detail.cast.isNotEmpty()) {
            Text(
                "Cast",
                color = NexusText,
                fontSize = 17.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(start = 48.dp, top = 20.dp, bottom = 8.dp),
            )
            LazyRow(
                contentPadding = PaddingValues(horizontal = 48.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(detail.cast.take(16)) { person ->
                    Column(
                        modifier = Modifier
                            .width(130.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .background(NexusCard)
                            .padding(10.dp),
                    ) {
                        Text(person.name, color = NexusText, fontSize = 13.sp, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        if (person.role.isNotBlank()) {
                            Text(person.role, color = NexusDim, fontSize = 11.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
        }

        // Episodes (for a series episode): one focusable row per episode.
        if (detail.seasons.isNotEmpty()) {
            val total = detail.seasons.sumOf { it.episodes.size }
            Text(
                "${detail.seasons.firstOrNull()?.season?.let { "Season $it" } ?: "Episodes"} · $total episodes",
                color = NexusText,
                fontSize = 17.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(start = 48.dp, top = 20.dp, bottom = 8.dp),
            )
            detail.seasons.forEach { group ->
                LazyRow(
                    contentPadding = PaddingValues(horizontal = 48.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(group.episodes, key = { "ep-${group.season}-${it.id}" }) { ep ->
                        val current = ep.id == detail.id
                        TvEpisodeCard(ep, runtime.baseUrl, current) {
                            if (!current) onOpenItem(ep)
                        }
                    }
                }
            }
        }

        if (detail.similar.isNotEmpty()) {
            Text(
                "More like this",
                color = NexusText,
                fontSize = 17.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(start = 48.dp, top = 20.dp, bottom = 8.dp),
            )
            LazyRow(
                contentPadding = PaddingValues(horizontal = 44.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(detail.similar, key = { "sim-${it.id}" }) { sim ->
                    TvMediaCard(
                        item = sim,
                        baseUrl = runtime.baseUrl,
                        onClick = { onOpenItem(sim) },
                        modifier = Modifier.width(146.dp),
                    )
                }
            }
        }

        Spacer(Modifier.height(22.dp))
        Text(
            "Audio ${detail.audioTracks.size} · Subtitles ${detail.subtitles.size} · " +
                "${detail.videoCodec?.uppercase() ?: "video"} · ${detail.container?.uppercase() ?: ""} · " +
                "${detail.width ?: "—"}×${detail.height ?: "—"} · ${Format.size(detail.size)}",
            color = NexusMuted,
            fontSize = 13.sp,
            modifier = Modifier.padding(horizontal = 48.dp),
        )
        Spacer(Modifier.height(44.dp))
    }
}

@Composable
private fun TvEpisodeCard(ep: MediaItem, baseUrl: String, current: Boolean, onClick: () -> Unit) {
    var focused by remember { mutableStateOf(false) }
    Column(
        modifier = Modifier
            .width(210.dp)
            .onFocusChanged { focused = it.isFocused }
            .focusable()
            .clickable(onClick = onClick)
            .scale(if (focused) 1.05f else 1f)
            .clip(RoundedCornerShape(12.dp))
            .background(if (current) Color(0xFF123A3A) else NexusCard)
            .padding(8.dp),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(96.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(NexusSurfaceHigh),
        ) {
            AsyncImage(
                model = ep.absolutePoster(baseUrl),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }
        Spacer(Modifier.height(6.dp))
        Text(
            ep.episodeLabel,
            color = if (current) NexusAccent else NexusText,
            fontSize = 12.sp,
            fontWeight = FontWeight.Medium,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
        Text(
            if (current) "Now selected" else ep.durationSeconds?.takeIf { it > 0 }?.let { Format.duration(it) } ?: "",
            color = NexusDim,
            fontSize = 10.sp,
        )
    }
}
