package io.nexus.cinema.mobile.ui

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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import io.nexus.cinema.core.LoginRequest
import io.nexus.cinema.core.NexusButton
import io.nexus.cinema.core.NexusField
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.RegisterRequest
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.launch

@Composable
fun AuthScreen(
    runtime: CinemaRuntime,
    onAuthenticated: () -> Unit,
    onBack: () -> Unit,
) {
    var register by remember { mutableStateOf(false) }
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var displayName by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("NEXUS Cinema", color = NexusText, fontSize = 24.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(4.dp))
        Text(runtime.baseUrl, color = NexusMuted, fontSize = 11.sp)
        Spacer(Modifier.height(28.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TextButton(onClick = { register = false; error = null }) {
                Text(
                    "Sign in",
                    color = if (!register) NexusText else NexusMuted,
                    fontWeight = if (!register) FontWeight.SemiBold else FontWeight.Normal,
                )
            }
            TextButton(onClick = { register = true; error = null }) {
                Text(
                    "Create account",
                    color = if (register) NexusText else NexusMuted,
                    fontWeight = if (register) FontWeight.SemiBold else FontWeight.Normal,
                )
            }
        }
        Spacer(Modifier.height(12.dp))

        NexusField(
            value = username,
            onValueChange = { username = it; error = null },
            label = "Username",
            modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp),
        )
        if (register) {
            NexusField(
                value = displayName,
                onValueChange = { displayName = it },
                label = "Display name (optional)",
                modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp),
            )
        }
        NexusField(
            value = password,
            onValueChange = { password = it; error = null },
            label = "Password",
            password = true,
            modifier = Modifier.fillMaxWidth().padding(bottom = 16.dp),
        )

        if (error != null) {
            Text(
                error ?: "",
                color = MaterialTheme.colorScheme.error,
                fontSize = 12.sp,
                modifier = Modifier.padding(bottom = 10.dp),
            )
        }

        NexusButton(
            text = when {
                busy -> "Please wait…"
                register -> "Create account"
                else -> "Sign in"
            },
            enabled = !busy && username.isNotBlank() && password.length >= 8,
            modifier = Modifier.fillMaxWidth(),
            onClick = {
                busy = true
                error = null
                scope.launch {
                    try {
                        if (register) {
                            runtime.api.register(
                                RegisterRequest(
                                    username = username.trim(),
                                    password = password,
                                    displayName = displayName.ifBlank { null },
                                    deviceName = "Android Phone",
                                    deviceKind = "mobile",
                                )
                            )
                        } else {
                            runtime.api.login(
                                LoginRequest(
                                    username = username.trim(),
                                    password = password,
                                    deviceId = runtime.store.deviceId.ifBlank { null },
                                    deviceName = "Android Phone",
                                    deviceKind = "mobile",
                                )
                            )
                        }
                        onAuthenticated()
                    } catch (e: Exception) {
                        error = e.message ?: "Sign-in failed"
                    } finally {
                        busy = false
                    }
                }
            },
        )
        Spacer(Modifier.height(10.dp))
        TextButton(onClick = onBack) {
            Text("Change server", color = NexusMuted, fontSize = 12.sp)
        }
        Spacer(Modifier.height(6.dp))
        Text(
            "Cinema accounts are separate from the NEXUS administrator login.",
            color = NexusMuted,
            fontSize = 11.sp,
        )
    }
}
