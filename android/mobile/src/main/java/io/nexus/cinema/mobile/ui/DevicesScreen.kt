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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.DeviceInfo
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusCard
import io.nexus.cinema.core.NexusDanger
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun DevicesScreen(
    runtime: CinemaRuntime,
    tick: Int,
    onControl: (String) -> Unit,
    onLogout: () -> Unit,
) {
    var devices by remember { mutableStateOf<List<DeviceInfo>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var code by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var sessionDeviceId by remember { mutableStateOf<String?>(null) }
    var sessionTitle by remember { mutableStateOf("") }
    var reload by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()

    fun load() {
        scope.launch {
            try {
                devices = runtime.api.devices().devices
                error = null
            } catch (e: Exception) {
                error = e.message
            } finally {
                loading = false
            }
        }
    }

    fun loadActive() {
        scope.launch {
            runCatching { runtime.api.sessions() }.onSuccess { response ->
                val active = response.sessions.firstOrNull {
                    (it.status == "playing" || it.status == "paused") &&
                        it.deviceId != runtime.store.deviceId
                }
                sessionDeviceId = active?.deviceId
                sessionTitle = active?.online?.title ?: active?.media?.displayTitle ?: ""
            }
        }
    }

    LaunchedEffect(tick, reload) {
        load()
        loadActive()
    }

    LaunchedEffect(Unit) {
        while (true) {
            delay(5000)
            runCatching { runtime.api.devices() }.onSuccess { devices = it.devices }
            loadActive()
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("TVs & Remote", color = NexusText, fontSize = 23.sp, fontWeight = FontWeight.Bold)
                Text(
                    "Signed in as ${runtime.store.username.ifBlank { "cinema" }}",
                    color = NexusMuted,
                    fontSize = 11.sp,
                )
            }
            Text(
                "Sign out",
                color = NexusMuted,
                fontSize = 12.sp,
                modifier = Modifier
                    .clip(RoundedCornerShape(10.dp))
                    .clickable(onClick = onLogout)
                    .padding(horizontal = 8.dp, vertical = 6.dp),
            )
        }

        // Active playback shortcut (session recovery)
        if (sessionDeviceId != null) {
            val device = devices.firstOrNull { it.id == sessionDeviceId }
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 4.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(Color(0xFF0E2B2B))
                    .clickable { sessionDeviceId?.let(onControl) }
                    .padding(14.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Playing now", color = NexusAccent, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                    Text(
                        sessionTitle.ifBlank { "Active session" },
                        color = NexusText,
                        fontSize = 13.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(device?.name?.ifBlank { "TV" } ?: "TV", color = NexusMuted, fontSize = 11.sp)
                }
                Text("Open remote ›", color = NexusText, fontSize = 12.sp, fontWeight = FontWeight.Medium)
            }
        }

        // Pair a TV
        Column(
            modifier = Modifier
                .padding(horizontal = 16.dp, vertical = 8.dp)
                .fillMaxWidth()
                .clip(RoundedCornerShape(16.dp))
                .background(NexusCard)
                .padding(14.dp),
        ) {
            Text("Pair a TV", color = NexusText, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
            Text(
                "On the TV, sign in with the same account. A six-digit code appears on screen; enter it here.",
                color = NexusMuted,
                fontSize = 11.sp,
                lineHeight = 16.sp,
                modifier = Modifier.padding(vertical = 6.dp),
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                NexusField(
                    value = code,
                    onValueChange = { code = it.filter { c -> c.isDigit() }.take(6) },
                    label = "6-digit code",
                    keyboardType = KeyboardType.Number,
                    modifier = Modifier.weight(1f).padding(end = 8.dp),
                )
                NexusButton(
                    text = if (busy) "Pairing…" else "Pair",
                    enabled = code.length == 6 && !busy,
                    onClick = {
                        busy = true
                        message = null
                        scope.launch {
                            try {
                                runtime.api.pair(code)
                                message = "TV paired. You can control it now."
                                code = ""
                                load()
                            } catch (e: Exception) {
                                message = e.message
                            } finally {
                                busy = false
                            }
                        }
                    },
                )
            }
            if (message != null) {
                Text(
                    message ?: "",
                    color = if (message?.contains("paired", ignoreCase = true) == true) NexusAccent else NexusDanger,
                    fontSize = 11.sp,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }

        Spacer(Modifier.height(6.dp))

        when {
            loading && devices.isEmpty() -> LoadingState("Loading devices…")
            error != null && devices.isEmpty() -> ErrorState(error ?: "", onRetry = { loading = true; reload++ })
            devices.isEmpty() -> EmptyState("No devices yet. Sign in on an Android TV to pair it.")
            else -> LazyColumn(
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 6.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(devices, key = { it.id }) { device ->
                    val approved = device.status == "approved"
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(14.dp))
                            .background(NexusCard)
                            .padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            modifier = Modifier
                                .width(38.dp)
                                .height(38.dp)
                                .clip(CircleShape)
                                .background(if (approved) Color(0xFF0E2B2B) else Color(0xFF1A1F29)),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                if (device.kind == "tv") "▣" else "▯",
                                color = if (approved) NexusAccent else NexusMuted,
                                fontSize = 16.sp,
                            )
                        }
                        Spacer(Modifier.width(12.dp))
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                device.name.ifBlank { if (device.kind == "tv") "Android TV" else "Device" },
                                color = NexusText,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Medium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                "${device.kind} · ${device.status}" +
                                    (if (device.online) " · connected" else "") +
                                    (if (device.playing) " · playing" else "") +
                                    (if (device.id == runtime.store.deviceId) " · this phone" else ""),
                                color = if (approved) NexusAccent else NexusMuted,
                                fontSize = 10.sp,
                            )
                        }
                        // Real presence dot: green only when the app on that
                        // device currently has a live connection to NEXUS.
                        Box(
                            modifier = Modifier
                                .width(10.dp)
                                .height(10.dp)
                                .clip(CircleShape)
                                .background(
                                    when {
                                        device.online && device.playing -> Color(0xFF2EE6A6)
                                        device.online -> NexusAccent
                                        else -> NexusDim
                                    }
                                ),
                        )
                        Spacer(Modifier.width(10.dp))
                        if (device.kind == "tv" && approved) {
                            Box(
                                modifier = Modifier
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(NexusAccent)
                                    .clickable { onControl(device.id) }
                                    .padding(horizontal = 14.dp, vertical = 8.dp),
                            ) {
                                Text("Remote", color = Color(0xFF04100F), fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            }
                        } else if (device.kind == "tv" && device.status == "pending") {
                            Text("Waiting for code", color = NexusMuted, fontSize = 10.sp)
                        }
                    }
                }
            }
        }
    }
}
