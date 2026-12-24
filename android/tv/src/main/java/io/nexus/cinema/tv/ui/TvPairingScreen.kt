package io.nexus.cinema.tv.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.delay

@Composable
fun TvPairingScreen(
    runtime: TvRuntime,
    deviceId: String,
    initialCode: String?,
    onApproved: () -> Unit,
    onBack: () -> Unit,
) {
    var code by remember { mutableStateOf(initialCode ?: "") }
    var error by remember { mutableStateOf<String?>(null) }
    var attempts by remember { mutableStateOf(0) }

    LaunchedEffect(deviceId) {
        while (true) {
            runCatching { runtime.api.deviceStatus(deviceId) }
                .onSuccess { response ->
                    code = response.pairing?.code ?: code
                    when (response.device.status) {
                        "approved" -> {
                            onApproved()
                            return@LaunchedEffect
                        }
                        "revoked" -> error = "This TV was revoked by the server"
                    }
                }
                .onFailure { error = it.message }
            attempts++
            delay(3000)
        }
    }

    Box(modifier = Modifier.fillMaxSize().padding(48.dp), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text("Pair this TV", color = NexusText, fontSize = 30.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(10.dp))
            Text(
                "Open NEXUS Cinema on your phone, sign in with the same account,\nthen go to TV and enter this code.",
                color = NexusMuted,
                fontSize = 14.sp,
                lineHeight = 20.sp,
            )
            Spacer(Modifier.height(30.dp))
            Text(
                code.ifBlank { "······" },
                color = NexusAccent,
                fontSize = 64.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 8.sp,
            )
            Spacer(Modifier.height(26.dp))
            Text(
                if (error != null) (error ?: "") else "Waiting for approval… (checked $attempts times)",
                color = if (error != null) MaterialTheme.colorScheme.error else NexusMuted,
                fontSize = 13.sp,
            )
            Spacer(Modifier.height(26.dp))
            TvButton(text = "Back", primary = false, onClick = onBack)
        }
    }
}
