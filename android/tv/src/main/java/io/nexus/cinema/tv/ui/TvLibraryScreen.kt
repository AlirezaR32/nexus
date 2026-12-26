package io.nexus.cinema.tv.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items as rowItems
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.HomeResponse
import io.nexus.cinema.core.LandscapeCard
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusCard
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusGold
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.R
import io.nexus.cinema.core.absoluteBackdrop
import io.nexus.cinema.core.absolutePoster
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.delay

private enum class TvTab(val label: String, val icon: Int) {
    Home("Home", R.drawable.ic_nexus_crown),
    Movies("Movies", R.drawable.ic_nexus_reel),
    Shows("TV Shows", R.drawable.ic_nexus_scroll),
    Genres("Genres", R.drawable.ic_nexus_gears),
    Search("Search", R.drawable.ic_nexus_lens),
}

@Composable
fun TvLibraryScreen(
    runtime: TvRuntime,
    onOpen: (MediaItem) -> Unit,
    onLogout: () -> Unit,
    onOpenOnline: () -> Unit = {},
) {
    var tab by remember { mutableStateOf(TvTab.Home) }
    var genre by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var feed by remember { mutableStateOf<HomeResponse?>(null) }
    var items by remember { mutableStateOf<List<MediaItem>>(emptyList()) }
    var facets by remember { mutableStateOf(io.nexus.cinema.core.LibraryFacets()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var tick by remember { mutableIntStateOf(0) }

    LaunchedEffect(tick, tab, genre) {
        loading = items.isEmpty() && feed == null
        error = null
        delay(120)
        try {
            when (tab) {
                TvTab.Home -> {
                    feed = runtime.api.home()
                    facets = feed?.facets ?: facets
                }
                TvTab.Movies -> {
                    val r = runtime.api.library(kind = "movie", sort = "added", limit = 300)
                    items = r.items
                    facets = r.facets
                }
                TvTab.Shows -> {
                    // One card per series (server-side grouping with the
                    // resume/first episode as the card's target).
                    val r = runtime.api.series(sort = "title", limit = 300)
                    items = r.items
                    facets = r.facets
                }
                TvTab.Genres -> {
                    val r = runtime.api.library(kind = "movie", genre = genre,
                                                sort = "rating", limit = 300)
                    items = r.items
                    facets = r.facets
                }
                TvTab.Search -> {
                    val r = runtime.api.library(query = query, sort = "title", limit = 300)
                    items = r.items
                    facets = r.facets
                }
            }
        } catch (e: Exception) {
            error = e.message ?: "Could not load the library"
        } finally {
            loading = false
        }
    }

    LaunchedEffect(tab) {
        if (tab == TvTab.Home) {
            while (true) {
                delay(15000)
                runCatching { runtime.api.home() }.onSuccess { feed = it }
            }
        }
    }

    Column(modifier = Modifier.fillMaxSize().background(io.nexus.cinema.core.NexusBackground)) {
        // Header with category tabs
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp, vertical = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.width(190.dp)) {
                Text("NEXUS", color = NexusAccent, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 3.sp)
                Text("Cinema", color = NexusText, fontSize = 25.sp, fontWeight = FontWeight.Bold)
            }
            Row(
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.weight(1f),
            ) {
                TvTab.entries.forEach { t ->
                    TvTabChip(t.label, t == tab, icon = t.icon) {
                        tab = t
                        if (t != TvTab.Genres) genre = ""
                        if (t == TvTab.Home) feed = null
                        items = emptyList()
                        loading = true
                    }
                }
            }
            TvButton("Online", primary = false, onClick = onOpenOnline)
            TvButton("Sign out", primary = false, onClick = onLogout)
        }

        when {
            loading && feed == null && items.isEmpty() -> LoadingState("Loading your cinema…")
            error != null && feed == null && items.isEmpty() -> ErrorState(error ?: "", onRetry = { tick++ })
            else -> when (tab) {
                TvTab.Home -> HomeContent(feed, runtime, onOpen)
                TvTab.Search -> SearchContent(query, { query = it; tick++ }, items, runtime, onOpen)
                TvTab.Genres -> GenresContent(facets.genreNames, genre, { genre = it; items = emptyList(); loading = true }, items, runtime, onOpen)
                else -> CategoryContent(items, facets.counts, runtime, onOpen)
            }
        }
    }
}

@Composable
private fun HomeContent(feed: HomeResponse?, runtime: TvRuntime, onOpen: (MediaItem) -> Unit) {
    if (feed == null || feed.sections.isEmpty()) {
        EmptyState("No titles yet. Scan the media folder from the NEXUS Cinema page in the browser.")
        return
    }
    val hero = feed.sections.firstOrNull { it.id == "recently_added" }?.items?.firstOrNull()
        ?: feed.sections.firstOrNull()?.items?.firstOrNull()
    LazyColumn(
        contentPadding = PaddingValues(bottom = 44.dp),
        modifier = Modifier.fillMaxSize(),
    ) {
        if (hero != null) {
            item("hero") {
                TvHero(hero, runtime.baseUrl, onClick = { onOpen(hero) })
            }
        }
        feed.sections.forEach { section ->
            if (section.id == "genres") {
                if (section.groups.isNotEmpty()) {
                    item("genres-title") { TvSectionTitle("Browse by Genre") }
                    section.groups.forEach { group ->
                        item("genre-${group.id}") {
                            Column(modifier = Modifier.padding(top = 8.dp)) {
                                Text(
                                    group.label.ifBlank { group.name },
                                    color = NexusText,
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Medium,
                                    modifier = Modifier.padding(horizontal = 44.dp, vertical = 4.dp),
                                )
                                LazyRow(
                                    contentPadding = PaddingValues(horizontal = 40.dp),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    rowItems(group.items.take(20), key = { "g-${group.id}-${it.id}" }) { item ->
                                        TvMediaCard(
                                            item = item,
                                            baseUrl = runtime.baseUrl,
                                            onClick = { onOpen(item) },
                                            modifier = Modifier.width(146.dp),
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
                return@LazyColumn
            }
            if (section.items.isEmpty()) return@forEach
            item("row-${section.id}") {
                Column(modifier = Modifier.padding(top = 14.dp)) {
                    TvSectionTitle(section.title)
                    LazyRow(
                        contentPadding = PaddingValues(horizontal = 40.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        if (section.layout == "landscape") {
                            rowItems(section.items, key = { "l-${section.id}-${it.id}" }) { item ->
                                TvFocusBox(onClick = { onOpen(item) }) {
                                    LandscapeCard(
                                        item = item,
                                        baseUrl = runtime.baseUrl,
                                        onClick = { onOpen(item) },
                                        width = 270.dp,
                                    )
                                }
                            }
                        } else {
                            rowItems(section.items, key = { "p-${section.id}-${it.id}" }) { item ->
                                TvMediaCard(
                                    item = item,
                                    baseUrl = runtime.baseUrl,
                                    onClick = { onOpen(item) },
                                    modifier = Modifier.width(146.dp),
                                )
                            }
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                }
            }
        }
    }
}

@Composable
private fun CategoryContent(
    items: List<MediaItem>,
    counts: io.nexus.cinema.core.FacetCounts,
    runtime: TvRuntime,
    onOpen: (MediaItem) -> Unit,
) {
    if (items.isEmpty()) {
        EmptyState("Nothing here yet.")
        return
    }
    LazyVerticalGrid(
        columns = GridCells.Adaptive(160.dp),
        contentPadding = PaddingValues(horizontal = 40.dp, vertical = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
        modifier = Modifier.fillMaxSize(),
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Text(
                "${items.size} titles",
                color = NexusMuted,
                fontSize = 12.sp,
            )
        }
        items(items, key = { it.id }) { item ->
            TvMediaCard(
                item = item,
                baseUrl = runtime.baseUrl,
                onClick = { onOpen(item) },
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

@Composable
private fun GenresContent(
    genreNames: List<String>,
    genre: String,
    onGenre: (String) -> Unit,
    items: List<MediaItem>,
    runtime: TvRuntime,
    onOpen: (MediaItem) -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        if (genreNames.isNotEmpty()) {
            LazyRow(
                contentPadding = PaddingValues(horizontal = 44.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                rowItems(genreNames) { name ->
                    TvTabChip(name.replaceFirstChar { it.uppercase() }, name == genre) {
                        onGenre(if (name == genre) name else name)
                    }
                }
            }
        }
        if (genre.isBlank()) {
            EmptyState("Choose a genre to see its titles.")
        } else if (items.isEmpty()) {
            LoadingState("Loading titles…")
        } else {
            LazyVerticalGrid(
                columns = GridCells.Adaptive(160.dp),
                contentPadding = PaddingValues(horizontal = 40.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(18.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                items(items, key = { it.id }) { item ->
                    TvMediaCard(
                        item = item,
                        baseUrl = runtime.baseUrl,
                        onClick = { onOpen(item) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}

@Composable
private fun SearchContent(
    query: String,
    onQuery: (String) -> Unit,
    items: List<MediaItem>,
    runtime: TvRuntime,
    onOpen: (MediaItem) -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        NexusField(
            value = query,
            onValueChange = onQuery,
            label = "Search titles, series, actors…",
            modifier = Modifier.fillMaxWidth(0.6f).padding(horizontal = 44.dp, vertical = 8.dp),
        )
        if (query.isBlank()) {
            EmptyState("Type a title, series, actor or director.")
        } else if (items.isEmpty()) {
            EmptyState("No titles match \"$query\".")
        } else {
            LazyVerticalGrid(
                columns = GridCells.Adaptive(160.dp),
                contentPadding = PaddingValues(horizontal = 40.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(18.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                items(items, key = { it.id }) { item ->
                    TvMediaCard(
                        item = item,
                        baseUrl = runtime.baseUrl,
                        onClick = { onOpen(item) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}

@Composable
private fun TvSectionTitle(title: String) {
    Text(
        title,
        color = NexusText,
        fontSize = 18.sp,
        fontWeight = FontWeight.SemiBold,
        modifier = Modifier.padding(horizontal = 44.dp, vertical = 6.dp),
    )
}

@Composable
private fun TvHero(item: MediaItem, baseUrl: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 40.dp, vertical = 6.dp)
            .height(300.dp)
            .clip(RoundedCornerShape(20.dp))
            .clickable(onClick = onClick),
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
            modifier = Modifier.fillMaxSize().background(
                Brush.horizontalGradient(
                    0f to Color(0xF0050608),
                    0.55f to Color(0x99050608),
                    1f to Color(0x22050608),
                )
            )
        )
        Column(
            modifier = Modifier.align(Alignment.BottomStart).padding(28.dp).fillMaxWidth(0.55f),
        ) {
            Text(
                if (item.kind == "episode") item.episodeLabel else item.displayTitle,
                color = Color.White,
                fontSize = 30.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                item.year?.let { Text("$it", color = NexusMuted, fontSize = 13.sp) }
                item.rating?.let { Text("★ ${Format.rating(it)}", color = NexusGold, fontSize = 13.sp) }
                item.durationSeconds?.takeIf { it > 0 }?.let {
                    Text(Format.duration(it), color = NexusMuted, fontSize = 13.sp)
                }
                if (item.genres.isNotEmpty()) {
                    Text(
                        item.genres.take(3).joinToString(" · ") { g -> g.replaceFirstChar { it.uppercase() } },
                        color = NexusAccent,
                        fontSize = 13.sp,
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            if (item.overview.isNotBlank()) {
                Text(
                    item.overview,
                    color = Color(0xFFD8DEE9),
                    fontSize = 13.sp,
                    lineHeight = 19.sp,
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.height(12.dp))
            Text("Press OK to open details", color = NexusAccent, fontSize = 12.sp, fontWeight = FontWeight.Medium)
        }
    }
}

/** D-pad focusable chip for the category tabs (shared with the Online hub). */
@Composable
fun TvTabChip(label: String, selected: Boolean, icon: Int? = null, onClick: () -> Unit) {
    var focused by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(20.dp)
    Box(
        modifier = Modifier
            .onFocusChanged { focused = it.isFocused }
            .focusable()
            .clickable(onClick = onClick)
            .scale(if (focused) 1.06f else 1f)
            .background(
                when {
                    focused -> NexusAccent
                    selected -> Color(0xFF123A3A)
                    else -> NexusCard
                },
                shape,
            )
            .border(1.dp, if (focused || selected) NexusAccent else Color(0xFF232A37), shape)
            .padding(horizontal = 16.dp, vertical = 9.dp),
        contentAlignment = Alignment.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (icon != null) {
                Icon(
                    painter = painterResource(icon),
                    contentDescription = null,
                    tint = if (focused) Color(0xFF04100F)
                           else if (selected) NexusAccent else NexusMuted,
                    modifier = Modifier.size(18.dp),
                )
            }
            Text(
                label,
                color = if (focused) Color(0xFF04100F) else NexusText,
                fontSize = 13.sp,
                fontWeight = if (selected || focused) FontWeight.SemiBold else FontWeight.Normal,
                maxLines = 1,
            )
        }
    }
}

@Composable
fun TvFocusBox(onClick: () -> Unit, content: @Composable () -> Unit) {
    var focused by remember { mutableStateOf(false) }
    Box(
        modifier = Modifier
            .onFocusChanged { focused = it.isFocused }
            .focusable()
            .clickable(onClick = onClick)
            .scale(if (focused) 1.05f else 1f)
            .border(
                width = if (focused) 2.dp else 0.dp,
                color = if (focused) NexusAccent else Color.Transparent,
                shape = RoundedCornerShape(16.dp),
            ),
    ) { content() }
}
