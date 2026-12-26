package io.nexus.cinema.tv.ui

import android.view.ViewGroup
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onKeyEvent
import androidx.compose.ui.input.key.type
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
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import io.nexus.cinema.core.CommandRequest
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.PlaybackReducer
import io.nexus.cinema.core.PlayerState
import io.nexus.cinema.core.SessionState
import io.nexus.cinema.core.WsEvent
import io.nexus.cinema.core.absoluteStream
import io.nexus.cinema.core.absoluteUrl
import io.nexus.cinema.tv.TvRuntime
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** A validated online stream sent to the TV (from the phone or the TV's own session). */
data class TvOnlinePlay(val url: String, val kind: String, val title: String)

class TvPlayerViewModel(
    private val runtime: TvRuntime,
    val item: MediaItem?,
    val online: TvOnlinePlay?,
    hint: SessionState?,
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
    val preparing = MutableStateFlow(false)
    private var released = false

    private var sessionId: String? = null
    private var lastRevision = -1L
    private var lastSentPosition = -1.0
    private val httpFactory = DefaultHttpDataSource.Factory()
        // Auth headers work for BOTH the library stream and the server-side
        // online relay; only a raw external URL would need none.
        .setDefaultRequestProperties(runtime.api.authHeaders)
        .setAllowCrossProtocolRedirects(true)

    init {
        val startPosition = hint?.positionSeconds
            ?: (item?.resumePositionSeconds ?: 0.0)
        if (item != null) {
            val subtitles = item.subtitles.filter { !it.embedded && !it.url.isNullOrBlank() }.map { track ->
                PlayerMediaItem.SubtitleConfiguration.Builder(
                    android.net.Uri.parse(track.absoluteUrl(runtime.baseUrl))
                )
                    .setMimeType(
                        when (track.codec?.lowercase()) {
                            "webvtt" -> MimeTypes.TEXT_VTT
                            "ass", "ssa" -> MimeTypes.TEXT_SSA
                            else -> MimeTypes.APPLICATION_SUBRIP
                        }
                    )
                    .setLanguage(track.language ?: "und")
                    .setLabel(track.title ?: track.language ?: "Subtitle")
                    .setSelectionFlags(0)
                    .build()
            }
            val mediaItem = PlayerMediaItem.Builder()
                .setUri(item.absoluteStream(runtime.baseUrl))
                .setSubtitleConfigurations(subtitles)
                .build()
            player.setMediaSource(
                ProgressiveMediaSource.Factory(httpFactory).createMediaSource(mediaItem)
            )
            player.prepare()
        }
        if (startPosition > 1) {
            player.seekTo((startPosition * 1000).toLong())
        }
        player.addListener(object : Player.Listener {
            override fun onPlayerError(e: PlaybackException) {
                error.value = when (e.errorCodeName) {
                    "ERROR_CODE_IO_NETWORK_CONNECTION_FAILED",
                    "ERROR_CODE_IO_NETWORK_CONNECTION_TIMEOUT" ->
                        "Network problem while streaming. Check the server connection, then retry."
                    else -> "Playback error: ${e.errorCodeName}"
                }
                preparing.value = false
            }

            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_READY) {
                    error.value = null
                    preparing.value = false
                }
            }
        })

        if (hint != null) {
            // Session already started on this TV (sent from the phone): join it.
            sessionId = hint.id
            lastRevision = hint.revision
            state.value = PlaybackReducer.reduce(null, hint, null)
            player.playWhenReady = hint.status == "playing"
            player.setPlaybackSpeed((hint.speed.takeIf { it > 0 } ?: 1.0).toFloat())
            player.volume = (hint.volume / 100f).coerceIn(0f, 1f)
            if (item == null) attachOnlineSource(hint)
        } else {
            player.playWhenReady = true
            scope.launch {
                runCatching {
                    if (item != null) {
                        runtime.api.createSession(
                            mediaId = item.id,
                            deviceId = runtime.store.deviceId.ifBlank { null },
                            positionSeconds = startPosition,
                        )
                    } else {
                        val stream = online ?: TvOnlinePlay("", "direct", "Online stream")
                        runtime.api.createOnlineSession(
                            url = stream.url,
                            kind = stream.kind,
                            title = stream.title,
                            deviceId = runtime.store.deviceId.ifBlank { null },
                            positionSeconds = startPosition,
                        )
                    }
                }.onSuccess { session ->
                    sessionId = session.id
                    lastRevision = session.revision
                    state.value = PlaybackReducer.reduce(null, session, runtime.store.deviceId)
                    if (item == null) attachOnlineSource(session)
                }.onFailure { error.value = it.message }
            }
        }
        scope.launch {
            while (true) {
                delay(5000)
                syncPosition()
            }
        }
    }

    /**
     * Online streams play through the NEXUS relay instead of the raw link:
     * TVs often cannot reach foreign file hosts directly, and the relay also
     * keeps authentication and Range/seek handling consistent.
     */
    private fun attachOnlineSource(session: SessionState) {
        val url = session.online?.url ?: online?.url ?: return
        if (url.isBlank()) return
        val kind = session.online?.kind ?: online?.kind ?: "direct"
        preparing.value = true
        val builder = PlayerMediaItem.Builder()
            .setUri(android.net.Uri.parse(runtime.config.sessionOnlineStream(session.id)))
        when (kind) {
            "hls" -> builder.setMimeType(MimeTypes.APPLICATION_M3U8)
            "dash" -> builder.setMimeType(MimeTypes.APPLICATION_MPD)
        }
        player.setMediaSource(
            DefaultMediaSourceFactory(httpFactory).createMediaSource(builder.build())
        )
        player.prepare()
    }

    /** Try the same source again after a playback error. */
    fun retry() {
        error.value = null
        preparing.value = true
        player.prepare()
        player.play()
    }

    /** Feed a WebSocket frame into the player. Only frames for this TV are used. */
    fun onPlayback(session: SessionState, originDeviceId: String?) {
        if (session.deviceId != runtime.store.deviceId) return
        if (sessionId == null) sessionId = session.id
        if (session.id != sessionId) return
        val reduced = PlaybackReducer.reduce(state.value, session, originDeviceId) ?: return
        applyServerState(reduced)
    }

    private fun applyServerState(incoming: PlayerState) {
        if (incoming.revision <= lastRevision) return
        lastRevision = incoming.revision
        state.value = incoming
        if (incoming.originDeviceId == runtime.store.deviceId) return
        when (incoming.status) {
            "playing" -> {
                val diff = kotlin.math.abs(player.currentPosition / 1000.0 - incoming.positionSeconds)
                if (diff > 3) player.seekTo((incoming.positionSeconds * 1000).toLong())
                player.play()
            }
            "paused" -> {
                val diff = kotlin.math.abs(player.currentPosition / 1000.0 - incoming.positionSeconds)
                if (diff > 3) player.seekTo((incoming.positionSeconds * 1000).toLong())
                player.pause()
            }
            "stopped", "ended" -> {
                player.stop()
                stopped.value = true
            }
        }
        player.volume = (incoming.volume / 100f).coerceIn(0f, 1f)
        player.setPlaybackSpeed((incoming.speed.takeIf { it > 0 } ?: 1.0).toFloat())
        // Subtitle and aspect commands from the phone are applied, not just
        // recorded: index maps to the matching subtitle language.
        if (incoming.subtitleIndex < 0) {
            val params = trackSelector.buildUponParameters()
                .setRendererDisabled(C.TRACK_TYPE_TEXT, true)
            trackSelector.parameters = params.build()
        } else if (item != null) {
            item.subtitles.getOrNull(incoming.subtitleIndex)?.let { track ->
                val params = trackSelector.buildUponParameters()
                    .setRendererDisabled(C.TRACK_TYPE_TEXT, false)
                params.setPreferredTextLanguage(track.language ?: "und")
                trackSelector.parameters = params.build()
            }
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
        val target = (player.currentPosition / 1000.0 + deltaSeconds).coerceAtLeast(0.0)
        player.seekTo((target * 1000).toLong())
        send("SEEK", position = target)
    }

    fun setVolume(percent: Int) {
        val clamped = percent.coerceIn(0, 100)
        player.volume = (clamped / 100f).coerceIn(0f, 1f)
        send("SET_VOLUME", volume = clamped)
    }

    fun selectSubtitle(index: Int) {
        val track = item?.subtitles?.getOrNull(index)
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
        val track = item?.audioTracks?.getOrNull(index)
        val params = trackSelector.buildUponParameters()
        track?.language?.let { params.setPreferredAudioLanguage(it) }
        trackSelector.parameters = params.build()
        send("SET_AUDIO_TRACK", audioIndex = index)
    }

    private fun syncPosition() {
        if (!player.isPlaying) return
        val position = player.currentPosition / 1000.0
        if (kotlin.math.abs(position - lastSentPosition) < 5) return
        lastSentPosition = position
        // PROGRESS keeps the server position fresh without touching the
        // status or polluting the watch history / audit trail.
        send("PROGRESS", position = position)
    }

    private fun send(
        command: String,
        position: Double? = null,
        volume: Int? = null,
        subtitleIndex: Int? = null,
        audioIndex: Int? = null,
    ) {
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
        shutdown()
    }

    /**
     * Deterministic teardown. This ViewModel is activity-scoped, so without an
     * explicit release a stopped player instance used to survive in the
     * ViewModelStore: re-opening the same title returned the dead instance and
     * every button press replayed the old frozen state. `shutdown()` is now
     * also called from the composable's `onDispose`, so a fresh ViewModel (and
     * a fresh ExoPlayer) is created for every playback.
     */
    fun shutdown() {
        if (released) return
        released = true
        val id = sessionId
        if (id != null && stopped.value != true) {
            CoroutineScope(Dispatchers.IO).launch {
                runCatching { runtime.api.stopSession(id) }
            }
        }
        runCatching { player.stop() }
        runCatching { player.release() }
        scope.cancel()
    }
}

@Composable
fun TvPlayerScreen(
    runtime: TvRuntime,
    item: MediaItem?,
    online: TvOnlinePlay?,
    hint: SessionState?,
    vmKey: String,
    onExit: () -> Unit,
    onNext: (MediaItem) -> Unit,
    onSessionAttached: (String) -> Unit = {},
) {
    val context = LocalContext.current
    val viewModel: TvPlayerViewModel = viewModel(
        key = vmKey,
        factory = object : androidx.lifecycle.ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T =
                TvPlayerViewModel(runtime, item, online, hint, context.applicationContext) as T
        },
    )
    // Release the decoder the moment the screen leaves composition (Stop,
    // Back, a new transfer or the next episode). Without this the old player
    // instance kept running in the activity-scoped ViewModelStore.
    DisposableEffect(viewModel) {
        onDispose { viewModel.shutdown() }
    }
    val playerState by viewModel.state.collectAsState()
    val stopped by viewModel.stopped.collectAsState()
    val apiError by viewModel.error.collectAsState()
    var controlsVisible by remember { mutableStateOf(true) }
    var showSubtitles by remember { mutableStateOf(false) }
    var showAudio by remember { mutableStateOf(false) }
    var errorText by remember { mutableStateOf<String?>(null) }
    val rootFocus = remember { FocusRequester() }
    val controlsFocus = remember { FocusRequester() }
    // Tell the root which session this screen is attached to, so incoming
    // frames for the SAME session (e.g. a remote-control seek from the phone)
    // do not rebuild the player screen from scratch.
    LaunchedEffect(playerState?.sessionId) {
        val id = playerState?.sessionId
        if (!id.isNullOrBlank()) onSessionAttached(id)
    }

    LaunchedEffect(vmKey) {
        runtime.startRealtime()
        runtime.ws.events.collect { event ->
            when (event) {
                is WsEvent.Playback -> viewModel.onPlayback(event.session, event.originDeviceId)
                is WsEvent.Failure -> errorText = event.message
                else -> Unit
            }
        }
    }
    LaunchedEffect(stopped) { if (stopped) onExit() }
    LaunchedEffect(apiError) { errorText = apiError }

    // Auto-hide controls after a few seconds without interaction.
    LaunchedEffect(controlsVisible, showSubtitles, showAudio) {
        if (controlsVisible && !showSubtitles && !showAudio) {
            delay(6000)
            controlsVisible = false
        }
    }
    LaunchedEffect(controlsVisible) {
        runCatching { if (controlsVisible) controlsFocus.requestFocus() else rootFocus.requestFocus() }
    }

    BackHandler { onExit() }

    val aspect = playerState?.aspect ?: "fit"
    val title = when {
        item != null && item.kind == "episode" -> item.episodeLabel
        item != null -> item.displayTitle
        else -> online?.title?.ifBlank { "Online stream" } ?: "Online stream"
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            .focusRequester(rootFocus)
            .focusable()
            .onKeyEvent { keyEvent ->
                if (keyEvent.type != KeyEventType.KeyDown || controlsVisible) return@onKeyEvent false
                when (keyEvent.key) {
                    Key.DirectionCenter, Key.Enter -> {
                        viewModel.togglePlayPause()
                        true
                    }
                    Key.DirectionLeft -> {
                        viewModel.seekBy(-10.0)
                        true
                    }
                    Key.DirectionRight -> {
                        viewModel.seekBy(10.0)
                        true
                    }
                    Key.DirectionUp -> {
                        viewModel.setVolume(((viewModel.player.volume * 100).toInt()) + 5)
                        true
                    }
                    Key.DirectionDown -> {
                        viewModel.setVolume(((viewModel.player.volume * 100).toInt()) - 5)
                        true
                    }
                    Key.Menu, Key.MediaPlayPause -> {
                        controlsVisible = true
                        true
                    }
                    else -> false
                }
            },
    ) {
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
                    setShutterBackgroundColor(android.graphics.Color.BLACK)
                }
            },
            update = { view ->
                view.player = viewModel.player
                view.resizeMode = when (aspect) {
                    "fill" -> AspectRatioFrameLayout.RESIZE_MODE_FILL
                    "zoom" -> AspectRatioFrameLayout.RESIZE_MODE_ZOOM
                    else -> AspectRatioFrameLayout.RESIZE_MODE_FIT
                }
            },
            onRelease = { it.player = null },
            modifier = Modifier.fillMaxSize(),
        )

        // Always-visible error card. Playback errors used to live inside the
        // auto-hiding controls, so failures showed as a silent black screen.
        if (errorText != null) {
            Column(
                modifier = Modifier
                    .align(Alignment.Center)
                    .fillMaxWidth()
                    .padding(horizontal = 120.dp)
                    .background(Color(0xE6140A0B), RoundedCornerShape(16.dp))
                    .padding(28.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text("Playback problem", color = Color(0xFFFF8A8A),
                     fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.height(8.dp))
                Text(errorText ?: "", color = NexusText, fontSize = 15.sp,
                     modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(18.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Box(Modifier.focusRequester(controlsFocus)) {
                        TvButton("Retry", primary = true) { viewModel.retry() }
                    }
                    TvButton("Back") { onExit() }
                }
            }
        }

        if (controlsVisible) {
            Column(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .background(
                        Brush.verticalGradient(
                            0f to Color.Transparent,
                            1f to Color(0xE6050608),
                        )
                    )
                    .padding(horizontal = 48.dp, vertical = 26.dp),
            ) {
                Text(
                    title,
                    color = NexusText,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(Modifier.height(6.dp))
                val s = playerState
                if (s != null) {
                    val pos = s.positionSeconds
                    val dur = s.durationSeconds
                    Text(
                        "${if (s.status == "playing") "▶ Playing" else "❚❚ Paused"}  ·  " +
                            Format.position(pos) + if (dur > 0) " / ${Format.position(dur)}" else "" +
                            "  ·  Vol ${s.volume}%" + if (s.speed != 1.0) "  ·  ${s.speed}x" else "",
                        color = NexusAccent,
                        fontSize = 14.sp,
                    )
                } else {
                    Text(
                        if (online != null) "Online · ${online.kind.uppercase()}" else "Starting playback…",
                        color = NexusAccent,
                        fontSize = 14.sp,
                    )
                }
                Spacer(Modifier.height(14.dp))
                Row(
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(Modifier.focusRequester(controlsFocus)) {
                        TvButton("⏪ 10s") { viewModel.seekBy(-10.0); controlsVisible = true }
                    }
                    TvButton(if (viewModel.player.isPlaying) "❚❚ Pause" else "▶ Play", primary = true) {
                        viewModel.togglePlayPause()
                        controlsVisible = true
                    }
                    TvButton("10s ⏩") { viewModel.seekBy(10.0); controlsVisible = true }
                    if (item != null) {
                        TvButton("Subtitles") { showSubtitles = true }
                        TvButton("Audio") { showAudio = true }
                    }
                    if (item != null && item.nextEpisode != null) {
                        TvButton("Next episode") { item.nextEpisode?.let(onNext) }
                    }
                    TvButton("Stop") { viewModel.stop() }
                }
                if (errorText != null) {
                    Spacer(Modifier.height(8.dp))
                    Text(errorText ?: "", color = Color(0xFFFF8A8A), fontSize = 13.sp)
                }
                Spacer(Modifier.height(10.dp))
                Text(
                    if (playerState == null || !controlsVisible) "" else
                        "OK: play/pause · ◀ ▶: seek 10s · ▲ ▼: volume · MENU: show controls",
                    color = NexusMuted,
                    fontSize = 12.sp,
                )
            }
        }
    }

    if (showSubtitles) {
        AlertDialog(
            onDismissRequest = { showSubtitles = false },
            containerColor = io.nexus.cinema.core.NexusSurfaceHigh,
            confirmButton = {},
            title = { Text("Subtitles", color = NexusText) },
            text = {
                Column {
                    TvButton("Off") { viewModel.selectSubtitle(-1); showSubtitles = false; controlsVisible = true }
                    item?.subtitles?.forEachIndexed { index, track ->
                        Spacer(Modifier.height(6.dp))
                        TvButton(
                            (if (track.external) "Online · " else if (track.embedded) "Embedded · " else "")
                                + "${track.language ?: "und"} · ${track.codec ?: "sub"}"
                        ) {
                            viewModel.selectSubtitle(index)
                            showSubtitles = false
                            controlsVisible = true
                        }
                    }
                    if (item?.subtitles.isNullOrEmpty()) {
                        Text(
                            "No subtitles in this title. Add one from the phone app's title page.",
                            color = NexusMuted,
                            fontSize = 13.sp,
                            modifier = Modifier.padding(top = 8.dp),
                        )
                    }
                }
            },
        )
    }
    if (showAudio) {
        AlertDialog(
            onDismissRequest = { showAudio = false },
            containerColor = io.nexus.cinema.core.NexusSurfaceHigh,
            confirmButton = {},
            title = { Text("Audio track", color = NexusText) },
            text = {
                Column {
                    item?.audioTracks?.forEachIndexed { index, track ->
                        Spacer(Modifier.height(6.dp))
                        TvButton("#${index + 1} ${track.language ?: "und"} · ${track.codec ?: "audio"}") {
                            viewModel.selectAudio(index)
                            showAudio = false
                            controlsVisible = true
                        }
                    }
                }
            },
        )
    }
}
