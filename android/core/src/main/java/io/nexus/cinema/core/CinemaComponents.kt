package io.nexus.cinema.core

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage

/** Poster with a dark placeholder and rounded corners. */
@Composable
fun MoviePoster(
    url: String,
    contentDescription: String?,
    modifier: Modifier = Modifier,
    corner: Dp = 14.dp,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(corner))
            .background(NexusCard),
        contentAlignment = Alignment.Center,
    ) {
        if (url.isNotBlank()) {
            AsyncImage(
                model = url,
                contentDescription = contentDescription,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(
                        Brush.verticalGradient(
                            0.55f to Color.Transparent,
                            1f to Color(0x99000000),
                        )
                    )
            )
        } else {
            Text(
                text = contentDescription?.firstOrNull()?.uppercase() ?: "·",
                color = NexusDim,
                fontSize = 28.sp,
                fontWeight = FontWeight.Bold,
            )
        }
    }
}

/** Poster card used in grids and rows. */
@Composable
fun MediaCard(
    item: MediaItem,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    wide: Boolean = false,
    baseUrl: String = "",
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .clickable(onClick = onClick)
            .padding(2.dp),
    ) {
        Box {
            MoviePoster(
                url = item.absolutePoster(baseUrl),
                contentDescription = item.displayTitle,
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(if (wide) 16f / 9f else 2f / 3f),
            )
            if (item.height != null && item.height >= 1000) {
                Box(
                    modifier = Modifier
                        .align(Alignment.TopStart)
                        .padding(6.dp)
                        .clip(RoundedCornerShape(6.dp))
                        .background(Color(0xB3000000))
                        .padding(horizontal = 6.dp, vertical = 2.dp),
                ) {
                    Text(
                        if (item.height >= 2000) "4K" else "HD",
                        color = NexusAccent,
                        fontSize = 9.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
            if (item.favorite) {
                Text(
                    "♥",
                    color = NexusGold,
                    fontSize = 13.sp,
                    modifier = Modifier
                        .align(Alignment.TopEnd)
                        .padding(6.dp),
                )
            }
            val progress = if (item.progressPercent > 0) item.progressPercent
            else if (item.resumePositionSeconds > 0 && !item.durationSeconds.isNullOrZero()) {
                item.resumePositionSeconds / item.durationSeconds!! * 100.0
            } else 0.0
            if (progress > 0.5) {
                ProgressLine(
                    fraction = (progress / 100.0).toFloat(),
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .fillMaxWidth(),
                )
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = item.displayTitle,
            color = NexusText,
            fontSize = 12.sp,
            fontWeight = FontWeight.Medium,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            lineHeight = 15.sp,
        )
        Row(
            modifier = Modifier.padding(top = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(5.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (item.kind == "series" && item.seriesLabel.isNotBlank()) {
                Text(item.seriesLabel, color = NexusMuted, fontSize = 10.sp)
            }
            if (item.year != null) {
                Text("${item.year}", color = NexusMuted, fontSize = 10.sp)
            }
            if (item.rating != null) {
                Text("★ ${Format.rating(item.rating)}", color = NexusGold, fontSize = 10.sp)
            }
            if (item.kind != "series" &&
                item.durationSeconds != null && item.durationSeconds > 0) {
                Text(Format.duration(item.durationSeconds), color = NexusMuted, fontSize = 10.sp)
            }
        }
    }
}

private fun Double?.isNullOrZero(): Boolean = this == null || this <= 0.0

/** Wide (16:9) card used for Continue Watching and Recently Watched. */
@Composable
fun LandscapeCard(
    item: MediaItem,
    baseUrl: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    width: Dp = 240.dp,
) {
    val progress = when {
        item.progressPercent > 0 -> item.progressPercent
        item.resumePositionSeconds > 0 && (item.durationSeconds ?: 0.0) > 0 ->
            item.resumePositionSeconds / item.durationSeconds!! * 100.0
        else -> 0.0
    }
    Box(
        modifier = modifier
            .width(width)
            .aspectRatio(16f / 9f)
            .clip(RoundedCornerShape(14.dp))
            .background(NexusCard)
            .clickable(onClick = onClick),
    ) {
        val image = item.absoluteBackdrop(baseUrl).ifBlank { item.absolutePoster(baseUrl) }
        if (image.isNotBlank()) {
            AsyncImage(
                model = image,
                contentDescription = item.displayTitle,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        0.35f to Color.Transparent,
                        1f to Color(0xE6000000),
                    )
                )
        )
        Column(
            modifier = Modifier
                .align(Alignment.BottomStart)
                .padding(10.dp),
        ) {
            Text(
                text = if (item.kind == "episode") item.episodeLabel else item.displayTitle,
                color = Color.White,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (item.durationSeconds != null && item.durationSeconds > 0) {
                Text(
                    Format.duration(item.durationSeconds),
                    color = Color(0xCCFFFFFF),
                    fontSize = 10.sp,
                )
            }
        }
        if (progress > 0.5) {
            ProgressLine(
                fraction = (progress / 100.0).toFloat(),
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth(),
            )
        }
        if (item.kind == "episode" && item.resumePositionSeconds > 1) {
            Box(
                modifier = Modifier
                    .align(Alignment.Center)
                    .size(34.dp)
                    .clip(CircleShape)
                    .background(Color(0x99000000)),
                contentAlignment = Alignment.Center,
            ) {
                Text("▶", color = Color.White, fontSize = 13.sp)
            }
        }
    }
}

@Composable
fun ProgressLine(fraction: Float, modifier: Modifier = Modifier, height: Dp = 3.dp) {
    Box(
        modifier = modifier
            .height(height)
            .background(Color(0x55FFFFFF))
    ) {
        Box(
            modifier = Modifier
                .fillMaxWidth(fraction.coerceIn(0f, 1f))
                .height(height)
                .background(NexusAccent)
        )
    }
}

@Composable
fun PosterBackdrop(
    url: String?,
    modifier: Modifier = Modifier,
) {
    Box(modifier = modifier.background(NexusBackground)) {
        if (!url.isNullOrBlank()) {
            AsyncImage(
                model = url,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(
                    Brush.verticalGradient(
                        colors = listOf(Color(0x22000000), Color(0x66000000), NexusBackground),
                        startY = 60f,
                    )
                )
        )
    }
}

@Composable
fun SectionTitle(
    title: String,
    modifier: Modifier = Modifier,
    action: String? = null,
    onAction: (() -> Unit)? = null,
) {
    Row(
        modifier = modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 14.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = title,
            color = NexusText,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.weight(1f),
        )
        if (action != null && onAction != null) {
            Text(
                text = action,
                color = NexusAccent,
                fontSize = 12.sp,
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable(onClick = onAction)
                    .padding(horizontal = 8.dp, vertical = 4.dp),
            )
        }
    }
}

@Composable
fun NexusPill(
    text: String,
    selected: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(20.dp))
            .background(if (selected) NexusAccent else NexusCard)
            .border(1.dp, if (selected) NexusAccent else NexusOutline, RoundedCornerShape(20.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 7.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = text,
            color = if (selected) Color(0xFF04100F) else NexusText,
            fontSize = 12.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            maxLines = 1,
        )
    }
}

@Composable
fun LoadingState(message: String = "Loading…", modifier: Modifier = Modifier) {
    Box(modifier = modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            CircularProgressIndicator(color = NexusAccent, modifier = Modifier.size(26.dp))
            Spacer(Modifier.height(10.dp))
            Text(message, color = NexusMuted, fontSize = 12.sp)
        }
    }
}

@Composable
fun ErrorState(message: String, modifier: Modifier = Modifier, onRetry: (() -> Unit)? = null) {
    Box(modifier = modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text("Something went wrong", color = NexusText, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(6.dp))
            Text(message, color = NexusMuted, fontSize = 12.sp, maxLines = 4)
            if (onRetry != null) {
                Spacer(Modifier.height(14.dp))
                NexusButton("Try again", onClick = onRetry)
            }
        }
    }
}

@Composable
fun EmptyState(message: String, modifier: Modifier = Modifier) {
    Box(modifier = modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
        Text(message, color = NexusMuted, fontSize = 13.sp, maxLines = 4)
    }
}

@Composable
fun NexusButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    primary: Boolean = true,
) {
    if (primary) {
        Button(
            onClick = onClick,
            enabled = enabled,
            modifier = modifier,
            colors = ButtonDefaults.buttonColors(
                containerColor = NexusAccent,
                contentColor = Color(0xFF04100F),
                disabledContainerColor = Color(0xFF1D3A3A),
                disabledContentColor = NexusMuted,
            ),
            shape = RoundedCornerShape(12.dp),
        ) { Text(text, fontWeight = FontWeight.SemiBold) }
    } else {
        OutlinedButton(
            onClick = onClick,
            enabled = enabled,
            modifier = modifier,
            colors = ButtonDefaults.outlinedButtonColors(contentColor = NexusText),
            border = BorderStroke(1.dp, NexusOutline),
            shape = RoundedCornerShape(12.dp),
        ) { Text(text) }
    }
}

@Composable
fun NexusField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    password: Boolean = false,
    keyboardType: KeyboardType = KeyboardType.Text,
    singleLine: Boolean = true,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onValueChange,
        label = { Text(label) },
        singleLine = singleLine,
        modifier = modifier.widthIn(max = 520.dp),
        keyboardOptions = KeyboardOptions(keyboardType = keyboardType),
        visualTransformation = if (password) PasswordVisualTransformation() else VisualTransformation.None,
        colors = TextFieldDefaults.colors(
            focusedIndicatorColor = NexusAccent,
            unfocusedIndicatorColor = NexusOutline,
            focusedLabelColor = NexusAccent,
            unfocusedLabelColor = NexusMuted,
            cursorColor = NexusAccent,
            focusedTextColor = NexusText,
            unfocusedTextColor = NexusText,
            focusedContainerColor = NexusSurfaceHigh,
            unfocusedContainerColor = NexusSurfaceHigh,
        ),
        shape = RoundedCornerShape(12.dp),
    )
}
