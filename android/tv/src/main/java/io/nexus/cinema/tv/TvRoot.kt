package io.nexus.cinema.tv

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.PrefsTokenStore
import io.nexus.cinema.core.SessionState
import io.nexus.cinema.core.WsEvent
import io.nexus.cinema.tv.ui.TvAuthScreen
import io.nexus.cinema.tv.ui.TvDetailScreen
import io.nexus.cinema.tv.ui.TvLibraryScreen
import io.nexus.cinema.tv.ui.TvOnlinePlay
import io.nexus.cinema.tv.ui.TvOnlineScreen
import io.nexus.cinema.tv.ui.TvPairingScreen
import io.nexus.cinema.tv.ui.TvPlayerScreen
import io.nexus.cinema.tv.ui.TvServerSetupScreen
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

sealed class TvScreen {
    data object Server : TvScreen()
    data object Auth : TvScreen()
    data class Pairing(val deviceId: String, val code: String?) : TvScreen()
    data object Library : TvScreen()
    data object Online : TvScreen()
    data class Detail(val item: MediaItem) : TvScreen()
    data class Player(
        val item: MediaItem?,
        val online: TvOnlinePlay? = null,
        val hint: SessionState? = null,
        val seq: Int = 0,
    ) : TvScreen()
}

@Composable
fun TvRoot(store: PrefsTokenStore, onChange: () -> Unit) {
    val baseUrl = store.baseUrl
    val token = store.accessToken
    val initial: TvScreen = when {
        baseUrl.isBlank() -> TvScreen.Server
        token.isBlank() -> TvScreen.Auth
        else -> TvScreen.Library
    }
    var screen by remember(baseUrl, token) { mutableStateOf<TvScreen>(initial) }
    val scope = rememberCoroutineScope()
    val runtime = remember(baseUrl) { TvRuntime(store, scope) }

    // Every playback gets a unique instance key. ViewModels live in the
    // activity-scoped store, so without this a stopped player instance was
    // returned again when the same title was re-opened: nothing played and
    // every key press replayed the old frozen state.
    var playSeq by remember { mutableIntStateOf(0) }
    fun nextSeq(): Int {
        playSeq += 1
        return playSeq
    }
    // Session the currently shown player is attached to. Remote-control frames
    // for THIS session must not rebuild the screen; frames for a new session
    // (a transfer from the phone) still must.
    var activePlayerSessionId by remember { mutableStateOf<String?>(null) }

    fun openPlayer(item: MediaItem) {
        activePlayerSessionId = null
        screen = TvScreen.Player(item = item, seq = nextSeq())
    }

    LaunchedEffect(token) {
        if (token.isBlank()) return@LaunchedEffect
        runtime.startRealtime()
        val status = runCatching { runtime.api.deviceStatus(store.deviceId) }.getOrNull()
        if (status != null) {
            when (status.device.status) {
                "pending" -> screen = TvScreen.Pairing(status.device.id, status.pairing?.code)
                "revoked" -> {
                    runtime.stopRealtime()
                    store.clearSession()
                    onChange()
                }
                else -> screen = TvScreen.Library
            }
        }
    }

    // Device heartbeat: keeps last_seen fresh for the phone's device list even
    // when no WebSocket frame is in flight (e.g. paused playback).
    LaunchedEffect(token) {
        if (token.isBlank()) return@LaunchedEffect
        while (true) {
            delay(60_000)
            val id = store.deviceId
            if (id.isNotBlank()) {
                runCatching { runtime.api.heartbeatDevice(id) }
            }
        }
    }

    // Receive playback sessions started by the phone or another device:
    // a transferred film opens the player on this TV without touching the phone stream.
    LaunchedEffect(token) {
        if (token.isBlank()) return@LaunchedEffect
        runtime.ws.events.collect { event ->
            if (event !is WsEvent.Playback) return@collect
            val session = event.session
            val self = store.deviceId
            if (session.deviceId != self) return@collect
            if (session.status != "playing" && session.status != "paused") return@collect
            val fromOther = event.originDeviceId != null && event.originDeviceId != self
            if (!fromOther) return@collect
            // Already playing exactly this session in the current player screen:
            // the player's own collector applies the frame, do not rebuild.
            if (screen is TvScreen.Player && activePlayerSessionId == session.id) return@collect
            val current = screen as? TvScreen.Player
            val staleHintRepeat = current?.hint?.id == session.id &&
                session.revision <= (current.hint?.revision ?: 0L)
            if (staleHintRepeat) return@collect
            val onlineStream = session.online
            if (onlineStream != null && onlineStream.url.isNotBlank()) {
                activePlayerSessionId = null
                screen = TvScreen.Player(
                    item = null,
                    online = TvOnlinePlay(onlineStream.url, onlineStream.kind, onlineStream.title),
                    hint = session,
                    seq = nextSeq(),
                )
            } else if (session.mediaId > 0) {
                val item = runCatching { runtime.api.media(session.mediaId) }.getOrNull()
                if (item != null) {
                    activePlayerSessionId = null
                    screen = TvScreen.Player(item = item, hint = session, seq = nextSeq())
                }
            }
        }
    }

    fun logout() {
        scope.launch {
            runCatching { runtime.api.logout() }
            runtime.stopRealtime()
            store.clearSession()
            onChange()
        }
    }

    BackHandler(enabled = screen !is TvScreen.Server && screen !is TvScreen.Auth) {
        screen = when (val s = screen) {
            is TvScreen.Detail -> TvScreen.Library
            is TvScreen.Player -> if (s.item != null) TvScreen.Detail(s.item) else TvScreen.Library
            is TvScreen.Pairing -> TvScreen.Auth
            is TvScreen.Online -> TvScreen.Library
            else -> TvScreen.Library
        }
    }

    when (val s = screen) {
        is TvScreen.Server -> TvServerSetupScreen(
            initial = store.baseUrl,
            onSaved = { url ->
                store.clearAll()
                store.baseUrl = url
                onChange()
            },
        )
        is TvScreen.Auth -> TvAuthScreen(
            runtime = runtime,
            onAuthenticated = { deviceId, code ->
                runtime.startRealtime()
                if (code != null) screen = TvScreen.Pairing(deviceId, code)
                else screen = TvScreen.Library
                onChange()
            },
            onBack = { screen = TvScreen.Server },
        )
        is TvScreen.Pairing -> TvPairingScreen(
            runtime = runtime,
            deviceId = s.deviceId,
            initialCode = s.code,
            onApproved = {
                screen = TvScreen.Library
                onChange()
            },
            onBack = { screen = TvScreen.Auth },
        )
        is TvScreen.Library -> TvLibraryScreen(
            runtime = runtime,
            onOpen = { screen = TvScreen.Detail(it) },
            onLogout = ::logout,
            onOpenOnline = { screen = TvScreen.Online },
        )
        is TvScreen.Online -> TvOnlineScreen(
            runtime = runtime,
            onPlayOnline = { url, kind, title ->
                activePlayerSessionId = null
                screen = TvScreen.Player(item = null, online = TvOnlinePlay(url, kind, title),
                                         seq = nextSeq())
            },
            onLogout = ::logout,
        )
        is TvScreen.Detail -> TvDetailScreen(
            runtime = runtime,
            item = s.item,
            onBack = { screen = TvScreen.Library },
            onPlay = ::openPlayer,
            onOpenItem = { screen = TvScreen.Detail(it) },
        )
        is TvScreen.Player -> TvPlayerScreen(
            runtime = runtime,
            item = s.item,
            online = s.online,
            hint = s.hint,
            vmKey = "tvplayer-${s.seq}",
            onExit = {
                activePlayerSessionId = null
                screen = if (s.item != null) TvScreen.Detail(s.item) else TvScreen.Library
            },
            onNext = ::openPlayer,
            onSessionAttached = { activePlayerSessionId = it },
        )
    }
}
