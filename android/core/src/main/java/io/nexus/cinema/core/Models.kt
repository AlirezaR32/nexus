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
    val online: Boolean = false,
    val playing: Boolean = false,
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
    val external: Boolean = false,
    val provider: String? = null,
    val release: String? = null,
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
data class CastMember(
    val name: String = "",
    val role: String = "",
)

@Serializable
data class SeasonGroup(
    val season: Int = 0,
    val episodes: List<MediaItem> = emptyList(),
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
    val countries: List<String> = emptyList(),
    val director: String = "",
    val cast: List<CastMember> = emptyList(),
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
    @SerialName("progress_percent") val progressPercent: Double = 0.0,
    val completed: Boolean = false,
    val favorite: Boolean = false,
    val seasons: List<SeasonGroup> = emptyList(),
    @SerialName("next_episode") val nextEpisode: MediaItem? = null,
    val similar: List<MediaItem> = emptyList(),
    // Series cards (/series + home feed): a collapsed group of episodes.
    @SerialName("episode_count") val episodeCount: Int = 0,
    @SerialName("season_count") val seasonCount: Int = 0,
    @SerialName("continue_episode") val continueEpisode: MediaItem? = null,
    @SerialName("has_nfo") val hasNfo: Boolean = false,
    @SerialName("created_at") val createdAt: String? = null,
) {
    val displayTitle: String
        get() = when {
            kind == "series" && seriesName.isNotBlank() -> seriesName
            kind == "episode" && seriesName.isNotBlank() -> {
                val tag = if (season != null && episode != null) {
                    "S%02dE%02d".format(season, episode)
                } else ""
                listOf(seriesName, tag).filter { it.isNotBlank() }.joinToString(" · ")
            }
            else -> title.ifBlank { file.name }
        }

    /** Sub line for an episode card, e.g. "S01E02 · The title". */
    val episodeLabel: String
        get() = if (season != null && episode != null) {
            "S%02dE%02d".format(season, episode) + if (title.isNotBlank()) " · $title" else ""
        } else title

    /** Badge for a series card, e.g. "2 seasons · 24 episodes". */
    val seriesLabel: String
        get() = when {
            seasonCount > 1 -> "$seasonCount seasons · $episodeCount episodes"
            episodeCount > 0 -> "$episodeCount episodes"
            else -> ""
        }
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
data class FacetCounts(
    val movie: Int = 0,
    val episode: Int = 0,
    val series: Int = 0,
    val total: Int = 0,
)

@Serializable
data class LibraryFacets(
    val genres: List<List<JsonElement>> = emptyList(),
    val years: List<List<JsonElement>> = emptyList(),
    val countries: List<List<JsonElement>> = emptyList(),
    val directors: List<List<JsonElement>> = emptyList(),
    val actors: List<List<JsonElement>> = emptyList(),
    val counts: FacetCounts = FacetCounts(),
) {
    /** Facet rows look like ["action", 12]; keep the names only. */
    val genreNames: List<String> get() = firstNames(genres)
    val countryNames: List<String> get() = firstNames(countries)
    val directorNames: List<String> get() = firstNames(directors)
    val actorNames: List<String> get() = firstNames(actors)
    val yearLabels: List<String> get() = firstNames(years)

    private fun firstNames(rows: List<List<JsonElement>>): List<String> =
        rows.mapNotNull { row ->
            val name = (row.firstOrNull() as? JsonPrimitive)?.content
            if (name.isNullOrBlank()) null else name
        }
}

@Serializable
data class GenreGroup(
    val id: String = "",
    val name: String = "",
    val label: String = "",
    val items: List<MediaItem> = emptyList(),
)

@Serializable
data class HomeSection(
    val id: String = "",
    val title: String = "",
    val layout: String = "poster",
    val items: List<MediaItem> = emptyList(),
    val groups: List<GenreGroup> = emptyList(),
)

@Serializable
data class HomeResponse(
    val sections: List<HomeSection> = emptyList(),
    val total: Int = 0,
    val facets: LibraryFacets = LibraryFacets(),
)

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
data class OnlineStream(
    val url: String = "",
    val kind: String = "direct",
    val title: String = "",
)

// ---- Online catalog (Film2Media browse / search / details / downloads) ----
@Serializable
data class OnlineCatalogItem(
    @SerialName("post_id") val postId: String = "",
    val kind: String = "movie",
    val title: String = "",
    @SerialName("title_fa") val titleFa: String = "",
    val year: Int? = null,
    val rating: Double? = null,
    val image: String = "",
    val url: String = "",
    @SerialName("imdb_id") val imdbId: String = "",
    val genres: List<String> = emptyList(),
    val dubbed: Boolean = false,
    val hardsub: Boolean = false,
)

@Serializable
data class OnlineCatalogResponse(
    val kind: String = "movie",
    val genre: String = "",
    val sortby: String = "newest",
    val page: Int = 1,
    val items: List<OnlineCatalogItem> = emptyList(),
    @SerialName("has_more") val hasMore: Boolean = false,
    val query: String? = null,
)

@Serializable
data class OnlineGenresResponse(
    val movie: List<OnlineGenre> = emptyList(),
    val series: List<OnlineGenre> = emptyList(),
)

@Serializable
data class OnlineGenre(
    val slug: String = "",
    val name: String = "",
    val count: Int? = null,
)

@Serializable
data class OnlineLink(
    val url: String = "",
    val quality: String = "",
    val encoder: String = "",
    val filename: String = "",
)

@Serializable
data class OnlineLinkGroup(
    val key: String = "other",
    val label: String = "Other versions",
    val links: List<OnlineLink> = emptyList(),
)

@Serializable
data class OnlinePostDetails(
    val title: String = "",
    val year: Int? = null,
    val poster: String = "",
    val sections: List<OnlineLinkGroup> = emptyList(),
    @SerialName("source_url") val sourceUrl: String = "",
)

@Serializable
data class OnlineDownloadRequest(
    val urls: List<String>,
    val title: String = "",
    @SerialName("via_vpn") val viaVpn: Boolean = false,
)

@Serializable
data class OnlineDownloadAdded(
    val url: String = "",
    val gid: String = "",
    val route: String = "",
)

@Serializable
data class OnlineDownloadResponse(
    val ok: Boolean = true,
    val added: List<OnlineDownloadAdded> = emptyList(),
    val route: String = "",
)

@Serializable
data class OnlineDownloadItem(
    val gid: String = "",
    val url: String = "",
    val title: String = "",
    val status: String = "active",
    val route: String = "",
    val progress: Double = 0.0,
    val speed: Long = 0,
    val eta: Long = 0,
    @SerialName("file_name") val fileName: String = "",
    val dir: String = "",
)

@Serializable
data class OnlineDownloadStats(
    val speed: Long = 0,
    val active: Int = 0,
    val waiting: Int = 0,
    val stopped: Int = 0,
)

@Serializable
data class OnlineDownloadsResponse(
    val items: List<OnlineDownloadItem> = emptyList(),
    val stats: OnlineDownloadStats = OnlineDownloadStats(),
)

// ---- Persian music (Radio Javan) ----
@Serializable
data class MusicTrack(
    val id: String = "",
    val artist: String = "",
    val song: String = "",
    val thumbnail: String = "",
    val album: String = "",
    val date: String = "",
)

@Serializable
data class MusicSearchResponse(
    val query: String = "",
    val items: List<MusicTrack> = emptyList(),
    val available: Boolean = true,
)

@Serializable
data class MusicTrendingResponse(val terms: List<String> = emptyList())

@Serializable
data class MusicSong(
    val id: String = "",
    val artist: String = "",
    val song: String = "",
    val album: String = "",
    val date: String = "",
    @SerialName("duration_s") val durationSeconds: Double? = null,
    val thumbnail: String = "",
    @SerialName("hls_url") val hlsUrl: String = "",
    val plays: Long = 0,
    val lyric: String = "",
)

@Serializable
data class MusicHlsResponse(
    val id: String = "",
    val title: String = "",
    val artist: String = "",
    val song: String = "",
    val url: String = "",
    val kind: String = "hls",
    val thumbnail: String = "",
    @SerialName("duration_s") val durationSeconds: Double? = null,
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
    @SerialName("backdrop_url") val backdropUrl: String? = null,
) {
    val displayTitle: String
        get() = if (kind == "episode" && seriesName.isNotBlank()) {
            val tag = if (season != null && episode != null) "S%02dE%02d".format(season, episode) else ""
            listOf(seriesName, tag).filter { it.isNotBlank() }.joinToString(" · ")
        } else title
}

@Serializable
data class SessionState(
    val id: String,
    @SerialName("media_id") val mediaId: Int = 0,
    val media: SessionMedia? = null,
    val online: OnlineStream? = null,
    @SerialName("device_id") val deviceId: String = "",
    val status: String = "stopped",
    @SerialName("position_s") val positionSeconds: Double = 0.0,
    @SerialName("duration_s") val durationSeconds: Double = 0.0,
    @SerialName("progress_percent") val progressPercent: Double = 0.0,
    val volume: Int = 100,
    val muted: Boolean = false,
    @SerialName("subtitle_index") val subtitleIndex: Int = -1,
    @SerialName("audio_index") val audioIndex: Int = 0,
    val speed: Double = 1.0,
    val aspect: String = "fit",
    @SerialName("next_media_id") val nextMediaId: Int? = null,
    @SerialName("transfer_from") val transferFrom: String? = null,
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
data class OnlineSessionRequest(
    val url: String,
    val kind: String = "direct",
    val title: String = "",
    @SerialName("device_id") val deviceId: String? = null,
    @SerialName("position_s") val positionSeconds: Double = 0.0,
)

@Serializable
data class TransferRequest(@SerialName("device_id") val deviceId: String)

@Serializable
data class CommandRequest(
    val command: String,
    @SerialName("position_s") val positionSeconds: Double? = null,
    val volume: Int? = null,
    val muted: Boolean? = null,
    @SerialName("subtitle_index") val subtitleIndex: Int? = null,
    @SerialName("audio_index") val audioIndex: Int? = null,
    val speed: Double? = null,
    val aspect: String? = null,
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

@Serializable
data class SubtitleResult(
    val provider: String = "",
    val id: String = "",
    val language: String = "und",
    val release: String = "",
    val title: String = "",
    val format: String = "",
    val downloads: Int = 0,
    val url: String = "",
)

@Serializable
data class SubtitleProvider(
    val name: String = "",
    val configured: Boolean = false,
    val error: String? = null,
)

@Serializable
data class SubtitleSearchResponse(
    val query: String = "",
    val providers: List<SubtitleProvider> = emptyList(),
    val results: List<SubtitleResult> = emptyList(),
)

@Serializable
data class SubtitleSelectRequest(
    val provider: String,
    @SerialName("provider_id") val providerId: String = "",
    val url: String = "",
    val language: String = "und",
    val release: String = "",
)

@Serializable
data class ExplorerInfo(
    val id: Int = 0,
    val ok: Boolean = false,
    val url: String = "",
    val kind: String = "direct",
    @SerialName("content_type") val contentType: String = "",
    @SerialName("content_length") val contentLength: Long = 0,
    val filename: String = "",
    @SerialName("accepts_ranges") val acceptsRanges: Boolean = false,
    @SerialName("requires_auth") val requiresAuth: Boolean = false,
)

@Serializable
data class ExplorerLink(
    val id: Int,
    val url: String = "",
    val title: String = "",
    val kind: String = "",
    val favorite: Boolean = false,
    @SerialName("last_used_at") val lastUsedAt: String? = null,
)

@Serializable
data class ExplorerLinksResponse(val links: List<ExplorerLink> = emptyList())

@Serializable
data class LinkRequest(val url: String, val title: String = "")

@Serializable
data class SendLinkRequest(
    val url: String,
    val title: String = "",
    @SerialName("device_id") val deviceId: String,
)

@Serializable
data class FavoriteRequest(val favorite: Boolean = true)

@Serializable
data class OkResponse(val ok: Boolean = true, val favorite: Boolean? = null)

@Serializable
private data class EmptyBody(val ok: Boolean = true)

private fun absolutize(baseUrl: String, path: String?): String {
    if (path.isNullOrBlank()) return ""
    if (path.startsWith("http://") || path.startsWith("https://")) return path
    return baseUrl.trimEnd('/') + path
}

fun MediaItem.absolutePoster(baseUrl: String): String = absolutize(baseUrl, posterUrl)

fun MediaItem.absoluteBackdrop(baseUrl: String): String = absolutize(baseUrl, backdropUrl)

fun MediaItem.absoluteStream(baseUrl: String): String = absolutize(baseUrl, streamUrl)

fun SubtitleTrack.absoluteUrl(baseUrl: String): String = absolutize(baseUrl, url)

fun SessionMedia.absolutePoster(baseUrl: String): String = absolutize(baseUrl, posterUrl)

fun SessionMedia.absoluteBackdrop(baseUrl: String): String = absolutize(baseUrl, backdropUrl)
