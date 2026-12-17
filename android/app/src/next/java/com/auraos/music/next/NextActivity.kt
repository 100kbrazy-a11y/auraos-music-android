@file:OptIn(ExperimentalFoundationApi::class)

package com.auraos.music.next

import kotlinx.coroutines.flow.distinctUntilChanged

import kotlinx.coroutines.flow.map

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.*
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.background
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.runtime.*
import androidx.compose.foundation.interaction.collectIsDraggedAsState
import androidx.compose.animation.core.spring
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.lerp
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntOffset
import kotlin.math.roundToInt
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.Coil
import coil.ImageLoader
import coil.memory.MemoryCache
import com.auraos.music.NativePlayer
import androidx.compose.ui.graphics.rememberGraphicsLayer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Strata Music, all native (Kotlin + Compose), drawn to look and behave like the WebView app. */
class NextActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        val crashFile = java.io.File(filesDir, "last-crash.txt")
        val prev = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { t, e ->
            try { crashFile.writeText("Strata Music crashed (${java.util.Date()}):\n" + android.util.Log.getStackTraceString(e)) } catch (_: Throwable) { }
            prev?.uncaughtException(t, e)
        }
        enableEdgeToEdge(SystemBarStyle.dark(android.graphics.Color.TRANSPARENT), SystemBarStyle.dark(android.graphics.Color.TRANSPARENT))
        super.onCreate(savedInstanceState)
        Store.init(this)
        Sphere.load()
        Coil.setImageLoader(
            ImageLoader.Builder(this)
                .memoryCache { MemoryCache.Builder(this).maxSizePercent(0.08).build() }
                .allowHardware(false)
                .build()
        )
        Prefs.init(this)
        DiscordRpc.init(this)   // erases any Discord token an older build kept
        if (savedInstanceState == null) Cfg.startTab.v.value.let { st -> if (st >= 0) Nav.tab.value = TabsCfg.order.value.indexOf(st).coerceAtLeast(0) }
        if (intent?.getBooleanExtra("seedDemo", false) == true) Demo.seed()
        
        NativePlayer.start(this)
        AudioRoute.start(this)
        if (savedInstanceState == null) Ctl.restore(this)
        handle(intent)
        Hap.init(this)
        // three layers: library & pages | liquid glass | controls (see LiquidHost.kt)
        val root = android.widget.FrameLayout(this)
        val bg = androidx.compose.ui.platform.ComposeView(this).apply { setContent { Themed { BgApp() } } }
        val glass = android.widget.FrameLayout(this)
        val fg = androidx.compose.ui.platform.ComposeView(this).apply { setContent { Themed { FgApp() } } }
        val mp = android.view.ViewGroup.LayoutParams.MATCH_PARENT
        root.addView(bg, mp, mp); root.addView(glass, mp, mp); root.addView(fg, mp, mp)
        Liquid.attach(glass, bg)
        // the glass is moved right before each frame is drawn, after everything is laid out: it can't trail a frame behind
        root.viewTreeObserver.addOnPreDrawListener { Liquid.frame(this); true }
        setContentView(root)
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); handle(intent) }
    private fun handle(i: Intent?) {
        i?.getStringExtra("decodeTest")?.let { SelfTest.run(this, it); return }
        i?.getStringExtra("asrTest")?.let { SelfTest.asr(this, it); return }
        i?.getStringExtra("open")?.let { o -> Tour.open(this, o); return }
        // a Strata Sphere code scanned with the phone's own camera
        val data: android.net.Uri? = i?.data
        if (i?.action == Intent.ACTION_VIEW && data != null && data.scheme == "strata" && data.host == "sphere") {
            val link = data.toString()
            Nav.stack.clear(); Nav.open(Page.SettingsSection("sphere"))
            if (Sphere.computer.value == null) Sphere.pair(link) { err -> if (err != null) Toasts.show(err) }
            else Dialogs.show { Confirm("Pair with a new computer?", "This phone is paired with ${Sphere.computer.value?.name}. Pair with the one you scanned instead?", "Pair") { Sphere.pair(link) { err -> if (err != null) Toasts.show(err) } } }
            return
        }
        if (i?.action == Intent.ACTION_SEND) { val t = i.getStringExtra(Intent.EXTRA_TEXT) ?: return; Nav.stack.clear(); Nav.open(Page.Search); Yt.link(t) }
    }
    private var fsJob: kotlinx.coroutines.Job? = null
    private fun applyFullscreen(on: Boolean) {
        val c = androidx.core.view.WindowCompat.getInsetsController(window, window.decorView)
        // draw into the camera cutout too: otherwise, with the status bar hidden, Android leaves a black bar across the top
        if (android.os.Build.VERSION.SDK_INT >= 28) window.attributes = window.attributes.apply {
            layoutInDisplayCutoutMode = if (android.os.Build.VERSION.SDK_INT >= 30) android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                else android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
        if (on) { c.systemBarsBehavior = androidx.core.view.WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE; c.hide(androidx.core.view.WindowInsetsCompat.Type.systemBars()) }
        else c.show(androidx.core.view.WindowInsetsCompat.Type.systemBars())
    }
    // while the computer plays (Strata Sphere), the volume buttons change its Strata volume instead of the phone's
    override fun onKeyDown(keyCode: Int, event: android.view.KeyEvent?): Boolean {
        if (Sphere.remote.value && (keyCode == android.view.KeyEvent.KEYCODE_VOLUME_UP || keyCode == android.view.KeyEvent.KEYCODE_VOLUME_DOWN)) {
            Sphere.nudgeVolume(if (keyCode == android.view.KeyEvent.KEYCODE_VOLUME_UP) 1 else -1); return true
        }
        return super.onKeyDown(keyCode, event)
    }
    override fun onWindowFocusChanged(hasFocus: Boolean) { super.onWindowFocusChanged(hasFocus); if (hasFocus) applyFullscreen(Prefs.fullscreen.value) }
    override fun onStart() {
        super.onStart()
        if (fsJob == null) fsJob = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + kotlinx.coroutines.Dispatchers.Main).launch {
            launch { Prefs.fullscreen.collect { applyFullscreen(it) } }
            launch { NativePlayer.state.map { it.id }.distinctUntilChanged().collect { Prefs.curSong.value = it; Prefs.applySpeed() } }   // a remembered song brings its own speed and pitch
        }
        VizHold.fg = true; VizHold.refresh(NativePlayer.state.value.playing, Prefs.motion.value && !Prefs.saving.value) }
    override fun onDestroy() { fsJob?.cancel(); fsJob = null; super.onDestroy() }
    override fun onStop() { super.onStop(); VizHold.fg = false; VizHold.refresh(false, false); Ctl.save(); Store.save(true) }
}

object Snack { val text = mutableStateOf<String?>(null) }
/** each tab reports whether it's scrolled, so the header (on the controls layer) can darken */
object TabScroll { val v = mutableStateListOf(false, false, false, false) }
/**
 * Tapping a tab slides the pages across at a pace you can follow (a swipe is still instant under your finger): about a third of a second
 * for the next tab, a little longer for each tab it has to pass.
 */
suspend fun androidx.compose.foundation.pager.PagerState.slideTo(page: Int) {
    val to = page.coerceIn(0, (pageCount - 1).coerceAtLeast(0))
    val dist = (to - currentPage - currentPageOffsetFraction) * (layoutInfo.pageSize + layoutInfo.pageSpacing)
    if (kotlin.math.abs(dist) < 1f) return
    val hops = kotlin.math.abs(to - currentPage).coerceIn(1, 3)
    animateScrollBy(dist, Motion.move(360 + 150 * hops))
}

/** set by the controls layer: the bottom layer's pager follows it */
object Pager {
    var animateTo: ((Int) -> Unit)? = null
    /** where the tab pages are right now (2.5 = halfway from Songs to Playlists), and whether a finger is moving them */
    val pos = mutableFloatStateOf(0f)
    val user = mutableStateOf(false)
}

@Composable
fun Themed(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = darkColorScheme(background = C.bg, surface = C.surface, onSurface = C.text, onBackground = C.text)) {
        val songs by Store.songs.collectAsState()
        val stS = NativePlayer.state.collectAsState(); val curIdx by remember { derivedStateOf { stS.value.index } }   // (not the position: that changes all the time)
        val q by Ctl.queue.collectAsState()
        val cur = q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s }
        // the whole app takes the playing song's cover colour (like --accent)
        val follow by Prefs.coverAccent.collectAsState(); val fixed by Prefs.accent.collectAsState()
        val fromCover = remember(cur?.cover) { cur?.cover?.takeIf { it.isNotEmpty() }?.let { Accents.of(Store.coverFile(it)) } }
        val wall by Prefs.wallAccent.collectAsState()
        val ctx = androidx.compose.ui.platform.LocalContext.current
        // Material You: the colour Android picked from the wallpaper (Android 12+)
        val wallColor = remember(wall) { if (wall && android.os.Build.VERSION.SDK_INT >= 31) runCatching { androidx.compose.ui.graphics.Color(ctx.getColor(android.R.color.system_accent1_200)) }.getOrNull() else null }
        val target = if (follow) fromCover ?: wallColor ?: C.defAccent else wallColor ?: androidx.compose.ui.graphics.Color(fixed)
        val acc by animateColorAsState(target, Motion.move(600), label = "acc")
        SideEffect { C.seed = acc }
        // the cover's two background colours are worked out now, in the background, so the player never stops to do it when it opens
        LaunchedEffect(cur?.id) { cur?.let { ForcedAligner.prioritize(it) } }
        LaunchedEffect(cur?.cover) { cur?.cover?.takeIf { it.isNotEmpty() }?.let { c -> kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { Accents.pal(Store.coverFile(c)) } } }
        val nav = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
        CompositionLocalProvider(LocalAccent provides acc, LocalBottom provides (if (isLand()) (if (cur != null) 96.dp else 24.dp) else if (cur != null) 163.dp else 100.dp) + nav) { content() }
    }
}

/** the bottom layer: the living background, the four tabs and the pages opened over them (what the glass looks through) */
@Composable
fun BgApp() {
    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
    val order by TabsCfg.order.collectAsState()
    val pager = rememberPagerState(initialPage = Nav.tab.value.coerceIn(0, order.size - 1)) { order.size }
    LaunchedEffect(order) { if (Nav.tab.value > order.size - 1) Nav.tab.value = order.size - 1 }
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { Pager.animateTo = { i -> scope.launch { pager.slideTo(i) } } }
    LaunchedEffect(Nav.tab.value) { if (pager.currentPage != Nav.tab.value || pager.currentPageOffsetFraction != 0f) pager.slideTo(Nav.tab.value) }
    // the tab bubble rides along with the pages while you swipe them (not only once they land)
    val swiping by pager.interactionSource.collectIsDraggedAsState()
    LaunchedEffect(swiping) { if (swiping) Pager.user.value = true }
    LaunchedEffect(pager) { snapshotFlow { pager.currentPage + pager.currentPageOffsetFraction }.collect { Pager.pos.floatValue = it } }
    LaunchedEffect(pager.settledPage, pager.isScrollInProgress) { if (!pager.isScrollInProgress) Pager.user.value = false }
    LaunchedEffect(pager.settledPage, pager.isScrollInProgress) { if (!pager.isScrollInProgress && Nav.tab.value != pager.settledPage) { Nav.tab.value = pager.settledPage; Hap.tick() } }   // only where a swipe lands
    Box(Modifier.fillMaxSize().background(C.bg)) {
        Aurora(motion && !saving)
        ShapesBg(Modifier.fillMaxSize())
        val leavesOn = Cfg.leaves.use() && motion && !saving
        LeafClockDriver(leavesOn)
        if (leavesOn && Nav.stack.isEmpty()) FallingLeaves()
        val land = isLand()
        val railPad by animateDpAsState(if (land) Rail + 22.dp else 0.dp, Motion.spatial(), label = "rail")
        CompositionLocalProvider(LocalBgLayer provides true) {
        Box(Modifier.fillMaxSize().nestedScroll(Tuck.watch).padding(end = railPad)) {
        HorizontalPager(pager, Modifier.fillMaxSize()) { page ->
            when (order.getOrElse(page) { 2 }) { 0 -> AlbumsScreen(); 1 -> ArtistsScreen(); 2 -> SongsScreen(); else -> PlaylistsScreen() }
        }
        val gone = Nav.leaving.value
        (Nav.stack.mapIndexed { i, p -> Triple(i, p, false) } + listOfNotNull(gone?.takeIf { it.first >= Nav.stack.size }?.let { Triple(it.first, it.second, true) })).forEach { (i, p, out) ->
            key(i, p) {
                var shown by remember { mutableStateOf(false) }
                LaunchedEffect(Unit) { shown = true }
                if (out) LaunchedEffect(Unit) { delay(240); if (Nav.leaving.value?.second === p) Nav.leaving.value = null }
                AnimatedVisibility(shown && !out, enter = slideInHorizontally(Motion.enter(320)) { it / 3 } + fadeIn(Motion.enter(200)), exit = slideOutHorizontally(Motion.exit(200)) { it / 3 } + fadeOut(Motion.exit(160))) {
                    Box(Modifier.fillMaxSize().background(C.bg)) { if (leavesOn && i == Nav.stack.lastIndex) FallingLeaves(); CompositionLocalProvider(LocalPageIndex provides i) {
                        when (p) {
                            is Page.AlbumP -> AlbumPage(p.key); is Page.ArtistP -> ArtistPage(p.name); is Page.PlaylistP -> PlaylistPage(p.name)
                            Page.Favorites -> FavoritesPage(); Page.Search -> SearchPage(); Page.Settings -> SettingsPage(); Page.Scanner -> ScannerPage()
                            is Page.SettingsSection -> SettingsSectionPage(p.id)
                        }
                    } }
                }
            }
        }
        }
        }
    }
}

/** the controls layer: tab headers, selection bar, messages, the dock, the player panel, menus and dialogs */
@Composable
fun FgApp() {

    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    Morph.scope = scope
    val songs by Store.songs.collectAsState()
    val stS = NativePlayer.state.collectAsState()
    val playing by remember { derivedStateOf { stS.value.playing } }; val curIdx by remember { derivedStateOf { stS.value.index } }
    val vMotion by Prefs.motion.collectAsState(); val vSaving by Prefs.saving.collectAsState()
    LaunchedEffect(playing, vMotion, vSaving) { VizHold.refresh(playing, vMotion && !vSaving) }
    LaunchedEffect(Unit) { kotlinx.coroutines.delay(1400); Onboard.check() }
    val q by Ctl.queue.collectAsState()
    val busy by Store.busy.collectAsState()
    val awake by Prefs.keepAwake.collectAsState()
    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
    var full by NpState.open
    val cur = q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s }
    val acc = accent
    val liquid by Prefs.liquid.collectAsState()
    val askNotif = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) { if (Build.VERSION.SDK_INT >= 33) askNotif.launch(Manifest.permission.POST_NOTIFICATIONS) }
    LaunchedEffect(Unit) { Toasts.flow.collect { Snack.text.value = it; Hap.forMessage(it) } }
    LaunchedEffect(Unit) {                     // the last crash, if there was one: shown once, with a Copy button
        val f = java.io.File(ctx.filesDir, "last-crash.txt")
        if (f.exists()) {
            val t = f.readText(); f.delete(); Diag.log(t)
            Dialogs.show {
                DTitle("Strata Music crashed last time")
                androidx.compose.foundation.layout.Box(Modifier.heightIn(max = 360.dp).verticalScroll(androidx.compose.foundation.rememberScrollState())) { T(t, 11.sp, color = C.sub, lines = 400) }
                DButtons("Copy" to { (ctx.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager).setPrimaryClip(android.content.ClipData.newPlainText("crash", t)); Toasts.show("Copied") }, "Close" to { Dialogs.close() })
            }
        }
    }
    LaunchedEffect(Snack.text.value) { if (Snack.text.value != null) { delay(3200); Snack.text.value = null } }
    LaunchedEffect(Unit) {
        if (!Migrate.done() && Store.songs.value.isEmpty()) { val r = Migrate.run(); if (r.isNotBlank() && !r.startsWith("There was nothing")) Toasts.show(r) }
        Tasks.poke()
        UpdateNotify.onLaunch(ctx)
    }
    LaunchedEffect(Unit) { while (true) { val was = Prefs.saving.value; Prefs.saving.value = Prefs.autoSaver.value && Tasks.saver(ctx); if (Prefs.saving.value != was || was == false && Diag.lines.value.none { it.contains("motion check") }) Diag.log("motion check: ${Tasks.motionWhy(ctx)}"); delay(60000) } }
    LaunchedEffect(awake, full) {
        val w = (ctx as? Activity)?.window ?: return@LaunchedEffect
        if (awake && full) w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) else w.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }
    var lastId by remember { mutableStateOf("") }
    var lastCoverId by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(cur?.id) {
        val c = cur ?: return@LaunchedEffect
        if (lastId.isNotEmpty() && lastId != c.id && Sleep.endOfSong.value) { Sleep.endOfSong.value = false; NativePlayer.toggle() }
        if (lastId.isNotEmpty() && lastId != c.id) Store.update(listOf(c.id)) { put("plays", optInt("plays") + 1); put("lastPlayed", System.currentTimeMillis()) }
        lastId = c.id
        if (c.cover != lastCoverId) {
            lastCoverId = c.cover
            val bytes = if (c.cover.isEmpty()) null else withContext(Dispatchers.IO) { try { Store.coverFile(c.cover).readBytes() } catch (_: Exception) { null } }
            NativePlayer.artwork(c.id, bytes)
        }
        Ctl.save()
    }
    LaunchedEffect(full) { if (full) { Morph.closing = false; Morph.f.animateTo(1f, OpenSpring) } else if (Morph.f.value > 0f) Morph.toDock() }
    LaunchedEffect(Unit) { NativePlayer.errors.collect { Toasts.show("Couldn't play: $it"); Diag.log("playback: $it") } }
    LaunchedEffect(Unit) { while (true) { delay(5000); if (NativePlayer.state.value.playing) Ctl.save() } }
    BackHandler(enabled = full || Nav.stack.isNotEmpty() || Sel.ids.isNotEmpty()) {
        Hap.soft(); when { full -> full = false; Sel.ids.isNotEmpty() -> Sel.ids.clear(); else -> Nav.back() }
    }
    Box(Modifier.fillMaxSize().onGloballyPositioned { Morph.screen = it.boundsInRoot() }) {
        // the four tabs' header: title + the glass pill of tools (pages draw their own header)
        val land = isLand()
        Box(Modifier.padding(end = if (land) Rail + 22.dp else 0.dp)) {
        if (Nav.stack.isEmpty()) {
            val tid = TabsCfg.order.collectAsState().value.getOrElse(Nav.tab.value) { 2 }
            Head(TabsCfg.NAMES[tid], TabScroll.v[tid]) { Tools(sortTab = tid) }
        } else {
            // a page's header is drawn up here too, so its bar can be real glass over the page
            val top = Nav.stack.lastIndex
            PageHeads.specs[top]?.let { h -> key(top, Nav.stack.last()) { HeadBar(h.title, h.scrolled, true, h.actions) } }
        }
        }
        AnimatedVisibility(Sel.ids.isNotEmpty(), enter = slideInVertically(Motion.enter(260)) { -it }, exit = slideOutVertically(Motion.exit(180)) { -it }) { SelectionBar() }
        Column(Modifier.align(Alignment.BottomCenter).padding(end = if (land) Rail + 24.dp else 0.dp, bottom = if (land) 86.dp else 0.dp)) {
            if (busy.isNotEmpty()) Box(Modifier.padding(horizontal = 24.dp, vertical = 4.dp).align(Alignment.CenterHorizontally).liquid("busy", 14.dp, C.surface2.copy(alpha = 0.4f), z = 4).clip(RoundedCornerShape(14.dp)).padding(horizontal = 14.dp, vertical = 8.dp)) { T(busy, 13.sp, W650) }
            AnimatedVisibility(Snack.text.value != null, enter = fadeIn(Motion.enter(220)) + slideInVertically(Motion.enter(300)) { it / 2 }, exit = fadeOut(Motion.exit(160)) + slideOutVertically(Motion.exit(180)) { it / 2 }) {
                Box(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), contentAlignment = Alignment.Center) {
                    Box(Modifier.liquid("snack", 14.dp, Color(0xFFECECF0).copy(alpha = 0.42f), z = 4).clip(RoundedCornerShape(14.dp)).heightIn(min = 48.dp).padding(horizontal = 18.dp, vertical = 12.dp), contentAlignment = Alignment.CenterStart) {
                        T(Snack.text.value ?: "", 15.sp, W550, Color(0xFF19191D), lines = 3)
                    }
                }
            }
            if (!land) AnimatedVisibility(!Nav.stack.lastOrNull().hidesDock, enter = slideInVertically(Motion.enter(320)) { it }, exit = slideOutVertically(Motion.exit(200)) { it }) {   // the bottom bar steps away in Settings
                Dock(cur, Nav.tab.value, { i -> Hap.tick(); Nav.stack.clear(); Nav.tab.value = i }) { full = true }
            }
        }
        if (land) LandDock(cur, Nav.tab.value, { i -> Hap.tick(); Nav.stack.clear(); Nav.tab.value = i }) { full = true }
        if (cur != null && Morph.f.value > 0.001f) PlayerPanel(cur) { full = false }
        if (cur != null && Morph.carrying) FloatingMini(cur)
        OnboardingOverlay()
        SheetHost()
    }
}
