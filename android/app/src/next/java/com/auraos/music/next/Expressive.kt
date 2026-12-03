package com.auraos.music.next

import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsIgnoringVisibility
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.runtime.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * Material 3 Expressive, the way the desktop app draws it. A shape that morphs between a soft square (a squircle) and a
 * cookie: [t] 0 = squircle, 1 = cookie with [bumps] scallops. The play button blooms into it while music plays.
 */
class MorphShape(private val t: Float, private val bumps: Int = 9, private val depth: Float = 0.085f) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val p = Path(); val cx = size.width / 2; val cy = size.height / 2; val r = minOf(cx, cy)
        val n = 140
        for (i in 0..n) {
            val a = 2 * PI * i / n
            val c = abs(cos(a)); val s = abs(sin(a))
            val squircle = (1.0 / (c.pow(4.0) + s.pow(4.0)).pow(0.25)) / 1.189          // fits the same circle as the cookie
            val cookie = 1 - depth * (0.5 - 0.5 * cos(bumps * a + PI / 2))
            val rr = r * (squircle * (1 - t) + cookie * t).toFloat()
            val x = cx + rr * cos(a).toFloat(); val y = cy + rr * sin(a).toFloat()
            if (i == 0) p.moveTo(x, y) else p.lineTo(x, y)
        }
        p.close()
        return Outline.Generic(p)
    }
}

/** the morph factor for the play button: it overshoots a little and settles, like the desktop's spring */
@Composable
fun rememberMorph(on: Boolean): State<Float> = animateFloatAsState(if (on) 1f else 0f, Motion.spatialSlow(), label = "morph")

/** a slow quarter turn per few seconds while [on] (Motion Effects permitting) */
@Composable
fun rememberSpin(on: Boolean, secs: Int = 16): State<Float> {
    val motion by Prefs.motion.collectAsState()
    val t = rememberInfiniteTransition(label = "spin")
    val a = t.animateFloat(0f, 360f, infiniteRepeatable(tween(secs * 1000, easing = LinearEasing)), label = "spin")
    return remember(on, motion) { derivedStateOf { if (on && motion) a.value else 0f } }
}

/**
 * Big soft shapes drifting, turning and morphing behind the pages, like the desktop's "Shapes" background and Kernora's wallpaper.
 * Only a tint of the accent, so text stays easy to read.
 */
@Composable
fun ShapesBg(modifier: Modifier = Modifier, count: Int = 6, strength: Float = 0.16f) {
    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
    val a = accent
    val live = motion && !saving
    val t = rememberInfiniteTransition(label = "shapes")
    val drift by t.animateFloat(0f, 1f, infiniteRepeatable(tween(42000, easing = LinearEasing)), label = "drift")
    val turn by t.animateFloat(0f, 360f, infiniteRepeatable(tween(90000, easing = LinearEasing)), label = "turn")
    val morph by t.animateFloat(0f, 1f, infiniteRepeatable(tween(9000, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "morph")
    val kinds = listOf(9 to 0.085f, 7 to 0.11f, 12 to 0.07f, 6 to 0.12f, 8 to 0.10f, 10 to 0.09f)
    BoxWithConstraints(modifier.graphicsLayer { clip = true }) {
        val w = constraints.maxWidth.toFloat(); val h = constraints.maxHeight.toFloat()
        fun rnd(i: Int, k: Int): Float { val x = sin((i + 1) * 12.9898 + k * 78.233) * 43758.5453; return (x - kotlin.math.floor(x)).toFloat() }
        val colors = listOf(mix(a, 0.55f, C.surface3), mix(a, 0.30f, C.surface3), mix(a, 0.75f, C.surface2), mix(a, 0.40f, C.surface2))
        with(LocalDensity.current) {
            for (i in 0 until count) {
                val size = (140 + rnd(i, 1) * 220).dp
                val ax = (if (i % 2 == 1) 0.75f + rnd(i, 2) * 0.35f else -0.1f + rnd(i, 2) * 0.35f) * w
                val ay = (rnd(i, 3) * 1.1f - 0.05f) * h
                val dx = (rnd(i, 4) - 0.5f) * 160.dp.toPx(); val dy = (rnd(i, 1) - 0.5f) * 140.dp.toPx()
                val ph = (if (live) drift else 0f) * 2 * PI.toFloat()
                val (b, d) = kinds[i % kinds.size]
                val m = if (live) morph * (0.4f + rnd(i, 2) * 0.6f) else 0f
                Box(Modifier.offset { IntOffset((ax - size.toPx() / 2 + dx * sin(ph + i)).roundToInt(), (ay - size.toPx() / 2 + dy * cos(ph + i)).roundToInt()) }
                    .size(size)
                    .graphicsLayer { rotationZ = rnd(i, 1) * 360f + (if (live) turn * (if (rnd(i, 4) > 0.5f) 1 else -1) else 0f); alpha = strength * (0.55f + rnd(i, 2) * 0.45f) }
                    .clip(MorphShape(m, b, d)).background(colors[i % colors.size]))
            }
        }
    }
}

/** M3 Expressive wavy progress: the played part waves gently while music plays and flattens when it stops */
@Composable
fun WavyTrack(frac: Float, playing: Boolean, color: Color, track: Color, thickness: Dp, modifier: Modifier = Modifier) {
    val motion by Prefs.motion.collectAsState()
    val amp by animateFloatAsState(if (playing && motion) 1f else 0f, Motion.move(450), label = "amp")
    val t = rememberInfiniteTransition(label = "wave")
    val phase by t.animateFloat(0f, (2 * PI).toFloat(), infiniteRepeatable(tween(1400, easing = LinearEasing)), label = "phase")
    Canvas(modifier) {
        val th = thickness.toPx(); val cy = size.height / 2; val gap = 8.dp.toPx()
        if (size.width < th * 2 || size.height <= 0f) return@Canvas      // (while the player is still opening it can be 0 wide)
        val f = if (frac.isNaN()) 0f else frac.coerceIn(0f, 1f)
        val hx = (f * size.width).coerceIn(th / 2, size.width - th / 2)
        val stroke = Stroke(th, cap = StrokeCap.Round)
        if (hx + gap < size.width - th / 2) drawLine(track, Offset(hx + gap, cy), Offset(size.width - th / 2, cy), th, StrokeCap.Round)
        if (hx - gap > th / 2) {
            val p = Path(); val a = amp * 4.dp.toPx(); val wl = 40.dp.toPx()
            var x = th / 2; p.moveTo(x, cy + (sin(x / wl * 2 * PI - phase) * a).toFloat())
            while (x <= hx - gap) { p.lineTo(x, cy + (sin(x / wl * 2 * PI - phase) * a).toFloat()); x += 2f }
            drawPath(p, color, style = stroke)
        }
        drawCircle(color, th * 0.9f, Offset(hx, cy))     // the handle
    }
}

/** the playful shapes, as (scallops, depth): cookies, clovers, flowers and softer bursts */
private val PLAYFUL = listOf(9 to 0.085f, 7 to 0.11f, 12 to 0.07f, 6 to 0.12f, 4 to 0.16f, 8 to 0.10f, 5 to 0.13f, 10 to 0.08f, 3 to 0.18f, 14 to 0.055f)
fun playfulOf(key: String): Pair<Int, Float> { var h = 0; for (c in key) h = (h * 31 + c.code) and 0x7fffffff; return PLAYFUL[h % PLAYFUL.size] }
/** every cover, artist and playlist gets its own playful shape, always the same one for the same thing */
fun playfulShape(key: String, puff: Float = 0f): Shape {
    val (b, d) = playfulOf(key)
    if (puff != 0f) return MorphShape(1f, b, d * (1f + puff))
    // one shape object per kind, reused everywhere: the same object lets Compose keep its outline instead of rebuilding it
    return shapeCache.getOrPut(b * 1000 + (d * 1000).toInt()) { MorphShape(1f, b, d) }
}
private val shapeCache = java.util.concurrent.ConcurrentHashMap<Int, Shape>()

/** the desktop's album cover: a soft square (squircle) */
val Squircle: Shape = MorphShape(0f)

/** true while a finger is on it; only watches, so taps, long presses and double taps still reach the item */
@Composable
fun Modifier.watchHeld(held: MutableState<Boolean>): Modifier = this.pointerInput(Unit) {
    awaitEachGesture {
        awaitFirstDown(requireUnconsumed = false, pass = androidx.compose.ui.input.pointer.PointerEventPass.Initial)
        held.value = true
        do { val ev = awaitPointerEvent(androidx.compose.ui.input.pointer.PointerEventPass.Initial) } while (ev.changes.any { it.pressed })
        held.value = false
    }
}

/** an album cover: its own playful shape, whose scallops puff up while you press it */
@Composable
fun AlbumArt(cover: String, phName: String, modifier: Modifier = Modifier, held: Boolean) {
    val m by animateFloatAsState(if (held && Prefs.motion.value) 1f else 0f, Motion.spatialSlow(), label = "bloom")
    Art(cover, null, modifier, if (Cfg.artShape.use() == 3) playfulShape(cover.ifEmpty { phName }, 0.8f * m) else artShapeDefault(), Ic.Disc, phName)
}

/**
 * A shadow that's safe for any shape. Android's real shadows are computed around the outline every frame, and around
 * a scalloped, concave outline that stalls the drawing thread (the player stopped responding when it opened or when
 * play was pressed). Playful shapes get a soft glow drawn behind them instead; plain rounded shapes keep a real shadow.
 */
fun Modifier.coverShadow(elevation: Dp, shape: Shape): Modifier =
    if (shape is MorphShape) this.drawBehind {
        val r = size.minDimension / 2
        drawCircle(androidx.compose.ui.graphics.Brush.radialGradient(listOf(Color.Black.copy(alpha = 0.45f), Color.Transparent), center = center.copy(y = center.y + elevation.toPx() * 0.25f), radius = r + elevation.toPx()),
            radius = r + elevation.toPx(), center = center.copy(y = center.y + elevation.toPx() * 0.25f))
    } else this.shadow(elevation, shape)

/**
 * Room at the top: what the status bar takes when it shows, even while it's hidden (fullscreen mode), or the camera
 * cutout if that's bigger. The whole app uses this one value, so in fullscreen nothing moves up under the top edge
 * (or under overlays there), and headers and the lists below them stay lined up.
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun topInset(): Dp {
    val d = LocalDensity.current
    val bar = WindowInsets.statusBarsIgnoringVisibility.getTop(d)
    val cut = WindowInsets.displayCutout.getTop(d)
    return with(d) { maxOf(bar, cut).toDp() }
}

@Composable
fun Modifier.topSafe(): Modifier = this.padding(top = topInset())
