package io.nexus.cinema.mobile.ui

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import io.nexus.cinema.core.DeviceInfo
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaCard
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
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
import io.nexus.cinema.core.SectionTitle
import io.nexus.cinema.core.SubtitleResult
import io.nexus.cinema.core.SubtitleSelectRequest
import io.nexus.cinema.core.absoluteBackdrop
import io.nexus.cinema.core.absolutePoster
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
    onOpenItem: (MediaItem) -> Unit,
) {
    var detail by remember(item.id) { mutableStateOf(item) }
    var devices by remember { mutableStateOf<List<DeviceInfo>>(emptyList()) }
    var showPicker by remember { mutableStateOf(false) }
    var showSubtitles by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var uploadingSubtitle by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current

    // Import a subtitle file from this phone (e.g. downloaded .srt): the file
    // is stored on the server and becomes selectable on every device,
    // including the TV after a transfer.
    val subtitlePicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri: Uri? ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            uploadingSubtitle = true
            error = null
            notice = null
            try {
                val name = queryDisplayName(context, uri) ?: "subtitle.srt"
                val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                    ?: throw IllegalStateException("Could not read the selected file")
                detail = runtime.api.uploadSubtitle(detail.id, name, bytes)
                notice = "Subtitle attached: $name. It is now selectable on the TV too."
            } catch (e: Exception) {
                error = e.message ?: "Subtitle import failed"
            } finally {
                uploadingSubtitle = false
            }
        }
    }

    LaunchedEffect(item.id) {
        runCatching { runtime.api.media(item.id) }.onSuccess { detail = it }
        runCatching { runtime.api.devices() }.onSuccess { devices = it.devices }
    }

    fun startOnTv(deviceId: String) {
        scope.launch {
            busy = true
            error = null
            try {
                runtime.api.createSession(
                    mediaId = detail.id,
                    deviceId = deviceId,
                    positionSeconds = detail.resumePositionSeconds,
                )
                showPicker = false
                onPlayOnTv(deviceId)
            } catch (e: Exception) {
                error = e.message ?: "Could not start playback on the TV"
            } finally {
                busy = false
            }
        }
    }

    fun toggleFavorite() {
        val next = !detail.favorite
        scope.launch {
            runCatching { runtime.api.setFavorite(detail.id, next) }
                .onSuccess { detail = detail.copy(favorite = next) }
                .onFailure { notice = it.message }
        }
    }

    Column(modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        // Hero backdrop
        Box(modifier = Modifier.fillMaxWidth().aspectRatio(16f / 9f)) {
            val heroImage = detail.absoluteBackdrop(runtime.baseUrl)
                .ifBlank { detail.absolutePoster(runtime.baseUrl) }
            if (heroImage.isNotBlank()) {
                AsyncImage(
                    model = heroImage,
                    contentDescription = detail.displayTitle,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize(),
                )
            }
            Box(
                modifier = Modifier.fillMaxSize().background(
                    Brush.verticalGradient(
                        0f to Color(0x33000000),
                        0.55f to Color(0x66000000),
                        1f to NexusBackground,
                    )
                )
            )
            Row(
                modifier = Modifier.fillMaxWidth().padding(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(20.dp))
                        .background(Color(0x99000000))
                        .clickable(onClick = onBack)
                        .padding(horizontal = 12.dp, vertical = 7.dp),
                ) {
                    Text("← Back", color = Color.White, fontSize = 13.sp)
                }
                Spacer(Modifier.weight(1f))
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(20.dp))
                        .background(Color(0x99000000))
                        .clickable { toggleFavorite() }
                        .padding(horizontal = 12.dp, vertical = 7.dp),
                ) {
                    Text(
                        if (detail.favorite) "♥ Favorite" else "♡ Favorite",
                        color = if (detail.favorite) NexusGold else Color.White,
                        fontSize = 13.sp,
                    )
                }
            }
        }

        // Title block
        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            AsyncImage(
                model = detail.absolutePoster(runtime.baseUrl),
                contentDescription = detail.displayTitle,
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .width(96.dp)
                    .height(144.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(NexusCard),
            )
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    if (detail.kind == "episode") detail.seriesName.ifBlank { detail.displayTitle } else detail.title,
                    color = NexusText,
                    fontSize = 20.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (detail.kind == "episode") {
                    Spacer(Modifier.height(2.dp))
                    Text(
                        detail.episodeLabel,
                        color = NexusText,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
                Spacer(Modifier.height(6.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    detail.year?.let { Text("$it", color = NexusMuted, fontSize = 12.sp) }
                    detail.durationSeconds?.takeIf { it > 0 }?.let {
                        Text(Format.duration(it), color = NexusMuted, fontSize = 12.sp)
                    }
                    detail.rating?.let { Text("★ ${Format.rating(it)}", color = NexusGold, fontSize = 12.sp) }
                    detail.height?.takeIf { it >= 1000 }?.let {
                        Text(if (it >= 2000) "4K" else "HD", color = NexusAccent, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                    }
                }
                if (detail.genres.isNotEmpty()) {
                    Spacer(Modifier.height(8.dp))
                    Text(
                        detail.genres.take(4).joinToString(" · ") { it.replaceFirstChar { c -> c.uppercase() } },
                        color = NexusAccent,
                        fontSize = 12.sp,
                        maxLines = 2,
                    )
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

        // Action buttons
        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            NexusButton(
                text = if (detail.resumePositionSeconds > 1) "▶  Resume" else "▶  Play",
                enabled = !busy,
                onClick = { onPlay(detail) },
                modifier = Modifier.weight(1f),
            )
            NexusButton(
                text = "▣ Play on TV",
                primary = false,
                enabled = !busy,
                onClick = {
                    val approved = devices.filter { it.kind == "tv" && it.status == "approved" }
                    error = null
                    notice = null
                    when {
                        targetDeviceId != null -> startOnTv(targetDeviceId)
                        approved.isEmpty() -> {
                            error = "No paired TV is available. Open the TV tab to pair a TV, or keep watching on this phone."
                        }
                        approved.size == 1 -> startOnTv(approved.first().id)
                        else -> showPicker = true
                    }
                },
                modifier = Modifier.weight(1f),
            )
        }
        if (busy) {
            Row(
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                CircularProgressIndicator(color = NexusAccent, modifier = Modifier.width(16.dp).height(16.dp), strokeWidth = 2.dp)
                Text("Starting playback on the TV…", color = NexusMuted, fontSize = 12.sp)
            }
        }
        if (error != null) {
            Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)) {
                Text(error ?: "", color = NexusDanger, fontSize = 12.sp, lineHeight = 17.sp)
                if (devices.none { it.kind == "tv" && it.status == "approved" }) {
                    TextButton(onClick = onChooseTv) { Text("Open TV tab", color = NexusAccent) }
                }
            }
        }
        if (notice != null) {
            Text(notice ?: "", color = NexusMuted, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
        }

        if (detail.nextEpisode != null) {
            Spacer(Modifier.height(8.dp))
            NexusButton(
                text = "Next episode ▸",
                primary = false,
                onClick = { detail.nextEpisode?.let(onOpenItem) },
                modifier = Modifier.padding(horizontal = 16.dp).fillMaxWidth(),
            )
        }

        // Overview
        if (detail.overview.isNotBlank()) {
            Spacer(Modifier.height(18.dp))
            Text(
                detail.overview,
                color = NexusText,
                fontSize = 13.sp,
                lineHeight = 20.sp,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }

        // Info chips
        Spacer(Modifier.height(16.dp))
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (detail.countries.isNotEmpty()) {
                InfoChip("Country: " + detail.countries.joinToString(", ") { c -> c.replaceFirstChar { it.uppercase() } })
            }
            if (detail.director.isNotBlank()) InfoChip("Director: ${detail.director}")
            InfoChip("Audio · ${detail.audioTracks.size}")
            InfoChip("Subtitles · ${detail.subtitles.size}")
            InfoChip("Video · ${detail.videoCodec?.uppercase() ?: "—"}")
            InfoChip(detail.container?.uppercase() ?: detail.file.container?.uppercase() ?: "File")
            if (detail.size > 0) InfoChip(Format.size(detail.size))
        }

        // Cast
        if (detail.cast.isNotEmpty()) {
            Text(
                "Cast",
                color = NexusText,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(start = 16.dp, top = 18.dp, bottom = 6.dp),
            )
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .horizontalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                detail.cast.take(12).forEach { person ->
                    Column(
                        modifier = Modifier
                            .width(92.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .background(NexusCard)
                            .padding(8.dp),
                    ) {
                        Text(person.name, color = NexusText, fontSize = 11.sp, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        if (person.role.isNotBlank()) {
                            Text(person.role, color = NexusDim, fontSize = 10.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
        }

        // Online subtitles
        Spacer(Modifier.height(18.dp))
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Subtitles", color = NexusText, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    if (detail.subtitles.isEmpty()) "No subtitle tracks yet"
                    else "${detail.subtitles.size} track(s) available",
                    color = NexusMuted,
                    fontSize = 11.sp,
                )
            }
            NexusButton(text = "Import file",
                        primary = false,
                        enabled = !uploadingSubtitle,
                        onClick = {
                            subtitlePicker.launch(arrayOf(
                                "text/*", "application/x-subrip",
                                "application/octet-stream", "*/*"))
                        })
            Spacer(Modifier.width(8.dp))
            NexusButton(text = "Find online", primary = false, onClick = { showSubtitles = true })
        }
        detail.subtitles.take(6).forEach { track ->
            Text(
                "• ${track.language ?: "und"} · ${track.codec ?: "sub"}" +
                    (track.title?.let { " · $it" } ?: "") +
                    if (track.external) "  (imported)" else if (track.embedded) "  (embedded)" else "",
                color = NexusMuted,
                fontSize = 11.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 2.dp),
            )
        }

        // Seasons & episodes
        if (detail.seasons.isNotEmpty()) {
            detail.seasons.forEach { group ->
                SectionTitle(title = if (group.season > 0) "Season ${group.season}" else "Episodes")
                group.episodes.forEach { ep ->
                    val current = ep.id == detail.id
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 3.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .background(if (current) Color(0xFF0E2B2B) else NexusCard)
                            .clickable { if (!current) onOpenItem(ep) }
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            modifier = Modifier
                                .width(68.dp)
                                .aspectRatio(16f / 9f)
                                .clip(RoundedCornerShape(8.dp))
                                .background(NexusSurfaceHigh),
                        ) {
                            AsyncImage(
                                model = ep.absolutePoster(runtime.baseUrl),
                                contentDescription = null,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.fillMaxSize(),
                            )
                        }
                        Spacer(Modifier.width(10.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                ep.episodeLabel,
                                color = if (current) NexusAccent else NexusText,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Medium,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            val epDuration = ep.durationSeconds ?: 0.0
                            if (epDuration > 0.0) {
                                Text(Format.duration(epDuration), color = NexusDim, fontSize = 10.sp)
                            }
                        }
                        if (ep.progressPercent > 0.5) {
                            Text("${ep.progressPercent.toInt()}%", color = NexusAccent, fontSize = 10.sp)
                        }
                        if (current) Text("Playing", color = NexusAccent, fontSize = 10.sp)
                    }
                }
            }
        }

        // Similar
        if (detail.similar.isNotEmpty()) {
            SectionTitle(title = "More like this")
            LazyRow(
                contentPadding = PaddingValues(horizontal = 14.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(detail.similar, key = { "sim-${it.id}" }) { sim ->
                    MediaCard(
                        item = sim,
                        onClick = { onOpenItem(sim) },
                        baseUrl = runtime.baseUrl,
                        modifier = Modifier.width(104.dp),
                    )
                }
            }
        }

        // File
        Spacer(Modifier.height(18.dp))
        Text(
            "File",
            color = NexusText,
            fontSize = 14.sp,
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
            ).filter { it.isNotBlank() }.joinToString(" · "),
            color = NexusMuted,
            fontSize = 11.sp,
            lineHeight = 16.sp,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
        Spacer(Modifier.height(36.dp))
    }

    if (showPicker) {
        val approved = devices.filter { it.kind == "tv" && it.status == "approved" }
        AlertDialog(
            onDismissRequest = { showPicker = false },
            containerColor = NexusSurfaceHigh,
            confirmButton = {},
            title = { Text("Choose a TV", color = NexusText) },
            text = {
                Column {
                    approved.forEach { device ->
                        Text(
                            device.name.ifBlank { "Android TV" },
                            color = NexusText,
                            fontSize = 14.sp,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { startOnTv(device.id) }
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

    if (showSubtitles) {
        SubtitleDialog(
            runtime = runtime,
            detail = detail,
            onDismiss = { showSubtitles = false },
            onUpdated = { detail = it },
        )
    }
}

@Composable
private fun InfoChip(text: String) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .background(NexusCard)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    ) {
        Text(text, color = NexusMuted, fontSize = 11.sp)
    }
}

@Composable
private fun SubtitleDialog(
    runtime: CinemaRuntime,
    detail: MediaItem,
    onDismiss: () -> Unit,
    onUpdated: (MediaItem) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf(if (detail.kind == "episode") detail.seriesName else detail.title) }
    var year by remember { mutableStateOf(detail.year?.toString() ?: "") }
    var searching by remember { mutableStateOf(false) }
    var downloading by remember { mutableStateOf<String?>(null) }
    var results by remember { mutableStateOf<List<SubtitleResult>>(emptyList()) }
    var providerNotes by remember { mutableStateOf<List<String>>(emptyList()) }
    var message by remember { mutableStateOf<String?>(null) }
    var searched by remember { mutableStateOf(false) }

    fun runSearch() {
        searching = true
        message = null
        scope.launch {
            try {
                val response = runtime.api.subtitleSearch(
                    mediaId = detail.id,
                    query = query,
                    year = year.toIntOrNull(),
                    imdbId = "",
                )
                results = response.results
                providerNotes = response.providers.mapNotNull { p ->
                    when {
                        p.error == "API key not configured" -> "${p.name}: API key not configured on the server"
                        p.error != null -> "${p.name}: ${p.error}"
                        else -> null
                    }
                }
                searched = true
            } catch (e: Exception) {
                message = e.message ?: "Subtitle search failed"
            } finally {
                searching = false
            }
        }
    }

    LaunchedEffect(detail.id) { runSearch() }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = NexusSurfaceHigh,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close", color = NexusAccent) } },
        title = { Text("Online subtitles", color = NexusText, fontWeight = FontWeight.SemiBold) },
        text = {
            Column(modifier = Modifier.heightIn(max = 470.dp).verticalScroll(rememberScrollState())) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    NexusField(
                        value = query,
                        onValueChange = { query = it },
                        label = "Title",
                        modifier = Modifier.weight(1f),
                    )
                    NexusField(
                        value = year,
                        onValueChange = { year = it.filter { c -> c.isDigit() }.take(4) },
                        label = "Year",
                        modifier = Modifier.width(86.dp),
                    )
                }
                Spacer(Modifier.height(8.dp))
                NexusButton(
                    text = if (searching) "Searching…" else "Search",
                    enabled = !searching && query.length >= 2,
                    onClick = { runSearch() },
                )
                if (message != null) {
                    Spacer(Modifier.height(8.dp))
                    Text(message ?: "", color = NexusDanger, fontSize = 12.sp)
                }
                providerNotes.forEach { note ->
                    Spacer(Modifier.height(4.dp))
                    Text(note, color = NexusGold, fontSize = 11.sp)
                }
                if (searched && results.isEmpty() && message == null) {
                    Spacer(Modifier.height(10.dp))
                    Text(
                        if (providerNotes.isNotEmpty()) "No results. Fix the providers above or try another title/year."
                        else "No subtitles found for this title.",
                        color = NexusMuted,
                        fontSize = 12.sp,
                    )
                }
                results.forEach { result ->
                    val key = "${result.provider}-${result.id}-${result.language}"
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 4.dp)
                            .clip(RoundedCornerShape(10.dp))
                            .background(NexusCard)
                            .clickable(enabled = downloading == null) {
                                downloading = key
                                message = null
                                scope.launch {
                                    try {
                                        val updated = runtime.api.selectSubtitle(
                                            detail.id,
                                            SubtitleSelectRequest(
                                                provider = result.provider,
                                                providerId = result.id,
                                                url = result.url,
                                                language = result.language,
                                                release = result.release,
                                            ),
                                        )
                                        onUpdated(updated)
                                        message = "Subtitle saved: ${result.language} · ${result.release.take(40)}"
                                    } catch (e: Exception) {
                                        message = e.message ?: "Download failed"
                                    } finally {
                                        downloading = null
                                    }
                                }
                            }
                            .padding(horizontal = 10.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                "${result.language.uppercase()} · ${result.provider}" +
                                    if (result.format.isNotBlank()) " · ${result.format}" else "",
                                color = NexusText,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                result.release.ifBlank { result.title }.ifBlank { "Subtitle" },
                                color = NexusMuted,
                                fontSize = 10.sp,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        if (downloading == key) {
                            CircularProgressIndicator(color = NexusAccent, modifier = Modifier.width(16.dp).height(16.dp), strokeWidth = 2.dp)
                        } else {
                            Text("Download", color = NexusAccent, fontSize = 11.sp)
                        }
                    }
                }
            }
        },
    )
}

/** Resolve the human file name of a document-picker uri (best effort). */
private fun queryDisplayName(context: Context, uri: Uri): String? = runCatching {
    context.contentResolver.query(
        uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null,
    )?.use { cursor ->
        if (cursor.moveToFirst()) cursor.getString(0) else null
    }
}.getOrNull()
