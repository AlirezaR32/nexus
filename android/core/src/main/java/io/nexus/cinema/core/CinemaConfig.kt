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
    val sessionsUrl: String get() = "$httpBase/api/cinema/v1/sessions"
    val historyUrl: String get() = "$httpBase/api/cinema/v1/history"

    companion object {
        fun valid(raw: String): Boolean {
            val value = raw.trim()
            if (value.isEmpty()) return false
            return value.startsWith("http://") || value.startsWith("https://")
        }
    }
}
