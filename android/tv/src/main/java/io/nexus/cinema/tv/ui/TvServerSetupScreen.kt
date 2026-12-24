package io.nexus.cinema.tv.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.CinemaApi
import io.nexus.cinema.core.CinemaConfig
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import kotlinx.coroutines.launch

@Composable
fun TvServerSetupScreen(
    initial: String,
    onSaved: (String) -> Unit,
) {
    var url by remember { mutableStateOf(initial) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    Box(modifier = Modifier.fillMaxSize().padding(48.dp), contentAlignment = Alignment.Center) {
        Column(
            modifier = Modifier.fillMaxWidth(0.6f),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text("NEXUS Cinema", color = NexusText, fontSize = 34.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text(
                "Enter the NEXUS server address on your local network",
                color = NexusMuted,
                fontSize = 15.sp,
            )
            Spacer(Modifier.height(28.dp))
            NexusField(
                value = url,
                onValueChange = { url = it; error = null },
                label = "Server address",
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(18.dp))
            TvButton(
                text = if (busy) "Checking…" else "Continue",
                primary = true,
                onClick = {
                    val config = CinemaConfig(url)
                    if (!CinemaConfig.valid(config.httpBase)) {
                        error = "Use http:// or https://"
                        return@TvButton
                    }
                    busy = true
                    scope.launch {
                        try {
                            val health = CinemaApi(config, TvDummyStore).health()
                            if (health.ok) onSaved(config.httpBase)
                            else error = "Not a NEXUS Cinema server"
                        } catch (e: Exception) {
                            error = "Unreachable: ${e.message ?: "network error"}"
                        } finally {
                            busy = false
                        }
                    }
                },
            )
            if (error != null) {
                Spacer(Modifier.height(14.dp))
                Text(error ?: "", color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
            }
        }
    }
}

internal object TvDummyStore : io.nexus.cinema.core.TokenStore {
    override var baseUrl: String = ""
    override var accessToken: String = ""
    override var refreshToken: String = ""
    override var deviceId: String = ""
    override var username: String = ""
    override fun clearSession() = Unit
    override fun clearAll() = Unit
}
