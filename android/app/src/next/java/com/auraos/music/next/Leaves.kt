package com.auraos.music.next

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.lerp
import androidx.compose.runtime.withFrameNanos
import java.util.Calendar
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

/**
 * Seasonal things falling behind the app (it started as the Thanksgiving Update's leaves).
 *
 *  - Autumn: five kinds of leaf. Yellow when autumn starts, orange in the middle and brown near its end.
 *  - Winter: soft snow dots, six-armed snowflakes and flat star crystals.
 *  - Spring: flowers, cherry petals, and pink and blue leaves.
 *  - Summer: beach umbrellas, suns, beach balls, sunglasses, palm fronds, starfish and ice creams.
 *
 * One shared clock ([LeafClock]) is advanced by [LeafClockDriver] (about 30 frames a second, and only while motion is on and
 * the phone is not in battery saver). [FallingLeaves] only draws from that clock, so a page that slides over the library
 * shows everything at exactly the same place, and nothing is animated twice. Each piece's position is worked out from the
 * clock alone (no per-piece state), and the drawing reads the clock inside the draw step, so the screen is redrawn without
 * being recomposed. When the app is left the clock simply stops, so it carries on from the same place when you come back.
 */
object LeafClock { var t by mutableFloatStateOf(0f) }

/** Which season is falling, and how far through it we are (0 = its first day, 1 = its last). */
object Seasons {
    const val AUTUMN = 0; const val WINTER = 1; const val SPRING = 2; const val SUMMER = 3

    /** The season by the calendar: Sep–Nov autumn, Dec–Feb winter, Mar–May spring, Jun–Aug summer. */
    fun byDate(cal: Calendar = Calendar.getInstance()): Pair<Int, Float> {
        val m = cal.get(Calendar.MONTH)
        val s = when (m) { 8, 9, 10 -> AUTUMN; 11, 0, 1 -> WINTER; 2, 3, 4 -> SPRING; else -> SUMMER }
        val start = when (s) { AUTUMN -> 8; WINTER -> 11; SPRING -> 2; else -> 5 }
        val monthsIn = (m - start + 12) % 12
        val day = (cal.get(Calendar.DAY_OF_MONTH) - 1f) / cal.getActualMaximum(Calendar.DAY_OF_MONTH)
        return s to ((monthsIn + day) / 3f).coerceIn(0f, 1f)
    }

    /** [choice]: 0 = by the date, otherwise 1 + a season. A chosen season uses today's progress if it is that season, else the middle. */
    fun pick(choice: Int): Pair<Int, Float> {
        val (s, p) = byDate()
        if (choice <= 0) return s to p
        val want = (choice - 1).coerceIn(0, 3)
        return want to (if (want == s) p else 0.5f)
    }
}

// ---------------------------------------------------------------------------------------------------------------------------
// the pieces

private enum class K { LEAF, MAPLE, OAK, BIRCH, WILLOW, DOT, FLAKE, CRYSTAL, FLOWER, PETAL, UMBRELLA, SUN, BALL, SHADES, PALM, STAR, ICE }

private class Piece(
    val k: K, val x: Float, val y0: Float, val fall: Float, val sway: Float, val freq: Float, val phase: Float,
    val spin: Float, val flip: Float, val size: Float, val alpha: Float,
    val a: Color, val b: Color, val c: Color = a,
    val turn: Float,     // how much it turns over as it falls (0 = never, 1 = all the way to edge-on)
    val tilt: Float      // how far it rocks to each side, in degrees
)

// autumn: each list is indexed together, so a leaf keeps its own hue as the season moves from yellow to orange to brown
private val YEL = listOf(Color(0xFFF7D774), Color(0xFFF2C14E), Color(0xFFE9C46A), Color(0xFFFFD54F), Color(0xFFE9A820))
private val ORA = listOf(Color(0xFFE8772E), Color(0xFFD9822B), Color(0xFFC8602A), Color(0xFFD64933), Color(0xFFEF8A17))
private val BRN = listOf(Color(0xFF8D5524), Color(0xFF6F4E37), Color(0xFFA0522D), Color(0xFF7B4A2A), Color(0xFF5D4037))

private fun autumnColour(i: Int, q: Float): Color {
    val j = i % YEL.size
    return if (q < 0.5f) lerp(YEL[j], ORA[j], q / 0.5f) else lerp(ORA[j], BRN[j], (q - 0.5f) / 0.5f)
}

private val PINKS = listOf(Color(0xFFF48FB1), Color(0xFFF8BBD0), Color(0xFFEC407A), Color(0xFFFFC1E3))
private val BLUES = listOf(Color(0xFF81D4FA), Color(0xFF4FC3F7), Color(0xFF90CAF9), Color(0xFF64B5F6))
private val SNOW = listOf(Color(0xFFFFFFFF), Color(0xFFEAF4FF), Color(0xFFDDEEFF), Color(0xFFF3F8FF))

private fun build(season: Int, progress: Float): List<Piece> {
    val r = Random(1123 + season)
    fun f(a: Float, b: Float) = a + r.nextFloat() * (b - a)
    fun sign() = if (r.nextBoolean()) 1f else -1f
    fun <T> List<T>.any1() = this[r.nextInt(size)]
    return when (season) {
        Seasons.AUTUMN -> List(24) { i ->
            val k = listOf(K.LEAF, K.MAPLE, K.OAK, K.BIRCH, K.WILLOW)[i % 5]
            val fill = autumnColour(i, (progress + (r.nextFloat() - 0.5f) * 0.5f).coerceIn(0f, 1f))
            Piece(k, r.nextFloat(), f(0f, 1.25f), f(0.045f, 0.105f), f(0.02f, 0.07f), f(0.5f, 1.4f), f(0f, 6.28f),
                sign() * f(0.25f, 0.85f), f(0.8f, 2.4f), f(9f, 21f) * (if (k == K.MAPLE) 1.15f else 1f), f(0.42f, 0.72f),
                fill, lerp(fill, Color.Black, 0.42f), turn = 0.72f, tilt = 50f)
        }
        Seasons.WINTER -> List(44) { i ->
            val k = when (i % 4) { 0, 1 -> K.DOT; 2 -> K.FLAKE; else -> if (r.nextBoolean()) K.CRYSTAL else K.FLAKE }
            val dot = k == K.DOT
            Piece(k, r.nextFloat(), f(0f, 1.25f), if (dot) f(0.05f, 0.11f) else f(0.035f, 0.075f), f(0.01f, 0.04f), f(0.4f, 1.1f),
                f(0f, 6.28f), sign() * f(0.1f, 0.4f), f(0.5f, 1.2f), if (dot) f(1.6f, 4.2f) else f(6f, 14f),
                if (dot) f(0.45f, 0.85f) else f(0.5f, 0.85f), SNOW.any1(), Color(0xFFB3D7FF), turn = if (dot) 0f else 0.3f, tilt = 20f)
        }
        Seasons.SPRING -> List(26) { i ->
            val k = when (i % 5) { 0, 1 -> K.FLOWER; 2 -> K.PETAL; 3 -> K.LEAF; else -> K.BIRCH }
            val (a, b, c) = when (k) {
                K.FLOWER -> Triple(listOf(PINKS.any1(), BLUES.any1(), Color.White, Color(0xFFCE93D8)).any1(), Color(0xFFFFD54F), Color(0xFFFFA000))
                K.PETAL -> PINKS.any1().let { Triple(it, lerp(it, Color.White, 0.4f), it) }
                else -> (if (i % 2 == 0) PINKS else BLUES).any1().let { Triple(it, lerp(it, Color.Black, 0.3f), it) }
            }
            Piece(k, r.nextFloat(), f(0f, 1.25f), f(0.04f, 0.09f), f(0.02f, 0.06f), f(0.5f, 1.3f), f(0f, 6.28f),
                sign() * f(0.2f, 0.7f), f(0.8f, 2.2f), if (k == K.PETAL) f(6f, 10f) else f(9f, 17f), f(0.5f, 0.8f), a, b, c,
                turn = if (k == K.FLOWER) 0.35f else 0.65f, tilt = 45f)
        }
        else -> List(18) { i ->
            val k = listOf(K.UMBRELLA, K.SUN, K.BALL, K.SHADES, K.PALM, K.STAR, K.ICE, K.UMBRELLA, K.PALM)[i % 9]
            val (a, b, c) = when (k) {
                K.UMBRELLA -> listOf(Triple(Color(0xFFE53935), Color.White, Color(0xFF8D6E63)), Triple(Color(0xFF1E88E5), Color(0xFFFFF59D), Color(0xFF8D6E63)),
                    Triple(Color(0xFF43A047), Color.White, Color(0xFF8D6E63)), Triple(Color(0xFFFF7043), Color(0xFFFFEE58), Color(0xFF8D6E63))).any1()
                K.SUN -> Triple(Color(0xFFFFD54F), Color(0xFFFFA000), Color(0xFFFFA000))
                K.BALL -> Triple(Color(0xFFE53935), Color(0xFF1E88E5), Color(0xFFFDD835))
                K.SHADES -> Triple(Color(0xFF212121), listOf(Color(0xFFE91E63), Color(0xFF00ACC1), Color(0xFFFFB300)).any1(), Color(0xFF424242))
                K.PALM -> Triple(Color(0xFF43A047), Color(0xFF2E7D32), Color(0xFF66BB6A))
                K.STAR -> Triple(listOf(Color(0xFFFF8A65), Color(0xFFFFB74D), Color(0xFFF06292)).any1(), Color(0xFFBF360C), Color(0xFFBF360C))
                else -> Triple(listOf(Color(0xFFF48FB1), Color(0xFFFFF59D), Color(0xFFA5D6A7), Color(0xFF81D4FA)).any1(), Color(0xFFD7A86E), Color(0xFFB07A3E))
            }
            Piece(k, r.nextFloat(), f(0f, 1.25f), f(0.035f, 0.07f), f(0.02f, 0.05f), f(0.35f, 0.9f), f(0f, 6.28f),
                sign() * f(0.05f, 0.3f), f(0.5f, 1.2f), f(13f, 22f), f(0.55f, 0.82f), a, b, c,
                turn = if (k == K.PALM) 0.5f else 0.12f, tilt = if (k == K.UMBRELLA) 28f else 35f)
        }
    }
}

// ---- shapes, drawn about (0,0) and roughly one unit from the centre to the edge

private val LEAF_PATH: Path by lazy {
    Path().apply { moveTo(0f, -1f); cubicTo(0.95f, -0.55f, 0.85f, 0.55f, 0f, 1f); cubicTo(-0.85f, 0.55f, -0.95f, -0.55f, 0f, -1f); close() }
}
private val WILLOW_PATH: Path by lazy {
    Path().apply { moveTo(0f, -1.15f); cubicTo(0.42f, -0.5f, 0.38f, 0.6f, 0f, 1f); cubicTo(-0.38f, 0.6f, -0.42f, -0.5f, 0f, -1.15f); close() }
}
private val BIRCH_PATH: Path by lazy {
    Path().apply { moveTo(0f, -0.95f); cubicTo(1.05f, -0.85f, 0.95f, 0.55f, 0f, 0.8f); cubicTo(-0.95f, 0.55f, -1.05f, -0.85f, 0f, -0.95f); close() }
}
private fun mirrored(right: List<Pair<Float, Float>>): Path = Path().apply {
    moveTo(right[0].first, right[0].second)
    for (p in right.drop(1)) lineTo(p.first, p.second)
    for (p in right.reversed().drop(1)) lineTo(-p.first, p.second)
    close()
}
private val MAPLE_PATH: Path by lazy {
    mirrored(listOf(0f to -1f, 0.14f to -0.62f, 0.4f to -0.78f, 0.33f to -0.42f, 0.82f to -0.52f, 0.66f to -0.24f, 0.95f to -0.08f,
        0.5f to 0.1f, 0.56f to 0.38f, 0.14f to 0.3f, 0.06f to 0.52f, 0f to 0.48f))
}
private val OAK_PATH: Path by lazy {
    // rounded lobes: each curve bulges out to a lobe and comes back in to a notch; the left side mirrors the right
    val notch = listOf(0.2f to -0.6f, 0.26f to -0.2f, 0.26f to 0.2f, 0.18f to 0.55f, 0.05f to 0.82f)
    val lobe = listOf(0.62f to -0.92f, 0.82f to -0.45f, 0.86f to 0f, 0.72f to 0.4f, 0.42f to 0.76f)
    Path().apply {
        moveTo(0f, -1f)
        for (i in notch.indices) quadraticBezierTo(lobe[i].first, lobe[i].second, notch[i].first, notch[i].second)
        lineTo(-notch.last().first, notch.last().second)
        for (i in notch.indices.reversed()) {
            val to = if (i == 0) 0f to -1f else -notch[i - 1].first to notch[i - 1].second
            quadraticBezierTo(-lobe[i].first, lobe[i].second, to.first, to.second)
        }
        close()
    }
}
private val PETAL_PATH: Path by lazy {
    Path().apply { moveTo(0f, 1f); cubicTo(0.85f, 0.4f, 0.65f, -0.9f, 0.14f, -0.88f); lineTo(0f, -0.62f); lineTo(-0.14f, -0.88f)
        cubicTo(-0.65f, -0.9f, -0.85f, 0.4f, 0f, 1f); close() }
}
private val CANOPY_PATH: Path by lazy {
    Path().apply {
        moveTo(-1f, 0f); cubicTo(-1f, -0.95f, 1f, -0.95f, 1f, 0f)
        for (i in 0 until 4) { val x0 = 1f - i * 0.5f; quadraticBezierTo(x0 - 0.25f, -0.2f, x0 - 0.5f, 0f) }
        close()
    }
}
private val STAR_PATH: Path by lazy {
    Path().apply {
        for (i in 0 until 10) {
            val a = -PI / 2 + i * PI / 5; val rr = if (i % 2 == 0) 1f else 0.45f
            val x = (cos(a) * rr).toFloat(); val y = (sin(a) * rr).toFloat()
            if (i == 0) moveTo(x, y) else lineTo(x, y)
        }
        close()
    }
}
private val CONE_PATH: Path by lazy { Path().apply { moveTo(-0.42f, -0.05f); lineTo(0.42f, -0.05f); lineTo(0f, 1f); close() } }
private val HEX_PATH: Path by lazy {
    Path().apply { for (i in 0 until 6) { val a = i * PI / 3; val x = (cos(a) * 0.42f).toFloat(); val y = (sin(a) * 0.42f).toFloat(); if (i == 0) moveTo(x, y) else lineTo(x, y) }; close() }
}

private fun DrawScope.piece(p: Piece, al: Float, thin: Stroke, line: Stroke) {
    when (p.k) {
        K.LEAF, K.WILLOW, K.BIRCH -> {
            drawPath(when (p.k) { K.WILLOW -> WILLOW_PATH; K.BIRCH -> BIRCH_PATH; else -> LEAF_PATH }, p.a, alpha = al)
            drawLine(p.b, Offset(0f, -0.82f), Offset(0f, 1.3f), 0.07f, StrokeCap.Round, alpha = al)
        }
        K.MAPLE -> {
            drawPath(MAPLE_PATH, p.a, alpha = al)
            for (end in listOf(Offset(0f, -0.8f), Offset(0.65f, -0.38f), Offset(-0.65f, -0.38f), Offset(0.42f, 0.2f), Offset(-0.42f, 0.2f)))
                drawLine(p.b, Offset(0f, 0.42f), end, 0.06f, StrokeCap.Round, alpha = al)
            drawLine(p.b, Offset(0f, 0.42f), Offset(0.03f, 1.05f), 0.08f, StrokeCap.Round, alpha = al)
        }
        K.OAK -> {
            drawPath(OAK_PATH, p.a, alpha = al)
            drawLine(p.b, Offset(0f, -0.85f), Offset(0f, 1.15f), 0.07f, StrokeCap.Round, alpha = al)
        }
        K.DOT -> {
            drawCircle(p.a, 1.6f, Offset.Zero, alpha = al * 0.25f)
            drawCircle(p.a, 1f, Offset.Zero, alpha = al)
        }
        K.FLAKE, K.CRYSTAL -> {
            if (p.k == K.CRYSTAL) drawPath(HEX_PATH, p.a, alpha = al * 0.55f)
            for (i in 0 until 6) rotate(i * 60f, Offset.Zero) {
                drawLine(p.a, Offset.Zero, Offset(0f, -1f), 0.11f, StrokeCap.Round, alpha = al)
                if (p.k == K.FLAKE) {
                    drawLine(p.a, Offset(0f, -0.45f), Offset(0.26f, -0.68f), 0.09f, StrokeCap.Round, alpha = al)
                    drawLine(p.a, Offset(0f, -0.45f), Offset(-0.26f, -0.68f), 0.09f, StrokeCap.Round, alpha = al)
                    drawLine(p.a, Offset(0f, -0.72f), Offset(0.16f, -0.88f), 0.08f, StrokeCap.Round, alpha = al)
                    drawLine(p.a, Offset(0f, -0.72f), Offset(-0.16f, -0.88f), 0.08f, StrokeCap.Round, alpha = al)
                } else drawCircle(p.a, 0.13f, Offset(0f, -1f), alpha = al)
            }
        }
        K.FLOWER -> {
            for (i in 0 until 5) rotate(i * 72f, Offset.Zero) { drawOval(p.a, Offset(-0.3f, -1f), Size(0.6f, 0.82f), alpha = al) }
            drawCircle(p.b, 0.3f, Offset.Zero, alpha = al)
            drawCircle(p.c, 0.3f, Offset.Zero, alpha = al, style = thin)
        }
        K.PETAL -> drawPath(PETAL_PATH, p.a, alpha = al)
        K.UMBRELLA -> {
            drawLine(p.c, Offset(0f, -0.55f), Offset(0f, 0.95f), 0.08f, StrokeCap.Round, alpha = al)
            clipPath(CANOPY_PATH) {
                drawRect(p.a, Offset(-1f, -1f), Size(2f, 1.1f), alpha = al)
                for (i in 0 until 3) drawRect(p.b, Offset(-0.7f + i * 0.6f, -1f), Size(0.3f, 1.1f), alpha = al)
            }
            drawCircle(p.c, 0.07f, Offset(0f, -0.72f), alpha = al)
        }
        K.SUN -> {
            for (i in 0 until 8) rotate(i * 45f, Offset.Zero) { drawLine(p.b, Offset(0f, -0.66f), Offset(0f, -1f), 0.14f, StrokeCap.Round, alpha = al) }
            drawCircle(p.a, 0.52f, Offset.Zero, alpha = al)
        }
        K.BALL -> {
            val cols = listOf(p.a, Color.White, p.b, Color.White, p.c, Color.White)
            for (i in 0 until 6) drawArc(cols[i], i * 60f, 60f, true, Offset(-1f, -1f), Size(2f, 2f), alpha = al)
            drawCircle(Color.White, 0.2f, Offset.Zero, alpha = al)
            drawCircle(Color(0x33000000), 1f, Offset.Zero, alpha = al, style = thin)
        }
        K.SHADES -> {
            drawOval(p.a, Offset(-1f, -0.3f), Size(0.85f, 0.62f), alpha = al)
            drawOval(p.a, Offset(0.15f, -0.3f), Size(0.85f, 0.62f), alpha = al)
            drawOval(p.b, Offset(-0.85f, -0.22f), Size(0.32f, 0.16f), alpha = al * 0.7f)
            drawOval(p.b, Offset(0.3f, -0.22f), Size(0.32f, 0.16f), alpha = al * 0.7f)
            drawLine(p.c, Offset(-0.15f, -0.18f), Offset(0.15f, -0.18f), 0.08f, StrokeCap.Round, alpha = al)
            drawLine(p.c, Offset(-1f, -0.2f), Offset(-1.15f, -0.35f), 0.07f, StrokeCap.Round, alpha = al)
            drawLine(p.c, Offset(1f, -0.2f), Offset(1.15f, -0.35f), 0.07f, StrokeCap.Round, alpha = al)
        }
        K.PALM -> {
            drawLine(p.b, Offset(0f, -1f), Offset(0f, 1.05f), 0.08f, StrokeCap.Round, alpha = al)
            for (i in 0 until 7) {
                val y = -0.85f + i * 0.27f; val len = 0.75f - abs(i - 2.5f) * 0.1f
                drawLine(p.a, Offset(0f, y), Offset(len, y + 0.32f), 0.17f, StrokeCap.Round, alpha = al)
                drawLine(p.a, Offset(0f, y), Offset(-len, y + 0.32f), 0.17f, StrokeCap.Round, alpha = al)
            }
        }
        K.STAR -> {
            drawPath(STAR_PATH, p.a, alpha = al)
            drawPath(STAR_PATH, p.b, alpha = al * 0.6f, style = line)
        }
        K.ICE -> {
            drawPath(CONE_PATH, p.b, alpha = al)
            drawLine(p.c, Offset(-0.25f, 0.2f), Offset(0.18f, 0.55f), 0.05f, alpha = al)
            drawLine(p.c, Offset(0.25f, 0.2f), Offset(-0.18f, 0.55f), 0.05f, alpha = al)
            drawCircle(p.a, 0.46f, Offset(0f, -0.38f), alpha = al)
            drawCircle(Color(0xFFE53935), 0.1f, Offset(0.05f, -0.86f), alpha = al)
        }
    }
}

/** Advances [LeafClock]. Call it once (from the background layer). */
@Composable
fun LeafClockDriver(moving: Boolean) {
    LaunchedEffect(moving) {
        if (!moving) return@LaunchedEffect
        var last = 0L
        while (true) {
            withFrameNanos { n ->
                if (last == 0L) last = n
                val dt = (n - last) / 1_000_000_000f
                if (dt >= 1f / 32f) { LeafClock.t += dt.coerceAtMost(0.1f); last = n }
            }
        }
    }
}

/** Draws this season's falling things. Does not receive touches, so everything under it keeps working. */
@Composable
fun FallingLeaves(modifier: Modifier = Modifier.fillMaxSize()) {
    val choice = Cfg.season.use()
    val (season, progress) = remember(choice, Calendar.getInstance().get(Calendar.DAY_OF_YEAR)) { Seasons.pick(choice) }
    val pieces = remember(season, (progress * 30).toInt()) { build(season, progress) }
    val thin = remember { Stroke(width = 0.06f) }
    val line = remember { Stroke(width = 0.08f, cap = StrokeCap.Round) }
    Canvas(modifier) {
        val t = LeafClock.t
        val w = size.width; val h = size.height
        if (w <= 0f || h <= 0f) return@Canvas
        val span = 1.25f
        for (p in pieces) {
            val q = ((t * p.fall + p.y0) % span + span) % span          // 0..1.25 of the screen height, then starts again at the top
            val y = (q - 0.12f) * h
            val x = p.x * w + sin(t * p.freq + p.phase) * p.sway * w + q * 0.06f * w
            val rot = sin(t * p.freq * 0.8f + p.phase) * p.tilt + t * p.spin * 18f * (if (p.tilt < 40f) 0.3f else 1f)
            val flip = (1f - p.turn) + p.turn * abs(cos(t * p.flip + p.phase))     // turning over as it falls
            val s = p.size * density
            withTransform({ translate(x, y); rotate(rot, Offset.Zero); scale(s * flip, s, Offset.Zero) }) { piece(p, p.alpha, thin, line) }
        }
    }
}
