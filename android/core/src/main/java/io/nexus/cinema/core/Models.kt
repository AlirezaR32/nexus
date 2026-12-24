package io.nexus.cinema.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive

@Serializable
data class HealthResponse(
    val ok: Boolean = false,
    val service: String = "",
    val version: String = "",
    val registration: Boolean = false,
    val api: String = "",
)

@Serializable
data class UserProfile(
    val id: Int,
    val username: String,
    @SerialName("display_name") val displayName: String = "",
)

@Serializable
data class DeviceInfo(
    val id: String,
    val name: String = "",
    val kind: String = "mobile",
    val status: String = "pending",
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("last_seen_at") val lastSeenAt: String? = null,
)

@Serializable
data class PairingInfo(
    val code: String,
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("ttl_s") val ttlSeconds: Long = 0,
)

@Serializable
data class AuthResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("token_type") val tokenType: String = "bearer",
    @SerialName("expires_in") val expiresIn: Long = 0,
    val user: UserProfile,
    val device: DeviceInfo? = null,
    val pairing: PairingInfo? = null,
)

@Serializable
data class LoginRequest(
    val username: String,
    val password: String,
    @SerialName("device_id") val deviceId: String? = null,
    @SerialName("device_name") val deviceName: String? = null,
    @SerialName("device_kind") val deviceKind: String? = null,
)

@Serializable
data class RegisterRequest(
    val username: String,
    val password: String,
    @SerialName("display_name") val displayName: String? = null,
    @SerialName("device_name") val deviceName: String? = null,
    @SerialName("device_kind") val deviceKind: String? = null,
)

@Serializable
data class RefreshRequest(@SerialName("refresh_token") val refreshToken: String)

@Serializable
data class PairRequest(val code: String)

@Serializable
data class CreateDeviceRequest(val name: String, val kind: String)

@Serializable
data class MediaFile(
    val name: String,
    val size: Long = 0,
    val container: String? = null,
    val mtime: Long? = null,
)

@Serializable
data class SubtitleTrack(
    val index: Int,
    @SerialName("stream_index") val streamIndex: Int? = null,
    val language: String? = null,
    val title: String? = null,
    val codec: String? = null,
    val embedded: Boolean = false,
    val url: String? = null,
)

@Serializable
data class AudioTrack(
    val index: Int,
    @SerialName("stream_index") val streamIndex: Int? = null,
    val language: String? = null,
    val title: String? = null,
    val codec: String? = null,
    val channels: Int? = null,
)

@Serializable
data class MediaItem(
    val id: Int,
    val title: String,
    @SerialName("sort_title") val sortTitle: String = "",
    val kind: String = "movie",
    @SerialName("series_name") val seriesName: String = "",
    val season: Int? = null,
    val episode: Int? = null,
    val year: Int? = null,
    val overview: String = "",
    val genres: List<String> = emptyList(),
    val rating: Double? = null,
    @SerialName("duration_s") val durationSeconds: Double? = null,
    val width: Int? = null,
    val height: Int? = null,
    @SerialName("video_codec") val videoCodec: String? = null,
    @SerialName("audio_codec") val audioCodec: String? = null,
    val container: String? = null,
    val size: Long = 0,
    val hidden: Boolean = false,
    val missing: Boolean = false,
    @SerialName("poster_url") val posterUrl: String = "",
    @SerialName("backdrop_url") val backdropUrl: String? = null,
    @SerialName("stream_url") val streamUrl: String = "",
    @SerialName("remux_url") val remuxUrl: String = "",
    val subtitles: List<SubtitleTrack> = emptyList(),
    @SerialName("audio_tracks") val audioTracks: List<AudioTrack> = emptyList(),
    val file: MediaFile = MediaFile(name = ""),
    @SerialName("resume_position_s") val resumePositionSeconds: Double = 0.0,
    val completed: Boolean = false,
    @SerialName("created_at") val createdAt: String? = null,
) {
    val displayTitle: String
        get() = if (kind == "episode" && seriesName.isNotBlank()) {
            val tag = if (season != null && episode != null) {
                "S%02dE%02d".format(season, episode)
            } else ""
            listOf(seriesName, tag).filter { it.isNotBlank() }.joinToString(" · ")
        } else title.ifBlank { file.name }
}

@Serializable
data class LibraryResponse(
    val items: List<MediaItem> = emptyList(),
    val total: Int = 0,
    val limit: Int = 0,
    val offset: Int = 0,
    val scan: ScanInfo? = null,
    val facets: LibraryFacets = LibraryFacets(),
)

@Serializable
data class LibraryFacets(
    val genres: List<List<JsonElement>> = emptyList(),
    val years: List<List<JsonElement>> = emptyList(),
) {
    /** Facet rows look like ["action", 12]; keep the genre names only. */
    val genreNames: List<String>
        get() = genres.mapNotNull { row ->
            val name = (row.firstOrNull() as? JsonPrimitive)?.content
            if (name.isNullOrBlank()) null else name
        }
}

@Serializable
data class ScanInfo(
    val running: Boolean = false,
    val scanned: Int = 0,
    val added: Int = 0,
    val updated: Int = 0,
    val missing: Int = 0,
    val truncated: Boolean = false,
    val error: String? = null,
)

@Serializable
data class SessionMedia(
    val id: Int,
    val title: String = "",
    val kind: String = "movie",
    @SerialName("series_name") val seriesName: String = "",
    val season: Int? = null,
    val episode: Int? = null,
    @SerialName("duration_s") val durationSeconds: Double? = null,
    @SerialName("poster_url") val posterUrl: String = "",
)

@Serializable
data class SessionState(
    val id: String,
    @SerialName("media_id") val mediaId: Int,
    val media: SessionMedia? = null,
    @SerialName("device_id") val deviceId: String = "",
    val status: String = "stopped",
    @SerialName("position_s") val positionSeconds: Double = 0.0,
    @SerialName("duration_s") val durationSeconds: Double = 0.0,
    @SerialName("progress_percent") val progressPercent: Double = 0.0,
    val volume: Int = 100,
    val muted: Boolean = false,
    @SerialName("subtitle_index") val subtitleIndex: Int = -1,
    @SerialName("audio_index") val audioIndex: Int = 0,
    val revision: Long = 0,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("updated_at") val updatedAt: String? = null,
)

@Serializable
data class SessionsResponse(val sessions: List<SessionState> = emptyList())

@Serializable
data class CreateSessionRequest(
    @SerialName("media_id") val mediaId: Int,
    @SerialName("device_id") val deviceId: String? = null,
    @SerialName("position_s") val positionSeconds: Double = 0.0,
)

@Serializable
data class CommandRequest(
    val command: String,
    @SerialName("position_s") val positionSeconds: Double? = null,
    val volume: Int? = null,
    val muted: Boolean? = null,
    @SerialName("subtitle_index") val subtitleIndex: Int? = null,
    @SerialName("audio_index") val audioIndex: Int? = null,
)

@Serializable
data class DeviceListResponse(
    val devices: List<DeviceInfo> = emptyList(),
    @SerialName("pairing_ttl_s") val pairingTtlSeconds: Long = 0,
)

@Serializable
data class DeviceStatusResponse(
    val device: DeviceInfo,
    val pairing: PairingInfo? = null,
)

@Serializable
data class MeResponse(
    val user: UserProfile,
    val devices: List<DeviceInfo> = emptyList(),
    @SerialName("active_sessions") val activeSessions: Int = 0,
    @SerialName("max_active_sessions") val maxActiveSessions: Int = 0,
)

@Serializable
data class HistoryEntry(
    val media: MediaItem,
    @SerialName("position_s") val positionSeconds: Double = 0.0,
    @SerialName("duration_s") val durationSeconds: Double = 0.0,
    val completed: Boolean = false,
    @SerialName("play_count") val playCount: Int = 0,
    @SerialName("updated_at") val updatedAt: String? = null,
)

@Serializable
data class HistoryResponse(
    @SerialName("continue_watching") val continueWatching: List<MediaItem> = emptyList(),
    val history: List<HistoryEntry> = emptyList(),
)

private fun absolutize(baseUrl: String, path: String?): String {
    if (path.isNullOrBlank()) return ""
    if (path.startsWith("http://") || path.startsWith("https://")) return path
    return baseUrl.trimEnd('/') + path
}

fun MediaItem.absolutePoster(baseUrl: String): String = absolutize(baseUrl, posterUrl)

fun MediaItem.absoluteBackdrop(baseUrl: String): String = absolutize(baseUrl, backdropUrl)

fun MediaItem.absoluteStream(baseUrl: String): String = absolutize(baseUrl, streamUrl)

fun SubtitleTrack.absoluteUrl(baseUrl: String): String = absolutize(baseUrl, url)
