package com.auraos.music.next

import android.os.Looper
import androidx.annotation.OptIn
import androidx.media3.common.DeviceInfo
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.common.SimpleBasePlayer
import androidx.media3.common.util.UnstableApi
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import kotlin.math.roundToInt

/**
 * While the computer plays (Strata Sphere), this stands in for the phone's player in its media session, so the lock
 * screen, the notification, quick settings and Bluetooth buttons all show the computer's song, cover and progress, and
 * their play, pause, skip and seek control the computer.
 */
@OptIn(UnstableApi::class)
class RemoteSession : SimpleBasePlayer(Looper.getMainLooper()) {
    private var art = mutableMapOf<String, ByteArray?>()

    /** call when the computer's song, queue or play state changes (the position runs by itself) */
    fun update() = invalidateState()

    private fun item(r: Sphere.RSong, uid: String): MediaItemData {
        // (only found covers are remembered: one fetched from the computer a moment later still shows up)
        val bytes = art[r.id] ?: run {
            val mine = Sphere.onPhone(r)?.cover?.takeIf { it.isNotEmpty() } ?: "sphere-" + r.id
            Store.coverFile(mine).takeIf { it.exists() }?.readBytes()?.also { art[r.id] = it }
        }
        val md = MediaMetadata.Builder().setTitle(r.title).setArtist(r.artist).setAlbumTitle(r.album)
            .setAlbumArtist(r.albumArtist.ifEmpty { null })
            .setStation(Sphere.computer.value?.name)
            .apply { if (bytes != null) setArtworkData(bytes, MediaMetadata.PICTURE_TYPE_FRONT_COVER) }
            .build()
        return MediaItemData.Builder(uid).setMediaItem(MediaItem.Builder().setMediaId("sphere-" + r.id).setMediaMetadata(md).build())
            .setDurationUs((r.dur * 1_000_000).toLong().coerceAtLeast(0)).setIsSeekable(true).build()
    }

    override fun getState(): State {
        val st = Sphere.state.value
        val r = st.song
        val b = State.Builder().setAvailableCommands(Player.Commands.Builder().addAll(
            Player.COMMAND_PLAY_PAUSE, Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM,
            Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM, Player.COMMAND_SEEK_IN_CURRENT_MEDIA_ITEM,
            Player.COMMAND_GET_CURRENT_MEDIA_ITEM, Player.COMMAND_GET_METADATA, Player.COMMAND_GET_TIMELINE, Player.COMMAND_STOP,
            Player.COMMAND_GET_DEVICE_VOLUME, Player.COMMAND_SET_DEVICE_VOLUME_WITH_FLAGS, Player.COMMAND_ADJUST_DEVICE_VOLUME_WITH_FLAGS).build())
            // a remote device with its own volume: Android sends the phone's volume buttons here (the computer's Strata volume)
            .setDeviceInfo(DeviceInfo.Builder(DeviceInfo.PLAYBACK_TYPE_REMOTE).setMinVolume(0).setMaxVolume(STEPS).build())
            .setDeviceVolume((Sphere.state.value.volume * STEPS).roundToInt().coerceIn(0, STEPS))
        if (r == null) return b.setPlaybackState(Player.STATE_IDLE).build()
        // the current song and what's next (so "next" exists); "previous" always restarts or goes back on the computer
        val items = listOf(item(r, "0:" + r.id)) + st.upNext.take(1).mapIndexed { i, n -> item(n, "${i + 1}:" + n.id) }
        return b.setPlaylist(items).setCurrentMediaItemIndex(0)
            .setPlaybackState(Player.STATE_READY)
            .setPlayWhenReady(st.playing, Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST)
            .setContentPositionMs { (Sphere.livePos() * 1000).toLong() }
            .build()
    }

    override fun handleSetPlayWhenReady(playWhenReady: Boolean): ListenableFuture<*> {
        Sphere.cmd(if (playWhenReady) "play" else "pause")
        val s = Sphere.state.value
        Sphere.state.value = s.copy(playing = playWhenReady, pos = Sphere.livePos(), at = Sphere.compNow())
        return Futures.immediateVoidFuture()
    }

    override fun handleSeek(mediaItemIndex: Int, positionMs: Long, seekCommand: Int): ListenableFuture<*> {
        when {
            seekCommand == Player.COMMAND_SEEK_TO_NEXT || seekCommand == Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM || mediaItemIndex > 0 -> Sphere.cmd("next")
            seekCommand == Player.COMMAND_SEEK_TO_PREVIOUS || seekCommand == Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM -> Sphere.cmd("previous")
            else -> Sphere.cmd("seek") { put("t", positionMs / 1000.0) }
        }
        return Futures.immediateVoidFuture()
    }

    override fun handleSetDeviceVolume(deviceVolume: Int, flags: Int): ListenableFuture<*> { Sphere.setVolume(deviceVolume.toDouble() / STEPS); return Futures.immediateVoidFuture() }
    override fun handleIncreaseDeviceVolume(flags: Int): ListenableFuture<*> { Sphere.nudgeVolume(+1); return Futures.immediateVoidFuture() }
    override fun handleDecreaseDeviceVolume(flags: Int): ListenableFuture<*> { Sphere.nudgeVolume(-1); return Futures.immediateVoidFuture() }

    companion object { const val STEPS = 20 }   // the computer's volume in 5% steps, like the phone's own

    override fun handleStop(): ListenableFuture<*> { Sphere.cmd("pause"); return Futures.immediateVoidFuture() }
}
