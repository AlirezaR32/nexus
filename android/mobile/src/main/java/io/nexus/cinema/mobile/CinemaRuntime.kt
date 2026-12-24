package io.nexus.cinema.mobile

import io.nexus.cinema.core.CinemaApi
import io.nexus.cinema.core.CinemaConfig
import io.nexus.cinema.core.PrefsTokenStore
import io.nexus.cinema.core.WsClient
import kotlinx.coroutines.CoroutineScope

/** One runtime per server address. Recreated when the user edits the server IP. */
class CinemaRuntime(val store: PrefsTokenStore, scope: CoroutineScope) {
    val config: CinemaConfig = CinemaConfig(store.baseUrl)
    val api: CinemaApi = CinemaApi(config, store)
    val ws: WsClient = WsClient(config, store, scope)

    fun startRealtime() {
        if (store.accessToken.isNotBlank()) ws.start()
    }

    fun stopRealtime() {
        ws.stop()
    }

    val baseUrl: String get() = config.httpBase
}
