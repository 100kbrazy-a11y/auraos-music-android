package com.auraos.music.next

import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.Easing
import androidx.compose.animation.core.FiniteAnimationSpec
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween

/**
 * Strata's motion rules, shared by every animation (the desktop app uses the same numbers).
 *
 * 1. Spatial consistency: things come from where they live and go back there. Pages slide in from the right and leave to
 *    the right; sheets rise from the bottom edge and fall back to it; the player grows out of the mini player and shrinks into it.
 * 2. Restraint: repetitive actions answer instantly or nearly so (tabs, switches, chips, skipping songs, list presses);
 *    only arrivals, departures and changes of place get a full animation. "Reduce motion" (Motion Effects off) makes it all instant.
 * 3. Speed and easing: entering and leaving use ease-out (fast start, gentle stop, so it feels immediate); things already on
 *    screen that change place or size use ease-in-out (they speed up and slow down like a real object).
 * 4. Personality: Strata is playful (Material 3 Expressive), so moving things use springs with a little bounce; fades and
 *    colours use springs with no bounce, because a colour that overshoots looks like a flicker.
 */
object Motion {
    private val on get() = Prefs.motion.value

    // ease-out: entering and leaving (Material's "emphasized decelerate")
    val EaseOut: Easing = CubicBezierEasing(0.05f, 0.7f, 0.1f, 1f)
    // ease-in-out: things already on screen moving or resizing (Material's "emphasized")
    val EaseInOut: Easing = CubicBezierEasing(0.2f, 0f, 0f, 1f)

    /** arriving: ease-out, ~250–350 ms */
    fun <T> enter(ms: Int = 300): FiniteAnimationSpec<T> = if (on) tween(ms, easing = EaseOut) else snap()
    /** leaving: ease-out too, and shorter than arriving: once you've decided, it should get out of the way */
    fun <T> exit(ms: Int = 180): FiniteAnimationSpec<T> = if (on) tween(ms, easing = EaseOut) else snap()
    /** something on screen changing place or size: ease-in-out */
    fun <T> move(ms: Int = 300): FiniteAnimationSpec<T> = if (on) tween(ms, easing = EaseInOut) else snap()

    // Springs, Material 3 Expressive: spatial ones bounce a little, effects (fades, colours) don't
    /** small things answering a touch: buttons, switches, tab bubbles (damping 0.6, stiffness 800) */
    fun <T> spatialFast(): FiniteAnimationSpec<T> = if (on) spring(0.6f, 800f) else snap()
    /** panels, sheets settling, the player (damping 0.8, stiffness 380) */
    fun <T> spatial(): FiniteAnimationSpec<T> = if (on) spring(0.8f, 380f) else snap()
    /** big, slow, playful changes such as the play button's shape (damping 0.8, stiffness 200) */
    fun <T> spatialSlow(): FiniteAnimationSpec<T> = if (on) spring(0.8f, 200f) else snap()
    /** fades and colours: no bounce (damping 1, stiffness 3800 / 1600 / 800) */
    fun <T> effectsFast(): FiniteAnimationSpec<T> = if (on) spring(1f, 3800f) else snap()
    fun <T> effects(): FiniteAnimationSpec<T> = if (on) spring(1f, 1600f) else snap()
    fun <T> effectsSlow(): FiniteAnimationSpec<T> = if (on) spring(1f, 800f) else snap()

    /**
     * Artificial time: a few things finish faster than people can believe (pairing, saving to the computer, the firewall).
     * They show their "working" state at least this long, then a clear done, so it's obvious something really happened.
     */
    const val TRUST_MS = 700L
}
