package io.nexus.cinema.core

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

sealed class WsEvent {
    data class Playback(val session: SessionState, val originDeviceId: String?) : WsEvent()
    data class DeviceChanged(val deviceId: String, val status: String) : WsEvent()
    data class Sessions(val sessions: List<SessionState>) : WsEvent()
    data class Notice(val message: String) : WsEvent()
    data class Failure(val message: String) : WsEvent()
}

enum class WsStatus { Idle, Connecting, Open, Closed, Failed }

/**
 * Authenticated playback channel. The access token travels in the
 * `Authorization` header, never in the URL. Reconnection uses exponential
 * backoff and the server sends a `resume` snapshot after every reconnect.
 *
 * Keepalive: the server closes sockets that stay silent for a few minutes and
 * protocol-level pings (OkHttp `pingInterval`) do NOT count as activity there.
 * We therefore send an app-level `{"type":"ping"}` every 30 s - this is what
 * keeps the TV's command channel alive, and it makes the phone show a real
 * "TV online" state on the server side.
 */
class WsClient(
    private val config: CinemaConfig,
    private val store: TokenStore,
    private val scope: CoroutineScope,
    client: OkHttpClient = OkHttpClient(),
) {
    private val http = client.newBuilder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .build()
    private val json = Json { ignoreUnknownKeys = true; coerceInputValues = true }
    private val _status = MutableStateFlow(WsStatus.Idle)
    val status: StateFlow<WsStatus> = _status
    private val _events = MutableSharedFlow<WsEvent>(extraBufferCapacity = 64)
    val events: SharedFlow<WsEvent> = _events
    private val active = AtomicBoolean(false)
    private val running = AtomicBoolean(false)
    private var socket: WebSocket? = null
    private var reconnectJob: Job? = null
    private var keepaliveJob: Job? = null
    private var attempt = 0
    // Watchdog state: half-open sockets (TV sleep, Wi-Fi drop) keep reporting
    // "Open" while every frame is silently lost. Any received frame refreshes
    // this timestamp; when nothing arrives for WATCHDOG_S the socket is
    // cancelled and the normal reconnect flow takes over.
    private val lastMessageAt = AtomicLong(System.currentTimeMillis())

    fun start() {
        if (!active.compareAndSet(false, true)) return
        running.set(true)
        lastMessageAt.set(System.currentTimeMillis())
        connect()
        keepaliveJob?.cancel()
        keepaliveJob = scope.launch {
            while (isActive) {
                delay(15_000)
                if (!running.get() || _status.value != WsStatus.Open) continue
                // App-level ping: the server counts these as activity.
                val sent = runCatching { sendPing() }.getOrDefault(false)
                val silentFor = System.currentTimeMillis() - lastMessageAt.get()
                if (!sent || silentFor > WATCHDOG_S * 1000L) {
                    // Dead socket: cancel it so onFailure triggers reconnect.
                    runCatching { socket?.cancel() }
                }
            }
        }
    }

    fun stop() {
        active.set(false)
        running.set(false)
        reconnectJob?.cancel()
        keepaliveJob?.cancel()
        socket?.close(1000, "client stopping")
        socket = null
        _status.value = WsStatus.Idle
    }

    fun sendCommand(
        sessionId: String,
        command: String,
        positionSeconds: Double? = null,
        volume: Int? = null,
        muted: Boolean? = null,
        subtitleIndex: Int? = null,
        audioIndex: Int? = null,
        speed: Double? = null,
        aspect: String? = null,
    ): Boolean {
        val payload = buildJsonObject {
            put("type", "command")
            put("session_id", sessionId)
            put("command", command)
            positionSeconds?.let { put("position_s", it) }
            volume?.let { put("volume", it) }
            muted?.let { put("muted", it) }
            subtitleIndex?.let { put("subtitle_index", it) }
            audioIndex?.let { put("audio_index", it) }
            speed?.let { put("speed", it) }
            aspect?.let { put("aspect", it) }
            put("request_id", "r${System.nanoTime()}")
        }
        return socket?.send(payload.toString()) ?: false
    }

    fun sendPing(): Boolean = socket?.send("{\"type\":\"ping\"}") ?: false

    private fun connect() {
        if (!running.get()) return
        val token = store.accessToken
        if (token.isBlank()) {
            _status.value = WsStatus.Failed
            return
        }
        _status.value = WsStatus.Connecting
        val request = Request.Builder()
            .url(config.wsUrl)
            .header("Authorization", "Bearer $token")
            .build()
        socket = http.newWebSocket(request, listener)
    }

    private val listener = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            attempt = 0
            lastMessageAt.set(System.currentTimeMillis())
            _status.value = WsStatus.Open
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            lastMessageAt.set(System.currentTimeMillis())
            try {
                val obj = json.parseToJsonElement(text) as? JsonObject ?: return
                when (obj["type"]?.let { (it as? JsonPrimitive)?.content }) {
                    "playback_state" -> {
                        val session = obj["session"]?.let {
                            json.decodeFromJsonElement(SessionState.serializer(), it)
                        } ?: return
                        val origin = obj["origin_device_id"]?.let {
                            (it as? JsonPrimitive)?.content
                        }
                        _events.tryEmit(WsEvent.Playback(session, origin))
                    }
                    "resume" -> {
                        val arr = obj["sessions"]?.toString().orEmpty()
                        val sessions = json.decodeFromString(
                            SessionsResponse.serializer(), "{\"sessions\":$arr}"
                        ).sessions
                        _events.tryEmit(WsEvent.Sessions(sessions))
                    }
                    "device_updated", "devices_changed" -> {
                        val device = obj["device"] as? JsonObject
                        _events.tryEmit(
                            WsEvent.DeviceChanged(
                                device?.get("id")?.let { (it as? JsonPrimitive)?.content } ?: "",
                                device?.get("status")?.let { (it as? JsonPrimitive)?.content } ?: "",
                            )
                        )
                    }
                    "error" -> {
                        _events.tryEmit(
                            WsEvent.Failure(
                                obj["message"]?.let { (it as? JsonPrimitive)?.content } ?: "error"
                            )
                        )
                    }
                    "hello", "pong", "ack" -> Unit
                }
            } catch (_: Exception) {
                // Malformed frames are ignored; the connection stays usable.
            }
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            _status.value = WsStatus.Failed
            scheduleReconnect()
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
            _status.value = WsStatus.Closed
            scheduleReconnect()
        }
    }

    private fun scheduleReconnect() {
        if (!running.get()) return
        if (reconnectJob?.isActive == true) return
        reconnectJob = scope.launch {
            // 1s, 2s, 4s, 8s, 15s... capped at 15s so a TV waking from sleep
            // is reconnected quickly instead of waiting half a minute.
            val backoff = (1000L shl attempt.coerceAtMost(4)).coerceAtMost(15_000L)
            attempt += 1
            delay(backoff)
            if (running.get()) connect()
        }
    }

    private companion object {
        /** Max seconds without any inbound frame before we force reconnect. */
        const val WATCHDOG_S = 75L
    }
}
