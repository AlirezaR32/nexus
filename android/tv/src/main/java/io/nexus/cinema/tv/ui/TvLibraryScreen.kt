package io.nexus.cinema.tv.ui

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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items as rowItems
import androidx.compose.material3.AlertDialog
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.delay

@Composable
fun TvLibraryScreen(
    runtime: TvRuntime,
    onOpen: (MediaItem) -> Unit,
    onLogout: () -> Unit,
    onPlayUrl: (String) -> Unit = {},
) {
    var all by remember { mutableStateOf<List<MediaItem>>(emptyList()) }
    var watching by remember { mutableStateOf<List<MediaItem>>(emptyList()) }
    var query by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var tick by remember { mutableIntStateOf(0) }
    var showUrlDialog by remember { mutableStateOf(false) }
    var linkUrl by remember { mutableStateOf("") }
    var linkError by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(tick) {
        loading = true
        error = null
        delay(200)
        try {
            val response = runtime.api.library(limit = 200)
            all = response.items
            watching = runCatching { runtime.api.history().continueWatching }.getOrDefault(emptyList())
        } catch (e: Exception) {
            error = e.message ?: "Could not load the library"
        } finally {
            loading = false
        }
    }

    val filtered = if (query.isBlank()) {
        all
    } else {
        all.filter {
            it.displayTitle.contains(query, ignoreCase = true) ||
                it.seriesName.contains(query, ignoreCase = true)
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 40.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("NEXUS Cinema", color = NexusText, fontSize = 26.sp, fontWeight = FontWeight.Bold)
                Text(
                    "${all.size} titles · ${runtime.store.username.ifBlank { "cinema" }}",
                    color = NexusMuted,
                    fontSize = 12.sp,
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                TvButton(text = "Play link", primary = false, onClick = { showUrlDialog = true })
                TvButton(text = "Sign out", primary = false, onClick = onLogout)
            }
        }

        NexusField(
            value = query,
            onValueChange = { query = it },
            label = "Search",
            modifier = Modifier
                .fillMaxWidth(0.55f)
                .padding(horizontal = 40.dp, vertical = 4.dp),
        )

        when {
            loading && all.isEmpty() -> LoadingState("Loading your library…")
            error != null && all.isEmpty() -> ErrorState(error ?: "", onRetry = { tick++ })
            all.isEmpty() -> EmptyState("No titles yet. Scan the media folder from the NEXUS panel.")
            else -> {
                if (query.isNotBlank()) {
                    LazyVerticalGrid(
                        columns = GridCells.Adaptive(150.dp),
                        contentPadding = PaddingValues(horizontal = 36.dp, vertical = 16.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalArrangement = Arrangement.spacedBy(14.dp),
                        modifier = Modifier.fillMaxSize(),
                    ) {
                        items(filtered, key = { it.id }) { item ->
                            TvMediaCard(item, runtime.baseUrl, onClick = { onOpen(item) })
                        }
                    }
                } else {
                    LazyColumn(
                        contentPadding = PaddingValues(bottom = 40.dp),
                        modifier = Modifier.fillMaxSize(),
                    ) {
                        if (watching.isNotEmpty()) {
                            row("Continue watching", watching, runtime, onOpen)
                        }
                        row("Movies", all.filter { it.kind == "movie" }, runtime, onOpen)
                        row("Episodes", all.filter { it.kind == "episode" }, runtime, onOpen)
                        row(
                            "Recently added",
                            all.sortedByDescending { it.createdAt ?: "" },
                            runtime,
                            onOpen,
                        )
                    }
                }
            }
        }
    }
    if (showUrlDialog) {
        AlertDialog(
            onDismissRequest = { showUrlDialog = false },
            confirmButton = {},
            title = { Text("Play a video link", color = NexusText) },
            text = {
                Column {
                    Text(
                        "Paste a direct media URL (http/https). The TV streams it without saving it to the library.",
                        color = NexusMuted,
                        fontSize = 12.sp,
                        lineHeight = 17.sp,
                    )
                    Spacer(Modifier.height(10.dp))
                    NexusField(
                        value = linkUrl,
                        onValueChange = { linkUrl = it; linkError = null },
                        label = "https://…",
                        modifier = Modifier.fillMaxWidth(),
                    )
                    if (linkError != null) {
                        Spacer(Modifier.height(8.dp))
                        Text(linkError ?: "", color = androidx.compose.material3.MaterialTheme.colorScheme.error, fontSize = 12.sp)
                    }
                    Spacer(Modifier.height(12.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        TvButton(
                            text = "Play",
                            primary = true,
                            onClick = {
                                val candidate = linkUrl.trim()
                                if (candidate.startsWith("http://") || candidate.startsWith("https://")) {
                                    showUrlDialog = false
                                    linkUrl = ""
                                    onPlayUrl(candidate)
                                } else {
                                    linkError = "The link must start with http:// or https://"
                                }
                            },
                        )
                        TvButton(text = "Cancel", primary = false, onClick = { showUrlDialog = false })
                    }
                }
            },
        )
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.row(
    title: String,
    items: List<MediaItem>,
    runtime: TvRuntime,
    onOpen: (MediaItem) -> Unit,
) {
    if (items.isEmpty()) return
    item(key = "row-$title") {
        Column(modifier = Modifier.padding(top = 18.dp)) {
            Text(
                title,
                color = NexusText,
                fontSize = 17.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(horizontal = 40.dp, vertical = 6.dp),
            )
            LazyRow(
                contentPadding = PaddingValues(horizontal = 36.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                rowItems(items.take(30), key = { "${title}-${it.id}" }) { item ->
                    TvMediaCard(
                        item = item,
                        baseUrl = runtime.baseUrl,
                        onClick = { onOpen(item) },
                        modifier = Modifier.width(150.dp),
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}
