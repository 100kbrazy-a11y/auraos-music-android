package com.auraos.music.next

import android.content.Context
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import kotlinx.coroutines.delay
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** Material You's scalloped "cookie": [bumps] soft bumps around a circle */
class CookieShape(private val bumps: Int = 9, private val depth: Float = 0.09f) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val p = Path(); val cx = size.width / 2; val cy = size.height / 2; val r = minOf(cx, cy)
        val n = 120
        for (i in 0..n) {
            val a = 2 * PI * i / n - PI / 2
            val rr = r * (1 - depth + depth * (0.5 + 0.5 * cos(bumps * a))).toFloat()
            val x = cx + rr * cos(a).toFloat(); val y = cy + rr * sin(a).toFloat()
            if (i == 0) p.moveTo(x, y) else p.lineTo(x, y)
        }
        p.close()
        return Outline.Generic(p)
    }
}

/** opens Google's QR scanner (Play services draws it, so no camera permission is needed) */
fun scanSphereCode(ctx: Context, done: (String?) -> Unit) {
    try {
        val opts = com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions.Builder()
            .setBarcodeFormats(com.google.mlkit.vision.barcode.common.Barcode.FORMAT_QR_CODE).build()
        com.google.mlkit.vision.codescanner.GmsBarcodeScanning.getClient(ctx, opts).startScan()
            .addOnSuccessListener { done(it.rawValue) }
            .addOnCanceledListener { done(null) }
            .addOnFailureListener { Toasts.show("The scanner isn't available, type the code instead"); done(null) }
    } catch (_: Throwable) { Toasts.show("The scanner isn't available, type the code instead"); done(null) }
}

/** Settings › Strata Sphere */
fun sphereBlocks(): List<@Composable () -> Unit> = listOf({ SpherePage() })

@Composable
private fun SpherePage() {
    val comp by Sphere.computer.collectAsState()
    DisposableEffect(comp?.key) { Sphere.pageOpen = true; runCatching { Sphere.start(); Sphere.refreshLibrary() }; onDispose { Sphere.pageOpen = false; if (!Sphere.remote.value) runCatching { Sphere.stop() } } }
    if (comp == null) PairCard() else Connected(comp!!)
}

@Composable
private fun Blob(modifier: Modifier, color: Color, bumps: Int, depth: Float, secs: Int, reverse: Boolean = false) {
    val t = rememberInfiniteTransition(label = "blob")
    val a by t.animateFloat(0f, if (reverse) -360f else 360f, infiniteRepeatable(tween(secs * 1000, easing = LinearEasing), RepeatMode.Restart), label = "spin")
    Box(modifier.rotate(if (Prefs.motion.collectAsState().value) a else 0f).clip(CookieShape(bumps, depth)).background(color))
}

@Composable
private fun PairCard() {
    val ctx = LocalContext.current
    val a = accent
    val busy by Sphere.busy.collectAsState()
    var err by remember { mutableStateOf<String?>(null) }
    var typing by remember { mutableStateOf(false) }
    var addr by remember { mutableStateOf("") }; var code by remember { mutableStateOf("") }
    // Android 17 asks before an app talks to devices on the local network
    val ask = androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        if (android.os.Build.VERSION.SDK_INT >= 37 && androidx.core.content.ContextCompat.checkSelfPermission(ctx, "android.permission.ACCESS_LOCAL_NETWORK") != android.content.pm.PackageManager.PERMISSION_GRANTED)
            runCatching { ask.launch("android.permission.ACCESS_LOCAL_NETWORK") }
    }
    Column(Modifier.padding(horizontal = 14.dp, vertical = 6.dp).fillMaxWidth().clip(RoundedCornerShape(32.dp)).background(C.surface).padding(22.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(190.dp), contentAlignment = Alignment.Center) {
            Blob(Modifier.size(190.dp), mix(a, 0.30f, C.surface2), 12, 0.07f, 40)
            Blob(Modifier.size(140.dp), mix(a, 0.55f, C.surface2), 4, 0.16f, 24, reverse = true)
            Box(Modifier.size(84.dp).clip(CookieShape(9, 0.11f)).background(a), contentAlignment = Alignment.Center) { SIcon(SG.Sphere, 40.dp, C.onAccent) }
        }
        Spacer(Modifier.height(14.dp))
        T("Strata Sphere", 26.sp, W750)
        T("Your phone and your computer as one player. Control the music on your computer from here, move a song between them mid-listen, and sync music both ways.",
            15.sp, color = C.sub, lines = 5, align = TextAlign.Center, modifier = Modifier.padding(top = 6.dp, bottom = 18.dp))
        Btn(if (busy == "pairing") "Pairing…" else "Scan the QR code", Ic.Qr, modifier = Modifier.fillMaxWidth(), enabled = busy.isEmpty()) {
            err = null
            scanSphereCode(ctx) { raw -> if (raw != null) Sphere.pair(raw) { err = it } }
        }
        Spacer(Modifier.height(10.dp))
        Btn("Type the code instead", tonal = true, modifier = Modifier.fillMaxWidth()) { typing = !typing }
        if (typing) {
            Spacer(Modifier.height(12.dp))
            Field(addr, { addr = it }, "Computer's address (on the code screen, like 192.168.1.20, or its Tailscale address)")
            Spacer(Modifier.height(8.dp))
            Field(code, { code = it.filter { c -> c.isDigit() }.take(6) }, "6-digit code", number = true)
            Spacer(Modifier.height(10.dp))
            Btn("Pair", Ic.Check, modifier = Modifier.fillMaxWidth(), enabled = code.length == 6 && busy.isEmpty()) {
                val h = addr.trim().substringBefore(':'); val p = addr.trim().substringAfter(':', "8737").toIntOrNull() ?: 8737
                err = null
                Sphere.pairWith(if (h.isEmpty()) emptyList() else listOf(h), p, code, null) { err = it }
            }
        }
        err?.let { T(it, 14.sp, W600, C.danger, lines = 3, align = TextAlign.Center, modifier = Modifier.padding(top = 14.dp)) }
        T("On the computer: Strata Music › the devices button on the player bar, or Settings › Strata Sphere. Same Wi-Fi needs no setup. On another network, install Tailscale on both and type the computer's Tailscale address under “Type the code instead”.",
            13.sp, color = C.faint, lines = 4, align = TextAlign.Center, modifier = Modifier.padding(top = 16.dp))
    }
}

@Composable
private fun Connected(comp: Sphere.Computer) {
    val ctx = LocalContext.current
    val a = accent
    val st by Sphere.state.collectAsState()
    val on by Sphere.online.collectAsState()
    val busy by Sphere.busy.collectAsState()
    val lib by Sphere.library.collectAsState()
    val transfers by Sphere.transfers.collectAsState()
    val phone by com.auraos.music.NativePlayer.state.collectAsState()
    val queue by Ctl.queue.collectAsState()
    var tick by remember { mutableIntStateOf(0) }
    LaunchedEffect(st.playing) { while (st.playing) { delay(500); tick++ } }

    // ---- the computer, playing
    Column(Modifier.padding(horizontal = 14.dp, vertical = 6.dp).fillMaxWidth().clip(RoundedCornerShape(32.dp)).background(mix(a, 0.16f, C.surface)).padding(18.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.size(10.dp).clip(CircleShape).background(if (on) Color(0xFF7BE0A0) else C.faint))
            T(if (on) comp.name else "${comp.name} · looking for it…", 14.sp, W650, C.sub, modifier = Modifier.weight(1f))
            if (busy == "unpaired") T("Pair again", 14.sp, W700, a, modifier = Modifier.clickable { Sphere.forget() })
        }
        Spacer(Modifier.height(14.dp))
        val s = st.song
        if (s == null) {
            T(if (on) "Nothing's playing on the computer" else "Make sure Strata Music is open on the computer and both are on the same Wi-Fi", 16.sp, W650, lines = 3)
        } else {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                // the real album cover of what's playing there (fetched like a song is, then kept on the phone)
                val cover by produceState<String?>(null, s.id) { value = withContext(Dispatchers.IO) { runCatching { Sphere.coverFor(s) }.getOrNull() } }
                Box(Modifier.size(92.dp)) {
                    if (cover != null) Art(cover!!, null, Modifier.fillMaxSize(), playfulShape(cover!!), Ic.Disc, s.album)
                    else Box(Modifier.fillMaxSize().clip(playfulShape(s.album.ifEmpty { s.title })).background(C.surface3)) { Icon(Ic.Note, Modifier.align(Alignment.Center), 36.dp, C.sub) }
                }
                Column(Modifier.weight(1f)) {
                    T(s.title, 20.sp, W750, lines = 2)
                    T(s.artist, 15.sp, color = C.sub)
                    if (st.context.isNotEmpty()) T(st.context, 13.sp, color = C.faint)
                }
            }
            Spacer(Modifier.height(14.dp))
            val pos = remember(tick, st) { Sphere.livePos(st) }
            Slide(if (st.dur > 0) (pos / st.dur).toFloat().coerceIn(0f, 1f) else 0f, 0f..1f, 0.001f) { Sphere.cmd("seek") { put("t", it * st.dur) } }
            Row(Modifier.fillMaxWidth()) { T(fmt((pos * 1000).toLong()), 12.sp, color = C.sub); Spacer(Modifier.weight(1f)); T(fmt((st.dur * 1000).toLong()), 12.sp, color = C.sub) }
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.SpaceEvenly, verticalAlignment = Alignment.CenterVertically) {
                IB(Ic.Shuffle, if (st.shuffle) a else C.sub, on = st.shuffle) { Sphere.cmd("shuffle") { put("on", !st.shuffle) } }
                IB(Ic.Prev, size = 30.dp, box = 56.dp) { Sphere.cmd("previous") }
                Box(Modifier.size(72.dp).clip(if (st.playing) RoundedCornerShape(24.dp) else CircleShape).background(a).clickable { Hap.tap(); Sphere.cmd("toggle") },
                    contentAlignment = Alignment.Center) { Icon(if (st.playing) Ic.Pause else Ic.Play, size = 34.dp, tint = C.onAccent) }
                IB(Ic.Next, size = 30.dp, box = 56.dp) { Sphere.cmd("next") }
                IB(if (st.repeat == 2) Ic.RepeatOne else Ic.Repeat, if (st.repeat > 0) a else C.sub, on = st.repeat > 0) { Sphere.cmd("repeat") { put("mode", (st.repeat + 1) % 3) } }
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
                T("Volume", 13.sp, W650, C.sub, modifier = Modifier.width(64.dp))
                Box(Modifier.weight(1f)) { Slide(st.volume.toFloat(), 0f..1f, 0.01f) { Sphere.cmd("volume") { put("v", it.toDouble()) } } }
            }
            Spacer(Modifier.height(10.dp))
            Btn("Play on this phone", Ic.Download, tonal = true, modifier = Modifier.fillMaxWidth()) { Sphere.takeOver(ctx) }
        }
    }

    // ---- the other way: what the phone is playing goes to the computer
    val remote by Sphere.remote.collectAsState()
    if (remote) Group(null) {
        SRow(SG.Sphere, "Playing on ${comp.name}", "Songs you play on this phone go to the computer, the whole queue", trailing = {
            Btn("Stop", tonal = true) { Sphere.setRemote(false); Toasts.show("Songs play on this phone again") }
        })
    }
    val mine = queue.getOrNull(phone.index)
    if (mine != null && !remote) Group("On this phone") {
        SRow(SG.Music, mine.title, mine.artist, trailing = {
            Btn(if (busy == "sending") "Sending…" else "Play on computer", enabled = on && busy.isEmpty()) { Sphere.handOff() }
        })
        transfers[mine.id]?.let { p -> Box(Modifier.padding(horizontal = 18.dp, vertical = 8.dp).fillMaxWidth().height(4.dp).clip(CircleShape).background(C.surface3)) {
            Box(Modifier.fillMaxWidth(p.coerceIn(0f, 1f)).fillMaxHeight().background(a)) } }
    }

    // ---- syncing
    val phoneSongs by Store.songs.collectAsState()
    // worked out off the main thread (a big library takes a moment), then shown
    var missingHere by remember { mutableStateOf(emptyList<Sphere.RSong>()) }; var missingThere by remember { mutableStateOf(emptyList<Song>()) }
    LaunchedEffect(lib, phoneSongs) { withContext(Dispatchers.Default) {
        val h = lib.songs.filter { Sphere.onPhone(it) == null }; val t = if (lib.rev < 0) emptyList() else phoneSongs.filter { Sphere.onComputer(it) == null }
        withContext(Dispatchers.Main) { missingHere = h; missingThere = t } } }
    Group("Sync") {
        SRow(SG.Download, "Get the computer's music", if (lib.rev < 0) "Loading the computer's library…" else if (missingHere.isEmpty()) "Everything's already on your phone" else "${plural(missingHere.size, "song")} you don't have yet",
            trailing = { if (missingHere.isNotEmpty()) Btn(if (busy == "syncing") "…" else "Get", tonal = true, enabled = busy.isEmpty()) { Sphere.downloadSongs(missingHere) } })
        Div()
        SRow(SG.Upload, "Send my music to the computer", if (missingThere.isEmpty()) "The computer has everything" else "${plural(missingThere.size, "song")} it doesn't have",
            trailing = { if (missingThere.isNotEmpty()) Btn(if (busy == "sending") "…" else "Send", tonal = true, enabled = on && busy.isEmpty()) { Sphere.sendSongs(missingThere) } })
        if (transfers.isNotEmpty()) {
            val p = transfers.values.average().toFloat()
            T("Moving ${plural(transfers.size, "song")}…", 13.sp, color = C.sub, modifier = Modifier.padding(start = 18.dp, top = 8.dp))
            Box(Modifier.padding(horizontal = 18.dp, vertical = 8.dp).fillMaxWidth().height(4.dp).clip(CircleShape).background(C.surface3)) {
                Box(Modifier.fillMaxWidth(p.coerceIn(0f, 1f)).fillMaxHeight().background(a)) }
        }
    }
    if (lib.playlists.isNotEmpty()) Group("The computer's playlists") {
        lib.playlists.forEachIndexed { i, (name, ids) ->
            if (i > 0) Div()
            val songs = remember(lib, name) { val by = lib.songs.associateBy { it.id }; ids.mapNotNull { by[it] } }
            SRow(SG.Music, name, plural(songs.size, "song"), onClick = {
                Sphere.cmd("playSongs") { put("ids", JSONArray(songs.map { it.id })); put("context", name) }
            }, trailing = { IB(Ic.Download, C.sub) { Sphere.downloadSongs(songs, name) } })
        }
    }

    // ---- the computer's songs: tap plays it there, the arrow brings it here
    var q by remember { mutableStateOf("") }
    var showAll by remember { mutableStateOf(false) }
    if (lib.songs.isNotEmpty()) Group("The computer's songs") {
        SearchBox(q, { q = it }, "Search ${comp.name}", modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp))
        val words = q.lowercase().split(" ").filter { it.isNotEmpty() }
        val found = lib.songs.filter { r -> val h = "${r.title} ${r.artist} ${r.album}".lowercase(); words.all { it in h } }
        val shown = if (showAll || words.isNotEmpty()) found.take(300) else found.take(25)
        shown.forEach { r ->
            Row(Modifier.fillMaxWidth().clickable { Hap.tap(); Sphere.cmd("playSongs") { put("ids", JSONArray(found.map { it.id })); put("start", found.indexOf(r)); put("context", comp.name) } }
                .padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                val rc by produceState<String?>(null, r.id) { if (r.cover) value = withContext(Dispatchers.IO) { runCatching { Sphere.coverFor(r) }.getOrNull() } }
                Art(rc ?: "", 46.dp, phName = r.album.ifEmpty { r.title })
                Column(Modifier.weight(1f)) {
                    T(r.title, 15.sp, if (st.song?.id == r.id) W750 else W600, if (st.song?.id == r.id) a else C.text)
                    T(r.artist, 13.sp, color = C.sub)
                }
                val p = transfers[r.id]
                when {
                    p != null -> T("${(p * 100).toInt()}%", 13.sp, W650, a)
                    Sphere.onPhone(r) != null -> Icon(Ic.Check, size = 20.dp, tint = C.faint)
                    else -> IB(Ic.Download, C.sub) { Sphere.downloadSongs(listOf(r)) }
                }
            }
        }
        if (!showAll && words.isEmpty() && found.size > 25)
            T("Show all ${found.size}", 15.sp, W700, a, modifier = Modifier.clickable { showAll = true }.padding(18.dp))
    }

    Group(null) {
        SRow(SG.Info, "Forget ${comp.name}", "Stops this phone talking to it. You can pair again any time", onClick = {
            Dialogs.show { Confirm("Forget ${comp.name}?", "You'll need to scan its code again to use it from this phone.", "Forget") { Sphere.forget() } }
        })
    }
}
