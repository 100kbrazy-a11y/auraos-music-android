package com.auraos.music.next

import android.content.Context
import android.os.LocaleList
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/**
 * Languages. The app's text is written in English; [tr] swaps it for the chosen language right where it is drawn (see T in Ui.kt).
 *  - First run: the language the phone is set to, when we have it, otherwise English. Settings › Appearance › Language picks another.
 *  - The words live in assets/strings.tsv (the same file the WebView app uses): one row per English sentence, one column per language.
 *    A missing cell just shows the English. To add a language: add a column there and a line in [LANGS].
 *  - Sentences with changing parts use {0}, {1}… (or {n} for a number) in the English row, e.g. "Created “{0}” with {1}".
 *    Counts like "3 songs" are rows such as "{n} songs" whose cell lists the forms separated by ¦ (one ¦ few ¦ many ¦ other).
 */
object Lang {
    class L(val code: String, val name: String)
    /** each language written in itself */
    val LANGS = listOf(
        L("en", "English"), L("es", "Español"), L("fr", "Français"), L("de", "Deutsch"), L("pt", "Português"), L("it", "Italiano"),
        L("ru", "Русский"), L("tr", "Türkçe"), L("ja", "日本語"), L("ko", "한국어"), L("zh", "中文（简体）"),
    )

    private class Tpl(val re: Regex, val order: List<String>, val to: List<String>)
    private val exact = HashMap<String, HashMap<String, List<String>>>()
    private val tpl = HashMap<String, MutableList<Tpl>>()
    private val cache = HashMap<String, String>()
    private var loaded = false
    private val hole = Regex("""\{(\d|n)\}""")
    private val digits = Regex("""\d[\d,.]*""")

    /** the language in use (a Compose state: text drawn with T() redraws when it changes) */
    var code by mutableStateOf("en")
        private set
    val name: String get() = LANGS.firstOrNull { it.code == code }?.name ?: "English"

    fun load(ctx: Context) {
        if (loaded) return
        loaded = true
        try { parse(ctx.assets.open("strings.tsv").bufferedReader().use { it.readText() }) } catch (_: Exception) {}
    }

    private fun parse(text: String) {
        val lines = text.split("\n").filter { it.isNotBlank() && !it.startsWith("#") }
        if (lines.isEmpty()) return
        val cols = lines[0].split("\t").map { it.trim() }
        for (c in cols.drop(1)) { exact[c] = HashMap(); tpl[c] = ArrayList() }
        fun unesc(s: String) = s.replace("\\n", "\n")
        for (line in lines.drop(1)) {
            val cells = line.split("\t")
            val en = unesc(cells[0])
            val holes = hole.containsMatchIn(en)
            for (i in 1 until cols.size) {
                val raw = cells.getOrNull(i)?.trim().orEmpty()
                if (raw.isEmpty()) continue
                val forms = raw.split("¦").map { unesc(it.trim()) }
                val c = cols[i]
                if (!holes) { exact[c]!![en] = forms; continue }
                // a sentence with holes: build a matcher, e.g. "{0} of {1}" -> ^(.+?) of (.+?)$
                val order = ArrayList<String>(); val sb = StringBuilder("^"); var at = 0
                for (m in hole.findAll(en)) {
                    sb.append(Regex.escape(en.substring(at, m.range.first)))
                    val k = m.groupValues[1]; order.add(k)
                    sb.append(if (k == "n") """(\d[\d,.]*)""" else "(.+?)")
                    at = m.range.last + 1
                }
                sb.append(Regex.escape(en.substring(at))).append("$")
                tpl[c]!!.add(Tpl(Regex(sb.toString(), RegexOption.DOT_MATCHES_ALL), order, forms))
            }
        }
        for (l in tpl.values) l.sortByDescending { it.re.pattern.length }
    }

    /** the phone's language if we have it, else English */
    fun phone(): String {
        val have = LANGS.map { it.code }.toSet()
        val ll = LocaleList.getDefault()
        for (i in 0 until ll.size()) { val l = ll.get(i).language.lowercase(); if (l in have) return l }
        return "en"
    }

    /** use a language: its code, or "" for the phone's */
    fun set(saved: String) {
        val next = if (LANGS.any { it.code == saved }) saved else phone()
        if (next != code) { cache.clear(); code = next }
    }

    private fun pick(forms: List<String>, n: Int, c: String): String {
        if (forms.size == 1) return forms[0]
        if (forms.size == 2) return if (n == 1) forms[0] else forms[1]
        val i = if (c == "ru") { val a = n % 10; val b = n % 100; if (a == 1 && b != 11) 0 else if (a in 2..4 && b !in 12..14) 1 else 2 } else if (n == 1) 0 else 3
        return forms[minOf(i, forms.size - 1)]
    }

    /** translate one piece of text; English (or anything we don't have) comes back as it was */
    fun tr(s: String): String {
        val c = code                       // (reading the state makes whoever calls this redraw on a language change)
        if (c == "en" || s.isEmpty()) return s
        cache[s]?.let { return it }
        val out = translate(s, c)
        if (cache.size > 6000) cache.clear()
        cache[s] = out
        return out
    }

    private fun translate(s: String, c: String): String {
        val trimmed = s.trim()
        if (trimmed.isEmpty()) return s
        val lead = s.substring(0, s.indexOf(trimmed[0])); val tail = s.substring(s.lastIndexOf(trimmed.last()) + 1)
        exact[c]?.get(trimmed)?.let { return lead + pick(it, 1, c) + tail }
        for (m in tpl[c].orEmpty()) {
            val r = m.re.matchEntire(trimmed) ?: continue
            val vals = HashMap<String, String>()
            m.order.forEachIndexed { i, k -> val v = r.groupValues[i + 1]; vals[k] = if (digits.matches(v)) v else translate(v, c) }
            val n = (vals["n"] ?: vals["0"])?.filter { it.isDigit() }?.toIntOrNull() ?: 1
            return lead + hole.replace(pick(m.to, n, c)) { vals[it.groupValues[1]] ?: "" } + tail
        }
        if (trimmed.contains(" · ")) {       // "3 songs · 2 albums": each part on its own
            val parts = trimmed.split(" · "); val done = parts.map { translate(it, c) }
            if (done != parts) return lead + done.joinToString(" · ") + tail
        }
        return s
    }
}
