package com.auraos.music.next

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/** A single source of truth for the actions available for a local or remote media item. */
enum class MediaKind { SONG, ALBUM, ARTIST, PLAYLIST, FAVORITES, SELECTION }
data class MediaTarget(
    val kind: MediaKind, val title: String, val songs: List<Song>,
    val cover: String = songs.firstOrNull { it.cover.isNotBlank() }?.cover.orEmpty(),
    val playlist: String? = null, val artist: String? = null,
    val source: List<Song> = songs, val sourceLabel: String = title,
    val allowSelect: Boolean = true, val nowPlaying: Boolean = false,
    val onRemoved: () -> Unit = {}, val onRenamed: () -> Unit = {},
    val onQueueRemove: (() -> Unit)? = null
) {
    fun latest(): List<Song> { val by = Store.songs.value.associateBy { it.id }; return songs.map { by[it.id] ?: it } }
    val deviceKind: String? get() = when (kind) {
        MediaKind.SONG -> "song"; MediaKind.ALBUM -> when (songs.size) { 1 -> "single"; 2, 3 -> "EP"; else -> "album" }; MediaKind.ARTIST -> "artist"
        MediaKind.PLAYLIST -> "playlist"; else -> null
    }
}

@Composable
private fun ActionGroup(title: String) {
    T(title.uppercase(), 12.sp, W750, C.sub, spacing = 0.8.sp,
        modifier = Modifier.padding(start = 24.dp, end = 24.dp, top = 14.dp, bottom = 2.dp))
}

/** Uses the app's existing expressive SheetHead, Act, Btn, T, accent, Motion and Dialogs. */
@Composable
fun MediaActionSheet(target: MediaTarget, extraInfo: @Composable () -> Unit = {}) {
    val ctx = LocalContext.current
    val library by Store.songs.collectAsState()
    val favs by Store.favs.collectAsState()
    val favArtists by Store.favArtists.collectAsState()
    val computer by Sphere.computer.collectAsState()
    val transferBusy by Sphere.busy.collectAsState()
    val list = remember(target.songs, library) {
        val by = library.associateBy { it.id }; target.songs.map { by[it.id] ?: it }.distinctBy { it.id }
    }
    val local = remember(list, library) {
        val by = library.associateBy { it.id }; list.mapNotNull { by[it.id] }
    }
    val allLocal = list.isNotEmpty() && list.size == local.size
    val one = list.singleOrNull().takeIf { target.kind == MediaKind.SONG }
    val ids = local.map { it.id }
    val allFav = ids.isNotEmpty() && ids.all { it in favs }
    val name = target.title
    SheetScroll {
        SheetHead(target.cover, name, if (one != null) listOf(one.artist, one.album).filter { it.isNotBlank() }.joinToString(" · ") else plural(list.size, "song"), name, round = target.kind == MediaKind.ARTIST)
        if (list.isNotEmpty()) {
            ActionGroup("Playback")
            Act(Ic.Play, "Play", onLong = { PlayOn.ask(ctx, target.deviceKind, name, list, false) }) { Ctl.play(ctx, list, 0, name, false); if (target.kind == MediaKind.SELECTION) Sel.ids.clear() }
            if (list.size > 1) Act(Ic.Shuffle, "Shuffle", onLong = { PlayOn.ask(ctx, target.deviceKind, name, list, true) }) { Ctl.shuffleAll(ctx, list, name); if (target.kind == MediaKind.SELECTION) Sel.ids.clear() }
            Act(Ic.Computer, "Play on…") { PlayOn.ask(ctx, target.deviceKind, name, list, false) }
            Act(Ic.PlayNext, "Play Next") { Ctl.playNext(ctx, list); Toasts.show("Playing next"); if (target.kind == MediaKind.SELECTION) Sel.ids.clear() }
            Act(Ic.AddQ, "Add to Queue") { Ctl.addToQueue(ctx, list); Toasts.show("Added to queue"); if (target.kind == MediaKind.SELECTION) Sel.ids.clear() }
            if (one != null) Act(Ic.Spark, "Start Radio", "Similar songs from YouTube Music") { Radio.start(ctx, one) }
            else if (target.kind == MediaKind.ARTIST) Act(Ic.Spark, "Start Radio", "Similar songs from YouTube Music") { Radio.artist(ctx, name, list) }
        }
        if (allLocal || target.kind == MediaKind.ARTIST || target.kind == MediaKind.PLAYLIST || target.kind == MediaKind.SELECTION) {
            ActionGroup("Organize")
            if (allLocal) {
                Act(if (allFav) Ic.HeartFill else Ic.Heart, if (allFav) "Remove from Favorites" else "Add to Favorites") { Store.setFav(ids, !allFav); likeToast(!allFav); if (target.kind == MediaKind.SELECTION) Sel.ids.clear() }
                Act(Ic.List, "Add to Playlist…") { Dialogs.sheet { PlaylistPicker(ids) } }
                if (target.allowSelect && target.kind != MediaKind.SELECTION) Act(Ic.Select, "Select Songs") {
                    Sel.begin(target.source, target.sourceLabel, target.playlist, ids); NpState.open.value = false
                }
                if (target.kind == MediaKind.SELECTION) Act(Ic.Select, "Select All in ${Sel.label}") { Sel.selectAll() }
            }
            if (target.kind == MediaKind.ARTIST) {
                val pinned = name.lowercase() in favArtists
                Act(if (pinned) Ic.HeartFill else Ic.Heart, if (pinned) "Unpin Artist" else "Pin Artist") { Store.toggleFavArtist(name); likeToast(!pinned, "favorite artists") }
                Act(Ic.Globe, "Get More from YouTube Music") { Yt.findArtist(name, Store.artistInfo(name)?.optString("channel").orEmpty()); NpState.open.value = false; Nav.open(Page.Search); Yt.mode.value = true }
            }
            if (target.kind == MediaKind.PLAYLIST && target.playlist != null) {
                Act(Ic.Edit, "Rename Playlist…") { Dialogs.show { Prompt("Rename Playlist", name, "Rename") { n -> Store.renamePlaylist(name, n); target.onRenamed() } } }
            }
            if (one != null && allLocal) {
                Act(Ic.Disc, "Go to Album") { NpState.open.value = false; Nav.open(Page.AlbumP(one.albumKey)) }
                Act(Ic.Person, "Go to Artist") { NpState.open.value = false; Nav.open(Page.ArtistP(primaryArtist(one.artist).ifBlank { one.albumArtist })) }
            } else if (target.kind == MediaKind.ALBUM && target.artist != null) {
                Act(Ic.Person, "Go to Artist") { Nav.open(Page.ArtistP(target.artist)) }
            }
        }
        if (allLocal) {
            ActionGroup("Information & artwork")
            if (one != null) {
                Act(Ic.Edit, "Edit Metadata…") { Dialogs.show { EditInfo(one) } }
                Act(Ic.Info, "Song Info") { Dialogs.show { SongInfo(one) } }
                Act(Ic.Search, "Look Up Song Info…") { Dialogs.sheet { LookupSong(one) } }
                Act(Ic.Lyrics, "Find Lyrics…") { Dialogs.sheet { LyricsSearch(one) } }
                Act(Ic.Folder, "Import Lyrics…") { Dialogs.sheet { CohesiveLyricsImport(one) } }
            } else Act(Ic.Edit, "Edit Metadata…", "Change shared fields for these songs") { Dialogs.show { BulkMetadataSheet(local) } }
            // Launch the picker from a sheet that stays composed; Act closes its sheet before calling a handler.
            Act(Ic.Image, "Choose Artwork from Phone…") { Dialogs.sheet { ArtworkPickerSheet(ids) } }
            extraInfo()
            ActionGroup("Export & share")
            Act(Ic.Download, "Export & Share…", "Audio, Music Packs, lyrics and metadata") { Dialogs.sheet { CohesiveExportSheet(target.copy(songs = local)) } }
            if (computer != null && transferBusy.isBlank()) Act(Ic.Computer, "Send to ${computer?.name}…") {
                Dialogs.show { Confirm("Send ${plural(local.size, "song")}?", "Copy music to your paired computer.", "Send") { Sphere.sendSongs(local) } }
            }
            if (target.nowPlaying && one != null) Act(Ic.Info, "Export Timing Report…") {
                val pos = com.auraos.music.NativePlayer.livePos() + if (Prefs.trimSilence.value) (one.trimStart * 1000).toLong() else 0L
                TimingReport.start(ctx, one, pos)
            }
        } else if (list.isNotEmpty()) {
            ActionGroup("Export & share")
            T("Download remote songs to this phone before editing or exporting them.", 13.sp, color = C.sub, lines = 3, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
        }
        if ((allLocal && target.kind != MediaKind.PLAYLIST) || target.playlist != null || target.onQueueRemove != null || (allLocal && target.kind == MediaKind.PLAYLIST)) {
            ActionGroup("Remove")
            if (target.onQueueRemove != null) Act(Ic.Close, "Remove from Queue") { target.onQueueRemove.invoke() }
            if (target.playlist != null && (target.kind == MediaKind.SONG || target.kind == MediaKind.SELECTION) && ids.isNotEmpty()) {
                Act(Ic.Close, "Remove from This Playlist") {
                    val p = target.playlist
                    Dialogs.show { Confirm("Remove ${plural(ids.size, "song")}?", "The songs stay in your library.", "Remove") { Store.setPlaylist(p, (Store.playlists.value[p] ?: emptyList()).filterNot { it in ids }); Sel.ids.clear() } }
                }
            }
            if (target.kind == MediaKind.PLAYLIST && target.playlist != null) {
                Act(Ic.Trash, "Delete Playlist", danger = true) { Dialogs.show { Confirm("Delete “$name”?", "The songs stay in your library.", "Delete") { Store.deletePlaylist(target.playlist); target.onRemoved() } } }
            }
            if (allLocal && target.kind == MediaKind.FAVORITES) {
                Act(Ic.Heart, "Remove All from Favorites") { Dialogs.show { Confirm("Clear Favorites?", "The songs stay in your library.", "Clear") { Store.setFav(ids, false) } } }
            }
            if (allLocal) Act(Ic.Trash, "Remove from Library…", danger = true) {
                Dialogs.show { Confirm("Remove ${plural(ids.size, "song")}?", "Audio files are deleted from this phone and removed from every playlist. This can't be undone.", "Remove") { Store.remove(ids); Sel.ids.clear(); if (target.kind != MediaKind.PLAYLIST) target.onRemoved() } }
            }
        }
    }
}

@Composable
private fun ArtworkPickerSheet(ids: List<String>) {
    val ctx = LocalContext.current.applicationContext
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            Dialogs.close()
            CohesiveJobs.scope.launch {
                try {
                    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                        val data = ctx.contentResolver.openInputStream(uri)?.use { input ->
                            val out = java.io.ByteArrayOutputStream(); val buf = ByteArray(8192)
                            while (true) { val n = input.read(buf); if (n < 0) break; require(out.size() + n <= 25 * 1024 * 1024) { "Artwork is too large" }; out.write(buf, 0, n) }; out.toByteArray()
                        } ?: error("Couldn't read artwork")
                        require(data.isNotEmpty()) { "Empty artwork" }; Store.setCover(ids, data)
                    }
                    Accents.forget(); Toasts.show("Artwork updated")
                } catch (e: Exception) { Toasts.show("Couldn't change artwork: ${e.message}") }
            }
        }
    }
    SheetScroll {
        T("Choose Artwork", 22.sp, W700, modifier = Modifier.padding(horizontal = 24.dp))
        T("Changes artwork for ${plural(ids.size, "song")}. Songs in the same album may share their cover.", 13.sp, color = C.sub, lines = 3, modifier = Modifier.padding(24.dp))
        Btn("Choose from Phone", Ic.Folder, modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp)) { picker.launch("image/*") }
    }
}

@Composable
private fun BulkMetadataSheet(list: List<Song>) {
    val keys = listOf("artist" to "Artist", "album" to "Album", "albumartist" to "Album artist", "year" to "Year", "genre" to "Genre")
    val vals = remember { mutableStateMapOf<String, String>() }
    DTitle("Edit ${plural(list.size, "song")}")
    DText("Only filled fields are changed. Titles, track numbers and other fields stay intact.")
    Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        keys.forEach { (key, title) -> T(title, 13.sp, color = C.sub); Field(vals[key].orEmpty(), { vals[key] = it }, hint = "Keep unchanged") }
    }
    DButtons("Cancel" to { Dialogs.close() }, "Save" to {
        val fields: Map<String, Any> = vals.filterValues { it.isNotBlank() }.mapValues { it.value.trim() }
        Dialogs.close()
        if (fields.isNotEmpty()) CohesiveJobs.scope.launch {
            var done = 0; var failed = 0
            for (s in list) try { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Store.edit(s.id, fields) }; done++ } catch (_: Exception) { failed++ }
            Toasts.show("Updated $done songs" + if (failed > 0) " · $failed failed" else "")
        }
    })
}

@Composable
private fun CohesiveLyricsImport(song: Song) {
    val pick = rememberLrcPicker(song)
    SheetScroll {
        SheetHead(song.cover, "Import Lyrics", song.title)
        T("Choose a timed LRC or plain text lyric file for this song.", 13.sp, color = C.sub, lines = 3, modifier = Modifier.padding(24.dp))
        Btn("Choose Lyrics File", Ic.Folder, modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp)) { pick() }
    }
}
