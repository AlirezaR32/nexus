package io.nexus.cinema.tv.ui

import androidx.compose.foundation.background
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
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
import io.nexus.cinema.core.NexusCard
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.OnlineCatalogItem
import io.nexus.cinema.core.R
import io.nexus.cinema.core.OnlineCatalogResponse
import io.nexus.cinema.core.OnlineDownloadItem
import io.nexus.cinema.core.OnlineGenresResponse
import io.nexus.cinema.core.OnlinePostDetails
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.util.Locale

private enum class OnlineKind(val label: String, val icon: Int) {
    Movies("Movies", R.drawable.ic_nexus_reel),
    Series("TV Series", R.drawable.ic_nexus_scroll),
    Music("Music", R.drawable.ic_nexus_harp),
}
private val SORTS = listOf("newest" to "Newest", "popular" to "Popular",
    "imdb_rate" to "Top IMDb", "release" to "Release")

/**
 * The Online hub: browse/search the Film2Media catalog with the D-pad, then
 * watch through the NEXUS relay or send a copy to the download queue.
 */
@Composable
fun TvOnlineScreen(
    runtime: TvRuntime,
    onPlayOnline: (url: String, kind: String, title: String) -> Unit,
    onLogout: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var kind by remember { mutableStateOf(OnlineKind.Movies) }
    var sortby by remember { mutableStateOf("newest") }
    var genre by remember { mutableStateOf("") }
    var page by remember { mutableIntStateOf(1) }
    var query by remember { mutableStateOf("") }
    var searching by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<OnlineCatalogResponse?>(null) }
    var genres by remember { mutableStateOf<OnlineGenresResponse?>(null) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var detail by remember { mutableStateOf<OnlinePostDetails?>(null) }
    var detailLoading by remember { mutableStateOf(false) }
    var detailError by remember { mutableStateOf<String?>(null) }
    var selected by remember { mutableStateOf<OnlineCatalogItem?>(null) }
    var queue by remember { mutableStateOf<List<OnlineDownloadItem>>(emptyList()) }
    var showQueue by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf<String?>(null) }
    val gridFocus = remember { FocusRequester() }

    fun load() {
        scope.launch {
            loading = result == null
            error = null
            runCatching {
                if (searching && query.trim().length >= 2) {
                    runtime.api.onlineSearch(query.trim(), page)
                } else {
                    runtime.api.onlineBrowse(kind.name.lowercase(Locale.US),
                        genre, sortby, page)
                }
            }.onSuccess { result = it }
                .onFailure { error = it.message ?: "The catalog is unreachable" }
            loading = false
        }
    }

    LaunchedEffect(Unit) {
        runCatching { runtime.api.onlineGenres() }.onSuccess { genres = it }
        load()
    }
    LaunchedEffect(kind, sortby, genre, page) {
        if (genres == null) return@LaunchedEffect
        load()
    }
    LaunchedEffect(showQueue) {
        while (showQueue) {
            runCatching { runtime.api.onlineDownloads() }.onSuccess { queue = it.items }
            delay(2500)
        }
    }

    Column(modifier = Modifier.fillMaxSize().background(NexusBackground)) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp, vertical = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.width(190.dp)) {
                Text("NEXUS", color = NexusAccent, fontSize = 11.sp,
                     fontWeight = FontWeight.Bold, letterSpacing = 3.sp)
                Text("Online", color = NexusText, fontSize = 25.sp, fontWeight = FontWeight.Bold)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.weight(1f)) {
                TvTabChip(OnlineKind.Movies.label, kind == OnlineKind.Movies && !searching,
                          icon = OnlineKind.Movies.icon) {
                    kind = OnlineKind.Movies; searching = false; query = ""; genre = ""; page = 1
                    result = null; load()
                }
                TvTabChip(OnlineKind.Series.label, kind == OnlineKind.Series && !searching,
                          icon = OnlineKind.Series.icon) {
                    kind = OnlineKind.Series; searching = false; query = ""; genre = ""; page = 1
                    result = null; load()
                }
                TvTabChip(OnlineKind.Music.label, kind == OnlineKind.Music,
                          icon = OnlineKind.Music.icon) {
                    kind = OnlineKind.Music; searching = false; query = ""; genre = ""; page = 1
                    result = null; error = null
                }
                TvButton("Queue", primary = false) { showQueue = true }
            }
            TvButton("Sign out", primary = false, onClick = onLogout)
        }

        if (kind == OnlineKind.Music) {
            TvMusicPane(runtime, onPlayOnline)
        } else {
        // sort + genre chips
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SORTS.forEach { (key, label) ->
                TvTabChip(label, sortby == key && !searching) {
                    sortby = key; searching = false; query = ""; page = 1
                    result = null; load()
                }
            }
            Spacer(Modifier.width(10.dp))
            val chips = if (kind == OnlineKind.Movies) genres?.movie else genres?.series
            chips?.take(9)?.forEach { g ->
                TvTabChip(g.name, genre == g.slug && !searching) {
                    genre = g.slug; searching = false; query = ""; page = 1
                    result = null; load()
                }
            }
        }

        // search row
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(modifier = Modifier.width(430.dp)) {
                NexusField(query, { query = it }, "Search the catalog")
            }
            TvButton("Search", primary = true) {
                if (query.trim().length >= 2) {
                    searching = true; page = 1; result = null; load()
                }
            }
            if (searching) {
                TvButton("Clear") {
                    searching = false; query = ""; page = 1
                    result = null; load()
                }
            }
            if (notice != null) {
                Text(notice ?: "", color = NexusAccent, fontSize = 13.sp, maxLines = 2)
            }
        }

        when {
            loading -> LoadingState("Loading the catalog…")
            error != null -> ErrorState(error ?: "", onRetry = { load() })
            (result?.items.isNullOrEmpty()) -> EmptyState(
                if (searching) "Nothing matched \"${query.trim()}\"."
                else "The catalog answered but no titles were found.")
            else -> {
                val items = result?.items ?: emptyList()
                LazyVerticalGrid(
                    columns = GridCells.Fixed(6),
                    contentPadding = PaddingValues(horizontal = 40.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    items(items, key = { it.url }) { entry ->
                        TvFocusBox(onClick = { selected = entry }) {
                            OnlineCatalogCard(entry)
                        }
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TvButton("◀ Prev", primary = false, enabled = page > 1) { page -= 1 }
                    Text("Page $page", color = NexusMuted, fontSize = 13.sp)
                    TvButton("Next ▶", primary = false,
                             enabled = result?.hasMore == true) { page += 1 }
                }
            }
        }
        }
    }

    // ---- detail / actions dialog ----
    val entry = selected
    if (entry != null) {
        LaunchedEffect(entry) {
            detailLoading = true
            detailError = null
            detail = null
            runCatching { runtime.api.onlineItem(entry.url) }
                .onSuccess { detail = it }
                .onFailure { detailError = it.message }
            detailLoading = false
        }
        AlertDialog(
            onDismissRequest = { selected = null },
            containerColor = NexusCard,
            confirmButton = {},
            title = {
                Column {
                    Text(entry.title, color = NexusText, fontSize = 19.sp,
                         fontWeight = FontWeight.SemiBold)
                    Text(
                        listOfNotNull(entry.year?.toString(),
                            entry.rating?.let { "★ %.1f".format(it) }).joinToString("  ·  "),
                        color = NexusAccent, fontSize = 13.sp,
                    )
                }
            },
            text = {
                Column {
                    if (detailLoading) Text("Reading download options…",
                                            color = NexusMuted, fontSize = 13.sp)
                    detailError?.let {
                        Text(it, color = Color(0xFFFF8A8A), fontSize = 13.sp)
                        Spacer(Modifier.height(10.dp))
                    }
                    detail?.sections?.forEach { group ->
                        Text(group.label, color = NexusText, fontSize = 13.sp,
                             fontWeight = FontWeight.SemiBold,
                             modifier = Modifier.padding(top = 8.dp, bottom = 4.dp))
                        group.links.take(6).forEach { link ->
                            TvButton(
                                link.quality.ifBlank { link.filename.ifBlank { "Download" } }
                                    .take(60),
                                primary = false,
                            ) {
                                scope.launch {
                                    runCatching {
                                        runtime.api.onlineDownload(listOf(link.url),
                                            entry.title, viaVpn = false)
                                    }.onSuccess {
                                        notice = "Download queued (${it.route})"
                                        showQueue = true
                                    }.onFailure {
                                        notice = it.message ?: "Download failed"
                                    }
                                }
                            }
                            Spacer(Modifier.height(6.dp))
                        }
                    }
                    if (!detailLoading && detail != null &&
                        detail?.sections.isNullOrEmpty() && detailError == null) {
                        Text("No direct links were found on this page.",
                             color = NexusMuted, fontSize = 13.sp)
                    }
                    Spacer(Modifier.height(12.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        TvButton("▶  Watch here", primary = true) {
                            selected = null
                            onPlayOnline(entry.url, "direct", entry.title)
                        }
                        TvButton("Close", primary = false) { selected = null }
                    }
                }
            },
        )
    }

    // ---- download queue dialog ----
    if (showQueue) {
        AlertDialog(
            onDismissRequest = { showQueue = false },
            containerColor = NexusCard,
            confirmButton = {},
            title = { Text("Download queue", color = NexusText) },
            text = {
                Column {
                    if (queue.isEmpty()) {
                        Text("Nothing is downloading right now.",
                             color = NexusMuted, fontSize = 13.sp)
                    }
                    queue.take(10).forEach { item ->
                        Column(modifier = Modifier.padding(vertical = 6.dp)) {
                            Text(
                                item.fileName.ifBlank { item.title.ifBlank { item.url } },
                                color = NexusText, fontSize = 13.sp, maxLines = 1,
                            )
                            Text(
                                "${"%.0f".format(item.progress)}%" +
                                    (if (item.status == "active")
                                        " · ${item.speed / 1024} KB/s"
                                    else " · ${item.status}") +
                                    (if (item.route.isNotBlank()) " · ${item.route}" else ""),
                                color = NexusAccent, fontSize = 11.sp,
                            )
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    TvButton("Close", primary = false) { showQueue = false }
                }
            },
        )
    }
}

@Composable
private fun OnlineCatalogCard(entry: OnlineCatalogItem) {
    Column(
        modifier = Modifier
            .clip(RoundedCornerShape(12.dp))
            .background(NexusCard)
            .padding(6.dp),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(190.dp)
                .clip(RoundedCornerShape(9.dp))
                .background(NexusSurfaceHigh),
        ) {
            if (entry.image.isNotBlank()) {
                AsyncImage(
                    model = entry.image,
                    contentDescription = entry.title,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(entry.title, color = NexusText, fontSize = 12.sp, maxLines = 2)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(entry.year?.toString() ?: "", color = NexusMuted, fontSize = 10.sp)
            Spacer(Modifier.width(6.dp))
            entry.rating?.let {
                Text("★ %.1f".format(it), color = NexusAccent, fontSize = 10.sp)
            }
            if (entry.dubbed) {
                Spacer(Modifier.width(6.dp))
                Text("DUB", color = NexusAccent, fontSize = 9.sp, fontWeight = FontWeight.Bold)
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Persian music (Radio Javan through the NEXUS relay)
// ---------------------------------------------------------------------------
@Composable
private fun TvMusicPane(
    runtime: TvRuntime,
    onPlayOnline: (url: String, kind: String, title: String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf("") }
    var tracks by remember { mutableStateOf<List<io.nexus.cinema.core.MusicTrack>>(emptyList()) }
    var trending by remember { mutableStateOf<List<String>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }

    fun search() {
        if (query.trim().length < 2) return
        loading = true
        error = null
        scope.launch {
            runCatching { runtime.api.musicSearch(query.trim()) }
                .onSuccess {
                    tracks = it.items
                    if (it.items.isEmpty()) error = "No tracks matched."
                }
                .onFailure { error = it.message ?: "Music source unreachable" }
            loading = false
        }
    }

    LaunchedEffect(Unit) {
        runCatching { runtime.api.musicTrending() }.onSuccess { trending = it.terms }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(modifier = Modifier.width(430.dp)) {
                NexusField(query, { query = it }, "Search a Persian song or artist")
            }
            TvButton("Search", primary = true, enabled = !loading && query.trim().length >= 2) {
                search()
            }
            if (notice != null) Text(notice ?: "", color = NexusAccent, fontSize = 13.sp)
        }
        if (tracks.isEmpty() && trending.isNotEmpty() && !loading) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 44.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                trending.take(6).forEach { term ->
                    TvTabChip(term, false) { query = term; search() }
                }
            }
        }
        error?.let {
            Text(it, color = Color(0xFFFF8A8A), fontSize = 13.sp,
                 modifier = Modifier.padding(horizontal = 44.dp, vertical = 6.dp))
        }
        when {
            loading -> LoadingState("Searching…")
            else -> {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState()),
                ) {
                    if (tracks.isEmpty() && error == null) {
                        Text("Search for a song to start listening.",
                             color = NexusMuted, fontSize = 14.sp,
                             modifier = Modifier.padding(44.dp))
                    }
                    tracks.take(40).forEach { track ->
                        TvFocusBox(onClick = {
                            notice = "Connecting…"
                            scope.launch {
                                runCatching { runtime.api.musicSongHls(track.id) }
                                    .onSuccess { hls ->
                                        notice = null
                                        onPlayOnline(
                                            hls.url, hls.kind.ifBlank { "direct" },
                                            "${track.artist} - ${track.song}")
                                    }
                                    .onFailure { notice = it.message ?: "Could not play" }
                            }
                        }) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 44.dp, vertical = 6.dp),
                            ) {
                                Box(
                                    modifier = Modifier
                                        .width(64.dp)
                                        .height(64.dp)
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(NexusSurfaceHigh),
                                ) {
                                    if (track.thumbnail.isNotBlank()) {
                                        AsyncImage(track.thumbnail, null,
                                                   contentScale = ContentScale.Crop,
                                                   modifier = Modifier.fillMaxSize())
                                    }
                                }
                                Spacer(Modifier.width(14.dp))
                                Column {
                                    Text(track.song, color = NexusText, fontSize = 16.sp,
                                         maxLines = 1)
                                    Text(track.artist, color = NexusMuted, fontSize = 13.sp,
                                         maxLines = 1)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
