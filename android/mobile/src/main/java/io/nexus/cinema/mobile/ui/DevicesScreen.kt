package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.DeviceInfo
import io.nexus.cinema.core.EmptyState
import io.nexus.cinema.core.ErrorState
import io.nexus.cinema.core.LoadingState
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusSurfaceHigh
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.launch

@Composable
fun DevicesScreen(
    runtime: CinemaRuntime,
    onBack: () -> Unit,
    onControl: (String) -> Unit,
) {
    var devices by remember { mutableStateOf<List<DeviceInfo>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var code by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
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

    LaunchedEffect(Unit) { load() }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Devices", color = NexusText, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                Text("Pair a TV, then control it from this phone.", color = NexusMuted, fontSize = 11.sp)
            }
            TextButton(onClick = onBack) { Text("Done", color = NexusAccent) }
        }

        Surface(
            color = NexusSurfaceHigh,
            shape = androidx.compose.foundation.shape.RoundedCornerShape(12.dp),
            modifier = Modifier.padding(horizontal = 16.dp).fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(14.dp)) {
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
                        keyboardType = androidx.compose.ui.text.input.KeyboardType.Number,
                        modifier = Modifier.weight(1f).padding(end = 8.dp),
                    )
                    NexusButton(
                        text = "Pair",
                        enabled = code.length == 6 && !busy,
                        onClick = {
                            busy = true
                            scope.launch {
                                try {
                                    runtime.api.pair(code)
                                    message = "TV approved"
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
                    Text(message ?: "", color = NexusAccent, fontSize = 11.sp)
                }
            }
        }

        Spacer(Modifier.height(12.dp))

        when {
            loading -> LoadingState("Loading devices…")
            error != null -> ErrorState(error ?: "", onRetry = { loading = true; load() })
            devices.isEmpty() -> EmptyState("No devices yet. Sign in on an Android TV to pair it.")
            else -> LazyColumn(
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(devices, key = { it.id }) { device ->
                    Surface(
                        color = Color(0xFF0D1016),
                        shape = androidx.compose.foundation.shape.RoundedCornerShape(12.dp),
                        border = androidx.compose.foundation.BorderStroke(
                            1.dp,
                            if (device.status == "approved") Color(0xFF1E3A3A) else Color(0xFF242B36),
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(
                            modifier = Modifier.padding(14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(device.name.ifBlank { "Device" }, color = NexusText, fontSize = 13.sp)
                                Text(
                                    "${device.kind} · ${device.status}" +
                                        (device.lastSeenAt?.let { " · seen $it" } ?: ""),
                                    color = if (device.status == "approved") NexusAccent else NexusMuted,
                                    fontSize = 10.sp,
                                )
                            }
                            if (device.kind == "tv" && device.status == "approved") {
                                NexusButton(text = "Control", onClick = { onControl(device.id) })
                            }
                        }
                    }
                }
            }
        }
    }
}
