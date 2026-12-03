package com.auraos.music.next

import android.content.Context
import android.net.Uri
import android.net.wifi.WifiManager
import android.os.Build
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetSocketAddress
import java.net.URL
import java.net.URLEncoder

/**
 * Strata Sphere: this phone and Strata Music on a computer (Kernora / Debian) as one player.
 * Pairing is a QR code the computer shows (strata://sphere?h=ip,ip&p=port&c=code&n=name&id=id); after that the phone
 * holds a key and talks to the computer's little HTTP server on the same Wi-Fi: it plays the computer like Spotify
 * Connect, moves songs between the two mid-listen, and syncs music both ways. The computer also says "I'm here" on
 * UDP 8738, so a new address after a router restart is found again by itself.
 */
object Sphere {
    data class Computer(val id: String, val name: String, val hosts: List<String>, val port: Int, val key: String)
    data class RSong(val id: String, val title: String, val artist: String, val album: String, val albumArtist: String, val track: Int,
                     val disc: Int, val year: String, val genre: String, val dur: Double, val size: Long, val ext: String, val cover: Boolean)
    data class RState(val playing: Boolean = false, val pos: Double = 0.0, val dur: Double = 0.0, val at: Long = 0, val song: RSong? = null,
                      val volume: Double = 1.0, val shuffle: Boolean = false, val repeat: Int = 0, val context: String = "",
                      val upNext: List<RSong> = emptyList(), val rev: Int = 0, val libRev: Int = 0)
    data class RLibrary(val songs: List<RSong> = emptyList(), val playlists: List<Pair<String, List<String>>> = emptyList(), val rev: Int = -1)

    val computer = MutableStateFlow<Computer?>(null)
    val online = MutableStateFlow(false)
    val state = MutableStateFlow(RState())
    val library = MutableStateFlow(RLibrary())
    /** song id -> 0..1 while it's coming to the phone (or going to the computer) */
    val transfers = MutableStateFlow<Map<String, Float>>(emptyMap())
    val busy = MutableStateFlow("")

    // a network hiccup must never take the app down: anything unexpected in a background job is logged and dropped
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO + kotlinx.coroutines.CoroutineExceptionHandler { _, e -> android.util.Log.w("Sphere", "background job failed", e) })
    private var poller: Job? = null
    private var host: String = ""
    private val pending = java.util.concurrent.ConcurrentHashMap<String, Job>()

    fun load() = try { loadSaved() } catch (e: Throwable) { android.util.Log.w("Sphere", "couldn't load the saved computer", e) }
    private fun loadSaved() {
        val j = Store.settings().optJSONObject("sphere") ?: return
        val hosts = j.optJSONArray("hosts")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
        if (j.optString("key").isNotEmpty()) computer.value = Computer(j.optString("id"), j.optString("name"), hosts, j.optInt("port", 8737), j.optString("key"))
        host = j.optString("host")
        if (computer.value != null) start()   // stay in touch while Strata runs, so the computer can see and sync this phone
    }
    private fun save(c: Computer?) {
        computer.value = c
        if (c == null) Store.settings().remove("sphere")
        else Store.settings().put("sphere", JSONObject().put("id", c.id).put("name", c.name).put("hosts", JSONArray(c.hosts)).put("port", c.port)
            .put("key", c.key).put("host", host))
        Store.save()
    }

    // ------------------------------------------------------------------ talking to the computer

    private class Res(val code: Int, val body: ByteArray) { val text get() = String(body); val json get() = try { JSONObject(text) } catch (_: Exception) { JSONObject() } }

    private fun call(h: String, port: Int, path: String, method: String = "GET", body: ByteArray? = null, key: String? = computer.value?.key, timeout: Int = 6000): Res {
        val c = URL("http://$h:$port$path").openConnection() as HttpURLConnection
        c.connectTimeout = 2500; c.readTimeout = timeout; c.requestMethod = method; c.useCaches = false
        if (key != null) c.setRequestProperty("X-Strata-Key", key)
        if (body != null) { c.doOutput = true; c.setRequestProperty("Content-Type", "application/json"); c.setFixedLengthStreamingMode(body.size); c.outputStream.use { it.write(body) } }
        return try {
            val code = c.responseCode
            Res(code, (if (code < 400) c.inputStream else c.errorStream)?.use { it.readBytes() } ?: ByteArray(0))
        } finally { c.disconnect() }
    }

    /** a request to the paired computer, trying the address that worked last, the others, then the beacon */
    private fun req(path: String, method: String = "GET", body: JSONObject? = null, timeout: Int = 6000): Res? = try { reqUnsafe(path, method, body, timeout) } catch (e: Throwable) { online.value = false; null }
    private fun reqUnsafe(path: String, method: String, body: JSONObject?, timeout: Int): Res? {
        val c = computer.value ?: return null
        val bytes = body?.toString()?.toByteArray()
        val tries = (listOf(host) + c.hosts).filter { it.isNotEmpty() }.distinct()
        for (h in tries) {
            try {
                val r = call(h, c.port, path, method, bytes, timeout = timeout)
                if (r.code == 401) { online.value = false; busy.value = "unpaired"; return r }
                if (h != host) { host = h; save(c) }
                online.value = true
                return r
            } catch (_: Exception) { }
        }
        // moved? listen for its beacon
        val found = listen(c.id, 4000)
        if (found != null && found != host) {
            host = found; save(c.copy(hosts = (listOf(found) + c.hosts).distinct().take(4)))
            try { val r = call(found, c.port, path, method, bytes, timeout = timeout); online.value = true; return r } catch (_: Exception) { }
        }
        online.value = false
        return null
    }

    /** waits for a computer's "I'm here" on UDP 8738; with [id] only that one. Returns its address */
    private fun listen(id: String?, ms: Int): String? = try { listenUnsafe(id, ms) } catch (e: Throwable) { null }
    private fun listenUnsafe(id: String?, ms: Int): String? {
        val wifi = Store.app.applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
        val lock = wifi?.createMulticastLock("strata-sphere")?.apply { setReferenceCounted(false); try { acquire() } catch (_: Exception) { } }
        try {
            DatagramSocket(null).use { s ->
                s.reuseAddress = true; s.broadcast = true; s.soTimeout = 800
                s.bind(InetSocketAddress(8738))
                val end = System.currentTimeMillis() + ms
                val buf = ByteArray(1024)
                while (System.currentTimeMillis() < end) {
                    val p = DatagramPacket(buf, buf.size)
                    try { s.receive(p) } catch (_: java.net.SocketTimeoutException) { continue }
                    val j = try { JSONObject(String(p.data, 0, p.length)) } catch (_: Exception) { continue }
                    if (j.optInt("strata") == 1 && (id == null || j.optString("id") == id)) return p.address.hostAddress
                }
            }
        } catch (_: Exception) {
        } finally { try { lock?.release() } catch (_: Exception) { } }
        return null
    }

    fun songUrl(id: String): String { val c = computer.value ?: return ""; return "http://${host.ifEmpty { c.hosts.firstOrNull() ?: "" }}:${c.port}/song/$id?k=${c.key}" }
    fun coverUrl(id: String): String { val c = computer.value ?: return ""; return "http://${host.ifEmpty { c.hosts.firstOrNull() ?: "" }}:${c.port}/cover/$id?k=${c.key}" }

    // ------------------------------------------------------------------ pairing

    /** from the QR code (or typed address + code). Calls back on the main thread with null on success or what went wrong */
    fun pair(link: String, done: (String?) -> Unit) {
        val u = try { Uri.parse(link.trim()) } catch (_: Exception) { null }
        if (u == null || u.scheme != "strata" || u.host != "sphere") { done("That isn't a Strata Sphere code"); return }
        val hosts = (u.getQueryParameter("h") ?: "").split(',').map { it.trim() }.filter { it.isNotEmpty() }
        pairWith(hosts, u.getQueryParameter("p")?.toIntOrNull() ?: 8737, u.getQueryParameter("c") ?: "", u.getQueryParameter("id"), done)
    }

    fun pairWith(hostsIn: List<String>, port: Int, code: String, id: String?, done: (String?) -> Unit) {
        busy.value = "pairing"
        val t0 = System.currentTimeMillis()
        scope.launch {
            var paired: Computer? = null
            var hosts = hostsIn
            if (hosts.isEmpty()) listen(id, 5000)?.let { hosts = listOf(it) }
            val name = (Build.MODEL ?: "Phone").let { m -> if (Build.MANUFACTURER != null && !m.startsWith(Build.MANUFACTURER, true) && !m.startsWith("Pixel")) "${Build.MANUFACTURER} $m" else m }
            var err: String? = if (hosts.isEmpty()) "Couldn't find the computer. Are both on the same Wi-Fi?" else null
            for (h in hosts) {
                try {
                    val r = call(h, port, "/pair", "POST", JSONObject().put("code", code.trim()).put("name", name).toString().toByteArray(), key = null)
                    when (r.code) {
                        200 -> {
                            val j = r.json; host = h
                            paired = Computer(j.optString("id", id ?: ""), j.optString("name", "Computer"), hosts, port, j.optString("key"))
                            err = null; break
                        }
                        403 -> { err = "That code didn't work. Show a new one on the computer and try again"; break }
                        429 -> { err = "Too many tries. Wait a minute and try again"; break }
                        else -> err = "The computer said no (${r.code})"
                    }
                } catch (e: Exception) {
                    val why = when {
                        e is java.net.SocketTimeoutException -> "no answer. The computer's firewall may be blocking it, or it's on another network"
                        e is java.net.ConnectException -> (e.message ?: "refused").substringAfterLast(": ").ifBlank { "refused" }
                        e is java.net.UnknownHostException -> "that address doesn't exist"
                        e is SecurityException -> "Android blocked it: allow Nearby devices / Local network for Strata in the phone's app settings"
                        else -> e.javaClass.simpleName
                    }
                    err = "Couldn't reach ${h}: $why"
                }
            }
            // artificial time: "Connecting…" stays up long enough to read, so a pairing that took 40 ms still feels like it happened
            kotlinx.coroutines.delay((Motion.TRUST_MS - (System.currentTimeMillis() - t0)).coerceAtLeast(0))
            paired?.let { save(it) }
            busy.value = ""
            withContext(Dispatchers.Main) {
                if (err == null) { online.value = true; Hap.success(); Toasts.show("✓ Paired with ${computer.value?.name}"); refreshLibrary() }
                else Hap.error()
                done(err)
            }
        }
    }

    fun forget() { setRemote(false); stop(); host = ""; save(null); state.value = RState(); library.value = RLibrary(); online.value = false }

    // ------------------------------------------------------------------ the computer's player

    private fun rsong(o: JSONObject?) = o?.let {
        RSong(it.optString("id"), it.optString("title"), it.optString("artist"), it.optString("album"), it.optString("albumArtist"), it.optInt("track"),
            it.optInt("disc"), it.optString("year"), it.optString("genre"), it.optDouble("duration", 0.0), it.optLong("size"), it.optString("ext"), it.optBoolean("cover"))
    }
    private fun parseState(j: JSONObject): RState {
        val up = j.optJSONArray("upNext")
        return RState(j.optBoolean("playing"), j.optDouble("position", 0.0), j.optDouble("duration", 0.0), (if (clockSynced) j.optDouble("at", 0.0).toLong() else 0L).takeIf { it > 0 } ?: compNow(), rsong(j.optJSONObject("song")),
            j.optDouble("volume", 1.0), j.optBoolean("shuffle"), j.optInt("repeat"), j.optString("context"),
            (0 until (up?.length() ?: 0)).mapNotNull { rsong(up?.optJSONObject(it)) }, j.optInt("rev"), j.optInt("library"))
    }
    /** where the computer's song is now, guessed between updates */
    fun livePos(s: RState = state.value): Double = if (s.playing) (s.pos + (compNow() - s.at) / 1000.0).coerceAtMost(s.dur.coerceAtLeast(s.pos)) else s.pos

    /** keeps [state] fresh while the Sphere page is open: long polls, so changes arrive at once */
    /**
     * How far the computer's clock is ahead of the phone's, in ms. The computer stamps where its song is with its own clock,
     * so the phone has to read that stamp on the computer's clock too, or the lyrics drift by however far apart the clocks are.
     */
    @Volatile var clockOffset = 0L
    @Volatile private var clockSynced = false
    /** the time now, on the computer's clock */
    fun compNow() = System.currentTimeMillis() + clockOffset
    /** asks "what time is it?" a few times; the quickest answer is the most exact (half its round trip is the only doubt) */
    private fun syncClock() {
        var best = Long.MAX_VALUE; var off: Long? = null
        repeat(7) {
            val t0 = System.currentTimeMillis()
            val r = req("/time", timeout = 2000)
            val t1 = System.currentTimeMillis()
            val now = r?.takeIf { it.code == 200 }?.json?.optDouble("now", Double.NaN) ?: Double.NaN
            if (!now.isNaN() && t1 - t0 < best) { best = t1 - t0; off = now.toLong() - (t0 + t1) / 2 }
        }
        off?.let { clockOffset = it; clockSynced = true }
    }

    fun start() {
        if (poller?.isActive == true || computer.value == null) return
        scope.launch { while (isActive && computer.value != null && poller?.isActive != false) { runCatching { syncClock() }; delay(60000) } }
        poller = scope.launch {
            var rev = 0
            while (isActive && computer.value != null) {
                val r = req(if (rev > 0) "/state?since=$rev" else "/state", timeout = 30000)
                if (r == null || r.code != 200) { delay(if (r?.code == 401) 10000 else 3000); rev = 0; continue }
                val s = parseState(r.json)
                state.value = s; rev = s.rev
                if (s.libRev != library.value.rev) refreshLibrary()
                r.json.optJSONArray("jobs")?.let { runCatching { doJobs(it) } }
            }
        }
        reporter?.cancel()
        reporter = scope.launch { runCatching { reportLoop() } }
    }
    fun stop() { poller?.cancel(); poller = null; reporter?.cancel(); reporter = null }

    // ------------------------------------------------------------------ the computer's side of things
    // While Strata is open (or playing) the phone tells the computer what it's playing and what songs it has, so the
    // computer's own Strata Sphere settings can show them, and it does what the computer asks: send songs, take songs,
    // play, pause, skip, or hand its song over.

    private var reporter: kotlinx.coroutines.Job? = null
    private val jobsDone = java.util.Collections.synchronizedSet(mutableSetOf<String>())

    private suspend fun reportLoop() {
        var lastSongs: List<Song>? = null; var lastNow = ""; var lastCover = ""
        while (kotlinx.coroutines.currentCoroutineContext().isActive && computer.value != null) {
            val songs = Store.songs.value
            val st = com.auraos.music.NativePlayer.state.value
            val cur = Ctl.queue.value.getOrNull(st.index)?.takeIf { !remote.value }
            val now = if (cur == null) JSONObject() else JSONObject().put("id", cur.id).put("title", cur.title).put("artist", cur.artist).put("album", cur.album)
                .put("playing", st.playing).put("pos", st.pos / 1000.0).put("dur", st.dur / 1000.0)
            val nowSig = "${cur?.id}/${st.playing}"
            val body = JSONObject()
            if (nowSig != lastNow) body.put("now", now)
            if (songs !== lastSongs) body.put("songs", JSONArray().apply { songs.forEach { put(JSONObject().put("id", it.id).put("title", it.title).put("artist", it.artist).put("album", it.album).put("dur", it.durMs / 1000.0)) } })
            if (body.length() > 0 && postBytes("/phone/report", body.toString().toByteArray())) { lastNow = nowSig; lastSongs = songs }
            // the playing song's cover, so the computer shows it too
            if (cur != null && cur.id != lastCover && cur.cover.isNotEmpty()) {
                val f = Store.coverFile(cur.cover)
                if (f.exists() && postBytes("/phone/cover", f.readBytes())) lastCover = cur.id
            }
            delay(if (body.length() > 0) 1500 else 1000)
        }
    }

    private suspend fun doJobs(arr: JSONArray) {
        val acks = JSONArray()
        for (i in 0 until arr.length()) {
            val j = arr.optJSONObject(i) ?: continue
            val id = j.optString("job"); acks.put(id)
            if (!jobsDone.add(id)) continue
            val ids = j.optJSONArray("ids")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
            when (val what = j.optString("do")) {
                "push" -> { val have = Store.songs.value.associateBy { it.id }; sendSongs(ids.mapNotNull { have[it] }) }
                "pull" -> { ensureLibrary(); val there = library.value.songs.associateBy { it.id }; downloadSongs(ids.mapNotNull { there[it] }) }
                "handoff" -> withContext(Dispatchers.Main) { if (Ctl.queue.value.isNotEmpty()) handOff() }
                // the computer's "Play on › this phone": its own copies where it has them, streamed from the computer otherwise
                "playSongs" -> {
                    ensureLibrary()
                    val there = library.value.songs.associateBy { it.id }
                    val rs = ids.mapNotNull { there[it] }
                    rs.take(3).forEach { r -> if (onPhone(r) == null) runCatching { coverOf(r) } }
                    val list = rs.map { onPhone(it) ?: streamed(it) }
                    if (list.isNotEmpty()) withContext(Dispatchers.Main) {
                        setRemote(false)
                        Ctl.play(Store.app, list, 0, "From ${computer.value?.name ?: "your computer"}", false)
                        Toasts.show("${computer.value?.name ?: "Your computer"} is playing on this phone")
                    }
                }
                "play", "pause", "toggle", "next", "previous" -> withContext(Dispatchers.Main) {
                    if (remote.value) return@withContext   // (the computer is playing; it doesn't need to steer itself through the phone)
                    val p = com.auraos.music.NativePlayer
                    when (what) { "play" -> if (!p.state.value.playing) p.toggle(); "pause" -> if (p.state.value.playing) p.toggle(); "toggle" -> p.toggle(); "next" -> p.next(); else -> p.prev() }
                }
            }
        }
        if (acks.length() > 0) postBytes("/phone/ack", JSONObject().put("ids", acks).toString().toByteArray())
    }

    fun cmd(what: String, extra: JSONObject.() -> Unit = {}) {
        // feels instant: update the local copy first
        val s = state.value
        when (what) {
            "toggle" -> state.value = s.copy(playing = !s.playing, pos = livePos(s), at = compNow())
            "seek" -> { val o = JSONObject().apply(extra); state.value = s.copy(pos = o.optDouble("t"), at = compNow()) }
            "volume" -> { val o = JSONObject().apply(extra); state.value = s.copy(volume = o.optDouble("v")) }
        }
        val body = JSONObject().put("do", what).apply(extra)
        if (what == "seek" || what == "volume") {             // dragging: only the latest one goes out
            pending[what]?.cancel()
            pending[what] = scope.launch { delay(90); req("/cmd", "POST", body) }
        } else scope.launch { req("/cmd", "POST", body) }
    }

    fun refreshLibrary() { scope.launch { loadLibrary() } }
    /** waits for the computer's song list when it isn't here yet, so a song it already has is recognised (and plays at once) */
    private fun ensureLibrary() { if (library.value.rev < 0) loadLibrary() }
    private fun loadLibrary() {
        run {
            val r = req("/library", timeout = 20000) ?: return
            if (r.code != 200) return
            val j = r.json
            val a = j.optJSONArray("songs") ?: JSONArray()
            val pl = j.optJSONArray("playlists") ?: JSONArray()
            library.value = RLibrary((0 until a.length()).mapNotNull { rsong(a.optJSONObject(it)) },
                (0 until pl.length()).mapNotNull { pl.optJSONObject(it) }.map { p -> p.optString("name") to (p.optJSONArray("songs")?.let { s -> (0 until s.length()).map { s.optString(it) } } ?: emptyList()) },
                j.optInt("rev"))
        }
    }

    // ------------------------------------------------------------------ moving music

    private val tidied = java.util.concurrent.ConcurrentHashMap<String, String>()
    private fun tidy(t: String): String = tidied[t] ?: tidyNow(t).also { if (tidied.size < 50000) tidied[t] = it }
    private fun tidyNow(t: String) = t.lowercase().replace(Regex("""\s*[\(\[](feat|ft|with|remaster|official|audio|lyrics?|explicit)[^\)\]]*[\)\]]"""), "")
        .replace(Regex("[^\\p{L}\\p{N}]+"), " ").trim()
    private fun key(t: String, a: String) = tidy(t) + "\u0001" + tidy(primaryArtist(a))
    fun unknownArtist(a: String) = a.isBlank() || a.startsWith("Unknown", ignoreCase = true)
    /**
     * Each side's songs indexed once (by tidy title + artist, and by tidy title alone for unknown artists), and rebuilt only
     * when that library changes. Matching a song is then a lookup, not a scan of the whole library: comparing every song
     * against every other one froze the app on big libraries when Strata Sphere opened.
     */
    private class Index<T>(val byKey: Map<String, T>, val byTitle: Map<String, List<T>>)
    private fun <T> index(items: List<T>, title: (T) -> String, artist: (T) -> String) =
        Index(items.associateBy { key(title(it), artist(it)) }.let { HashMap(it) }, items.groupBy { tidy(title(it)) })
    @Volatile private var phoneIdx: Pair<List<Song>, Index<Song>>? = null
    @Volatile private var compIdx: Pair<List<RSong>, Index<RSong>>? = null
    private fun phoneIndex(): Index<Song> { val l = Store.songs.value; phoneIdx?.let { if (it.first === l) return it.second }
        return index(l, { it.title }, { it.artist }).also { phoneIdx = l to it } }
    private fun compIndex(): Index<RSong> { val l = library.value.songs; compIdx?.let { if (it.first === l) return it.second }
        return index(l, { it.title }, { it.artist }).also { compIdx = l to it } }
    private fun <T> find(ix: Index<T>, title: String, artist: String, durS: Double, oArtist: (T) -> String, oDur: (T) -> Double): T? {
        ix.byKey[key(title, artist)]?.let { return it }
        // one side doesn't know the artist: the same title and (nearly) the same length is the same song
        return ix.byTitle[tidy(title)]?.firstOrNull { (unknownArtist(artist) || unknownArtist(oArtist(it))) && durS > 0 && oDur(it) > 0 && kotlin.math.abs(durS - oDur(it)) < 3 }
    }
    fun onPhone(r: RSong): Song? = find(phoneIndex(), r.title, r.artist, r.dur, { it.artist }, { it.durMs / 1000.0 })
    fun onComputer(s: Song): RSong? = find(compIndex(), s.title, s.artist, s.durMs / 1000.0, { it.artist }, { it.dur })

    // ------------------------------------------------------------------ sharing what one side knows with the other

    /** the computer's cover for a song, kept on the phone, so streamed songs show their art too */
    /** the cover for the computer's song: the phone's own copy of it if it has one, otherwise fetched from the computer and kept */
    fun coverFor(r: RSong): String? = onPhone(r)?.cover?.takeIf { it.isNotEmpty() && Store.coverFile(it).exists() } ?: coverOf(r)
    private fun coverOf(r: RSong): String? {
        if (!r.cover) return null
        val id = "sphere-" + r.id; val f = Store.coverFile(id)
        if (f.exists()) return id
        val b = req("/cover/${r.id}")?.takeIf { it.code == 200 }?.body ?: return null
        f.parentFile?.mkdirs(); f.writeBytes(b); return id
    }

    /**
     * Fills the gaps between the two copies of a song: an "Unknown Artist" (or missing album) on one side takes what the
     * other knows, a missing cover is sent across, and the artist's picture goes to whichever side doesn't have one.
     */
    private fun shareInfo(mine: Song?, there: RSong?) {
        if (mine != null && there != null) {
            val fill = mutableMapOf<String, Any>()
            if (unknownArtist(mine.artist) && !unknownArtist(there.artist)) fill["artist"] = there.artist
            if (mine.album.isBlank() && there.album.isNotBlank()) fill["album"] = there.album
            if (mine.albumArtist.isBlank() && there.albumArtist.isNotBlank()) fill["albumartist"] = there.albumArtist
            if (fill.isNotEmpty()) kotlinx.coroutines.runBlocking(Dispatchers.Main) { runCatching { Store.edit(mine.id, fill) } }
            if (!unknownArtist(mine.artist) && unknownArtist(there.artist) || mine.album.isNotBlank() && there.album.isBlank())
                cmd("fill") { put("id", there.id); put("fields", JSONObject().put("artist", mine.artist).put("album", mine.album).put("albumArtist", mine.albumArtist)) }
            if (!there.cover && mine.cover.isNotEmpty()) sendCover(there.id, Store.coverFile(mine.cover))
            if (mine.cover.isEmpty() && there.cover) coverOf(there)?.let { id -> val b = Store.coverFile(id).readBytes(); kotlinx.coroutines.runBlocking(Dispatchers.Main) { runCatching { Store.setCover(listOf(mine.id), b) } } }
        }
        val artist = primaryArtist(when { mine != null && !unknownArtist(mine.artist) -> mine.artist; there != null -> there.artist; else -> "" })
        if (unknownArtist(artist)) return
        val img = Store.artistInfo(artist)?.optString("image")?.takeIf { it.isNotEmpty() }?.let { Store.coverFile(it) }?.takeIf { it.exists() }
        if (img != null) postBytes("/artistup?name=" + URLEncoder.encode(artist, "UTF-8"), img.readBytes())
        else req("/artist?name=" + URLEncoder.encode(artist, "UTF-8"))?.takeIf { it.code == 200 }?.body?.let { b ->
            kotlinx.coroutines.runBlocking(Dispatchers.Main) { runCatching { Store.setArtistInfo(artist, emptyMap(), b) } }
        }
    }
    private val shared = java.util.Collections.synchronizedSet(mutableSetOf<String>())
    /** once per song per session, in the background */
    private fun shareLater(mine: Song?, there: RSong?) {
        val k = (there?.id ?: "") + "/" + (mine?.id ?: "")
        if (!shared.add(k)) return
        scope.launch { runCatching { shareInfo(mine, there) } }
    }
    private fun sendCover(id: String, f: File) { if (f.exists()) postBytes("/coverup/$id", f.readBytes()) }
    private fun postBytes(path: String, data: ByteArray): Boolean {
        val c = computer.value ?: return false
        val h = host.ifEmpty { c.hosts.firstOrNull() ?: return false }
        return try {
            val con = URL("http://$h:${c.port}$path").openConnection() as HttpURLConnection
            con.connectTimeout = 3000; con.readTimeout = 15000; con.requestMethod = "POST"; con.doOutput = true
            con.setRequestProperty("X-Strata-Key", c.key); con.setFixedLengthStreamingMode(data.size)
            con.outputStream.use { it.write(data) }; val ok = con.responseCode == 200; con.disconnect(); ok
        } catch (_: Exception) { false }
    }

    /** the computer's song as a phone song that streams from it (not in the library: it plays and goes) */
    private fun streamed(r: RSong): Song = Song(JSONObject().put("id", "sphere-" + r.id).put("file", songUrl(r.id)).put("title", r.title).put("artist", r.artist)
        .put("cover", if (Store.coverFile("sphere-" + r.id).exists()) "sphere-" + r.id else "")
        .put("album", r.album).put("albumartist", r.albumArtist).put("duration", r.dur))

    /** "Play on this phone": the computer's song carries on here from the same second; the computer pauses */
    fun takeOver(ctx: Context) {
        setRemote(false); sendJob?.cancel(); busy.value = ""
        val s = state.value; val r = s.song ?: return
        scope.launch {
            val local = onPhone(r)
            if (local == null) runCatching { coverOf(r) }      // the song arrives with its cover
            shareLater(local, r)
            val at = (livePos() * 1000).toLong()
            val list = listOf(local ?: streamed(r)) + s.upNext.map { onPhone(it) ?: streamed(it) }
            withContext(Dispatchers.Main) {
                Ctl.playAt(ctx, list, 0, at, "From ${computer.value?.name ?: "your computer"}")
                if (s.playing) cmd("pause")
                Toasts.show("Playing on this phone")
            }
        }
    }

    /**
     * The computer is the active device (like Spotify Connect): everything you play on the phone goes to it, the whole
     * queue and not only one song, until you choose "Play on this phone".
     */
    val remote = MutableStateFlow(false)
    private var sendJob: kotlinx.coroutines.Job? = null
    private var mirrorJob: kotlinx.coroutines.Job? = null
    private var phoneQueue: List<Song>? = null
    private var lockScreen: RemoteSession? = null
    private var lockSig = ""
    var pageOpen = false

    /** for the build checks: a pretend computer playing a song, so the mirrored player can be looked at without one */
    fun demoRemote() {
        computer.value = Computer("demo", "Kernora PC", listOf("127.0.0.1"), 9, "demo")
        state.value = RState(playing = true, pos = 42.0, dur = 214.0, at = compNow(),
            song = RSong("d1", "Midnight Static", "Luma Vale", "Afterglow", "Luma Vale", 1, 1, "2025", "", 214.0, 0, "mp3", false))
        setRemote(true)
    }

    /**
     * While the computer plays, the phone's player follows it: the computer's song, its queue and its timeline (ticking
     * live), and play / pause / skip / seek go to the computer. "Play on this phone" or Stop hands the phone its own player back.
     */
    fun setRemote(on: Boolean) {
        if (remote.value == on) return
        remote.value = on
        if (on) {
            start()
            phoneQueue = Ctl.queue.value
            com.auraos.music.NativePlayer.mirror = object : com.auraos.music.NativePlayer.MirrorCtl {
                override fun toggle() { val p = !state.value.playing; state.value = state.value.copy(playing = p, pos = livePos(), at = compNow()); cmd(if (p) "play" else "pause") }
                override fun next() { cmd("next") }
                override fun prev() { cmd("previous") }
                // the mirrored queue starts at the song playing there (index 0): a swipe or a tap in the queue moves the
                // computer the same way; the last song (a backwards swipe that wraps round) means Previous
                override fun jump(i: Int) {
                    val n = Ctl.queue.value.size
                    when { i <= 0 -> cmd("seek") { put("t", 0.0) }; i == n - 1 && n > 2 -> cmd("previous"); i == 1 -> cmd("next"); else -> cmd("jump") { put("row", i - 1) } }
                }
                // the computer's position, read on the computer's clock; the phone's own headphone delay doesn't apply
                // (the lyrics take it off), because the sound is coming out of the computer
                override fun pos(): Long = (livePos() * 1000).toLong() + AudioRoute.delayMs()
                override fun seek(ms: Long) { state.value = state.value.copy(pos = ms / 1000.0, at = compNow()); cmd("seek") { put("t", ms / 1000.0) } }
            }
            // the lock screen and notification show the computer's song while it plays
            runCatching { RemoteSession().also { lockScreen = it; com.auraos.music.NativePlayer.useSessionPlayer(it) } }
            mirrorJob?.cancel()
            mirrorJob = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + Dispatchers.Main).launch {
                var lastIds = emptyList<String>(); var lastSong = ""
                withContext(Dispatchers.IO) { ensureLibrary() }
                while (isActive) {
                    val st = state.value; val r = st.song
                    if (r != null) {
                        if (r.id != lastSong) {   // a new song: bring its cover over (and anything else one side is missing)
                            lastSong = r.id
                            val mine = onPhone(r)
                            if (mine == null && r.cover && !Store.coverFile("sphere-" + r.id).exists()) { withContext(Dispatchers.IO) { runCatching { coverOf(r) } }; lastIds = emptyList(); lockScreen?.update() }
                            shareLater(mine, r)
                            st.upNext.take(3).forEach { n -> if (onPhone(n) == null) scope.launch { runCatching { coverOf(n) } } }
                        }
                        val sig = "${r.id}/${st.playing}/${st.upNext.firstOrNull()?.id}/${(st.pos).toLong()}"
                        if (sig != lockSig) { lockSig = sig; lockScreen?.update() }
                        val rids = listOf(r.id) + st.upNext.map { it.id }
                        if (rids != lastIds) {   // only when the computer's queue changed: matching a whole queue is work
                            val list = withContext(Dispatchers.Default) { (listOf(r) + st.upNext).map { onPhone(it) ?: streamed(it) } }
                            Ctl.queue.value = list; lastIds = rids
                        }
                        val list = Ctl.queue.value
                        com.auraos.music.NativePlayer.state.value = com.auraos.music.NativePlayer.St(st.playing, 0, list[0].id, (livePos(st) * 1000).toLong(), (st.dur * 1000).toLong(), list.size)
                    }
                    kotlinx.coroutines.delay(250)   // the timeline ticks smoothly between the computer's updates
                }
            }
        } else {
            mirrorJob?.cancel(); mirrorJob = null
            com.auraos.music.NativePlayer.mirror = null
            runCatching { com.auraos.music.NativePlayer.useSessionPlayer(null); lockScreen?.release() }; lockScreen = null
            phoneQueue?.let { Ctl.queue.value = it }; phoneQueue = null
            com.auraos.music.NativePlayer.refresh()
        }
    }

    /** the computer's Strata volume, 0..1 (the phone's volume buttons while the computer plays) */
    fun setVolume(v: Double) {
        val x = (Math.round(v.coerceIn(0.0, 1.0) * RemoteSession.STEPS).toDouble() / RemoteSession.STEPS)
        cmd("volume") { put("v", x) }
        lockScreen?.update()
        Toasts.show("${computer.value?.name ?: "Computer"} volume ${(x * 100).toInt()}%")
    }
    fun nudgeVolume(dir: Int) = setVolume(state.value.volume + dir.toDouble() / RemoteSession.STEPS)

    /** "Play on computer": the phone's song carries on there from the same second, with the rest of the queue after it */
    fun handOff(done: (Boolean) -> Unit = {}) {
        val st = com.auraos.music.NativePlayer.state.value
        val q = Ctl.queue.value
        if (q.getOrNull(st.index) == null) return
        playThere(q, st.index, st.pos / 1000.0, done)
    }

    /** plays [list] from [index] on the computer; the phone pauses. Songs the computer doesn't have are sent first, in order */
    fun playThere(list: List<Song>, index: Int, at: Double = 0.0, done: (Boolean) -> Unit = {}) {
        val songs = list.drop(index.coerceIn(0, list.size - 1)).take(300)
        if (songs.isEmpty()) return
        if (com.auraos.music.NativePlayer.state.value.playing) com.auraos.music.NativePlayer.toggle()
        setRemote(true)
        sendJob?.cancel()
        busy.value = "sending"
        sendJob = scope.launch {
            ensureLibrary()   // so a song the computer already has is recognised and starts at once, with nothing sent
            fun idThere(s: Song, play: Boolean, at: Double): String? =
                if (s.id.startsWith("sphere-")) s.id.removePrefix("sphere-") else onComputer(s)?.id ?: upload(s, play = play, at = at)
            // the first song: plays the moment it's there
            val first = songs.first()
            val firstIsNew = !first.id.startsWith("sphere-") && onComputer(first) == null
            val fid = idThere(first, play = true, at = at)
            if (fid == null) { busy.value = ""; withContext(Dispatchers.Main) { Toasts.show("Couldn't send it to the computer"); done(false) }; return@launch }
            if (!firstIsNew) cmd("playSongs") { put("ids", JSONArray(listOf(fid))); put("at", at); put("context", "From your phone") }
            shareLater(first, onComputer(first))
            withContext(Dispatchers.Main) { Toasts.show("Playing on ${computer.value?.name}. Songs you play now go there too"); done(true) }
            // then the rest of the queue, in order (songs it already has go straight in)
            val have = mutableListOf<String>()
            for (s in songs.drop(1)) {
                if (!isActive) break
                val there = if (s.id.startsWith("sphere-")) s.id.removePrefix("sphere-") else onComputer(s)?.id
                if (there != null) { have += there; continue }
                if (have.isNotEmpty()) { val ids = have.toList(); have.clear(); cmd("queue") { put("ids", JSONArray(ids)) } }
                upload(s)?.let { id -> cmd("queue") { put("ids", JSONArray(listOf(id))) } }
            }
            if (have.isNotEmpty()) cmd("queue") { put("ids", JSONArray(have)) }
            busy.value = ""
            refreshLibrary()
        }
    }

    /** a phone song to the computer's library */
    /** sends a song, trying up to 3 times (a dropped connection or a sleepy Wi-Fi shouldn't lose it) */
    private fun upload(s: Song, play: Boolean = false, at: Double = 0.0): String? {
        repeat(3) { attempt ->
            if (attempt > 0) { loadLibrary(); onComputer(s)?.let { return it.id } }   // it may have arrived and only the reply got lost
            uploadOnce(s, play, at)?.let { return it }
            if (attempt < 2) { resolveHost(); Thread.sleep(1500L * (attempt + 1)) }
        }
        return null
    }
    private fun uploadOnce(s: Song, play: Boolean, at: Double): String? {
        val c = computer.value ?: return null
        val f = File(Store.app.filesDir, s.path)
        if (!f.exists()) return null
        fun e(v: String) = URLEncoder.encode(v, "UTF-8")
        val q = "/upload?name=${e(f.name)}&title=${e(s.title)}&artist=${e(s.artist)}&album=${e(s.album)}" + if (play) "&play=1&at=$at" else ""
        val tries = (listOf(host) + c.hosts).filter { it.isNotEmpty() }.distinct()
        for (h in tries) {
            try {
                val con = URL("http://$h:${c.port}$q").openConnection() as HttpURLConnection
                con.connectTimeout = 3000; con.readTimeout = 120000; con.requestMethod = "POST"; con.doOutput = true
                con.setRequestProperty("X-Strata-Key", c.key); con.setRequestProperty("Content-Type", "application/octet-stream")
                con.setFixedLengthStreamingMode(f.length())
                val total = f.length().coerceAtLeast(1); var sent = 0L
                con.outputStream.use { out -> f.inputStream().use { inp ->
                    val buf = ByteArray(64 * 1024)
                    while (true) { val n = inp.read(buf); if (n < 0) break; out.write(buf, 0, n); sent += n; progress(s.id, sent.toFloat() / total) }
                } }
                val ok = con.responseCode == 200
                val newId = if (ok) try { JSONObject(con.inputStream.use { it.readBytes() }.decodeToString()).optString("id") } catch (_: Exception) { "" } else ""
                con.disconnect()
                progress(s.id, null)
                if (ok) {
                    host = h
                    // the cover the phone has for it goes along, so the song looks the same on both
                    val cf = if (s.cover.isNotEmpty()) Store.coverFile(s.cover) else null
                    if (newId.isNotEmpty() && cf != null && cf.exists()) try {
                        val cc = URL("http://$h:${c.port}/coverup/$newId").openConnection() as HttpURLConnection
                        cc.connectTimeout = 3000; cc.readTimeout = 15000; cc.requestMethod = "POST"; cc.doOutput = true
                        cc.setRequestProperty("X-Strata-Key", c.key); cc.setFixedLengthStreamingMode(cf.length())
                        cc.outputStream.use { o -> cf.inputStream().use { it.copyTo(o) } }
                        cc.responseCode; cc.disconnect()
                    } catch (_: Exception) { }
                    return newId
                }
            } catch (_: Exception) { progress(s.id, null) }
        }
        return null
    }

    private fun progress(id: String, p: Float?) { transfers.value = if (p == null) transfers.value - id else transfers.value + (id to p) }

    /** the computer's song into the phone's library, tags and cover included */
    /** brings a song over, trying up to 3 times and carrying on from where a broken attempt stopped */
    private fun download(r: RSong): Song? {
        onPhone(r)?.let { return it }
        val c = computer.value ?: return null
        val tmp = File(Store.app.cacheDir, "sphere-${r.id}.${r.ext.ifEmpty { "mp3" }}")
        tmp.delete()
        try {
            var done = false
            for (attempt in 0 until 3) {
                try {
                    val have = tmp.length()
                    val con = URL(songUrl(r.id)).openConnection() as HttpURLConnection
                    con.connectTimeout = 4000; con.readTimeout = 60000
                    con.setRequestProperty("X-Strata-Key", c.key)
                    if (have > 0) con.setRequestProperty("Range", "bytes=$have-")
                    val code = con.responseCode
                    if (code != 200 && code != 206) { con.disconnect(); throw java.io.IOException("HTTP $code") }
                    val append = code == 206 && have > 0
                    val total = if (append) have + con.contentLengthLong.coerceAtLeast(0) else con.contentLengthLong.takeIf { it > 0 } ?: r.size.coerceAtLeast(1)
                    var got = if (append) have else 0L
                    con.inputStream.use { inp -> java.io.FileOutputStream(tmp, append).use { out ->
                        val buf = ByteArray(64 * 1024)
                        while (true) { val n = inp.read(buf); if (n < 0) break; out.write(buf, 0, n); got += n; progress(r.id, got.toFloat() / total.coerceAtLeast(1)) }
                    } }
                    con.disconnect()
                    if (r.size > 0 && got < r.size) throw java.io.IOException("cut short")
                    done = true; break
                } catch (e: Exception) {
                    if (attempt < 2) { resolveHost(); Thread.sleep(1500L * (attempt + 1)) }
                }
            }
            if (!done) { tmp.delete(); return null }
            val cover = if (r.cover) try { req("/cover/${r.id}")?.takeIf { it.code == 200 }?.body } catch (_: Exception) { null } else null
            val meta = Meta(r.title, r.artist, r.album, r.track.takeIf { it > 0 }, cover,
                r.albumArtist.ifBlank { null }, r.year.ifBlank { null }, r.genre.ifBlank { null }, r.disc.takeIf { it > 0 })
            // the library is changed on the main thread, like everywhere else in the app
            return kotlinx.coroutines.runBlocking(Dispatchers.Main) {
                Store.register(tmp, r.ext.ifEmpty { "mp3" }, meta) ?: Store.song(Store.lastDupId ?: "")
            }
        } catch (_: Exception) {
            tmp.delete(); return null
        } finally { progress(r.id, null) }
    }

    /** finds the computer's current address (it may have moved since the last request) before a batch of transfers */
    private fun resolveHost() { runCatching { req("/hello", timeout = 4000) } }

    /** keeps the Wi-Fi and the phone awake while songs move, so a transfer doesn't die when the screen turns off */
    private fun <T> awake(block: () -> T): T {
        val ctx = Store.app.applicationContext
        val wifi = (ctx.getSystemService(Context.WIFI_SERVICE) as? WifiManager)?.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "strata-sphere-transfer")
        val wake = (ctx.getSystemService(Context.POWER_SERVICE) as? android.os.PowerManager)?.newWakeLock(android.os.PowerManager.PARTIAL_WAKE_LOCK, "strata:sphere-transfer")
        try { runCatching { wifi?.acquire(); wake?.acquire(60 * 60 * 1000L) }; return block() }
        finally { runCatching { if (wifi?.isHeld == true) wifi.release(); if (wake?.isHeld == true) wake.release() } }
    }

    fun downloadSongs(songs: List<RSong>, playlist: String? = null) {
        if (songs.isEmpty()) return
        busy.value = "syncing"
        scope.launch {
            var n = 0; var failed = 0
            val ids = mutableListOf<String>()
            awake {
                resolveHost()
                for (r in songs) { val had = onPhone(r) != null; val s = download(r); if (s != null) { ids += s.id; if (!had) n++ } else failed++ }
            }
            if (playlist != null && ids.isNotEmpty()) withContext(Dispatchers.Main) {
                if (Store.meta.optJSONObject("playlists")?.has(playlist) == true) Store.setPlaylist(playlist, ids) else Store.newPlaylist(playlist, ids)
            }
            busy.value = ""
            withContext(Dispatchers.Main) { Toasts.show(when {
                failed > 0 && n == 0 -> "Couldn't get ${plural(failed, "song")}. Is the computer awake and on the same network?"
                failed > 0 -> "${plural(n, "song")} now on your phone, ${plural(failed, "song")} couldn't come across"
                n == 0 -> "Already on your phone"
                else -> "${plural(n, "song")} now on your phone" }) }
        }
    }

    fun sendSongs(songs: List<Song>) {
        if (songs.isEmpty()) return
        busy.value = "sending"
        scope.launch {
            var n = 0; var failed = 0
            awake { resolveHost(); for (s in songs) if (upload(s) != null) n++ else failed++ }
            busy.value = ""
            refreshLibrary()
            withContext(Dispatchers.Main) { Toasts.show(when {
                n == 0 -> "Couldn't send them. Is ${computer.value?.name} awake and on the same network?"
                failed > 0 -> "${plural(n, "song")} sent to ${computer.value?.name}, ${plural(failed, "song")} couldn't go"
                else -> "${plural(n, "song")} sent to ${computer.value?.name}" }) }
        }
    }
}
