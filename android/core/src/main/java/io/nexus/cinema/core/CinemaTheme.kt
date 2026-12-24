package io.nexus.cinema.core

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val NexusBackground = Color(0xFF07080B)
val NexusSurface = Color(0xFF0A0C11)
val NexusSurfaceHigh = Color(0xFF11141B)
val NexusAccent = Color(0xFF3DDBD9)
val NexusText = Color(0xFFE6EAF2)
val NexusMuted = Color(0xFF8A93A6)

private val Colors = darkColorScheme(
    primary = NexusAccent,
    onPrimary = Color(0xFF04100F),
    secondary = Color(0xFF8B9DF0),
    background = NexusBackground,
    onBackground = NexusText,
    surface = NexusSurface,
    onSurface = NexusText,
    surfaceVariant = NexusSurfaceHigh,
    onSurfaceVariant = NexusMuted,
    error = Color(0xFFFF5D5D),
    outline = Color(0xFF2A3140),
)

@Composable
fun NexusCinemaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = Colors, content = content)
}
