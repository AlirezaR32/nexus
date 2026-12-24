package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items as rowItems
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.MediaCard
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.delay

private const val PAGE = 48

@Composable
fun LibraryScreen(
    runtime: CinemaRuntime,
    targetDeviceId: String?,
    onOpen: (MediaItem) -> Unit,
    onDevices: () -> Unit,
    onLogout: () -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var sort by remember { mutableStateOf("title") }
    var kind by remember { mutableStateOf("") }
    var genre by remember { mutableStateOf("") }
    var genreNames by remember { mutableStateOf<List<String>>(emptyList()) }
    var items by remember { mutableStateOf<List<MediaItem>>(emptyList()) }
    var total by remember { mutableIntStateOf(0) }
    var limit by remember { mutableIntStateOf(PAGE) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var watching by remember { mutableStateOf<List<MediaItem>>(emptyList()) }
    var reloadTick by remember { mutableIntStateOf(0) }

    LaunchedEffect(query, sort, kind, genre, targetDeviceId, reloadTick) {
        loading = true
        error = null
        delay(250)
        try {
            val response = runtime.api.library(
                query = query,
                genre = genre,
                kind = kind,
                sort = sort,
                limit = limit,
                offset = 0,
            )
            items = response.items
            total = response.total
            genreNames = response.facets.genreNames
            if (watching.isEmpty()) {
                watching = runCatching { runtime.api.history().continueWatching }.getOrDefault(emptyList())
            }
        } catch (e: Exception) {
            error = e.message ?: "Could not load the library"
        } finally {
            loading = false
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Library", color = NexusText, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                Text(
                    if (targetDeviceId != null) "Choose a title to play on the TV"
                    else "$total titles · ${runtime.store.username.ifBlank { "cinema" }}",
                    color = NexusMuted,
                    fontSize = 11.sp,
                )
            }
            TextButton(onClick = onDevices) { Text("TV", color = NexusText) }
            TextButton(onClick = onLogout) { Text("Sign out", color = NexusMuted) }
        }

        if (targetDeviceId != null) {
            Text(
                "TV mode: tapping a title opens its detail page with Play on TV.",
                color = NexusAccent,
                fontSize = 11.sp,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
        }

        NexusField(
            value = query,
            onValueChange = { query = it },
            label = "Search the library",
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 6.dp),
        )

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SortChip("Title", sort == "title") { sort = "title" }
            SortChip("Recent", sort == "added") { sort = "added" }
            SortChip("Year", sort == "year") { sort = "year" }
        }

        // Category: movies or series episodes.
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SortChip("All", kind == "") { kind = ""; limit = PAGE }
            SortChip("Movies", kind == "movie") { kind = "movie"; limit = PAGE }
            SortChip("Series", kind == "episode") { kind = "episode"; limit = PAGE }
        }

        // Genre chips come from the library facets on the server.
        if (genreNames.isNotEmpty()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 2.dp)
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                SortChip("All genres", genre == "") { genre = ""; limit = PAGE }
                genreNames.forEach { name ->
                    val label = name.replaceFirstChar { it.uppercase() }
                    SortChip(label, genre.equals(name, ignoreCase = true)) {
                        genre = name
                        limit = PAGE
                    }
                }
            }
        }

        when {
            loading && items.isEmpty() -> LoadingState("Loading your library…")
            error != null && items.isEmpty() -> ErrorState(error ?: "", onRetry = { reloadTick++ })
            items.isEmpty() -> EmptyState(
                "No titles yet. On the server, open NEXUS → Cinema and scan your media folder."
            )
            else -> LazyVerticalGrid(
                columns = GridCells.Adaptive(minSize = 108.dp),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                if (watching.isNotEmpty()) {
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        Column {
                            Text(
                                "Continue watching",
                                color = NexusText,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.padding(horizontal = 4.dp, vertical = 6.dp),
                            )
                            LazyRow(
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                contentPadding = PaddingValues(horizontal = 4.dp),
                            ) {
                                rowItems(watching, key = { "w${it.id}" }) { item ->
                                    MediaCard(
                                        item = item,
                                        onClick = { onOpen(item) },
                                        baseUrl = runtime.baseUrl,
                                        modifier = Modifier.width(104.dp),
                                    )
                                }
                            }
                            Spacer(Modifier.height(8.dp))
                        }
                    }
                }
                items(items, key = { it.id }) { item ->
                    MediaCard(
                        item = item,
                        onClick = { onOpen(item) },
                        baseUrl = runtime.baseUrl,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                if (items.size < total) {
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        Column(
                            modifier = Modifier.fillMaxWidth().padding(12.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            NexusButton(
                                text = "Load more (${items.size} / $total)",
                                primary = false,
                                onClick = {
                                    limit += PAGE
                                    reloadTick++
                                },
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SortChip(label: String, selected: Boolean, onClick: () -> Unit) {
    FilterChip(
        selected = selected,
        onClick = onClick,
        label = { Text(label, fontSize = 11.sp) },
        colors = FilterChipDefaults.filterChipColors(
            containerColor = NexusBackground,
            labelColor = NexusMuted,
            selectedContainerColor = NexusAccent,
            selectedLabelColor = NexusBackground,
        ),
    )
}
