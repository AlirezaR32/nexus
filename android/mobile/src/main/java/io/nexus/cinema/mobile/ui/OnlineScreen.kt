package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items as lazyItems
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.DeviceInfo
import io.nexus.cinema.core.ExplorerInfo
import io.nexus.cinema.core.ExplorerLink
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MusicTrack
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusCard
import io.nexus.cinema.core.NexusDanger
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusGold
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusPill
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.OnlineCatalogItem
import io.nexus.cinema.core.OnlineCatalogResponse
import io.nexus.cinema.core.OnlineDownloadItem
import io.nexus.cinema.core.OnlineGenresResponse
import io.nexus.cinema.core.OnlinePostDetails
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private enum class OnlineTab(val label: String) {
    Catalog("Catalog"), Search("Search"), Music("Music"), Link("Paste link")
}

private enum class CatalogKind(val label: String) { Movies("Movies"), Series("Series") }
private val SORTS = listOf("newest" to "Newest", "popular" to "Popular",
    "imdb_rate" to "Top IMDb", "release" to "Release")

/**
 * The Online hub: browse the Film2Media catalog, watch through the server
 * relay, download into the local library, search, listen to Persian music and
 * still paste raw links when needed.
 */
@Composable
fun OnlineScreen(
    runtime: CinemaRuntime,
    onPlayHere: (String, String, String) -> Unit,
    onSentToTv: (String) -> Unit,
) {
    var tab by remember { mutableStateOf(OnlineTab.Catalog) }
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OnlineTab.entries.forEach { t ->
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(18.dp))
                        .background(if (tab == t) NexusAccent else NexusCard)
                        .clickable { tab = t }
                        .padding(horizontal = 14.dp, vertical = 8.dp),
                ) {
                    Text(t.label,
                         color = if (tab == t) Color(0xFF04100F) else NexusText,
                         fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
        when (tab) {
            OnlineTab.Catalog -> CatalogPane(runtime, initialSearch = "", searching = false,
                onPlayHere, onSentToTv)
            OnlineTab.Search -> CatalogPane(runtime, initialSearch = "", searching = true,
                onPlayHere, onSentToTv)
            OnlineTab.Music -> MusicPane(runtime, onPlayHere)
            OnlineTab.Link -> LinkPane(runtime, onPlayHere, onSentToTv)
        }
    }
}

// ---------------------------------------------------------------------------
// Catalog (browse + search share one grid)
// ---------------------------------------------------------------------------
@Composable
private fun CatalogPane(
    runtime: CinemaRuntime,
    initialSearch: String,
    searching: Boolean,
    onPlayHere: (String, String, String) -> Unit,
    onSentToTv: (String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var kind by remember { mutableStateOf(CatalogKind.Movies) }
    var sortby by remember { mutableStateOf("newest") }
    var genre by remember { mutableStateOf("") }
    var page by remember { mutableIntStateOf(1) }
    var query by remember { mutableStateOf(initialSearch) }
    var isSearch by remember { mutableStateOf(searching) }
    var result by remember { mutableStateOf<OnlineCatalogResponse?>(null) }
    var genres by remember { mutableStateOf<OnlineGenresResponse?>(null) }
    var loading by remember { mutableStateOf(true) }
    var loadingMore by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var selected by remember { mutableStateOf<OnlineCatalogItem?>(null) }
    var detail by remember { mutableStateOf<OnlinePostDetails?>(null) }
    var detailLoading by remember { mutableStateOf(false) }
    var detailError by remember { mutableStateOf<String?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var showDevicePicker by remember { mutableStateOf(false) }
    var pendingPlayUrl by remember { mutableStateOf<String?>(null) }
    var pendingPlayTitle by remember { mutableStateOf<String?>(null) }
    var devices by remember { mutableStateOf<List<DeviceInfo>>(emptyList()) }

    val kindParam = when (kind) {
        CatalogKind.Movies -> "movie"
        CatalogKind.Series -> "series"
    }

    fun load(reset: Boolean) {
        scope.launch {
            if (reset) loading = true else loadingMore = true
            error = null
            runCatching {
                if (isSearch && query.trim().length >= 2) {
                    runtime.api.onlineSearch(query.trim(), page)
                } else {
                    runtime.api.onlineBrowse(kindParam, genre, sortby, page)
                }
            }.onSuccess { fresh ->
                result = if (reset || result == null) fresh
                else fresh.copy(items = (result?.items ?: emptyList()) + fresh.items)
            }.onFailure { if (reset) error = it.message ?: "Catalog unreachable" }
            loading = false
            loadingMore = false
        }
    }

    LaunchedEffect(Unit) {
        runCatching { runtime.api.devices() }.onSuccess { devices = it.devices }
    }
    LaunchedEffect(isSearch, kind, sortby, genre, page) { load(reset = true) }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            CatalogKind.entries.forEach { k ->
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(16.dp))
                        .background(if (kind == k && !isSearch) Color(0xFF123A3A) else NexusCard)
                        .clickable { kind = k; isSearch = false; page = 1; result = null }
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                ) { Text(k.label, color = NexusText, fontSize = 11.sp) }
            }
            NexusField(query, { query = it }, "Search", modifier = Modifier.width(180.dp))
            NexusButton("Go", onClick = {
                isSearch = true; page = 1; result = null
            }, enabled = query.trim().length >= 2)
        }
        Spacer(Modifier.height(8.dp))
        LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            lazyItems(SORTS) { (key, label) ->
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(14.dp))
                        .background(if (sortby == key && !isSearch) NexusAccent else NexusCard)
                        .clickable { sortby = key; isSearch = false; page = 1; result = null }
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                ) {
                    Text(label,
                         color = if (sortby == key && !isSearch) Color(0xFF04100F) else NexusText,
                         fontSize = 11.sp)
                }
            }
            val chips = if (kind == CatalogKind.Movies) genres?.movie else genres?.series
            chips?.take(14)?.forEach { g ->
                lazyItems(listOf(g.slug)) { slug ->
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(14.dp))
                            .background(if (genre == slug && !isSearch) NexusAccent else NexusCard)
                            .clickable { genre = slug; isSearch = false; page = 1; result = null }
                            .padding(horizontal = 12.dp, vertical = 6.dp),
                    ) {
                        Text(g.name,
                             color = if (genre == slug && !isSearch) Color(0xFF04100F) else NexusText,
                             fontSize = 11.sp)
                    }
                }
            }
        }
        LaunchedEffect(Unit) {
            runCatching { runtime.api.onlineGenres() }.onSuccess { genres = it }
        }

        when {
            loading && result == null -> LoadingPane("Loading the catalog…")
            error != null -> ErrorPane(error ?: "", retry = { load(reset = true) })
            result?.items.isNullOrEmpty() -> EmptyPane(
                if (isSearch) "Nothing matched \"${query.trim()}\"." else "No titles found.")
            else -> LazyVerticalGrid(
                columns = GridCells.Fixed(3),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                items(result?.items ?: emptyList(), key = { it.url }) { entry ->
                    CatalogCard(entry) { selected = entry }
                }
                item("footer") {
                    Column(horizontalAlignment = Alignment.CenterHorizontally,
                           modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
                        if (result?.hasMore == true && !loadingMore) {
                            NexusButton("Load more", onClick = { page += 1 })
                        }
                        if (loadingMore) Text("Loading more…", color = NexusMuted, fontSize = 11.sp)
                    }
                }
            }
        }
        notice?.let {
            Text(it, color = NexusAccent, fontSize = 11.sp,
                 modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
        }
    }

    // ---- item dialog: quality groups + actions ----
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
            containerColor = NexusSurfaceHigh,
            confirmButton = {},
            title = {
                Text("${entry.title}${entry.year?.let { " ($it)" } ?: ""}",
                     color = NexusText, fontSize = 17.sp, maxLines = 2)
            },
            text = {
                Column(modifier = Modifier.verticalScroll(rememberScrollState())) {
                    entry.rating?.let { Text("★ %.1f".format(it), color = NexusGold, fontSize = 12.sp) }
                    if (detailLoading) Text("Reading download options…",
                                            color = NexusMuted, fontSize = 12.sp)
                    detailError?.let {
                        Text(it, color = NexusDanger, fontSize = 12.sp)
                        Spacer(Modifier.height(8.dp))
                    }
                    detail?.sections?.forEach { group ->
                        Text(group.label, color = NexusText, fontSize = 13.sp,
                             fontWeight = FontWeight.SemiBold,
                             modifier = Modifier.padding(top = 10.dp, bottom = 4.dp))
                        group.links.take(8).forEach { link ->
                            Row(verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.padding(vertical = 3.dp)) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(link.quality.ifBlank { link.filename.ifBlank { "Download" } }
                                             .take(46),
                                         color = NexusText, fontSize = 12.sp, maxLines = 1)
                                    if (link.encoder.isNotBlank()) {
                                        Text(link.encoder.take(30), color = NexusMuted,
                                             fontSize = 10.sp, maxLines = 1)
                                    }
                                }
                                Text("▶",
                                     color = NexusAccent, fontSize = 15.sp,
                                     modifier = Modifier
                                         .clickable {
                                             pendingPlayUrl = link.url
                                             pendingPlayTitle = entry.title
                                             showDevicePicker = true
                                         }
                                         .padding(horizontal = 10.dp, vertical = 6.dp),
                                )
                                Text("⬇",
                                     color = NexusAccent, fontSize = 15.sp,
                                     modifier = Modifier
                                         .clickable {
                                             scope.launch {
                                                 runCatching {
                                                     runtime.api.onlineDownload(
                                                         listOf(link.url), entry.title, false)
                                                 }.onSuccess {
                                                     notice = "Download queued (${it.route})"
                                                 }.onFailure {
                                                     notice = it.message ?: "Download failed"
                                                 }
                                             }
                                         }
                                         .padding(horizontal = 10.dp, vertical = 6.dp),
                                )
                            }
                        }
                    }
                    if (!detailLoading && detail != null &&
                        detail?.sections.isNullOrEmpty() && detailError == null) {
                        Text("No direct links were found on this page.",
                             color = NexusMuted, fontSize = 12.sp)
                    }
                }
            },
            dismissButton = {
                TextButton(onClick = { selected = null }) { Text("Close", color = NexusMuted) }
            },
        )
    }

    // ---- play/send device picker ----
    if (showDevicePicker) {
        val approved = devices.filter { it.kind == "tv" && it.status == "approved" }
        AlertDialog(
            onDismissRequest = { showDevicePicker = false },
            containerColor = NexusSurfaceHigh,
            confirmButton = {},
            title = { Text("Play or send", color = NexusText) },
            text = {
                Column {
                    NexusButton("▶  Watch on this phone", modifier = Modifier.fillMaxWidth(), onClick = {
                        showDevicePicker = false
                        pendingPlayUrl?.let { url ->
                            onPlayHere(url, "direct", pendingPlayTitle ?: "Online video")
                        }
                    })
                    Spacer(Modifier.height(8.dp))
                    Text("Send to TV:", color = NexusMuted, fontSize = 11.sp)
                    approved.forEach { device ->
                        Text(
                            "${device.name.ifBlank { "Android TV" }}" +
                                if (device.online) "  · connected" else "",
                            color = NexusText, fontSize = 14.sp,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    val url = pendingPlayUrl
                                    val title = pendingPlayTitle ?: "Online video"
                                    showDevicePicker = false
                                    if (url != null) {
                                        scope.launch {
                                            runCatching {
                                                runtime.api.sendOnline(url, title, device.id)
                                            }.onSuccess { onSentToTv(device.id) }
                                                .onFailure { notice = it.message }
                                        }
                                    }
                                }
                                .padding(vertical = 10.dp),
                        )
                    }
                    if (approved.isEmpty()) {
                        Text("No paired TV yet. Pair one from the TV tab.",
                             color = NexusMuted, fontSize = 12.sp)
                    }
                }
            },
            dismissButton = {
                TextButton(onClick = { showDevicePicker = false }) {
                    Text("Cancel", color = NexusMuted)
                }
            },
        )
    }
}

private fun OnlineCatalogItem.pageHash(): String = url.substringAfterLast('/')

// ---------------------------------------------------------------------------
// Music (Radio Javan)
// ---------------------------------------------------------------------------
@Composable
private fun MusicPane(runtime: CinemaRuntime, onPlayHere: (String, String, String) -> Unit) {
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf("") }
    var tracks by remember { mutableStateOf<List<MusicTrack>>(emptyList()) }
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
                .onSuccess { tracks = it.items; if (it.items.isEmpty()) error = "No tracks matched." }
                .onFailure { error = it.message ?: "Music source unreachable" }
            loading = false
        }
    }

    LaunchedEffect(Unit) {
        runCatching { runtime.api.musicTrending() }.onSuccess { trending = it.terms }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Column(modifier = Modifier.padding(horizontal = 16.dp)) {
            Text("Persian Music", color = NexusText, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Text("Streamed from Radio Javan through your NEXUS server.", color = NexusMuted, fontSize = 11.sp)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                NexusField(query, { query = it }, "Song or artist",
                           modifier = Modifier.weight(1f))
                NexusButton("Search", onClick = { search() },
                           enabled = !loading && query.trim().length >= 2)
            }
            if (trending.isNotEmpty() && tracks.isEmpty()) {
                Spacer(Modifier.height(8.dp))
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    lazyItems(trending.take(10)) { term ->
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(14.dp))
                                .background(NexusCard)
                                .clickable { query = term; search() }
                                .padding(horizontal = 12.dp, vertical = 6.dp),
                        ) { Text(term, color = NexusText, fontSize = 11.sp) }
                    }
                }
            }
            error?.let { Text(it, color = NexusDanger, fontSize = 12.sp,
                              modifier = Modifier.padding(top = 8.dp)) }
            notice?.let { Text(it, color = NexusAccent, fontSize = 11.sp,
                               modifier = Modifier.padding(top = 4.dp)) }
        }
        Spacer(Modifier.height(8.dp))
        if (loading) {
            LoadingPane("Searching…")
        } else {
            Column(modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())) {
                tracks.forEach { track ->
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 4.dp)
                            .clip(RoundedCornerShape(14.dp))
                            .background(NexusCard)
                            .clickable {
                                notice = "Connecting…"
                                scope.launch {
                                    runCatching { runtime.api.musicSongHls(track.id) }
                                        .onSuccess { hls ->
                                            notice = null
                                            onPlayHere(hls.url, hls.kind.ifBlank { "direct" },
                                                       "${track.artist} - ${track.song}")
                                        }
                                        .onFailure { notice = it.message ?: "Could not play" }
                                }
                            }
                            .padding(10.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(44.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .background(NexusSurfaceHigh),
                        ) {
                            if (track.thumbnail.isNotBlank()) {
                                AsyncImage(track.thumbnail, null,
                                           contentScale = ContentScale.Crop,
                                           modifier = Modifier.fillMaxSize())
                            }
                        }
                        Spacer(Modifier.width(10.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(track.song, color = NexusText, fontSize = 13.sp, maxLines = 1)
                            Text(track.artist, color = NexusMuted, fontSize = 11.sp, maxLines = 1)
                        }
                        Text("▶", color = NexusAccent, fontSize = 16.sp)
                    }
                }
                if (tracks.isEmpty() && error == null) {
                    Text("Search for a song to start listening.",
                         color = NexusMuted, fontSize = 12.sp,
                         modifier = Modifier.padding(16.dp))
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Paste-link explorer (unchanged behaviour, tabbed)
// ---------------------------------------------------------------------------
@Composable
private fun LinkPane(
    runtime: CinemaRuntime,
    onPlayHere: (String, String, String) -> Unit,
    onSentToTv: (String) -> Unit,
) {
    var url by remember { mutableStateOf("") }
    var title by remember { mutableStateOf("") }
    var info by remember { mutableStateOf<ExplorerInfo?>(null) }
    var links by remember { mutableStateOf<List<ExplorerLink>>(emptyList()) }
    var devices by remember { mutableStateOf<List<DeviceInfo>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var showPicker by remember { mutableStateOf(false) }
    var tick by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(tick) {
        runCatching { runtime.api.explorerLinks() }.onSuccess { links = it.links }
        runCatching { runtime.api.devices() }.onSuccess { devices = it.devices }
    }

    fun checkUrl() {
        if (url.isBlank()) return
        busy = true
        error = null
        info = null
        scope.launch {
            try {
                info = runtime.api.explorerCheck(url, title)
                tick++
            } catch (e: Exception) {
                error = e.message ?: "Could not check this link"
            } finally {
                busy = false
            }
        }
    }

    fun sendToTv(deviceId: String) {
        val current = info ?: return
        val streamTitle = title.ifBlank { current.filename }.ifBlank { "Online stream" }
        busy = true
        scope.launch {
            try {
                runtime.api.sendOnline(current.url, streamTitle, deviceId)
                showPicker = false
                onSentToTv(deviceId)
            } catch (e: Exception) {
                error = e.message ?: "Could not send the link to the TV"
            } finally {
                busy = false
            }
        }
    }

    fun sendClick() {
        val current = info
        if (current == null) {
            error = "Check the link first."
            return
        }
        val approved = devices.filter { it.kind == "tv" && it.status == "approved" }
        when {
            approved.isEmpty() -> error = "No paired TV is available. Pair a TV from the TV tab."
            approved.size == 1 -> sendToTv(approved.first().id)
            else -> showPicker = true
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(bottom = 28.dp),
    ) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp)) {
            Text("Paste a direct video or HLS link to play it here or send it to your TV.",
                 color = NexusMuted, fontSize = 11.sp, lineHeight = 16.sp)
        }
        Column(
            modifier = Modifier
                .padding(horizontal = 16.dp)
                .fillMaxWidth()
                .clip(RoundedCornerShape(16.dp))
                .background(NexusCard)
                .padding(14.dp),
        ) {
            NexusField(
                value = url,
                onValueChange = { url = it.trim(); info = null },
                label = "Stream URL (http/https, .mp4, .m3u8)",
                modifier = Modifier.fillMaxWidth(),
                keyboardType = KeyboardType.Uri,
            )
            Spacer(Modifier.height(8.dp))
            NexusField(
                value = title,
                onValueChange = { title = it },
                label = "Title (optional)",
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                NexusButton(
                    text = if (busy) "Checking…" else "Check link",
                    enabled = !busy && url.isNotBlank(),
                    onClick = { checkUrl() },
                    modifier = Modifier.weight(1f),
                )
                NexusButton(
                    text = "▣ Send to TV",
                    primary = false,
                    enabled = !busy && info != null,
                    onClick = { sendClick() },
                    modifier = Modifier.weight(1f),
                )
            }
            if (info != null) {
                Spacer(Modifier.height(10.dp))
                val current = info!!
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .background(NexusSurfaceHigh)
                        .padding(12.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            when (current.kind) {
                                "hls" -> "HLS stream"
                                "dash" -> "DASH stream"
                                else -> "Direct video"
                            },
                            color = NexusAccent,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(Modifier.width(8.dp))
                        if (current.contentType.isNotBlank()) {
                            Text(current.contentType, color = NexusMuted, fontSize = 11.sp,
                                 maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    if (current.filename.isNotBlank()) {
                        Text(current.filename, color = NexusText, fontSize = 12.sp,
                             modifier = Modifier.padding(top = 3.dp))
                    }
                    Text(
                        buildString {
                            if (current.contentLength > 0) append(Format.size(current.contentLength))
                            if (current.acceptsRanges) {
                                if (isNotEmpty()) append(" · ")
                                append("seek supported (HTTP Range)")
                            }
                        },
                        color = NexusMuted,
                        fontSize = 11.sp,
                        modifier = Modifier.padding(top = 2.dp),
                    )
                    Spacer(Modifier.height(8.dp))
                    NexusButton(
                        text = "▶  Play on this phone",
                        onClick = {
                            onPlayHere(
                                current.url,
                                current.kind,
                                title.ifBlank { current.filename }.ifBlank { "Online stream" },
                            )
                        },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
            if (error != null) {
                Spacer(Modifier.height(8.dp))
                Text(error ?: "", color = NexusDanger, fontSize = 12.sp, lineHeight = 17.sp)
            }
        }

        if (links.isNotEmpty()) {
            Text(
                "Recent links",
                color = NexusText, fontSize = 16.sp, fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(start = 16.dp, end = 12.dp, top = 14.dp, bottom = 6.dp),
            )
            links.forEach { link ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 4.dp)
                        .clip(RoundedCornerShape(14.dp))
                        .background(NexusCard)
                        .clickable {
                            url = link.url
                            title = link.title
                            info = null
                            error = null
                        }
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            link.title.ifBlank { link.url },
                            color = NexusText,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            link.kind.uppercase() + " · " + link.url,
                            color = NexusMuted,
                            fontSize = 10.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    Text(
                        if (link.favorite) "♥" else "♡",
                        color = if (link.favorite) NexusGold else NexusMuted,
                        fontSize = 18.sp,
                        modifier = Modifier
                            .clickable {
                                scope.launch {
                                    runCatching { runtime.api.explorerFavorite(link.id, !link.favorite) }
                                    tick++
                                }
                            }
                            .padding(horizontal = 8.dp, vertical = 4.dp),
                    )
                    Text(
                        "✕",
                        color = NexusMuted,
                        fontSize = 13.sp,
                        modifier = Modifier
                            .clickable {
                                scope.launch {
                                    runCatching { runtime.api.explorerDelete(link.id) }
                                    tick++
                                }
                            }
                            .padding(horizontal = 6.dp, vertical = 4.dp),
                    )
                }
            }
        }
    }

    if (showPicker) {
        val approved = devices.filter { it.kind == "tv" && it.status == "approved" }
        AlertDialog(
            onDismissRequest = { showPicker = false },
            containerColor = NexusSurfaceHigh,
            confirmButton = {},
            title = { Text("Send to TV", color = NexusText) },
            text = {
                Column {
                    approved.forEach { device ->
                        Text(
                            device.name.ifBlank { "Android TV" },
                            color = NexusText,
                            fontSize = 14.sp,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { sendToTv(device.id) }
                                .padding(vertical = 10.dp),
                        )
                    }
                }
            },
            dismissButton = {
                TextButton(onClick = { showPicker = false }) { Text("Cancel", color = NexusMuted) }
            },
        )
    }
}

// ---------------------------------------------------------------------------
// small local helpers
// ---------------------------------------------------------------------------
@Composable
private fun LoadingPane(message: String) {
    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) { Text(message, color = NexusMuted, fontSize = 13.sp) }
}

@Composable
private fun ErrorPane(message: String, retry: () -> Unit) {
    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(message, color = NexusDanger, fontSize = 13.sp)
        Spacer(Modifier.height(10.dp))
        NexusButton("Try again", primary = false, onClick = retry)
    }
}

@Composable
private fun EmptyPane(message: String) {
    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) { Text(message, color = NexusMuted, fontSize = 13.sp) }
}

@Composable
private fun CatalogCard(entry: OnlineCatalogItem, onClick: () -> Unit) {
    Column(
        modifier = Modifier
            .clip(RoundedCornerShape(12.dp))
            .background(NexusCard)
            .clickable(onClick = onClick)
            .padding(6.dp),
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(160.dp)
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
        Text(entry.title, color = NexusText, fontSize = 11.sp, maxLines = 2)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(entry.year?.toString() ?: "", color = NexusMuted, fontSize = 9.sp)
            Spacer(Modifier.width(5.dp))
            entry.rating?.let { Text("★ %.1f".format(it), color = NexusAccent, fontSize = 9.sp) }
            if (entry.dubbed) {
                Spacer(Modifier.width(4.dp))
                Text("DUB", color = NexusAccent, fontSize = 8.sp, fontWeight = FontWeight.Bold)
            }
        }
    }
}
