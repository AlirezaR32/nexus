package io.nexus.cinema.mobile.ui

import android.app.Activity
import android.content.Context
import android.content.pm.ActivityInfo
import android.view.ViewGroup
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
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
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import io.nexus.cinema.core.CommandRequest
import io.nexus.cinema.core.DeviceInfo
import io.nexus.cinema.core.Format
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusDanger
import io.nexus.cinema.core.NexusMuted
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.absoluteStream
import io.nexus.cinema.core.absoluteUrl
import io.nexus.cinema.mobile.CinemaRuntime
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** A validated external stream sent to the player. */
data class OnlinePlay(val url: String, val kind: String, val title: String)

class PlayerViewModel(
    private val runtime: CinemaRuntime,
    val item: MediaItem?,
    val online: OnlinePlay?,
    appContext: Context,
) : ViewModel() {
    private val context: Context = appContext
    val trackSelector = DefaultTrackSelector(context)
    val player: ExoPlayer = ExoPlayer.Builder(context)
        .setTrackSelector(trackSelector)
        .build()
    private val scope = kotlinx.coroutines.MainScope()
    private var lastSentPosition = -1.0
    private var transferred = false
    private var released = false
    val sessionIdState = MutableStateFlow<String?>(null)
    val errorState = MutableStateFlow<String?>(null)
    var aspect by mutableStateOf("fit")
        private set
    var speed by mutableStateOf(1.0)
        private set

    init {
        val dataSourceFactory = DefaultHttpDataSource.Factory()
            // Auth headers work for the library stream and the online relay.
            .setDefaultRequestProperties(runtime.api.authHeaders)
            .setAllowCrossProtocolRedirects(true)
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
            val mediaItemBuilder = PlayerMediaItem.Builder()
                .setUri(item.absoluteStream(runtime.baseUrl))
                .setSubtitleConfigurations(subtitles)
            val mediaSource = DefaultMediaSourceFactory(dataSourceFactory)
                .createMediaSource(mediaItemBuilder.build())
            player.setMediaSource(mediaSource)
            player.prepare()
            player.playWhenReady = true
            if (item.resumePositionSeconds > 1) {
                player.seekTo((item.resumePositionSeconds * 1000).toLong())
            }
            scope.launch {
                runCatching {
                    runtime.api.createSession(
                        mediaId = item.id,
                        deviceId = runtime.store.deviceId.ifBlank { null },
                        positionSeconds = item.resumePositionSeconds,
                    )
                }.onSuccess { sessionIdState.value = it.id }
                    .onFailure { errorState.value = it.message }
            }
        } else {
            // Online links play through the NEXUS relay: the phone often cannot
            // reach the source host directly, and the session must exist for the
            // relay endpoint anyway. Prepare once the server has validated the
            // URL and created the session.
            player.playWhenReady = true
            scope.launch {
                runCatching {
                    val stream = online ?: OnlinePlay("", "direct", "Online stream")
                    runtime.api.createOnlineSession(
                        url = stream.url,
                        kind = stream.kind,
                        title = stream.title,
                        deviceId = runtime.store.deviceId.ifBlank { null },
                    )
                }.onSuccess { session ->
                    sessionIdState.value = session.id
                    val url = session.online?.url ?: online?.url ?: ""
                    val kind = session.online?.kind ?: online?.kind ?: "direct"
                    if (url.isNotBlank()) {
                        val builder = PlayerMediaItem.Builder().setUri(
                            android.net.Uri.parse(runtime.config.sessionOnlineStream(session.id))
                        )
                        when (kind) {
                            "hls" -> builder.setMimeType(MimeTypes.APPLICATION_M3U8)
                            "dash" -> builder.setMimeType(MimeTypes.APPLICATION_MPD)
                        }
                        player.setMediaSource(
                            DefaultMediaSourceFactory(dataSourceFactory).createMediaSource(builder.build())
                        )
                        player.prepare()
                    }
                }.onFailure { errorState.value = it.message }
            }
        }

        player.addListener(object : Player.Listener {
            override fun onPlayerError(error: PlaybackException) {
                errorState.value = "Playback error: ${error.errorCodeName}"
            }
        })

        scope.launch {
            while (true) {
                delay(5000)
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

    fun togglePlayPause() {
        if (player.isPlaying) pause() else play()
    }

    fun seekTo(positionSeconds: Double) {
        val target = positionSeconds.coerceAtLeast(0.0)
        player.seekTo((target * 1000).toLong())
        send("SEEK", position = target)
    }

    fun seekBy(deltaSeconds: Double) {
        seekTo((player.currentPosition / 1000.0) + deltaSeconds)
    }

    fun selectAudio(index: Int) {
        val track = item?.audioTracks?.getOrNull(index)
        val params = trackSelector.buildUponParameters()
        if (track?.language != null) params.setPreferredAudioLanguage(track.language)
        trackSelector.parameters = params.build()
        send("SET_AUDIO_TRACK", audioIndex = index)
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

    fun applySpeed(value: Double) {
        speed = value
        player.setPlaybackSpeed(value.toFloat())
        send("SET_SPEED", speed = value)
    }

    fun applyAspect(value: String) {
        aspect = value
        send("SET_ASPECT", aspect = value)
    }

    fun setQuality(maxHeight: Int) {
        val params = trackSelector.buildUponParameters()
        when (maxHeight) {
            480 -> params.setMaxVideoSize(854, 480)
            720 -> params.setMaxVideoSize(1280, 720)
            1080 -> params.setMaxVideoSize(1920, 1080)
            else -> params.setMaxVideoSize(3840, 2160)
        }
        trackSelector.parameters = params.build()
    }

    fun markTransferred() {
        transferred = true
        player.pause()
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
        speed: Double? = null,
        aspect: String? = null,
    ) {
        val id = sessionIdState.value ?: return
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
                        speed = speed,
                        aspect = aspect,
                    )
                )
            }
        }
    }

    override fun onCleared() {
        shutdown()
    }

    /**
     * Deterministic teardown. The ViewModel is activity-scoped in this app, so
     * `onCleared()` would only fire when the whole app closes - after Back the
     * screen simply leaves composition and the player used to keep decoding
     * audio in the background. `shutdown()` is called from the composable's
     * `onDispose` instead: the decoder is released, the periodic sync stops
     * and the server session is stopped, so playback ends immediately.
     */
    fun shutdown() {
        if (released) return
        released = true
        if (!transferred) {
            sessionIdState.value?.let { id ->
                kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch {
                    runCatching { runtime.api.stopSession(id) }
                }
            }
        }
        runCatching { player.stop() }
        runCatching { player.release() }
        scope.cancel()
    }
}

@Composable
fun PlayerScreen(
    runtime: CinemaRuntime,
    item: MediaItem?,
    online: OnlinePlay? = null,
    vmKey: String = "player",
    onExit: () -> Unit,
    onNext: (MediaItem) -> Unit,
    onSentToTv: (String) -> Unit,
) {
    val context = LocalContext.current
    val activity = context as? Activity
    val viewModel: PlayerViewModel = viewModel(
        key = vmKey,
        factory = object : androidx.lifecycle.ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T =
                PlayerViewModel(runtime, item, online, context.applicationContext) as T
        },
    )
    // Kill playback the moment this screen leaves composition (Back press,
    // bottom-tab switch, transfer to the TV or a new "next episode" screen).
    DisposableEffect(viewModel) {
        onDispose { viewModel.shutdown() }
    }
    val scope = rememberCoroutineScope()
    var controlsVisible by remember { mutableStateOf(true) }
    var position by remember { mutableStateOf(0L) }
    var duration by remember { mutableStateOf(0L) }
    var playing by remember { mutableStateOf(true) }
    var dragging by remember { mutableStateOf(false) }
    var dragValue by remember { mutableStateOf(0f) }
    var dialog by remember { mutableStateOf<String?>(null) }
    var devices by remember { mutableStateOf<List<DeviceInfo>>(emptyList()) }
    var showTvPicker by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var landscape by remember { mutableStateOf(false) }
    val error by viewModel.errorState.collectAsState()

    val title = when {
        item != null && item.kind == "episode" -> item.episodeLabel
        item != null -> item.displayTitle
        else -> online?.title?.ifBlank { "Online stream" } ?: "Online stream"
    }

    // Immersive full-screen playback: hide the system bars while the player is open.
    DisposableEffect(Unit) {
        val window = activity?.window
        val controller = window?.let { WindowCompat.getInsetsController(it, it.decorView) }
        controller?.hide(WindowInsetsCompat.Type.systemBars())
        controller?.systemBarsBehavior =
            WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        onDispose {
            controller?.show(WindowInsetsCompat.Type.systemBars())
            activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }

    DisposableEffect(landscape) {
        activity?.requestedOrientation = if (landscape) {
            ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        } else {
            ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
        }
        onDispose { }
    }

    LaunchedEffect(Unit) {
        runCatching { runtime.api.devices() }.onSuccess { devices = it.devices }
    }

    LaunchedEffect(Unit) {
        while (true) {
            position = viewModel.player.currentPosition.coerceAtLeast(0L)
            val d = viewModel.player.duration
            duration = if (d > 0) d else 0L
            playing = viewModel.player.isPlaying
            delay(500)
        }
    }

    // Controls fade away while the video plays.
    LaunchedEffect(controlsVisible, playing, dialog, showTvPicker) {
        if (controlsVisible && playing && dialog == null && !showTvPicker) {
            delay(3500)
            controlsVisible = false
        }
    }

    BackHandler {
        if (controlsVisible && dialog == null) onExit() else controlsVisible = true
    }

    fun sendToTv(deviceId: String) {
        val sessionId = viewModel.sessionIdState.value
        if (sessionId == null) {
            message = "The playback session is still starting. Try again in a moment."
            return
        }
        scope.launch {
            try {
                runtime.api.transferSession(sessionId, deviceId)
                viewModel.markTransferred()
                showTvPicker = false
                onSentToTv(deviceId)
            } catch (e: Exception) {
                message = e.message ?: "Could not move playback to the TV"
            }
        }
    }

    val aspectMode = viewModel.aspect
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            .clickable(
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
            ) { controlsVisible = !controlsVisible },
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
                view.resizeMode = when (aspectMode) {
                    "fill" -> AspectRatioFrameLayout.RESIZE_MODE_FILL
                    "zoom" -> AspectRatioFrameLayout.RESIZE_MODE_ZOOM
                    else -> AspectRatioFrameLayout.RESIZE_MODE_FIT
                }
            },
            onRelease = { it.player = null },
            modifier = Modifier.fillMaxSize(),
        )

        if (controlsVisible) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(
                        Brush.verticalGradient(
                            0f to Color(0xB3000000),
                            0.28f to Color(0x22000000),
                            0.7f to Color(0x22000000),
                            1f to Color(0xCC000000),
                        )
                    )
            )

            // Top bar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .statusBarsPadding()
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .size(38.dp)
                        .clip(CircleShape)
                        .background(Color(0x66000000))
                        .clickable { onExit() },
                    contentAlignment = Alignment.Center,
                ) {
                    Text("←", color = Color.White, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.width(10.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        title,
                        color = Color.White,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (item?.genres?.isNotEmpty() == true || online != null) {
                        Text(
                            if (online != null) "Online · ${online.kind.uppercase()}"
                            else item?.genres?.take(2)?.joinToString(" · ") { it.replaceFirstChar { c -> c.uppercase() } }.orEmpty(),
                            color = Color(0xCCFFFFFF),
                            fontSize = 11.sp,
                        )
                    }
                }
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(20.dp))
                        .background(Color(0x66000000))
                        .clickable {
                            if (devices.none { it.kind == "tv" && it.status == "approved" }) {
                                message = "No paired TV is available. Pair a TV from the TV tab."
                            } else {
                                showTvPicker = true
                            }
                        }
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                ) {
                    Text("▣ Play on TV", color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                }
            }

            // Center controls
            Row(
                modifier = Modifier.align(Alignment.Center),
                horizontalArrangement = Arrangement.spacedBy(26.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                CircleControl("−10") { viewModel.seekBy(-10.0); controlsVisible = true }
                Box(
                    modifier = Modifier
                        .size(66.dp)
                        .clip(CircleShape)
                        .background(Color(0xCCFFFFFF))
                        .clickable { viewModel.togglePlayPause(); controlsVisible = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        if (playing) "❚❚" else "▶",
                        color = Color(0xFF050608),
                        fontSize = 22.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
                CircleControl("+10") { viewModel.seekBy(10.0); controlsVisible = true }
            }

            // Bottom controls
            Column(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .padding(horizontal = 14.dp, vertical = 12.dp),
            ) {
                if (message != null || error != null) {
                    Text(
                        message ?: error ?: "",
                        color = if (error != null) NexusDanger else NexusAccent,
                        fontSize = 12.sp,
                        modifier = Modifier.padding(bottom = 4.dp),
                    )
                }
                val total = duration
                val shown = if (dragging) dragValue else position.toFloat()
                Slider(
                    value = shown.coerceIn(0f, total.coerceAtLeast(1L).toFloat()),
                    onValueChange = {
                        dragging = true
                        dragValue = it
                        controlsVisible = true
                    },
                    onValueChangeFinished = {
                        viewModel.seekTo(dragValue / 1000.0)
                        dragging = false
                    },
                    valueRange = 0f..total.coerceAtLeast(1L).toFloat(),
                    colors = SliderDefaults.colors(
                        thumbColor = NexusAccent,
                        activeTrackColor = NexusAccent,
                        inactiveTrackColor = Color(0x55FFFFFF),
                    ),
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    val shownMs = shown.toLong()
                    Text(
                        Format.position(shownMs / 1000.0),
                        color = Color.White,
                        fontSize = 11.sp,
                    )
                    Spacer(Modifier.weight(1f))
                    Text(
                        "-" + Format.position((total - shownMs).coerceAtLeast(0L) / 1000.0),
                        color = Color(0xCCFFFFFF),
                        fontSize = 11.sp,
                    )
                }
                Spacer(Modifier.height(8.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    OverlayButton("CC") { dialog = "subtitles" }
                    OverlayButton("Audio") { dialog = "audio" }
                    OverlayButton("${trimSpeed(viewModel.speed)}x") { dialog = "speed" }
                    OverlayButton("Aspect") { dialog = "aspect" }
                    if (item != null) OverlayButton("Quality") { dialog = "quality" }
                    OverlayButton("Rotate") { landscape = !landscape; controlsVisible = true }
                    if (item != null && item.nextEpisode != null) {
                        OverlayButton("Next ▸") { item.nextEpisode?.let(onNext) }
                    }
                }
            }
        }
    }

    if (showTvPicker) {
        val approved = devices.filter { it.kind == "tv" && it.status == "approved" }
        AlertDialog(
            onDismissRequest = { showTvPicker = false },
            containerColor = io.nexus.cinema.core.NexusSurfaceHigh,
            confirmButton = {},
            title = { Text("Play on TV", color = NexusText) },
            text = {
                Column {
                    Text(
                        "Playback moves to the TV at the current position. This phone becomes the remote.",
                        color = NexusMuted,
                        fontSize = 11.sp,
                        lineHeight = 16.sp,
                        modifier = Modifier.padding(bottom = 8.dp),
                    )
                    approved.forEach { device ->
                        Text(
                            device.name.ifBlank { "Android TV" },
                            color = NexusText,
                            fontSize = 14.sp,
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { sendToTv(device.id) }
                                .padding(vertical = 10.dp),
                        )
                    }
                }
            },
            dismissButton = {
                TextButton(onClick = { showTvPicker = false }) { Text("Cancel", color = NexusMuted) }
            },
        )
    }

    when (dialog) {
        "subtitles" -> {
            val tracks = item?.subtitles.orEmpty()
            OptionDialog(
                title = "Subtitles",
                options = buildList {
                    add("Off" to { viewModel.selectSubtitle(-1) })
                    tracks.forEachIndexed { index, track ->
                        val label = (if (track.external) "Online · " else if (track.embedded) "Embedded · " else "") +
                            "${track.language ?: "und"} · ${track.codec ?: "sub"}" +
                            (track.title?.let { " · $it" } ?: "")
                        add(label to { viewModel.selectSubtitle(index) })
                    }
                },
                emptyText = "No subtitles in this file. Open the title page and use Find online.",
                onDismiss = { dialog = null },
            )
        }
        "audio" -> {
            val tracks = item?.audioTracks.orEmpty()
            OptionDialog(
                title = "Audio track",
                options = tracks.mapIndexed { index, track ->
                    val label = "#${index + 1} ${track.language ?: "und"} · ${track.codec ?: "audio"}" +
                        (track.channels?.let { " · ${it}ch" } ?: "") +
                        (track.title?.takeIf { it.isNotBlank() }?.let { " · $it" } ?: "")
                    label to { viewModel.selectAudio(index) }
                },
                emptyText = "No audio track list is available.",
                onDismiss = { dialog = null },
            )
        }
        "speed" -> OptionDialog(
            title = "Playback speed",
            options = listOf(0.5, 0.75, 1.0, 1.25, 1.5, 2.0).map { s ->
                "${trimSpeed(s)}x" to { viewModel.applySpeed(s) }
            },
            onDismiss = { dialog = null },
        )
        "aspect" -> OptionDialog(
            title = "Aspect ratio",
            options = listOf(
                "Fit (letterbox)" to { viewModel.applyAspect("fit") },
                "Stretch (fill screen)" to { viewModel.applyAspect("fill") },
                "Zoom (crop to fill)" to { viewModel.applyAspect("zoom") },
            ),
            onDismiss = { dialog = null },
        )
        "quality" -> OptionDialog(
            title = "Video quality",
            options = listOf(
                "Auto (best available)" to { viewModel.setQuality(0) },
                "1080p" to { viewModel.setQuality(1080) },
                "720p" to { viewModel.setQuality(720) },
                "480p" to { viewModel.setQuality(480) },
            ),
            emptyText = "Local files have one video track, so the decoder uses its original quality.",
            onDismiss = { dialog = null },
        )
    }
}

private fun trimSpeed(value: Double): String =
    if (value == value.toLong().toDouble()) value.toLong().toString() else value.toString()

@Composable
private fun CircleControl(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(50.dp)
            .clip(CircleShape)
            .background(Color(0x66000000))
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun OverlayButton(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(10.dp))
            .background(Color(0x55000000))
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 8.dp),
    ) {
        Text(label, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun OptionDialog(
    title: String,
    options: List<Pair<String, () -> Unit>>,
    onDismiss: () -> Unit,
    emptyText: String = "Nothing to choose here.",
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = io.nexus.cinema.core.NexusSurfaceHigh,
        confirmButton = { TextButton(onClick = onDismiss) { Text("Close", color = NexusMuted) } },
        title = { Text(title, color = NexusText, fontWeight = FontWeight.SemiBold) },
        text = {
            Column {
                if (options.isEmpty()) {
                    Text(emptyText, color = NexusMuted, fontSize = 12.sp, lineHeight = 17.sp)
                }
                options.forEach { (label, action) ->
                    Text(
                        label,
                        color = NexusText,
                        fontSize = 13.sp,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                action()
                                onDismiss()
                            }
                            .padding(vertical = 10.dp),
                    )
                }
            }
        },
    )
}

