package io.nexus.cinema.mobile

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
import io.nexus.cinema.mobile.ui.AuthScreen
import io.nexus.cinema.mobile.ui.DetailScreen
import io.nexus.cinema.mobile.ui.DevicesScreen
import io.nexus.cinema.mobile.ui.LibraryScreen
import io.nexus.cinema.mobile.ui.PlayerScreen
import io.nexus.cinema.mobile.ui.ServerSetupScreen
import io.nexus.cinema.mobile.ui.TvRemoteScreen
import kotlinx.coroutines.launch

sealed class MobileScreen {
    data object Server : MobileScreen()
    data object Auth : MobileScreen()
    data class Library(val targetDeviceId: String? = null) : MobileScreen()
    data class Detail(val item: MediaItem, val targetDeviceId: String? = null) : MobileScreen()
    data class Player(val item: MediaItem) : MobileScreen()
    data object Devices : MobileScreen()
    data class TvRemote(val deviceId: String) : MobileScreen()
}

@Composable
fun MobileRoot(store: PrefsTokenStore, onChange: () -> Unit) {
    val baseUrl = store.baseUrl
    val token = store.accessToken
    val initial: MobileScreen = when {
        baseUrl.isBlank() -> MobileScreen.Server
        token.isBlank() -> MobileScreen.Auth
        else -> MobileScreen.Library()
    }
    var screen by remember(baseUrl, token) { mutableStateOf<MobileScreen>(initial) }
    val scope = rememberCoroutineScope()
    val runtime = remember(baseUrl) { CinemaRuntime(store, scope) }

    LaunchedEffect(token) {
        if (token.isNotBlank()) runtime.startRealtime()
    }

    fun logout() {
        scope.launch {
            runCatching { runtime.api.logout() }
            runtime.stopRealtime()
            store.clearSession()
            onChange()
        }
    }

    BackHandler(enabled = screen !is MobileScreen.Server && screen !is MobileScreen.Auth) {
        screen = when (val s = screen) {
            is MobileScreen.Detail -> MobileScreen.Library(s.targetDeviceId)
            is MobileScreen.Player -> MobileScreen.Library()
            is MobileScreen.TvRemote -> MobileScreen.Devices
            is MobileScreen.Devices -> MobileScreen.Library()
            else -> MobileScreen.Library()
        }
    }

    when (val s = screen) {
        is MobileScreen.Server -> ServerSetupScreen(
            initial = store.baseUrl,
            onSaved = { url ->
                store.clearAll()
                store.baseUrl = url
                onChange()
            },
        )
        is MobileScreen.Auth -> AuthScreen(
            runtime = runtime,
            onAuthenticated = {
                runtime.startRealtime()
                onChange()
            },
            onBack = { screen = MobileScreen.Server },
        )
        is MobileScreen.Library -> LibraryScreen(
            runtime = runtime,
            targetDeviceId = s.targetDeviceId,
            onOpen = { item -> screen = MobileScreen.Detail(item, s.targetDeviceId) },
            onDevices = { screen = MobileScreen.Devices },
            onLogout = ::logout,
        )
        is MobileScreen.Detail -> DetailScreen(
            runtime = runtime,
            item = s.item,
            targetDeviceId = s.targetDeviceId,
            onBack = { screen = MobileScreen.Library(s.targetDeviceId) },
            onPlay = { item -> screen = MobileScreen.Player(item) },
            onPlayOnTv = { deviceId -> screen = MobileScreen.TvRemote(deviceId) },
            onChooseTv = { screen = MobileScreen.Devices },
        )
        is MobileScreen.Player -> PlayerScreen(
            runtime = runtime,
            item = s.item,
            onExit = { screen = MobileScreen.Detail(s.item) },
        )
        is MobileScreen.Devices -> DevicesScreen(
            runtime = runtime,
            onBack = { screen = MobileScreen.Library() },
            onControl = { deviceId -> screen = MobileScreen.TvRemote(deviceId) },
        )
        is MobileScreen.TvRemote -> TvRemoteScreen(
            runtime = runtime,
            deviceId = s.deviceId,
            onBack = { screen = MobileScreen.Devices },
            onChooseTitle = { screen = MobileScreen.Library(s.deviceId) },
        )
    }
}
