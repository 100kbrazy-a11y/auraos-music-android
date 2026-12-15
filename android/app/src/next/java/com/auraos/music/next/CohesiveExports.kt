package com.auraos.music.next

import android.content.Context
import android.net.Uri
import android.os.Build
import android.provider.DocumentsContract
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.Alignment
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** An application-process scope, not the transient composition of the menu which launched a job. */
object CohesiveJobs { val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main) }

enum class ExportKind { AUDIO, PACK, DETAILS }
enum class ExportDestination { SHARE, MUSIC, FOLDER }
data class ExportRequest(val title: String, val songs: List<Song>, val playlist: String?,
    val kind: ExportKind, val destination: ExportDestination, val format: ExFmt = ExFmt.Original,
    val kbps: Int = 192, val folder: Uri? = null)

data class ExportJobState(val title: String, val total: Int, val finished: Int = 0, val ok: Int = 0,
    val fraction: Float = 0f, val running: Boolean = true, val stopping: Boolean = false,
    val cancelled: Boolean = false, val errors: List<String> = emptyList(), val output: File? = null,
    val mime: String = "application/zip", val message: String = "Preparing…")

/** One active job; unique cache directories prevent exports from deleting each other's files. */
object ExportJobs {
    val state = MutableStateFlow<ExportJobState?>(null)
    @Volatile private var stop = false
    fun cancel() { if (state.value?.running == true) { stop = true; state.value = state.value?.copy(stopping = true, message = "Stopping after the current file…") } }
    fun dismiss() { if (state.value?.running != true) state.value = null }
    private fun change(f: (ExportJobState) -> ExportJobState) { state.update { it?.let(f) } }
    private fun name(s: Song) = "${safeName(s.artist.ifBlank { "Unknown Artist" })} - ${safeName(s.title)}"
    private fun mime(s: Song, f: ExFmt): String = if (f != ExFmt.Original) f.mime else when (s.ext) {
        "mp3" -> "audio/mpeg"; "m4a", "mp4" -> "audio/mp4"; "wav" -> "audio/wav"; "flac" -> "audio/flac";
        "opus", "ogg" -> "audio/ogg"; "webm" -> "audio/webm"; else -> s.j.optString("type").takeIf { it.startsWith("audio/") } ?: "application/octet-stream"
    }
    fun start(ctx: Context, request: ExportRequest) {
        if (state.value?.running == true) { Toasts.show("An export is already running"); return }
        val app = ctx.applicationContext
        val songs = request.songs.distinctBy { it.id }
        if (songs.isEmpty()) { Toasts.show("No songs to export"); return }
        stop = false
        state.value = ExportJobState(request.title, songs.size)
        CohesiveJobs.scope.launch {
            val dir = File(app.cacheDir, "cohesive-exports/${UUID.randomUUID()}")
            val files = ArrayList<Pair<File, String>>()
            val errors = ArrayList<String>()
            var done = 0; var ok = 0; var output: File? = null; var outMime = "application/zip"
            try {
                withContext(Dispatchers.IO) {
                    check(dir.mkdirs()) { "Couldn't create export folder" }
                    // Old exports are kept for at least a week so share targets can read them later.
                    dir.parentFile?.listFiles()?.filter { it != dir && System.currentTimeMillis() - it.lastModified() > 7L * 86400000 }?.forEach { it.deleteRecursively() }
                }
                if (request.kind == ExportKind.PACK) {
                    val available = withContext(Dispatchers.IO) { songs.filter { File(app.filesDir, it.path).isFile && !it.file.startsWith("http") } }
                    val availableIds = available.map { it.id }.toHashSet()
                    songs.filterNot { it.id in availableIds }.forEach { errors.add("${it.title}: local audio missing") }
                    if (!stop && available.isNotEmpty()) {
                        val f = Packs.build(request.title, available, request.playlist, dir, { stop }) { n -> change { it.copy(finished = n, ok = n, message = "Packing music…") } }
                        run {
                            // The Music Pack manifest is the authority for how many were actually packed.
                            ok = withContext(Dispatchers.IO) { java.util.zip.ZipFile(f).use { z -> JSONObject(z.getInputStream(z.getEntry("musicpack.json")).bufferedReader().use { it.readText() }).getJSONArray("songs").length() } }
                            if (!stop && ok < available.size) errors.add("${available.size - ok} audio files could not be included")
                            if (request.destination == ExportDestination.FOLDER) withContext(Dispatchers.IO) { saveFolder(app, request.folder ?: error("No folder selected"), f, "application/zip") }
                            else { output = f; outMime = "application/zip" }
                        }
                    }
                    done = if (stop) ok else songs.size
                } else if (request.kind == ExportKind.DETAILS) {
                    val f = File(dir, "${safeName(request.title)}-lyrics-and-metadata.zip")
                    val details = withContext(Dispatchers.IO) { writeDetails(f, songs) { d -> change { it.copy(finished = d, message = "Collecting lyrics and metadata…") } } }
                    done = details; ok = details
                    if (details > 0) {
                        if (request.destination == ExportDestination.FOLDER) withContext(Dispatchers.IO) { saveFolder(app, request.folder ?: error("No folder selected"), f, "application/zip") }
                        else { output = f; outMime = "application/zip" }
                    }
                } else {
                    val used = HashSet<String>()
                    for ((i, song) in songs.withIndex()) {
                        if (stop) break
                        change { it.copy(finished = done, ok = ok, fraction = 0f, message = song.title) }
                        try {
                            val s = Store.song(song.id) ?: song
                            check(!s.file.startsWith("http")) { "Download the song to this phone first" }
                            val trackDir = File(dir, "track-$i").apply { mkdirs() }
                            val f = Exporter.make(s, request.format, request.kbps, trackDir) { p -> change { it.copy(fraction = p.coerceIn(0f, 1f)) } }
                            val m = mime(s, request.format)
                            val unique = uniqueName(f.name, used)
                            val named = if (unique == f.name) f else File(f.parentFile!!, unique).also { check(f.renameTo(it)) { "Couldn't name export" } }
                            when (request.destination) {
                                ExportDestination.MUSIC -> check(Exporter.saveToMusic(app, named, m, s)) { "Saving to Music requires Android 10" }
                                ExportDestination.FOLDER -> withContext(Dispatchers.IO) { saveFolder(app, request.folder ?: error("No folder selected"), named, m) }
                                ExportDestination.SHARE -> files.add(named to m)
                            }
                            ok++
                            if (request.destination != ExportDestination.SHARE) trackDir.deleteRecursively()
                        } catch (e: Exception) { errors.add("${song.title}: ${e.message ?: e.javaClass.simpleName}") }
                        done++; change { it.copy(finished = done, ok = ok, fraction = 0f, errors = errors.toList()) }
                    }
                    if (files.size == 1 && songs.size == 1) { output = files[0].first; outMime = files[0].second }
                    else if (files.isNotEmpty()) {
                        change { it.copy(message = "Making the audio ZIP…", fraction = 0f) }
                        output = withContext(Dispatchers.IO) {
                            val f = File(dir, "${safeName(request.title)}-audio.zip")
                            ZipOutputStream(f.outputStream().buffered()).use { z ->
                                for ((file, _) in files) { z.putNextEntry(ZipEntry(file.name)); file.inputStream().use { it.copyTo(z) }; z.closeEntry() }
                            }; f
                        }
                        outMime = "application/zip"
                        files.forEach { it.first.parentFile?.deleteRecursively() }
                    }
                }
            } catch (e: Exception) { errors.add(e.message ?: e.javaClass.simpleName); output = null; if (request.kind != ExportKind.AUDIO) ok = 0 }
            finally {
                val cancelled = stop
                change { it.copy(finished = done, ok = ok, running = false, stopping = false, cancelled = cancelled,
                    errors = errors.toList(), output = output, mime = outMime, fraction = 0f,
                    message = if (cancelled) "Stopped" else if (errors.isEmpty() && ok > 0) "Export complete" else if (ok > 0) "Export finished with issues" else "Export failed") }
                Toasts.show(if (cancelled) "Export stopped · $ok of ${songs.size}" else "Export: $ok of ${songs.size} ready" + if (errors.isNotEmpty()) " · ${errors.size} issues" else "")
            }
        }
    }
    private fun uniqueName(name: String, used: MutableSet<String>): String {
        var n = name; var i = 2
        while (!used.add(n.lowercase(java.util.Locale.ROOT))) { n = "${name.substringBeforeLast('.')} ($i).${name.substringAfterLast('.', "audio")}"; i++ }
        return n
    }
    private fun saveFolder(ctx: Context, tree: Uri, f: File, mime: String) {
        val root = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
        val r = ctx.contentResolver
        val u = DocumentsContract.createDocument(r, root, mime, f.name) ?: error("Couldn't create ${f.name}")
        try { (r.openOutputStream(u) ?: error("Couldn't open destination")).use { o -> f.inputStream().use { it.copyTo(o) } } }
        catch (e: Exception) { runCatching { DocumentsContract.deleteDocument(r, u) }; throw e }
    }
    private fun writeDetails(out: File, songs: List<Song>, progress: (Int) -> Unit): Int {
        var n = 0; val records = JSONArray(); val used = HashSet<String>()
        ZipOutputStream(out.outputStream().buffered()).use { z ->
            fun add(path: String, text: String) { z.putNextEntry(ZipEntry(path)); z.write(text.toByteArray(Charsets.UTF_8)); z.closeEntry() }
            for ((index, s) in songs.withIndex()) {
                if (stop) break
                val base = "${index + 1} - " + uniqueName(name(s) + ".lrc", used).removeSuffix(".lrc")
                val rec = Store.meta.optJSONObject("lyrics")?.optJSONObject(s.id)
                val synced = rec?.optString("synced").orEmpty().let { if (it == "null") "" else it }
                val original = rec?.optString("syncedSrc").orEmpty().let { if (it == "null") "" else it }
                val plain = rec?.optString("plain").orEmpty().let { if (it == "null") "" else it }
                if (synced.isNotBlank()) add("Lyrics/$base.lrc", synced)
                if (original.isNotBlank() && original != synced) add("Lyrics/$base-original.lrc", original)
                if (plain.isNotBlank()) add("Lyrics/$base.txt", plain)
                val o = JSONObject()
                for ((k, v) in Exporter.packTags(s)) o.put(k, v)
                o.put("durationMs", s.durMs).put("format", s.ext).put("hasLyrics", synced.isNotBlank() || plain.isNotBlank())
                records.put(o); progress(++n)
            }
            add("metadata.json", records.toString(2))
            add("README.txt", "Strata Music: exported cached lyrics and metadata. Missing lyrics are not downloaded during export. Enhanced LRC timing is preserved when present.\n")
        }; return n
    }
}

@Composable
fun CohesiveExportSheet(target: MediaTarget) {
    val ctx = LocalContext.current
    val current by ExportJobs.state.collectAsState()
    var kind by remember { mutableStateOf(ExportKind.AUDIO) }
    var format by remember { mutableStateOf(ExFmt.Original) }
    var qi by remember { mutableStateOf(1) }
    val songs = remember(target) { target.latest().distinctBy { it.id } }
    fun begin(dest: ExportDestination, uri: Uri? = null) {
        ExportJobs.start(ctx, ExportRequest(target.title, songs, target.playlist.takeIf { target.kind == MediaKind.PLAYLIST }, kind, dest, format, Exporter.kbpsChoices[qi], uri))
        Dialogs.sheet { ExportStatusSheet() }
    }
    val folder = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri -> if (uri != null) begin(ExportDestination.FOLDER, uri) }
    SheetScroll {
        SheetHead(target.cover, "Export & Share", "${target.title} · ${plural(songs.size, "song")}")
        if (current != null) Act(Ic.Info, if (current?.running == true) "View Current Export" else "View Last Export") { Dialogs.sheet { ExportStatusSheet() } }
        SChoice("Export", listOf("Audio files", "Music Pack", "Lyrics & metadata"), kind.ordinal) { kind = ExportKind.values()[it] }
        if (kind == ExportKind.AUDIO) {
            SChoice("Format", ExFmt.values().map { it.label }, format.ordinal) { format = ExFmt.values()[it] }
            if (format.lossy) SChoice("Quality", Exporter.kbpsChoices.map { "$it kbps" }, qi) { qi = it }
            val note = when (format) {
                ExFmt.Original -> "Original audio without conversion. Existing tags are kept as-is."
                ExFmt.Opus -> "Copies existing Opus or remuxes compatible WebM without quality loss. Other files require an Opus encoder (Android 10+)."
                ExFmt.M4a -> "Copies existing M4A/MP4 or converts to AAC."
                ExFmt.Flac -> "Lossless encoding; does not restore quality already lost."
                ExFmt.Wav -> "Uncompressed audio; larger files."
            }
            T(note, 13.sp, color = C.sub, lines = 5, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
        } else T(if (kind == ExportKind.PACK) "The existing Strata Music Pack format: songs, artwork, tags and playlist name when applicable." else "A ZIP of cached plain/synced/enhanced lyrics and song metadata. Missing lyrics are skipped.", 13.sp, color = C.sub, lines = 4, modifier = Modifier.padding(24.dp))
        Column(Modifier.padding(horizontal = 24.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val enabled = songs.isNotEmpty() && current?.running != true
            if (kind == ExportKind.AUDIO && Build.VERSION.SDK_INT >= 29) Btn("Save to Music", Ic.Download, enabled = enabled, modifier = Modifier.fillMaxWidth()) { begin(ExportDestination.MUSIC) }
            Btn("Save to Folder…", Ic.Folder, tonal = true, enabled = enabled, modifier = Modifier.fillMaxWidth()) { folder.launch(null) }
            Btn(if (kind == ExportKind.AUDIO && songs.size == 1) "Prepare Audio to Share" else "Prepare ZIP to Share", Ic.Share, tonal = true, enabled = enabled, modifier = Modifier.fillMaxWidth()) { begin(ExportDestination.SHARE) }
        }
    }
}

@Composable
fun ExportStatusSheet() {
    val ctx = LocalContext.current
    val job by ExportJobs.state.collectAsState()
    SheetScroll {
        T("Exports", 22.sp, W700, modifier = Modifier.padding(horizontal = 24.dp, vertical = 6.dp))
        val j = job
        if (j == null) T("No export jobs yet.", 14.sp, color = C.sub, modifier = Modifier.padding(24.dp)) else {
            T(j.title, 17.sp, W700, lines = 2, modifier = Modifier.padding(horizontal = 24.dp))
            T(j.message, 14.sp, color = C.sub, lines = 3, modifier = Modifier.padding(horizontal = 24.dp, vertical = 6.dp))
            if (j.running) {
                val fraction = ((j.finished + j.fraction) / j.total.coerceAtLeast(1)).coerceIn(0f, 1f)
                androidx.compose.material3.LinearProgressIndicator(progress = fraction, modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp), color = accent, trackColor = C.surface2)
            }
            T("${j.finished} / ${j.total} processed · ${j.ok} ready", 14.sp, color = C.sub, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
            for (err in j.errors.take(12)) T(err, 12.sp, color = C.danger, lines = 3, modifier = Modifier.padding(horizontal = 24.dp, vertical = 3.dp))
            if (j.errors.size > 12) T("And ${j.errors.size - 12} more issues", 12.sp, color = C.sub, modifier = Modifier.padding(horizontal = 24.dp))
            Column(Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (j.running) Btn(if (j.stopping) "Stopping…" else "Stop After Current File", Ic.Close, tonal = true, enabled = !j.stopping, modifier = Modifier.fillMaxWidth()) { ExportJobs.cancel() }
                else {
                    j.output?.takeIf { it.isFile }?.let { f -> Btn("Share Prepared Export", Ic.Share, modifier = Modifier.fillMaxWidth()) { runCatching { Packs.share(ctx, f, j.mime) }.onFailure { Toasts.show("Couldn't share: ${it.message}") } } }
                    Btn("Dismiss", Ic.Close, tonal = true, modifier = Modifier.fillMaxWidth()) { ExportJobs.dismiss(); Dialogs.close() }
                }
            }
        }
    }
}

/** Reuse Strata's floating status treatment; the status survives closing the export menu. */
@Composable
fun ExportJobChip() {
    val job by ExportJobs.state.collectAsState()
    val j = job ?: return
    Box(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 4.dp), contentAlignment = Alignment.Center) {
        Row(Modifier.liquid("cohesive-export-status", 18.dp, C.surface2.copy(alpha = 0.48f), z = 4)
            .clip(RoundedCornerShape(18.dp)).press(0.98f) { Dialogs.sheet { ExportStatusSheet() } }.padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Icon(if (j.running) Ic.Download else Ic.Info, size = 18.dp, tint = accent)
            T(if (j.running) "Exporting · ${j.finished}/${j.total}" else "${j.message} · ${j.ok}/${j.total}", 13.sp, W650, lines = 2)
            Icon(Ic.Chevron, size = 16.dp, tint = C.sub)
        }
    }
}
