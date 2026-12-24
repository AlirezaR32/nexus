package io.nexus.cinema.tv.ui

import io.nexus.cinema.core.absoluteStream
import io.nexus.cinema.core.absoluteUrl
import android.view.ViewGroup
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.media3.common.C
import androidx.media3.common.MediaItem as PlayerMediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.ui.PlayerView
import io.nexus.cinema.core.CommandRequest
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.PlayerState
import io.nexus.cinema.core.PlaybackReducer
import io.nexus.cinema.core.SessionState
import io.nexus.cinema.core.WsEvent
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

class TvPlayerViewModel(
    private val runtime: TvRuntime,
    val item: MediaItem,
    appContext: android.content.Context,
) : ViewModel() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    val trackSelector = DefaultTrackSelector(appContext)
    val player: ExoPlayer = ExoPlayer.Builder(appContext)
        .setTrackSelector(trackSelector)
        .build()
    val error = MutableStateFlow<String?>(null)
    val stopped = MutableStateFlow(false)
    val state = MutableStateFlow<PlayerState?>(null)

    private var sessionId: String? = null
    private var lastRevision = -1L
    private var applyingRemote = false

    init {
        val factory = DefaultHttpDataSource.Factory()
            .setDefaultRequestProperties(runtime.api.authHeaders)
            .setAllowCrossProtocolRedirects(true)
        val subtitles = item.subtitles.filter { !it.embedded }.map { track ->
            PlayerMediaItem.SubtitleConfiguration.Builder(
                android.net.Uri.parse(track.absoluteUrl(runtime.baseUrl))
            )
                .setMimeType(
                    when (track.codec) {
                        "webvtt" -> MimeTypes.TEXT_VTT
                        "ass", "ssa" -> MimeTypes.TEXT_SSA
                        else -> MimeTypes.APPLICATION_SUBRIP
                    }
                )
                .setLanguage(track.language ?: "und")
                .setSelectionFlags(0)
                .build()
        }
        val mediaItem = PlayerMediaItem.Builder()
            .setUri(item.absoluteStream(runtime.baseUrl))
            .setSubtitleConfigurations(subtitles)
            .build()
        player.setMediaSource(
            ProgressiveMediaSource.Factory(factory).createMediaSource(mediaItem)
        )
        player.prepare()
        if (item.resumePositionSeconds > 1) {
            player.seekTo((item.resumePositionSeconds * 1000).toLong())
        }
        player.playWhenReady = true

        scope.launch {
            runCatching {
                runtime.api.createSession(
                    mediaId = item.id,
                    deviceId = runtime.store.deviceId.ifBlank { null },
                    positionSeconds = item.resumePositionSeconds,
                )
            }.onSuccess { session ->
                sessionId = session.id
                lastRevision = session.revision
            }.onFailure { error.value = it.message }
        }
    }

    fun applyServerState(incoming: PlayerState) {
        if (incoming.revision <= lastRevision) return
        lastRevision = incoming.revision
        state.value = incoming
        if (incoming.originDeviceId == runtime.store.deviceId) return
        applyingRemote = true
        try {
            when (incoming.status) {
                "playing" -> {
                    if (player.currentPosition / 1000.0 < incoming.positionSeconds - 3 ||
                        player.currentPosition / 1000.0 > incoming.positionSeconds + 3
                    ) {
                        player.seekTo((incoming.positionSeconds * 1000).toLong())
                    }
                    player.play()
                }
                "paused" -> player.pause()
                "stopped", "ended" -> {
                    player.stop()
                    stopped.value = true
                }
            }
            player.volume = (incoming.volume / 100f).coerceIn(0f, 1f)
        } finally {
            applyingRemote = false
        }
    }

    fun togglePlayPause() {
        if (player.isPlaying) pause() else play()
    }

    fun play() {
        player.play()
        send("PLAY", position = player.currentPosition / 1000.0)
    }

    fun pause() {
        player.pause()
        send("PAUSE", position = player.currentPosition / 1000.0)
    }

    fun stop() {
        send("STOP", position = player.currentPosition / 1000.0)
        player.stop()
        stopped.value = true
    }

    fun seekBy(deltaSeconds: Double) {
        val target = ((player.currentPosition / 1000.0) + deltaSeconds).coerceAtLeast(0.0)
        player.seekTo((target * 1000).toLong())
        send("SEEK", position = target)
    }

    fun setVolume(percent: Int) {
        player.volume = (percent / 100f).coerceIn(0f, 1f)
        send("SET_VOLUME", volume = percent)
    }

    fun selectSubtitle(index: Int) {
        val track = item.subtitles.getOrNull(index)
        val params = trackSelector.buildUponParameters()
        if (index < 0 || track == null) {
            params.setRendererDisabled(C.TRACK_TYPE_TEXT, true)
        } else {
            params.setRendererDisabled(C.TRACK_TYPE_TEXT, false)
            track.language?.let { params.setPreferredTextLanguage(it) }
        }
        trackSelector.parameters = params.build()
        send("SET_SUBTITLE", subtitleIndex = index)
    }

    fun selectAudio(index: Int) {
        val track = item.audioTracks.getOrNull(index)
        val params = trackSelector.buildUponParameters()
        track?.language?.let { params.setPreferredAudioLanguage(it) }
        trackSelector.parameters = params.build()
        send("SET_AUDIO_TRACK", audioIndex = index)
    }

    private fun send(command: String, position: Double? = null, volume: Int? = null,
                     subtitleIndex: Int? = null, audioIndex: Int? = null) {
        val id = sessionId ?: return
        scope.launch(Dispatchers.IO) {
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
            }.onFailure { error.value = it.message }
        }
    }

    override fun onCleared() {
        sessionId?.let { id ->
            CoroutineScope(Dispatchers.IO).launch {
                runCatching { runtime.api.stopSession(id) }
            }
        }
        player.release()
        scope.cancel()
    }
}

@Composable
fun TvPlayerScreen(
    runtime: TvRuntime,
    item: MediaItem,
    onExit: () -> Unit,
) {
    val context = LocalContext.current
    val viewModel: TvPlayerViewModel = viewModel(
        key = "tv-player-${item.id}",
        factory = object : androidx.lifecycle.ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T =
                TvPlayerViewModel(runtime, item, context.applicationContext) as T
        },
    )
    var showSubtitles by remember { mutableStateOf(false) }
    var showAudio by remember { mutableStateOf(false) }
    var volume by remember { mutableStateOf(100f) }
    var errorText by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(item.id) {
        runtime.startRealtime()
        runtime.ws.events.collect { event ->
            when (event) {
                is WsEvent.Playback -> {
                    val reduced = PlaybackReducer.reduce(viewModel.state.value, event.session, event.originDeviceId)
                    if (reduced != null) viewModel.applyServerState(reduced)
                }
                is WsEvent.Failure -> errorText = event.message
                else -> Unit
            }
        }
    }
    val stopped by viewModel.stopped.collectAsState()
    LaunchedEffect(stopped) { if (stopped) onExit() }
    val apiError by viewModel.error.collectAsState()
    LaunchedEffect(apiError) { errorText = apiError }

    DisposableEffect(Unit) {
        onDispose { }
    }

    Box(modifier = Modifier.fillMaxSize().background(Color.Black)) {
        AndroidView(
            factory = { ctx ->
                PlayerView(ctx).apply {
                    layoutParams = ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.MATCH_PARENT,
                    )
                    useController = false
                    setShowNextButton(false)
                    setShowPreviousButton(false)
                }
            },
            update = { it.player = viewModel.player },
            modifier = Modifier.fillMaxSize(),
        )

        Column(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .background(
                    Brush.verticalGradient(
                        0f to Color.Transparent,
                        1f to Color(0xCC07080B),
                    )
                )
                .padding(horizontal = 48.dp, vertical = 22.dp),
        ) {
            Text(
                item.displayTitle,
                color = NexusText,
                fontSize = 18.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                TvButton("⏮ 10s") { viewModel.seekBy(-10.0) }
                TvButton(if (viewModel.player.isPlaying) "Pause" else "Play") {
                    viewModel.togglePlayPause()
                }
                TvButton("Stop") { viewModel.stop() }
                TvButton("10s ⏭") { viewModel.seekBy(10.0) }
                TvButton("Subtitles") { showSubtitles = true }
                TvButton("Audio") { showAudio = true }
                TvButton("− Vol") { volume = (volume - 10).coerceAtLeast(0f); viewModel.setVolume(volume.toInt()) }
                TvButton("+ Vol") { volume = (volume + 10).coerceAtMost(100f); viewModel.setVolume(volume.toInt()) }
            }
            if (errorText != null) {
                Spacer(Modifier.height(8.dp))
                Text(errorText ?: "", color = Color(0xFFFF8A8A), fontSize = 12.sp)
            }
        }
    }

    if (showSubtitles) {
        AlertDialog(
            onDismissRequest = { showSubtitles = false },
            confirmButton = {},
            title = { Text("Subtitles", color = NexusText) },
            text = {
                Column {
                    TvButton("Off") { viewModel.selectSubtitle(-1); showSubtitles = false }
                    item.subtitles.forEachIndexed { index, track ->
                        Spacer(Modifier.height(6.dp))
                        TvButton("${track.language ?: "und"} · ${track.codec}") {
                            viewModel.selectSubtitle(index)
                            showSubtitles = false
                        }
                    }
                }
            },
        )
    }
    if (showAudio) {
        AlertDialog(
            onDismissRequest = { showAudio = false },
            confirmButton = {},
            title = { Text("Audio track", color = NexusText) },
            text = {
                Column {
                    item.audioTracks.forEachIndexed { index, track ->
                        Spacer(Modifier.height(6.dp))
                        TvButton("#${index + 1} ${track.language ?: "und"} · ${track.codec}") {
                            viewModel.selectAudio(index)
                            showAudio = false
                        }
                    }
                }
            },
        )
    }
}
