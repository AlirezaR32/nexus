package io.nexus.cinema.core

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// Cinematic dark palette shared by the phone and TV apps. Always dark: a
// cinema app should look the same at night with the lights off.
val NexusBackground = Color(0xFF050608)
val NexusSurface = Color(0xFF0B0D12)
val NexusSurfaceHigh = Color(0xFF131720)
val NexusCard = Color(0xFF151A24)
val NexusAccent = Color(0xFF3DDBD9)
val NexusGold = Color(0xFFF5B94A)
val NexusText = Color(0xFFF2F4F8)
val NexusMuted = Color(0xFF8F98AB)
val NexusDim = Color(0xFF5A6375)
val NexusDanger = Color(0xFFFF5D5D)
val NexusOutline = Color(0xFF232A37)

private val Colors = darkColorScheme(
    primary = NexusAccent,
    onPrimary = Color(0xFF04100F),
    secondary = NexusGold,
    background = NexusBackground,
    onBackground = NexusText,
    surface = NexusSurface,
    onSurface = NexusText,
    surfaceVariant = NexusSurfaceHigh,
    onSurfaceVariant = NexusMuted,
    error = NexusDanger,
    outline = NexusOutline,
)

@Composable
fun NexusCinemaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = Colors, content = content)
}
