package io.nexus.cinema.mobile.ui

import io.nexus.cinema.core.absoluteStream
import io.nexus.cinema.core.absoluteUrl
import android.view.ViewGroup
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.common.Tracks
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.HttpDataSource
import androidx.media3.ui.PlayerView
import io.nexus.cinema.core.CommandRequest
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.delay
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch

class PlayerViewModel(
    private val runtime: CinemaRuntime,
    val item: MediaItem,
    appContext: android.content.Context,
) : ViewModel() {
    private val context: android.content.Context = appContext
    val trackSelector = DefaultTrackSelector(context)
    val player: ExoPlayer = ExoPlayer.Builder(context)
        .setTrackSelector(trackSelector)
        .build()
    private var sessionId: String? = null
    private val scope = kotlinx.coroutines.MainScope()
    private var lastSentPosition = -1.0
    val error = kotlinx.coroutines.flow.MutableStateFlow<String?>(null)
    val playing = kotlinx.coroutines.flow.MutableStateFlow(false)

    init {
        player.addListener(object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                playing.value = isPlaying
            }

            override fun onPlayerError(exception: PlaybackException) {
                error.value = describePlaybackError(exception)
            }
        })
        val dataSourceFactory = DefaultHttpDataSource.Factory()
            .setDefaultRequestProperties(runtime.api.authHeaders)
            .setAllowCrossProtocolRedirects(true)
        val subtitles = item.subtitles.filter { !it.embedded }.map { track ->
            androidx.media3.common.MediaItem.SubtitleConfiguration.Builder(
                android.net.Uri.parse(track.absoluteUrl(runtime.baseUrl))
            )
                .setMimeType(
                    when (track.codec) {
                        "webvtt" -> androidx.media3.common.MimeTypes.TEXT_VTT
                        "ass", "ssa" -> androidx.media3.common.MimeTypes.TEXT_SSA
                        else -> androidx.media3.common.MimeTypes.APPLICATION_SUBRIP
                    }
                )
                .setLanguage(track.language ?: "und")
                .setSelectionFlags(0)
                .build()
        }
        val mediaItem = androidx.media3.common.MediaItem.Builder()
            .setUri(item.absoluteStream(runtime.baseUrl))
            .setSubtitleConfigurations(subtitles)
            .build()
        val mediaSource = ProgressiveMediaSource.Factory(dataSourceFactory)
            .createMediaSource(mediaItem)

        player.setMediaSource(mediaSource)
        player.prepare()
        if (item.resumePositionSeconds > 1) {
            player.seekTo((item.resumePositionSeconds * 1000).toLong())
        }
        player.playWhenReady = true

        scope.launch {
            runCatching {
                val session = runtime.api.createSession(
                    mediaId = item.id,
                    deviceId = runtime.store.deviceId.ifBlank { null },
                    positionSeconds = item.resumePositionSeconds,
                )
                sessionId = session.id
            }
        }
        scope.launch {
            while (true) {
                delay(10_000)
                syncPosition()
            }
        }
    }

    fun play() {
        player.play()
        send("PLAY", position = player.currentPosition / 1000.0)
    }

    fun pause() {
        player.pause()
        send("PAUSE", position = player.currentPosition / 1000.0)
    }

    fun seekTo(positionSeconds: Double) {
        player.seekTo((positionSeconds * 1000).toLong())
        send("SEEK", position = positionSeconds)
    }

    fun seekBy(deltaSeconds: Double) {
        seekTo(((player.currentPosition / 1000.0) + deltaSeconds).coerceAtLeast(0.0))
    }

    fun selectAudio(language: String?) {
        val params = trackSelector.buildUponParameters()
        if (language != null) params.setPreferredAudioLanguage(language)
        trackSelector.parameters = params.build()
        val index = item.audioTracks.indexOfFirst { it.language == language }.coerceAtLeast(0)
        send("SET_AUDIO_TRACK", audioIndex = index)
    }

    fun selectSubtitle(index: Int) {
        val track = item.subtitles.getOrNull(index)
        val params = trackSelector.buildUponParameters()
        if (track != null && track.language != null) {
            params.setPreferredTextLanguage(track.language)
        } else {
            params.setPreferredTextLanguage(null)
        }
        trackSelector.parameters = params.build()
        send("SET_SUBTITLE", subtitleIndex = index)
    }

    fun setVolume(volume: Int) {
        player.volume = volume / 100f
        send("SET_VOLUME", volume = volume)
    }

    private fun syncPosition() {
        if (!player.isPlaying) return
        val position = player.currentPosition / 1000.0
        if (kotlin.math.abs(position - lastSentPosition) < 5) return
        lastSentPosition = position
        send("PROGRESS", position = position)
    }

    private fun describePlaybackError(exception: PlaybackException): String {
        val cause = exception.cause
        val detail = when (cause) {
            is HttpDataSource.InvalidResponseCodeException ->
                "the server answered HTTP ${cause.responseCode}"
            is HttpDataSource.HttpDataSourceException ->
                cause.message ?: "network connection failed"
            else -> cause?.message ?: exception.errorCodeName
        }
        return "Playback error — ${exception.errorCodeName}: ${detail.take(180)}"
    }

    private fun send(command: String, position: Double? = null, volume: Int? = null,
                     subtitleIndex: Int? = null, audioIndex: Int? = null) {
        val id = sessionId ?: return
        kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch {
            runCatching {
                runtime.api.command(
                    id,
                    CommandRequest(
                        command = command,
                        positionSeconds = position,
                        volume = volume,
                        subtitleIndex = subtitleIndex,
                        audioIndex = audioIndex,
                    )
                )
            }
        }
    }

    override fun onCleared() {
        sessionId?.let { id ->
            kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch {
                runCatching { runtime.api.stopSession(id) }
            }
        }
        player.release()
        scope.cancel()
    }
}

@Composable
fun PlayerScreen(
    runtime: CinemaRuntime,
    item: MediaItem,
    onExit: () -> Unit,
) {
    val context = LocalContext.current
    val viewModel: PlayerViewModel = viewModel(
        key = "player-${item.id}",
        factory = object : androidx.lifecycle.ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T =
                PlayerViewModel(runtime, item, context.applicationContext) as T
        },
    )
    val apiError by viewModel.error.collectAsState()
    val isPlaying by viewModel.playing.collectAsState()
    var showSubtitles by remember { mutableStateOf(false) }
    var showAudio by remember { mutableStateOf(false) }
    var volume by remember { mutableStateOf(1f) }
    var showControls by remember { mutableStateOf(false) }

    DisposableEffect(Unit) {
        onDispose { }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        AndroidView(
            factory = { ctx ->
                PlayerView(ctx).apply {
                    layoutParams = ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT,
                    )
                    useController = true
                    setShowNextButton(false)
                    setShowPreviousButton(false)
                }
            },
            update = { it.player = viewModel.player },
            modifier = Modifier
                .fillMaxWidth()
                .aspectRatio(16f / 9f),
        )

        Text(
            item.displayTitle + if (isPlaying) "  ▶" else "  ‖",
            color = NexusText,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(16.dp),
        )
        if (apiError != null) {
            Text(
                apiError ?: "",
                color = androidx.compose.material3.MaterialTheme.colorScheme.error,
                fontSize = 12.sp,
                lineHeight = 16.sp,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }

        Row(
            modifier = Modifier.padding(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            NexusAccentButton("−10s") { viewModel.seekBy(-10.0) }
            NexusAccentButton("+10s") { viewModel.seekBy(10.0) }
            NexusAccentButton("Subtitles") { showSubtitles = true }
            NexusAccentButton("Audio") { showAudio = true }
        }

        Spacer(Modifier.height(14.dp))
        Text(
            "Volume",
            color = NexusMuted,
            fontSize = 11.sp,
            modifier = Modifier.padding(horizontal = 16.dp),
        )
        Slider(
            value = volume.coerceIn(0f, 1f),
            onValueChange = {
                volume = it.coerceIn(0f, 1f)
                viewModel.setVolume((volume * 100).toInt())
            },
            modifier = Modifier.padding(horizontal = 16.dp),
        )

        Spacer(Modifier.height(8.dp))
        Text(
            "Playback history is saved on the server. Use the TV tab to send this title to a television.",
            color = NexusMuted,
            fontSize = 11.sp,
            lineHeight = 16.sp,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
        )
        TextButton(onClick = onExit, modifier = Modifier.padding(horizontal = 8.dp)) {
            Text("Close player", color = NexusAccent)
        }
    }

    if (showSubtitles) {
        AlertDialog(
            onDismissRequest = { showSubtitles = false },
            confirmButton = {
                TextButton(onClick = { showSubtitles = false }) { Text("Close", color = NexusMuted) }
            },
            title = { Text("Subtitles", color = NexusText) },
            text = {
                Column {
                    TextButton(onClick = { viewModel.selectSubtitle(-1); showSubtitles = false }) {
                        Text("Off", color = NexusText)
                    }
                    item.subtitles.forEachIndexed { index, track ->
                        TextButton(onClick = { viewModel.selectSubtitle(index); showSubtitles = false }) {
                            Text(
                                "${track.language ?: "und"} · ${track.codec}" +
                                    if (track.embedded) " · embedded" else " · sidecar",
                                color = NexusText,
                            )
                        }
                    }
                }
            },
        )
    }

    if (showAudio) {
        AlertDialog(
            onDismissRequest = { showAudio = false },
            confirmButton = {
                TextButton(onClick = { showAudio = false }) { Text("Close", color = NexusMuted) }
            },
            title = { Text("Audio track", color = NexusText) },
            text = {
                Column {
                    item.audioTracks.forEachIndexed { index, track ->
                        TextButton(onClick = { viewModel.selectAudio(track.language); showAudio = false }) {
                            Text(
                                "#${index + 1} ${track.language ?: "und"} · ${track.codec}" +
                                    (track.channels?.let { " · ${it}ch" } ?: ""),
                                color = NexusText,
                            )
                        }
                    }
                }
            },
        )
    }
}

@Composable
private fun NexusAccentButton(text: String, onClick: () -> Unit) {
    Surface(
        onClick = onClick,
        shape = androidx.compose.foundation.shape.RoundedCornerShape(8.dp),
        color = Color(0xFF11141B),
        border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFF243040)),
    ) {
        Text(
            text,
            color = NexusText,
            fontSize = 12.sp,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
        )
    }
}
