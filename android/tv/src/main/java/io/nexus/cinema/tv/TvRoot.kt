package io.nexus.cinema.tv

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.PrefsTokenStore
import io.nexus.cinema.core.WsEvent
import io.nexus.cinema.tv.ui.TvAuthScreen
import io.nexus.cinema.tv.ui.TvDetailScreen
import io.nexus.cinema.tv.ui.TvLibraryScreen
import io.nexus.cinema.tv.ui.TvPairingScreen
import io.nexus.cinema.tv.ui.TvPlayerScreen
import io.nexus.cinema.tv.ui.TvServerSetupScreen
import kotlinx.coroutines.launch

sealed class TvScreen {
    data object Server : TvScreen()
    data object Auth : TvScreen()
    data class Pairing(val deviceId: String, val code: String?) : TvScreen()
    data object Library : TvScreen()
    data class Detail(val item: MediaItem) : TvScreen()
    data class Player(val item: MediaItem, val startAt: Double = 0.0) : TvScreen()
    data class PlayerUrl(val url: String) : TvScreen()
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

    // Global playback watcher: when another device (phone or web) starts or
    // pauses a session ON THIS TV, open the player and follow it. Without this
    // the TV only listened while a player was already open for that exact item,
    // so "Play on TV" from the phone appeared to do nothing.
    LaunchedEffect(runtime, token) {
        if (token.isBlank()) return@LaunchedEffect
        runtime.ws.events.collect { event ->
            if (event !is WsEvent.Playback) return@collect
            val origin = event.originDeviceId ?: return@collect
            val session = event.session
            if (origin == store.deviceId) return@collect
            if (session.deviceId != store.deviceId) return@collect
            when (session.status) {
                "playing", "paused" -> {
                    val current = screen
                    if (current is TvScreen.Library || current is TvScreen.Detail) {
                        runCatching { runtime.api.media(session.mediaId) }
                            .onSuccess { media ->
                                screen = TvScreen.Player(media, session.positionSeconds)
                            }
                    }
                }
                "stopped", "ended" -> {
                    val current = screen
                    if (current is TvScreen.Player && current.item.id == session.mediaId) {
                        screen = TvScreen.Detail(current.item)
                    }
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
            is TvScreen.Player -> TvScreen.Detail(s.item)
            is TvScreen.PlayerUrl -> TvScreen.Library
            is TvScreen.Pairing -> TvScreen.Auth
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
            onPlayUrl = { url -> screen = TvScreen.PlayerUrl(url) },
        )
        is TvScreen.Detail -> TvDetailScreen(
            runtime = runtime,
            item = s.item,
            onBack = { screen = TvScreen.Library },
            onPlay = { screen = TvScreen.Player(it) },
        )
        is TvScreen.Player -> TvPlayerScreen(
            runtime = runtime,
            item = s.item,
            startAt = s.startAt,
            onExit = { screen = TvScreen.Detail(s.item) },
        )
        is TvScreen.PlayerUrl -> TvPlayerScreen(
            runtime = runtime,
            item = MediaItem(id = -1, title = s.url.substringAfterLast('/')),
            directUrl = s.url,
            onExit = { screen = TvScreen.Library },
        )
    }
}
