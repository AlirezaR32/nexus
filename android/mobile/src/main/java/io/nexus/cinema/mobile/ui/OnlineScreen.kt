package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.DeviceInfo
import io.nexus.cinema.core.ExplorerInfo
import io.nexus.cinema.core.ExplorerLink
import io.nexus.cinema.core.Format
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
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.launch

@Composable
fun OnlineScreen(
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
    var message by remember { mutableStateOf<String?>(null) }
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
        message = null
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
        val current = info
        if (current == null) {
            error = "Check the link first."
            return
        }
        val streamTitle = title.ifBlank { current.filename }.ifBlank { "Online stream" }
        busy = true
        error = null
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
        error = null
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
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
            Text("Online Explorer", color = NexusText, fontSize = 23.sp, fontWeight = FontWeight.Bold)
            Text(
                "Paste a direct video link or an HLS (.m3u8) link to play it here or send it to your TV.",
                color = NexusMuted,
                fontSize = 11.sp,
                lineHeight = 16.sp,
            )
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
                keyboardType = androidx.compose.ui.text.input.KeyboardType.Uri,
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
                            Text(current.contentType, color = NexusMuted, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    if (current.filename.isNotBlank()) {
                        Text(current.filename, color = NexusText, fontSize = 12.sp, modifier = Modifier.padding(top = 3.dp))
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
            if (message != null) {
                Spacer(Modifier.height(8.dp))
                Text(message ?: "", color = NexusAccent, fontSize = 12.sp)
            }
            Spacer(Modifier.height(8.dp))
            Text(
                "Private and local addresses are blocked. Links that need a sign-in, cookie, token or DRM are not supported and NEXUS does not bypass them.",
                color = NexusDim,
                fontSize = 10.sp,
                lineHeight = 15.sp,
            )
        }

        if (links.isNotEmpty()) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 18.dp, bottom = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Recent links", color = NexusText, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
            }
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
