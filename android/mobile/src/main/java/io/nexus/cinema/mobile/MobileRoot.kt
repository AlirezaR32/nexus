package io.nexus.cinema.mobile

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.nexus.cinema.core.MediaItem
import io.nexus.cinema.core.NexusAccent
import io.nexus.cinema.core.NexusBackground
import io.nexus.cinema.core.NexusDim
import io.nexus.cinema.core.NexusSurface
import io.nexus.cinema.core.NexusText
import io.nexus.cinema.core.PrefsTokenStore
import io.nexus.cinema.core.R
import io.nexus.cinema.mobile.ui.AuthScreen
import io.nexus.cinema.mobile.ui.DetailScreen
import io.nexus.cinema.mobile.ui.DevicesScreen
import io.nexus.cinema.mobile.ui.HomeScreen
import io.nexus.cinema.mobile.ui.LibraryScreen
import io.nexus.cinema.mobile.ui.OnlineScreen
import io.nexus.cinema.mobile.ui.PlayerScreen
import io.nexus.cinema.mobile.ui.ServerSetupScreen
import io.nexus.cinema.mobile.ui.TvRemoteScreen
import kotlinx.coroutines.launch

sealed class MobileScreen {
    data object Server : MobileScreen()
    data object Auth : MobileScreen()
    data class Home(val tick: Int = 0) : MobileScreen()
    data class Library(val genre: String? = null, val targetDeviceId: String? = null) : MobileScreen()
    data class Detail(val item: MediaItem, val targetDeviceId: String? = null) : MobileScreen()
    data class Player(val item: MediaItem, val seq: Int = 0) : MobileScreen()
    data class OnlinePlayer(val url: String, val kind: String, val title: String,
                            val seq: Int = 0) : MobileScreen()
    data class Tv(val tick: Int = 0) : MobileScreen()
    data class Online(val tick: Int = 0) : MobileScreen()
    data class TvRemote(val deviceId: String, val fromPlayer: Boolean = false) : MobileScreen()
}

private enum class Tab(val label: String, val icon: Int) {
    Home("Home", R.drawable.ic_nexus_castle),
    Library("Library", R.drawable.ic_nexus_tome),
    Tv("TV", R.drawable.ic_nexus_orb),
    Online("Online", R.drawable.ic_nexus_portal),
}

@Composable
fun MobileRoot(store: PrefsTokenStore, onChange: () -> Unit) {
    val baseUrl = store.baseUrl
    val token = store.accessToken
    val initial: MobileScreen = when {
        baseUrl.isBlank() -> MobileScreen.Server
        token.isBlank() -> MobileScreen.Auth
        else -> MobileScreen.Home()
    }
    var screen by remember(baseUrl, token) { mutableStateOf<MobileScreen>(initial) }
    var homeTick by remember { mutableIntStateOf(0) }
    // Every playback gets a unique key: ViewModels live in the activity store,
    // so re-playing the same title must never resurrect a stopped instance.
    var playSeq by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    val runtime = remember(baseUrl) { CinemaRuntime(store, scope) }

    fun openPlayer(item: MediaItem) {
        playSeq += 1
        screen = MobileScreen.Player(item, playSeq)
    }

    fun openOnlinePlayer(url: String, kind: String, title: String) {
        playSeq += 1
        screen = MobileScreen.OnlinePlayer(url, kind, title, playSeq)
    }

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

    fun goHome() {
        homeTick += 1
        screen = MobileScreen.Home(homeTick)
    }

    val tabs = listOf(Tab.Home, Tab.Library, Tab.Tv, Tab.Online)
    val currentTab: Tab? = when (screen) {
        is MobileScreen.Home -> Tab.Home
        is MobileScreen.Library -> Tab.Library
        is MobileScreen.Tv -> Tab.Tv
        is MobileScreen.Online -> Tab.Online
        else -> null
    }

    BackHandler(enabled = screen !is MobileScreen.Server && screen !is MobileScreen.Auth) {
        screen = when (val s = screen) {
            is MobileScreen.Detail -> MobileScreen.Library(targetDeviceId = s.targetDeviceId)
            is MobileScreen.Player -> MobileScreen.Detail(s.item)
            is MobileScreen.OnlinePlayer -> MobileScreen.Online()
            is MobileScreen.TvRemote -> if (s.fromPlayer) MobileScreen.Home() else MobileScreen.Tv()
            is MobileScreen.Library -> if (currentTab == Tab.Library) MobileScreen.Home() else MobileScreen.Home()
            else -> MobileScreen.Home()
        }
    }

    Box(modifier = Modifier.fillMaxSize().background(NexusBackground)) {
        Column(modifier = Modifier.fillMaxSize()) {
            Box(modifier = Modifier.weight(1f)) {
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
                    is MobileScreen.Home -> HomeScreen(
                        runtime = runtime,
                        tick = s.tick,
                        onOpen = { item -> screen = MobileScreen.Detail(item) },
                        onPlay = ::openPlayer,
                        onGenre = { genre -> screen = MobileScreen.Library(genre = genre) },
                        onSearch = { screen = MobileScreen.Library() },
                        onOnline = { screen = MobileScreen.Online() },
                        onControlled = { deviceId -> screen = MobileScreen.TvRemote(deviceId) },
                    )
                    is MobileScreen.Library -> LibraryScreen(
                        runtime = runtime,
                        initialGenre = s.genre,
                        targetDeviceId = s.targetDeviceId,
                        onOpen = { item -> screen = MobileScreen.Detail(item, s.targetDeviceId) },
                        onDevices = { screen = MobileScreen.Tv() },
                    )
                    is MobileScreen.Detail -> DetailScreen(
                        runtime = runtime,
                        item = s.item,
                        targetDeviceId = s.targetDeviceId,
                        onBack = { screen = MobileScreen.Library(targetDeviceId = s.targetDeviceId) },
                        onPlay = ::openPlayer,
                        onPlayOnTv = { deviceId -> screen = MobileScreen.TvRemote(deviceId) },
                        onChooseTv = { screen = MobileScreen.Tv() },
                        onOpenItem = { item -> screen = MobileScreen.Detail(item, s.targetDeviceId) },
                    )
                    is MobileScreen.Player -> PlayerScreen(
                        runtime = runtime,
                        item = s.item,
                        vmKey = "player-${s.seq}",
                        onExit = { screen = MobileScreen.Detail(s.item) },
                        onNext = ::openPlayer,
                        onSentToTv = { deviceId -> screen = MobileScreen.TvRemote(deviceId, fromPlayer = true) },
                    )
                    is MobileScreen.OnlinePlayer -> PlayerScreen(
                        runtime = runtime,
                        item = null,
                        online = io.nexus.cinema.mobile.ui.OnlinePlay(s.url, s.kind, s.title),
                        vmKey = "online-player-${s.seq}",
                        onExit = { screen = MobileScreen.Online() },
                        onNext = { },
                        onSentToTv = { deviceId -> screen = MobileScreen.TvRemote(deviceId, fromPlayer = true) },
                    )
                    is MobileScreen.Tv -> DevicesScreen(
                        runtime = runtime,
                        tick = s.tick,
                        onControl = { deviceId -> screen = MobileScreen.TvRemote(deviceId) },
                        onLogout = ::logout,
                    )
                    is MobileScreen.Online -> OnlineScreen(
                        runtime = runtime,
                        onPlayHere = { url, kind, title -> openOnlinePlayer(url, kind, title) },
                        onSentToTv = { deviceId -> screen = MobileScreen.TvRemote(deviceId) },
                    )
                    is MobileScreen.TvRemote -> TvRemoteScreen(
                        runtime = runtime,
                        deviceId = s.deviceId,
                        onBack = {
                            if (s.fromPlayer) goHome() else screen = MobileScreen.Tv(homeTick + 1)
                        },
                        onChooseTitle = { screen = MobileScreen.Library(targetDeviceId = s.deviceId) },
                    )
                }
            }
            if (currentTab != null) {
                BottomBar(
                    current = currentTab,
                    onSelect = { tab ->
                        when (tab) {
                            Tab.Home -> goHome()
                            Tab.Library -> screen = MobileScreen.Library()
                            Tab.Tv -> screen = MobileScreen.Tv(homeTick + 1)
                            Tab.Online -> screen = MobileScreen.Online()
                        }
                    },
                )
            }
        }
    }
}

@Composable
private fun BottomBar(current: Tab, onSelect: (Tab) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(NexusSurface)
            .navigationBarsPadding()
            .height(62.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceEvenly,
    ) {
        Tab.entries.forEach { tab ->
            val selected = tab == current
            Column(
                modifier = Modifier
                    .weight(1f)
                    .clickable { onSelect(tab) }
                    .padding(vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Icon(
                    painter = painterResource(tab.icon),
                    contentDescription = tab.label,
                    tint = if (selected) NexusAccent else NexusDim,
                    modifier = Modifier.size(24.dp),
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    tab.label,
                    color = if (selected) NexusAccent else NexusDim,
                    fontSize = 10.sp,
                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                )
            }
        }
    }
}
