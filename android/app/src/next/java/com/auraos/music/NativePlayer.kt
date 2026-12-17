package com.auraos.music

import android.content.ComponentName
import android.content.Context
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.getcapacitor.JSObject
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/**
 * The native UI's handle on the existing audio engine (AuraPlaybackService: two ExoPlayers, crossfade, beat matching,
 * EQ, silence cutting...). Lives in package com.auraos.music on purpose: the engine's methods are package-private, so
 * the very same code that the WebView app drives is driven from here, unchanged.
 */
object NativePlayer {
    class Item(val id: String, val path: String, val title: String, val artist: String, val album: String)
    data class St(val playing: Boolean = false, val index: Int = -1, val id: String = "", val pos: Long = 0, val dur: Long = 0, val count: Int = 0)

    val state = MutableStateFlow(St())
    /** set while another device is playing (Strata Sphere): the player shows and controls that device, not this phone */
    @Volatile var mirror: MirrorCtl? = null
    interface MirrorCtl { fun toggle(); fun next(); fun prev(); fun seek(ms: Long); fun pos(): Long; fun jump(i: Int) }
    val errors = MutableSharedFlow<String>(extraBufferCapacity = 4)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var started = false
    private var ticker: Job? = null

    fun start(ctx: Context) {
        if (started) return
        started = true
        val c = ctx.applicationContext
        // building a controller is what starts the playback service (same as the WebView app's plugin does)
        MediaController.Builder(c, SessionToken(c, ComponentName(c, AuraPlaybackService::class.java))).buildAsync()
        AuraPlaybackService.events = AuraPlaybackService.Events { name, data ->
            scope.launch {
                if (name == "error") errors.tryEmit(data.optString("message", "Playback error")) else publish(data)
            }
        }
        ticker = scope.launch {
            while (true) {
                delay(400)
                if (state.value.playing) AuraPlaybackService.instance?.let { publish(it.state()) }
            }
        }
    }

    /** shows this phone's own player again (after another device was playing) */
    /** another device's stand-in player for the lock screen and notification (null: this phone's own player again) */
    fun useSessionPlayer(p: androidx.media3.common.Player?) { AuraPlaybackService.instance?.useSessionPlayer(p) }

    fun refresh() { AuraPlaybackService.instance?.let { publish(it.state()) } }

    private fun publish(d: JSObject) {
        if (mirror == null) state.value = St(d.optBoolean("playing"), d.optInt("index", -1), d.optString("id", ""), d.optLong("pos"), d.optLong("dur"), d.optInt("count"))
    }

    private suspend fun service(): AuraPlaybackService? {
        repeat(50) {
            AuraPlaybackService.instance?.let { return it }
            delay(100)
        }
        return null
    }

    suspend fun load(ctx: Context, items: List<Item>, index: Int, posMs: Long = 0, play: Boolean = true) {
        start(ctx)
        val s = service() ?: return
        val list = items.map {
            val o = JSObject()
            o.put("id", it.id); o.put("path", it.path); o.put("title", it.title); o.put("artist", it.artist); o.put("album", it.album)
            AuraPlaybackService.item(ctx.applicationContext, o)
        }
        s.crossfade = fadeSecs; s.beatMatch = fadeMatch
        s.setUserSpeed(spd, spdPitch, spdRatio)
        s.setQueue(list, index, posMs, play, false)
    }

    fun toggle() {
        mirror?.let { it.toggle(); return }
        val s = AuraPlaybackService.instance ?: return
        if (state.value.playing) s.pause() else s.play()
    }
    fun next() {
        mirror?.let { it.next(); return }
        val s = AuraPlaybackService.instance ?: return
        val st = state.value
        if (st.index + 1 < st.count) s.skipTo(st.index + 1, 0, true)
    }
    fun prev() {
        mirror?.let { it.prev(); return }
        val s = AuraPlaybackService.instance ?: return
        val st = state.value
        if (st.pos > AuraPlaybackService.prevMs || st.index <= 0) s.seek(0) else s.skipTo(st.index - 1, 0, true)
    }
    fun seek(ms: Long) { mirror?.let { it.seek(ms); return }; AuraPlaybackService.instance?.seek(ms) }
    /** 0 = off, 1 = all, 2 = one */
    fun repeat(mode: Int) {
        AuraPlaybackService.instance?.setRepeat(if (mode == 2) Player.REPEAT_MODE_ONE else if (mode == 1) Player.REPEAT_MODE_ALL else Player.REPEAT_MODE_OFF)
    }
    private var spd = 1f
    private var spdPitch = true
    /** playback speed (1 = normal); [pitch] true = the pitch moves with the speed, false = it stays where it was */
    private var spdRatio = 1f
    /** [semis] = the pitch in semitones (-12..12) when it doesn't follow the speed */
    fun speed(v: Float, pitch: Boolean, semis: Float = 0f) {
        spd = v; spdPitch = pitch; spdRatio = Math.pow(2.0, semis / 12.0).toFloat()
        AuraPlaybackService.instance?.setUserSpeed(v, pitch, spdRatio)
    }
    /** seconds into a song before Previous restarts it instead of going back (0 = always go back) */
    fun rewindAfter(secs: Int) { AuraPlaybackService.prevMs = secs * 1000L }
    private var fadeSecs = 0f
    private var fadeMatch = true
    fun crossfade(secs: Float, match: Boolean) { fadeSecs = secs; fadeMatch = match; AuraPlaybackService.instance?.let { it.crossfade = secs; it.beatMatch = match } }
    fun jump(i: Int) { mirror?.let { it.jump(i); return }; AuraPlaybackService.instance?.skipTo(i, 0, true) }
    fun artwork(id: String, bytes: ByteArray?) { AuraPlaybackService.instance?.setArtwork(id, bytes) }
    val sleepAt = MutableStateFlow(0L)
    private var sleepJob: Job? = null
    /** Pause after [mins] minutes (0 = cancel) */
    fun sleep(mins: Int) {
        sleepJob?.cancel()
        if (mins <= 0) { sleepAt.value = 0; return }
        sleepAt.value = System.currentTimeMillis() + mins * 60000L
        sleepJob = scope.launch { delay(mins * 60000L); AuraPlaybackService.instance?.pause(); sleepAt.value = 0 }
    }
    fun eq(gains: FloatArray, pre: Float) { AuraAudioProcessor.setEq(gains, pre) }
    /** the spectrum right now (512 bytes) for the visualizer; turns the analysis on while asked for */
    fun viz(on: Boolean) { AuraAudioProcessor.viz = on }
    fun levels(): ByteArray? = AuraPlaybackService.instance?.levels()
    fun vizShift(ms: Float) { AuraPlaybackService.vizShiftMs = ms.toDouble() }
    /** silence + beat: [start s, end s, dur s, bpmStart, beatStart s, confStart, bpmEnd, beatEnd s, confEnd] */
    fun scanSilence(f: java.io.File, durSec: Double): DoubleArray = AuraSilence.scan(f, durSec)
    /** re-encodes [f] to Opus (or AAC where there is no Opus encoder); returns (path, size, codec, mime) */
    fun compress(f: java.io.File, base: String, kbps: Int): Array<Any> { val r = AuraCompressor.run(f, base, kbps); return arrayOf(r.file ?: "", r.size, r.codec ?: "", r.mime ?: "") }
    /** queue of full items (with silence cut and beat grid); keep = the song playing carries on */
    suspend fun loadItems(ctx: Context, items: List<JSObject>, index: Int, posMs: Long, play: Boolean, keep: Boolean) {
        start(ctx)
        val s = service() ?: return
        s.crossfade = fadeSecs; s.beatMatch = fadeMatch
        s.setUserSpeed(spd, spdPitch, spdRatio)
        s.setQueue(items.map { AuraPlaybackService.item(ctx.applicationContext, it) }, index, posMs, play, keep)
    }
    /** where the song really is (the player counts from the cut start) */
    /** where the song is now; while another device plays, where it is on that device (on its clock) */
    fun livePos(): Long = mirror?.pos() ?: AuraPlaybackService.instance?.position() ?: state.value.pos
}
