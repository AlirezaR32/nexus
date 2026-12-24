package io.nexus.cinema.tv.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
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
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.LoginRequest
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.launch

@Composable
fun TvAuthScreen(
    runtime: TvRuntime,
    onAuthenticated: (deviceId: String, code: String?) -> Unit,
    onBack: () -> Unit,
) {
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    Box(modifier = Modifier.fillMaxSize().padding(48.dp), contentAlignment = Alignment.Center) {
        Column(
            modifier = Modifier.fillMaxWidth(0.55f),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("Sign in to NEXUS Cinema", color = NexusText, fontSize = 30.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text(runtime.baseUrl, color = NexusMuted, fontSize = 14.sp)
            Spacer(Modifier.height(26.dp))

            NexusField(
                value = username,
                onValueChange = { username = it; error = null },
                label = "Username",
                keyboardType = KeyboardType.Text,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(12.dp))
            NexusField(
                value = password,
                onValueChange = { password = it; error = null },
                label = "Password",
                password = true,
                keyboardType = KeyboardType.Password,
                modifier = Modifier.fillMaxWidth(),
            )

            if (error != null) {
                Spacer(Modifier.height(14.dp))
                Text(error ?: "", color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
            }

            Spacer(Modifier.height(24.dp))
            TvButton(
                text = if (busy) "Signing in…" else "Sign in",
                primary = true,
                onClick = {
                    busy = true
                    error = null
                    scope.launch {
                        try {
                            val response = runtime.api.login(
                                LoginRequest(
                                    username = username.trim(),
                                    password = password,
                                    deviceId = runtime.store.deviceId.ifBlank { null },
                                    deviceName = "Android TV",
                                    deviceKind = "tv",
                                )
                            )
                            val device = response.device
                            if (device == null) {
                                error = "The server did not register this TV"
                            } else {
                                onAuthenticated(device.id, response.pairing?.code)
                            }
                        } catch (e: Exception) {
                            error = e.message ?: "Sign-in failed"
                        } finally {
                            busy = false
                        }
                    }
                },
            )
            Spacer(Modifier.height(18.dp))
            Text(
                "No account? Create one from the NEXUS Cinema phone app or the web panel.",
                color = NexusMuted,
                fontSize = 12.sp,
            )
            Spacer(Modifier.height(8.dp))
            TvButton(text = "Change server", primary = false, onClick = onBack)
        }
    }
}
