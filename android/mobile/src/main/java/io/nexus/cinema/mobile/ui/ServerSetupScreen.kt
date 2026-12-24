package io.nexus.cinema.mobile.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import io.nexus.cinema.core.CinemaApi
import io.nexus.cinema.core.CinemaConfig
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import kotlinx.coroutines.launch

@Composable
fun ServerSetupScreen(
    initial: String,
    onSaved: (String) -> Unit,
) {
    var url by remember { mutableStateOf(initial) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    Box(modifier = Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = Color(0xFF0E1418),
                border = BorderStroke(1.dp, Color(0xFF1E2A30)),
                modifier = Modifier.size(64.dp),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Text("N", color = NexusAccent, fontSize = 28.sp, fontWeight = FontWeight.Bold)
                }
            }
            Spacer(Modifier.height(18.dp))
            Text("NEXUS Cinema", color = NexusText, fontSize = 22.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(4.dp))
            Text("Connect to your server on the local network", color = NexusMuted, fontSize = 12.sp)
            Spacer(Modifier.height(26.dp))

            NexusField(
                value = url,
                onValueChange = { url = it; error = null },
                label = "Server address (IP or hostname)",
                modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
            )
            if (error != null) {
                Text(error ?: "", color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
                Spacer(Modifier.height(10.dp))
            }
            NexusButton(
                text = if (busy) "Checking…" else "Validate & continue",
                onClick = {
                    val config = CinemaConfig(url)
                    if (!CinemaConfig.valid(config.httpBase)) {
                        error = "Enter a valid http:// or https:// address"
                        return@NexusButton
                    }
                    busy = true
                    scope.launch {
                        try {
                            val health = CinemaApi(config, DummyStore).health()
                            if (!health.ok) {
                                error = "This address is not a NEXUS Cinema server"
                            } else {
                                onSaved(config.httpBase)
                            }
                        } catch (e: Exception) {
                            error = "Could not reach ${config.httpBase}: ${e.message ?: "network error"}"
                        } finally {
                            busy = false
                        }
                    }
                },
                enabled = !busy,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(16.dp))
            Text(
                "Example: http://192.168.1.200:8787\n" +
                    "The server must be reachable on your LAN. Cinema accounts are separate from the NEXUS admin login.",
                color = NexusMuted,
                fontSize = 11.sp,
                lineHeight = 16.sp,
            )
        }
    }
}

/** Minimal store used only for the unauthenticated health probe. */
private object DummyStore : io.nexus.cinema.core.TokenStore {
    override var baseUrl: String = ""
    override var accessToken: String = ""
    override var refreshToken: String = ""
    override var deviceId: String = ""
    override var username: String = ""
    override fun clearSession() = Unit
    override fun clearAll() = Unit
}
