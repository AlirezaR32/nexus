package io.nexus.cinema.core

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.serializer
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

class CinemaApiException(val code: Int, message: String) : Exception(message)

/**
 * REST client for `/api/cinema/v1`. A 401 triggers exactly one refresh+retry;
 * the refresh token rotates on the server, so the new pair is persisted.
 */
class CinemaApi(
    val config: CinemaConfig,
    private val store: TokenStore,
    client: OkHttpClient = OkHttpClient(),
) {
    private val json = Json {
        ignoreUnknownKeys = true
        coerceInputValues = true
        isLenient = true
        encodeDefaults = false
    }
    private val http = client.newBuilder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .build()

    val authHeaders: Map<String, String>
        get() = if (store.accessToken.isNotBlank()) {
            mapOf("Authorization" to "Bearer ${store.accessToken}")
        } else emptyMap()

    suspend fun health(): HealthResponse = get(config.healthUrl, auth = false)

    suspend fun register(request: RegisterRequest): AuthResponse {
        val response: AuthResponse = post(config.authRegisterUrl, request, auth = false)
        saveAuth(response)
        return response
    }

    suspend fun login(request: LoginRequest): AuthResponse {
        val response: AuthResponse = post(config.authLoginUrl, request, auth = false)
        saveAuth(response)
        return response
    }

    suspend fun me(): MeResponse = get(config.meUrl)

    suspend fun logout() {
        post<Unit>("${config.httpBase}/api/cinema/v1/auth/logout", Unit)
        store.clearSession()
    }

    suspend fun devices(): DeviceListResponse = get(config.devicesUrl)

    suspend fun heartbeatDevice(deviceId: String): DeviceStatusResponse =
        post("${config.devicesUrl}/$deviceId/heartbeat", Unit)

    suspend fun createDevice(name: String, kind: String): DeviceStatusResponse =
        post(config.devicesUrl, CreateDeviceRequest(name, kind))

    suspend fun deviceStatus(deviceId: String): DeviceStatusResponse =
        get("${config.devicesUrl}/$deviceId")

    suspend fun pair(code: String): DeviceStatusResponse =
        post("${config.devicesUrl}/pair", PairRequest(code))

    suspend fun library(
        query: String = "",
        genre: String = "",
        kind: String = "",
        year: Int? = null,
        country: String = "",
        director: String = "",
        actor: String = "",
        favorite: Boolean = false,
        sort: String = "title",
        order: String = "",
        limit: Int = 60,
        offset: Int = 0,
    ): LibraryResponse = get(
        config.libraryUrl + buildQuery(
            "q" to query.takeIf { it.isNotBlank() },
            "genre" to genre.takeIf { it.isNotBlank() },
            "kind" to kind.takeIf { it.isNotBlank() },
            "year" to year?.toString(),
            "country" to country.takeIf { it.isNotBlank() },
            "director" to director.takeIf { it.isNotBlank() },
            "actor" to actor.takeIf { it.isNotBlank() },
            "favorite" to if (favorite) "true" else null,
            "sort" to sort,
            "order" to order.takeIf { it.isNotBlank() },
            "limit" to limit.toString(),
            "offset" to offset.toString(),
        )
    )

    suspend fun home(): HomeResponse =
        get("${config.httpBase}/api/cinema/v1/home")

    /** Episodes grouped into one card per series (Jellyfin-style library). */
    suspend fun series(
        query: String = "",
        genre: String = "",
        year: Int? = null,
        sort: String = "title",
        limit: Int = 200,
        offset: Int = 0,
    ): LibraryResponse = get(
        config.seriesUrl + buildQuery(
            "q" to query.takeIf { it.isNotBlank() },
            "genre" to genre.takeIf { it.isNotBlank() },
            "year" to year?.toString(),
            "sort" to sort,
            "limit" to limit.toString(),
            "offset" to offset.toString(),
        )
    )

    suspend fun media(mediaId: Int): MediaItem =
        get("${config.httpBase}/api/cinema/v1/media/$mediaId")

    suspend fun setFavorite(mediaId: Int, favorite: Boolean): OkResponse =
        if (favorite) {
            post("${config.httpBase}/api/cinema/v1/media/$mediaId/favorite", FavoriteRequest(true))
        } else {
            delete("${config.httpBase}/api/cinema/v1/media/$mediaId/favorite")
        }

    suspend fun subtitleSearch(
        mediaId: Int? = null,
        query: String = "",
        year: Int? = null,
        imdbId: String = "",
        languages: String = "fa,en",
    ): SubtitleSearchResponse = get(
        "${config.httpBase}/api/cinema/v1/subtitles/search" + buildQuery(
            "media_id" to mediaId?.toString(),
            "q" to query.takeIf { it.isNotBlank() },
            "year" to year?.toString(),
            "imdb_id" to imdbId.takeIf { it.isNotBlank() },
            "languages" to languages,
        )
    )

    suspend fun selectSubtitle(mediaId: Int, request: SubtitleSelectRequest): MediaItem =
        post("${config.httpBase}/api/cinema/v1/media/$mediaId/subtitles/select", request)

    /**
     * Attach a subtitle file picked on this device (.srt/.vtt/.ass). The raw
     * body keeps the Android document picker integration simple; the file
     * name rides in the `filename` query parameter.
     */
    suspend fun uploadSubtitle(
        mediaId: Int,
        fileName: String,
        content: ByteArray,
    ): MediaItem {
        val url = config.subtitleUploadUrl(mediaId) +
            "?filename=" + java.net.URLEncoder.encode(fileName, "UTF-8")
        val request = Request.Builder()
            .url(url)
            .post(content.toRequestBody("application/octet-stream".toMediaType()))
            .apply { authHeaders.forEach { (k, v) -> header(k, v) } }
            .build()
        return execute(request, true)
    }

    suspend fun explorerCheck(url: String, title: String = ""): ExplorerInfo =
        post("${config.httpBase}/api/cinema/v1/explorer/check", LinkRequest(url.trim(), title))

    suspend fun explorerLinks(): ExplorerLinksResponse =
        get("${config.httpBase}/api/cinema/v1/explorer/links")

    suspend fun explorerFavorite(linkId: Int, favorite: Boolean): OkResponse =
        post("${config.httpBase}/api/cinema/v1/explorer/links/$linkId/favorite", FavoriteRequest(favorite))

    suspend fun explorerDelete(linkId: Int): OkResponse =
        delete("${config.httpBase}/api/cinema/v1/explorer/links/$linkId")

    suspend fun sendOnline(url: String, title: String, deviceId: String): SessionState =
        post("${config.httpBase}/api/cinema/v1/explorer/send",
            SendLinkRequest(url.trim(), title, deviceId))

    // ------------------------------------------------ online catalog (F2M)
    suspend fun onlineBrowse(
        kind: String = "movie",
        genre: String = "",
        sortby: String = "newest",
        page: Int = 1,
    ): OnlineCatalogResponse = get(
        config.onlineBrowseUrl + buildQuery(
            "kind" to kind,
            "genre" to genre.takeIf { it.isNotBlank() },
            "sortby" to sortby,
            "page" to page.toString(),
        )
    )

    suspend fun onlineGenres(): OnlineGenresResponse = get(config.onlineGenresUrl)

    suspend fun onlineSearch(q: String, page: Int = 1): OnlineCatalogResponse =
        get(config.onlineSearchUrl + buildQuery(
            "q" to q,
            "page" to page.toString(),
        ))

    suspend fun onlineItem(url: String): OnlinePostDetails =
        get(config.onlineItemUrl + buildQuery("url" to url))

    suspend fun onlineDownload(urls: List<String>, title: String,
                               viaVpn: Boolean = false): OnlineDownloadResponse =
        post(config.onlineDownloadUrl,
            OnlineDownloadRequest(urls.map { it.trim() }.filter { it.isNotEmpty() },
                title, viaVpn))

    suspend fun onlineDownloads(): OnlineDownloadsResponse = get(config.onlineDownloadsUrl)

    // ------------------------------------------------ music (Radio Javan)
    suspend fun musicSearch(q: String): MusicSearchResponse = get(config.musicSearchUrl(q))

    suspend fun musicTrending(): MusicTrendingResponse = get(config.musicTrendingUrl)

    suspend fun musicSong(trackId: String): MusicSong = get(config.musicSongUrl(trackId))

    suspend fun musicSongHls(trackId: String): MusicHlsResponse =
        get(config.musicSongHlsUrl(trackId))

    suspend fun sessions(): SessionsResponse = get(config.sessionsUrl)

    suspend fun createSession(
        mediaId: Int,
        deviceId: String? = null,
        positionSeconds: Double = 0.0,
    ): SessionState = post(
        config.sessionsUrl,
        CreateSessionRequest(mediaId, deviceId, positionSeconds),
    )

    suspend fun createOnlineSession(
        url: String,
        kind: String,
        title: String,
        deviceId: String? = null,
        positionSeconds: Double = 0.0,
    ): SessionState = post(
        "${config.sessionsUrl}/online",
        OnlineSessionRequest(url, kind, title, deviceId, positionSeconds),
    )

    suspend fun transferSession(sessionId: String, deviceId: String): SessionState =
        post("${config.sessionsUrl}/$sessionId/transfer", TransferRequest(deviceId))

    suspend fun command(sessionId: String, request: CommandRequest): SessionState =
        post("${config.sessionsUrl}/$sessionId/command", request)

    suspend fun stopSession(sessionId: String): SessionState =
        post("${config.sessionsUrl}/$sessionId/stop", Unit)

    suspend fun history(): HistoryResponse = get(config.historyUrl)

    // ------------------------------------------------------------------ core
    private fun saveAuth(response: AuthResponse) {
        store.accessToken = response.accessToken
        store.refreshToken = response.refreshToken
        response.device?.let { store.deviceId = it.id }
        store.username = response.user.username
    }

    private suspend fun refresh() {
        val refresh = store.refreshToken
        if (refresh.isBlank()) {
            store.clearSession()
            throw CinemaApiException(401, "Session expired")
        }
        val request = Request.Builder()
            .url(config.authRefreshUrl)
            .post(json.encodeToString(RefreshRequest.serializer(), RefreshRequest(refresh))
                .toRequestBody(JSON))
            .build()
        val response = withContext(Dispatchers.IO) { http.newCall(request).execute() }
        val body = response.body?.string().orEmpty()
        response.close()
        if (!response.isSuccessful) {
            store.clearSession()
            throw CinemaApiException(response.code, errorMessage(body))
        }
        val decoded = json.decodeFromString(AuthResponse.serializer(), body)
        saveAuth(decoded)
    }

    private suspend inline fun <reified T> get(url: String, auth: Boolean = true): T {
        val request = Request.Builder().url(url).get().apply {
            if (auth) authHeaders.forEach { (k, v) -> header(k, v) }
        }.build()
        return execute(request, auth)
    }

    private suspend inline fun <reified T> post(
        url: String,
        body: Any?,
        auth: Boolean = true,
    ): T {
        val payload = when (body) {
            null, Unit -> "{}"
            is String -> body
            else -> json.encodeToString(serializer(body::class.java), body)
        }
        val request = Request.Builder()
            .url(url)
            .post(payload.toRequestBody(JSON))
            .apply { if (auth) authHeaders.forEach { (k, v) -> header(k, v) } }
            .build()
        return execute(request, auth)
    }

    private suspend inline fun <reified T> delete(url: String, auth: Boolean = true): T {
        val request = Request.Builder()
            .url(url)
            .delete()
            .apply { if (auth) authHeaders.forEach { (k, v) -> header(k, v) } }
            .build()
        return execute(request, auth)
    }

    private suspend inline fun <reified T> execute(
        request: Request,
        auth: Boolean,
    ): T = withContext(Dispatchers.IO) {
        var response = http.newCall(request).execute()
        if (response.code == 401 && auth && store.refreshToken.isNotBlank()) {
            response.close()
            refresh()
            val retry = request.newBuilder().apply {
                authHeaders.forEach { (k, v) -> header(k, v) }
            }.build()
            response = http.newCall(retry).execute()
        }
        val text = response.body?.string().orEmpty()
        val code = response.code
        response.close()
        if (code !in 200..299) {
            throw CinemaApiException(code, errorMessage(text))
        }
        if (T::class == Unit::class) {
            @Suppress("UNCHECKED_CAST")
            return@withContext Unit as T
        }
        json.decodeFromString(text)
    }

    private fun errorMessage(body: String): String {
        if (body.isBlank()) return "Request failed"
        return try {
            val element = json.parseToJsonElement(body)
            val obj = element as? JsonObject
            when (val detail = obj?.get("detail")) {
                is JsonPrimitive -> detail.content
                is JsonArray -> detail.joinToString(" ") { item ->
                    (item as? JsonObject)?.get("msg")?.let { msg ->
                        (msg as? JsonPrimitive)?.content ?: msg.toString()
                    } ?: item.toString()
                }
                is JsonObject -> detail.toString()
                else -> body.take(300)
            }
        } catch (_: Exception) {
            body.take(300)
        }
    }

    private fun buildQuery(vararg pairs: Pair<String, String?>): String {
        val query = pairs.filter { !it.second.isNullOrBlank() }
            .joinToString("&") { (k, v) ->
                "$k=" + java.net.URLEncoder.encode(v, "UTF-8")
            }
        return if (query.isEmpty()) "" else "?$query"
    }

    private companion object {
        val JSON = "application/json; charset=utf-8".toMediaType()
    }
}
