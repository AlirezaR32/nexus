package io.nexus.cinema.tv.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.MediaCard
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground

/** A D-pad focusable surface with an obvious scale + accent border. */
@Composable
fun TvFocusSurface(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    color: Color = Color(0xFF0D1016),
    corner: Int = 12,
    content: @Composable () -> Unit,
) {
    var focused by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(corner.dp)
    Box(
        modifier = modifier
            .onFocusChanged { focused = it.isFocused }
            .focusable()
            .clickable(onClick = onClick)
            .scale(if (focused) 1.04f else 1f)
            .background(color, shape)
            .border(
                width = if (focused) 2.dp else 1.dp,
                color = if (focused) NexusAccent else Color(0xFF1B222D),
                shape = shape,
            ),
        contentAlignment = Alignment.Center,
    ) {
        content()
    }
}

@Composable
fun TvMediaCard(
    item: MediaItem,
    baseUrl: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var focused by remember { mutableStateOf(false) }
    Box(
        modifier = modifier
            .onFocusChanged { focused = it.isFocused }
            .focusable()
            .clickable(onClick = onClick)
            .scale(if (focused) 1.05f else 1f),
    ) {
        MediaCard(
            item = item,
            onClick = onClick,
            baseUrl = baseUrl,
            modifier = Modifier.padding(4.dp),
        )
        if (focused) {
            Box(
                modifier = Modifier
                    .matchParentSize()
                    .border(2.dp, NexusAccent, RoundedCornerShape(12.dp))
            )
        }
    }
}

@Composable
fun TvButton(
    text: String,
    modifier: Modifier = Modifier,
    primary: Boolean = false,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    var focused by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(10.dp)
    Box(
        modifier = modifier
            .onFocusChanged { focused = it.isFocused }
            .focusable(enabled = enabled)
            .clickable(enabled = enabled, onClick = onClick)
            .scale(if (focused && enabled) 1.05f else 1f)
            .background(
                when {
                    !enabled -> Color(0xFF131722)
                    primary && focused -> NexusAccent
                    primary -> Color(0xFF123A3A)
                    focused -> Color(0xFF1B222D)
                    else -> Color(0xFF0D1016)
                },
                shape,
            )
            .border(1.dp, if (focused && enabled) NexusAccent else Color(0xFF2A3140), shape)
            .padding(horizontal = 22.dp, vertical = 12.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text,
            color = when {
                !enabled -> Color(0xFF5A6377)
                primary && focused -> NexusBackground
                else -> Color(0xFFE6EAF2)
            },
            fontSize = 15.sp,
            fontWeight = FontWeight.SemiBold,
        )
    }
}
