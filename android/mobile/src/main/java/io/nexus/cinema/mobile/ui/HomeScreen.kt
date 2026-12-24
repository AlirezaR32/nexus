package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.HomeResponse
import io.nexus.cinema.core.HomeSection
import io.nexus.cinema.core.LandscapeCard
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.MediaCard
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusGold
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusPill
import io.nexus.cinema.core.NexusSurface
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.SectionTitle
import io.nexus.cinema.core.absoluteBackdrop
import io.nexus.cinema.core.absolutePoster
import io.nexus.cinema.mobile.CinemaRuntime

@Composable
fun HomeScreen(
    runtime: CinemaRuntime,
    tick: Int,
    onOpen: (MediaItem) -> Unit,
    onPlay: (MediaItem) -> Unit,
    onGenre: (String) -> Unit,
    onSearch: () -> Unit,
    onOnline: () -> Unit,
    onControlled: (String) -> Unit,
) {
    var feed by remember { mutableStateOf<HomeResponse?>(null) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var activeSessionDevice by remember { mutableStateOf<String?>(null) }
    var activeSessionTitle by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }

    LaunchedEffect(tick, reload) {
        loading = feed == null
        try {
            feed = runtime.api.home()
            error = null
        } catch (e: Exception) {
            error = e.message ?: "Could not load the home page"
        } finally {
            loading = false
        }
        runCatching { runtime.api.sessions() }.onSuccess { response ->
            val active = response.sessions.firstOrNull {
                (it.status == "playing" || it.status == "paused") &&
                    it.deviceId != runtime.store.deviceId
            }
            activeSessionDevice = active?.deviceId
            activeSessionTitle = active?.online?.title ?: active?.media?.displayTitle ?: ""
        }
    }

    val hero: MediaItem? = feed?.sections
        ?.firstOrNull { it.id == "recently_added" }?.items?.firstOrNull()
        ?: feed?.sections?.firstOrNull()?.items?.firstOrNull()

    when {
        loading && feed == null -> LoadingState("Loading your cinema…")
        error != null && feed == null -> ErrorState(error ?: "", onRetry = { reload++ })
        else -> {
            val data = feed
            if (data == null || data.sections.isEmpty()) {
                Column(modifier = Modifier.fillMaxSize()) {
                    HomeTopBar(runtime.store.username, onSearch, onOnline)
                    EmptyState("No titles yet. Scan your media folder from the NEXUS Cinema page on the server.")
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(bottom = 28.dp),
                ) {
                    item("topbar") { HomeTopBar(runtime.store.username, onSearch, onOnline) }
                    if (activeSessionDevice != null && activeSessionTitle.isNotBlank()) {
                        item("remote-banner") {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 4.dp)
                                    .clip(RoundedCornerShape(14.dp))
                                    .background(Color(0xFF0E2B2B))
                                    .clickable { activeSessionDevice?.let(onControlled) }
                                    .padding(horizontal = 14.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text("▣", color = NexusAccent, fontSize = 16.sp)
                                Spacer(Modifier.width(10.dp))
                                Column(modifier = Modifier.weight(1f)) {
                                    Text("Playing on TV", color = NexusAccent, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                                    Text(activeSessionTitle, color = NexusText, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                }
                                Text("Remote ›", color = NexusText, fontSize = 12.sp)
                            }
                        }
                    }
                    if (hero != null) {
                        item("hero") {
                            HeroBanner(
                                item = hero,
                                baseUrl = runtime.baseUrl,
                                onPlay = { onPlay(hero) },
                                onDetails = { onOpen(hero) },
                            )
                        }
                    }
                    data.sections.forEach { section ->
                        when {
                            section.id == "genres" -> {
                                item(key = "genre-header") {
                                    SectionTitle(title = section.title)
                                }
                                section.groups.forEach { group ->
                                    item(key = "genre-${group.id}") {
                                        Column {
                                            Text(
                                                group.label.ifBlank { group.name },
                                                color = NexusText,
                                                fontSize = 13.sp,
                                                fontWeight = FontWeight.Medium,
                                                modifier = Modifier.padding(start = 16.dp, top = 6.dp, bottom = 4.dp),
                                            )
                                            LazyRow(
                                                contentPadding = PaddingValues(horizontal = 14.dp),
                                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                            ) {
                                                items(group.items.take(16), key = { "g-${group.id}-${it.id}" }) { item ->
                                                    MediaCard(
                                                        item = item,
                                                        onClick = { onOpen(item) },
                                                        baseUrl = runtime.baseUrl,
                                                        modifier = Modifier.width(108.dp),
                                                    )
                                                }
                                            }
                                        }
                                    }
                                }
                                item(key = "genre-chips") {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .horizontalScroll(rememberScrollState())
                                            .padding(horizontal = 16.dp, vertical = 10.dp),
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        data.facets.genreNames.forEach { name ->
                                            NexusPill(
                                                text = name.replaceFirstChar { it.uppercase() },
                                                selected = false,
                                                onClick = { onGenre(name) },
                                            )
                                        }
                                    }
                                }
                            }
                            section.layout == "landscape" -> {
                                item(key = "row-${section.id}") {
                                    Column {
                                        SectionTitle(title = section.title)
                                        LazyRow(
                                            contentPadding = PaddingValues(horizontal = 14.dp),
                                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                                        ) {
                                            items(section.items, key = { "l-${section.id}-${it.id}" }) { item ->
                                                LandscapeCard(
                                                    item = item,
                                                    baseUrl = runtime.baseUrl,
                                                    onClick = { onOpen(item) },
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                            else -> {
                                item(key = "row-${section.id}") {
                                    Column {
                                        SectionTitle(
                                            title = section.title,
                                            action = if (section.id == "movies" || section.id == "tv_shows") "See all" else null,
                                            onAction = if (section.id == "movies") {
                                                { onGenre("") }
                                            } else null,
                                        )
                                        LazyRow(
                                            contentPadding = PaddingValues(horizontal = 14.dp),
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        ) {
                                            items(section.items, key = { "p-${section.id}-${it.id}" }) { item ->
                                                MediaCard(
                                                    item = item,
                                                    onClick = { onOpen(item) },
                                                    baseUrl = runtime.baseUrl,
                                                    modifier = Modifier.width(112.dp),
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    item("footer") {
                        Text(
                            "${data.total} titles in your library",
                            color = NexusDim,
                            fontSize = 11.sp,
                            modifier = Modifier.fillMaxWidth().padding(top = 18.dp),
                            textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun HomeTopBar(username: String, onSearch: () -> Unit, onOnline: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text("NEXUS", color = NexusAccent, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 3.sp)
            Text(
                "Cinema",
                color = NexusText,
                fontSize = 23.sp,
                fontWeight = FontWeight.Bold,
            )
        }
        Text(
            "⌕",
            color = NexusText,
            fontSize = 22.sp,
            modifier = Modifier
                .clip(RoundedCornerShape(12.dp))
                .clickable(onClick = onSearch)
                .padding(horizontal = 10.dp, vertical = 4.dp),
        )
        Spacer(Modifier.width(4.dp))
        Box(
            modifier = Modifier
                .clip(RoundedCornerShape(12.dp))
                .background(NexusSurface)
                .clickable(onClick = onOnline)
                .padding(horizontal = 10.dp, vertical = 8.dp),
        ) {
            Text("⊕ Link", color = NexusText, fontSize = 12.sp)
        }
        Spacer(Modifier.width(8.dp))
        Box(
            modifier = Modifier
                .width(34.dp)
                .height(34.dp)
                .clip(RoundedCornerShape(17.dp))
                .background(NexusSurface)
                .clickable(onClick = onOnline),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                username.take(1).uppercase().ifBlank { "N" },
                color = NexusAccent,
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
            )
        }
    }
}

@Composable
private fun HeroBanner(
    item: MediaItem,
    baseUrl: String,
    onPlay: () -> Unit,
    onDetails: () -> Unit,
) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp)
            .aspectRatio(16f / 10f)
            .clip(RoundedCornerShape(20.dp))
            .clickable(onClick = onDetails),
    ) {
        val image = item.absoluteBackdrop(baseUrl).ifBlank { item.absolutePoster(baseUrl) }
        if (image.isNotBlank()) {
            AsyncImage(
                model = image,
                contentDescription = item.displayTitle,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        0.3f to Color(0x22000000),
                        0.65f to Color(0x99000000),
                        1f to Color(0xF2050608),
                    )
                )
        )
        Column(
            modifier = Modifier
                .align(Alignment.BottomStart)
                .padding(16.dp),
        ) {
            Text(
                if (item.kind == "episode") item.episodeLabel else item.displayTitle,
                color = Color.White,
                fontSize = 21.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(4.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (item.year != null) Text("${item.year}", color = NexusMuted, fontSize = 12.sp)
                if (item.rating != null) Text("★ ${Format.rating(item.rating)}", color = NexusGold, fontSize = 12.sp)
                val itemDuration = item.durationSeconds ?: 0.0
                if (itemDuration > 0.0) {
                    Text(Format.duration(itemDuration), color = NexusMuted, fontSize = 12.sp)
                }
                if (item.genres.isNotEmpty()) {
                    Text(item.genres.take(2).joinToString(" · ") { g -> g.replaceFirstChar { it.uppercase() } },
                        color = NexusAccent, fontSize = 12.sp)
                }
            }
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(22.dp))
                        .background(NexusAccent)
                        .clickable(onClick = onPlay)
                        .padding(horizontal = 22.dp, vertical = 9.dp),
                ) {
                    Text("▶  Play", color = Color(0xFF04100F), fontSize = 13.sp, fontWeight = FontWeight.Bold)
                }
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(22.dp))
                        .background(Color(0x55FFFFFF))
                        .clickable(onClick = onDetails)
                        .padding(horizontal = 18.dp, vertical = 9.dp),
                ) {
                    Text("Details", color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                }
            }
        }
    }
}
