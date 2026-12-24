package io.nexus.cinema.core

/**
 * Pure playback-state reducer shared by the phone and the TV.
 *
 * The server stamps every mutation with a monotonically increasing revision.
 * Out-of-order WebSocket frames therefore cannot move a player backwards.
 */
data class PlayerState(
    val sessionId: String,
    val mediaId: Int,
    val deviceId: String,
    val status: String,
    val positionSeconds: Double,
    val durationSeconds: Double,
    val volume: Int,
    val muted: Boolean,
    val subtitleIndex: Int,
    val audioIndex: Int,
    val revision: Long,
    val originDeviceId: String? = null,
    val media: SessionMedia? = null,
    val speed: Double = 1.0,
    val aspect: String = "fit",
    val nextMediaId: Int? = null,
    val onlineUrl: String = "",
    val onlineKind: String = "",
    val onlineTitle: String = "",
    val transferFrom: String? = null,
)

object PlaybackReducer {
    fun reduce(current: PlayerState?, incoming: SessionState, originDeviceId: String?): PlayerState? {
        if (current != null && incoming.revision <= current.revision) return current
        return PlayerState(
            sessionId = incoming.id,
            mediaId = incoming.mediaId,
            deviceId = incoming.deviceId,
            status = incoming.status,
            positionSeconds = incoming.positionSeconds,
            durationSeconds = incoming.durationSeconds,
            volume = incoming.volume,
            muted = incoming.muted,
            subtitleIndex = incoming.subtitleIndex,
            audioIndex = incoming.audioIndex,
            revision = incoming.revision,
            originDeviceId = originDeviceId,
            media = incoming.media,
            speed = incoming.speed,
            aspect = incoming.aspect,
            nextMediaId = incoming.nextMediaId,
            onlineUrl = incoming.online?.url ?: "",
            onlineKind = incoming.online?.kind ?: "",
            onlineTitle = incoming.online?.title ?: "",
            transferFrom = incoming.transferFrom ?: originDeviceId,
        )
    }

    fun isPlaying(status: String): Boolean = status == "playing"

    fun isStopped(status: String): Boolean = status == "stopped" || status == "ended"

    /** True when the frame was produced by another device (e.g. the phone). */
    fun fromAnotherDevice(state: PlayerState, selfDeviceId: String?): Boolean =
        state.originDeviceId != null && state.originDeviceId != selfDeviceId
}
