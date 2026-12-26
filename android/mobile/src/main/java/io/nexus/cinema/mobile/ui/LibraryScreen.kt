package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.material3.AlertDialog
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.LibraryFacets
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.MediaCard
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusPill
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.delay

private const val PAGE = 48

@Composable
fun LibraryScreen(
    runtime: CinemaRuntime,
    initialGenre: String?,
    targetDeviceId: String?,
    onOpen: (MediaItem) -> Unit,
    onDevices: () -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var sort by remember { mutableStateOf("title") }
    var kind by remember { mutableStateOf("") }
    var genre by remember { mutableStateOf(initialGenre.orEmpty()) }
    var year by remember { mutableStateOf("") }
    var country by remember { mutableStateOf("") }
    var director by remember { mutableStateOf("") }
    var actor by remember { mutableStateOf("") }
    var favoritesOnly by remember { mutableStateOf(false) }
    var facets by remember { mutableStateOf(LibraryFacets()) }
    var items by remember { mutableStateOf<List<MediaItem>>(emptyList()) }
    var total by remember { mutableIntStateOf(0) }
    var limit by remember { mutableIntStateOf(PAGE) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var reloadTick by remember { mutableIntStateOf(0) }
    var showFilters by remember { mutableStateOf(false) }

    LaunchedEffect(initialGenre) {
        if (!initialGenre.isNullOrBlank()) {
            genre = initialGenre
            limit = PAGE
        }
    }

    val filtered = query.isNotBlank() || genre.isNotBlank() || year.isNotBlank() ||
        country.isNotBlank() || director.isNotBlank() || actor.isNotBlank() || favoritesOnly

    LaunchedEffect(query, sort, kind, genre, year, country, director, actor, favoritesOnly, limit, targetDeviceId, reloadTick) {
        loading = true
        error = null
        if (query.isNotBlank()) delay(300)
        try {
            // TV Shows mode: episodes grouped into one card per series so the
            // library shows shows, not hundreds of loose episodes. The server
            // /series endpoint has no people/country filters, so those fall
            // back to the flat episode list.
            val useSeries = kind == "episode" && country.isBlank() &&
                director.isBlank() && actor.isBlank() && !favoritesOnly
            val response = if (useSeries) {
                runtime.api.series(
                    query = query,
                    genre = genre,
                    year = year.toIntOrNull(),
                    sort = sort.takeIf { it != "watched" } ?: "title",
                    limit = limit,
                    offset = 0,
                )
            } else {
                runtime.api.library(
                    query = query,
                    genre = genre,
                    kind = kind,
                    year = year.toIntOrNull(),
                    country = country,
                    director = director,
                    actor = actor,
                    favorite = favoritesOnly,
                    sort = sort,
                    limit = limit,
                    offset = 0,
                )
            }
            items = response.items
            total = response.total
            facets = response.facets
        } catch (e: Exception) {
            error = e.message ?: "Could not load the library"
        } finally {
            loading = false
        }
    }

    fun clearFilters() {
        genre = ""
        year = ""
        country = ""
        director = ""
        actor = ""
        favoritesOnly = false
        limit = PAGE
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Library", color = NexusText, fontSize = 23.sp, fontWeight = FontWeight.Bold)
                Text(
                    if (targetDeviceId != null) "Choose a title to play on the TV"
                    else "$total titles · Movies & TV shows",
                    color = NexusMuted,
                    fontSize = 11.sp,
                )
            }
            if (targetDeviceId != null) {
                Text(
                    "TV",
                    color = NexusAccent,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier
                        .clickable(onClick = onDevices)
                        .padding(horizontal = 8.dp, vertical = 6.dp),
                )
            }
        }

        NexusField(
            value = query,
            onValueChange = { query = it; limit = PAGE },
            label = "Search movies, series, actors…",
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        )

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 10.dp)
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            NexusPill("All", kind == "" && !favoritesOnly) {
                kind = ""; favoritesOnly = false; limit = PAGE
            }
            NexusPill("Movies", kind == "movie" && !favoritesOnly) {
                kind = "movie"; favoritesOnly = false; limit = PAGE
            }
            NexusPill("TV Shows", kind == "episode" && !favoritesOnly) {
                kind = "episode"; favoritesOnly = false; country = ""; director = ""; actor = ""; limit = PAGE
            }
            NexusPill("♥ Favorites", favoritesOnly) {
                favoritesOnly = !favoritesOnly; limit = PAGE
            }
            NexusPill("Filters" + if (filtered) " •" else "", showFilters) { showFilters = true }
            NexusPill("Title", sort == "title") { sort = "title"; limit = PAGE }
            NexusPill("Recent", sort == "added") { sort = "added"; limit = PAGE }
            NexusPill("Year", sort == "year") { sort = "year"; limit = PAGE }
            NexusPill("Rating", sort == "rating") { sort = "rating"; limit = PAGE }
            NexusPill("Most watched", sort == "watched") { sort = "watched"; limit = PAGE }
        }

        if (filtered) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 2.dp)
                    .horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val labels = buildList {
                    if (genre.isNotBlank()) add("Genre: ${genre.replaceFirstChar { it.uppercase() }}")
                    if (year.isNotBlank()) add("Year: $year")
                    if (country.isNotBlank()) add("Country: ${country.replaceFirstChar { it.uppercase() }}")
                    if (director.isNotBlank()) add("Director: $director")
                    if (actor.isNotBlank()) add("Actor: $actor")
                    if (favoritesOnly) add("Favorites")
                }
                labels.forEach { label ->
                    Text(
                        label,
                        color = NexusAccent,
                        fontSize = 11.sp,
                        modifier = Modifier
                            .background(Color(0xFF0E2B2B), RoundedCornerShape(10.dp))
                            .padding(horizontal = 10.dp, vertical = 5.dp),
                    )
                }
                Text(
                    "Clear",
                    color = NexusText,
                    fontSize = 11.sp,
                    modifier = Modifier
                        .clickable { clearFilters() }
                        .padding(horizontal = 8.dp, vertical = 5.dp),
                )
            }
        }

        when {
            loading && items.isEmpty() -> LoadingState("Loading your library…")
            error != null && items.isEmpty() -> ErrorState(error ?: "", onRetry = { reloadTick++ })
            items.isEmpty() -> EmptyState(
                if (filtered) "No titles match these filters."
                else "No titles yet. Scan your media folder from the NEXUS Cinema page on the server."
            )
            else -> LazyVerticalGrid(
                columns = GridCells.Adaptive(minSize = 108.dp),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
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
                                text = if (loading) "Loading…" else "Load more (${items.size} / $total)",
                                primary = false,
                                enabled = !loading,
                                onClick = { limit += PAGE },
                            )
                        }
                    }
                }
            }
        }
    }

    if (showFilters) {
        FilterDialog(
            facets = facets,
            genre = genre, year = year, country = country, director = director, actor = actor,
            onGenre = { genre = it; limit = PAGE },
            onYear = { year = it; limit = PAGE },
            onCountry = { country = it; limit = PAGE },
            onDirector = { director = it; limit = PAGE },
            onActor = { actor = it; limit = PAGE },
            onClear = { clearFilters() },
            onClose = { showFilters = false },
        )
    }
}

@Composable
private fun FilterDialog(
    facets: LibraryFacets,
    genre: String, year: String, country: String, director: String, actor: String,
    onGenre: (String) -> Unit,
    onYear: (String) -> Unit,
    onCountry: (String) -> Unit,
    onDirector: (String) -> Unit,
    onActor: (String) -> Unit,
    onClear: () -> Unit,
    onClose: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onClose,
        containerColor = io.nexus.cinema.core.NexusSurfaceHigh,
        title = { Text("Filters", color = NexusText, fontWeight = FontWeight.SemiBold) },
        confirmButton = {
            TextButton(onClick = onClose) { Text("Done", color = NexusAccent) }
        },
        dismissButton = {
            TextButton(onClick = onClear) { Text("Clear all", color = NexusMuted) }
        },
        text = {
            Column(modifier = Modifier.heightIn(max = 430.dp).verticalScroll(rememberScrollState())) {
                FilterGroup(
                    title = "Genre",
                    options = facets.genreNames.map { it.replaceFirstChar { c -> c.uppercase() } },
                    selected = genre,
                    onSelect = { onGenre(if (it.lowercase() == genre) "" else it.lowercase()) },
                )
                FilterGroup(
                    title = "Year",
                    options = facets.yearLabels,
                    selected = year,
                    onSelect = { onYear(if (it == year) "" else it) },
                )
                FilterGroup(
                    title = "Country",
                    options = facets.countryNames.map { it.replaceFirstChar { c -> c.uppercase() } },
                    selected = country,
                    onSelect = { onCountry(if (it == country) "" else it.lowercase()) },
                )
                FilterGroup(
                    title = "Director",
                    options = facets.directorNames,
                    selected = director,
                    onSelect = { onDirector(if (it == director) "" else it) },
                )
                FilterGroup(
                    title = "Actor",
                    options = facets.actorNames,
                    selected = actor,
                    onSelect = { onActor(if (it == actor) "" else it) },
                )
                if (facets.directorNames.isEmpty() && facets.actorNames.isEmpty()) {
                    Text(
                        "Director, actor and country filters appear after metadata is fetched from TMDB on the server.",
                        color = NexusMuted,
                        fontSize = 11.sp,
                        lineHeight = 16.sp,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
            }
        },
    )
}

@Composable
private fun FilterGroup(
    title: String,
    options: List<String>,
    selected: String,
    onSelect: (String) -> Unit,
) {
    if (options.isEmpty()) return
    Column(modifier = Modifier.padding(bottom = 10.dp)) {
        Text(title, color = NexusMuted, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(6.dp))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            options.forEach { option ->
                NexusPill(
                    text = option,
                    selected = option.equals(selected, ignoreCase = true),
                    onClick = { onSelect(option) },
                )
            }
        }
    }
}
