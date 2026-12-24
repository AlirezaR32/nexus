package io.nexus.cinema.tv

import io.nexus.cinema.core.CinemaApi
import io.nexus.cinema.core.CinemaConfig
import io.nexus.cinema.core.PrefsTokenStore
import io.nexus.cinema.core.WsClient
import kotlinx.coroutines.CoroutineScope

class TvRuntime(val store: PrefsTokenStore, scope: CoroutineScope) {
    val config: CinemaConfig = CinemaConfig(store.baseUrl)
    val api: CinemaApi = CinemaApi(config, store)
    val ws: WsClient = WsClient(config, store, scope)
    val baseUrl: String get() = config.httpBase

    fun startRealtime() {
        if (store.accessToken.isNotBlank()) ws.start()
    }

    fun stopRealtime() {
        ws.stop()
    }
}
