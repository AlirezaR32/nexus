package io.nexus.cinema.core

/**
 * Server address + derived endpoint URLs. Base URLs are normalised once so a
 * trailing slash or an `https://` prefix never produces a broken request.
 */
data class CinemaConfig(val baseUrl: String) {
    val httpBase: String = normalize(baseUrl)

    private fun normalize(raw: String): String {
        var value = raw.trim()
        if (value.isEmpty()) return ""
        if (!value.startsWith("http://") && !value.startsWith("https://")) {
            value = "http://$value"
        }
        return value.trimEnd('/')
    }

    val wsUrl: String
        get() = httpBase
            .replaceFirst("https://", "wss://")
            .replaceFirst("http://", "ws://") + "/api/cinema/v1/ws"

    fun mediaStream(mediaId: Int): String =
        "$httpBase/api/cinema/v1/media/$mediaId/stream"

    fun mediaRemux(mediaId: Int): String =
        "$httpBase/api/cinema/v1/media/$mediaId/remux"

    fun mediaPoster(mediaId: Int): String =
        "$httpBase/api/cinema/v1/media/$mediaId/poster"

    fun mediaBackdrop(mediaId: Int): String =
        "$httpBase/api/cinema/v1/media/$mediaId/backdrop"

    fun subtitle(mediaId: Int, index: Int): String =
        "$httpBase/api/cinema/v1/media/$mediaId/subtitles/$index"

    val healthUrl: String get() = "$httpBase/api/cinema/v1/health"
    val authLoginUrl: String get() = "$httpBase/api/cinema/v1/auth/login"
    val authRegisterUrl: String get() = "$httpBase/api/cinema/v1/auth/register"
    val authRefreshUrl: String get() = "$httpBase/api/cinema/v1/auth/refresh"
    val meUrl: String get() = "$httpBase/api/cinema/v1/auth/me"
    val devicesUrl: String get() = "$httpBase/api/cinema/v1/devices"
    val libraryUrl: String get() = "$httpBase/api/cinema/v1/media"
    val seriesUrl: String get() = "$httpBase/api/cinema/v1/series"
    val sessionsUrl: String get() = "$httpBase/api/cinema/v1/sessions"
    val historyUrl: String get() = "$httpBase/api/cinema/v1/history"

    /** Upload a subtitle file picked on this device for a library title. */
    fun subtitleUploadUrl(mediaId: Int): String =
        "$httpBase/api/cinema/v1/media/$mediaId/subtitles/upload"

    /** Server-side relay of an online session's upstream stream. */
    fun sessionOnlineStream(sessionId: String): String =
        "$httpBase/api/cinema/v1/sessions/$sessionId/online-stream"

    val onlineBrowseUrl: String get() = "$httpBase/api/cinema/v1/online/browse"
    val onlineGenresUrl: String get() = "$httpBase/api/cinema/v1/online/genres"
    val onlineSearchUrl: String get() = "$httpBase/api/cinema/v1/online/search"
    val onlineItemUrl: String get() = "$httpBase/api/cinema/v1/online/item"
    val onlineDownloadUrl: String get() = "$httpBase/api/cinema/v1/online/download"
    val onlineDownloadsUrl: String get() = "$httpBase/api/cinema/v1/online/downloads"

    fun musicSearchUrl(q: String): String =
        "$httpBase/api/cinema/v1/music/search?" +
            java.net.URLEncoder.encode(q, "UTF-8")
    val musicTrendingUrl: String get() = "$httpBase/api/cinema/v1/music/trending"
    fun musicSongUrl(trackId: String): String =
        "$httpBase/api/cinema/v1/music/songs/$trackId"
    fun musicSongHlsUrl(trackId: String): String =
        "$httpBase/api/cinema/v1/music/songs/$trackId/hls"

    companion object {
        fun valid(raw: String): Boolean {
            val value = raw.trim()
            if (value.isEmpty()) return false
            return value.startsWith("http://") || value.startsWith("https://")
        }
    }
}
