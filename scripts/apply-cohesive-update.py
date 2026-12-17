#!/usr/bin/env python3
"""Apply Strata Music updates through 2.30.5 to the verified native-next snapshot.

No dependencies. Validates all inputs before writing; leaves unrelated files and old releases alone.
Run from any directory; root defaults to the repository containing this script.
"""
import argparse, hashlib, json, pathlib, sys, zipfile, tempfile, os

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = pathlib.Path('android/app/src/next/java/com/auraos/music/next')
RELEASE = pathlib.Path('android/app/src/next/assets/release.json')
VERSION = '2.29.0'
NAME = 'The Cohesive Update'
NOTES = [
    'One consistent, grouped action menu for songs, Now Playing, albums, artists, playlists, Favorites and selected songs. The same actions use the same labels, icons and existing Strata design everywhere they apply.',
    'Open playlist actions by holding a playlist or using its page menu; artist and Favorites pages now have their own full action menus. Local search results and the playback queue also expose song actions.',
    'Select All stays within the song list you started from (including a filtered list, album, artist, playlist, Favorites or search results). Remove selected songs from a playlist without deleting the audio files.',
    'Export & Share works for songs and collections: Original, Opus, M4A/AAC, FLAC and WAV; save to Music, choose a folder, or prepare audio or ZIP files for sharing.',
    'Export Music Packs and cached lyrics/metadata from the same menu. Enhanced LRC timing and original lyric timestamps are preserved when available.',
    'Exports use isolated temporary folders, keep running after their menu closes while the app process stays alive, and show progress, partial failures and a stop-after-current-file option. Reopen the status from the export indicator or Settings › Library.',
    'Edit song metadata directly, edit common fields across selected songs, change artwork and find/import lyrics without having to open the full player. Existing album artwork and information lookup actions are retained.',
    'Play on… and Send to Strata Sphere are exposed consistently for eligible items. Remote-only songs explain why local editing and exporting are unavailable.',
    'Playlist deletion, removing items from a playlist, removing favorites, and deleting audio from the library are clearly separated. Existing playback, storage, themes, glass effects, motion and library formats remain in place.'
]
# Git blob hashes returned by the native-next branch. If a source has changed, fail closed instead of overwriting other work.
HASHES = {'Ui.kt':'3d94a384ff5c86e8255ed2e5ac36fd72e878b372', 'Library.kt':'c1ffe193625926ab739ed07abb777c8cc1b44349',
          'PlayerUi.kt':'818b670339d479d897dfb97ab5d55d563f6ff66b', 'Exporter.kt':'f97da7e01cdd6ce521ba3f7e2ac73411e58bea64',
          'Packs.kt':'e57aa0acf6e4b6cfbe3312b0c367f598f641decc', 'NextActivity.kt':'54249c79f3519344c3b09d922d11fe8896713423', 'SettingsScreen.kt':'4cee85596f7228e307679eab118bd8149bc122d2'}
MARK = '// COHESIVE-2.29: integrated shared media actions and exports\n'

def blob(data): return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
def once(s,a,b):
    if s.count(a) != 1: raise ValueError(f'Expected exactly one anchor, found {s.count(a)}: {a[:150]!r}')
    return s.replace(a,b,1)
def between(s,a,b,replacement):
    if s.count(a) != 1: raise ValueError(f'Expected one start: {a!r}')
    start=s.index(a); end=s.find(b,start+len(a))
    if end<0: raise ValueError(f'Missing end marker: {b!r}')
    return s[:start]+replacement+s[end:]

def ui(s):
    s=once(s,'object Sel { val ids = mutableStateListOf<String>(); fun toggle(id: String) { if (id in ids) ids.remove(id) else ids.add(id) } }','''object Sel {
    val ids = mutableStateListOf<String>()
    var source by mutableStateOf<List<String>>(emptyList()); private set
    var label by mutableStateOf("Songs"); private set
    var playlist by mutableStateOf<String?>(null); private set
    fun begin(list: List<Song>, name: String, inPlaylist: String?, selected: List<String>) {
        source = list.map { it.id }.distinct(); label = name; playlist = inPlaylist
        ids.clear(); ids.addAll(selected.filter { it in source }.distinct())
    }
    fun toggle(id: String, list: List<Song>, name: String, inPlaylist: String?) {
        val scope = list.map { it.id }.distinct()
        if (ids.isEmpty() || source != scope || label != name || playlist != inPlaylist) begin(list, name, inPlaylist, listOf(id))
        else if (id in ids) ids.remove(id) else ids.add(id)
    }
    fun selectAll() { val existing = Store.songs.value.map { it.id }.toHashSet(); ids.clear(); ids.addAll(source.filter { it in existing }) }
}''')
    s=once(s,'Sel.toggle(s.id) }, onDoubleClick', 'Sel.toggle(s.id, list, label, playlist) }, onDoubleClick')
    s=once(s,'if (selecting) { Sel.toggle(s.id);','if (selecting) { Sel.toggle(s.id, list, label, playlist);')
    s=once(s,'SongSheet(s, playlist) } }','SongSheet(s, playlist, list, label) } }')
    s=between(s,'@Composable\nfun SongSheet(', 'object Radio {', '''@Composable
fun SongSheet(s: Song, playlist: String? = null, source: List<Song> = listOf(s), label: String = s.title) {
    MediaActionSheet(MediaTarget(MediaKind.SONG, s.title, listOf(s), playlist = playlist, source = source, sourceLabel = label))
}

''')
    s=between(s,'@Composable\nfun SelectionBar()', 'suspend fun sharePack(', '''@Composable
fun SelectionBar() {
    val songs by Store.songs.collectAsState()
    val favs by Store.favs.collectAsState()
    val by = remember(songs) { songs.associateBy { it.id } }
    val list = Sel.source.filter { it in Sel.ids }.mapNotNull { by[it] }
    val a = accent
    Row(Modifier.fillMaxWidth().shadow(20.dp).liquid("selbar", 0.dp, mix(a, 0.22f, C.surface).copy(alpha = 0.45f), z = 5).topSafe().height(60.dp).padding(start = 4.dp, end = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        IB(Ic.Close) { Sel.ids.clear() }
        Column(Modifier.weight(1f).padding(start = 4.dp)) { T("${list.size} selected", 17.sp, W750); T(Sel.label, 11.sp, color = C.sub) }
        val all = list.isNotEmpty() && list.all { it.id in favs }
        IB(if (all) Ic.HeartFill else Ic.Heart) { if (list.isNotEmpty()) { Store.setFav(list.map { it.id }, !all); likeToast(!all); Sel.ids.clear() } }
        IB(Ic.List) { if (list.isNotEmpty()) Dialogs.sheet { PlaylistPicker(list.map { it.id }) } }
        IB(Ic.More) {
            if (list.isNotEmpty()) {
                val target = MediaTarget(MediaKind.SELECTION, "Selection", list, playlist = Sel.playlist, source = Sel.source.mapNotNull { by[it] }, sourceLabel = Sel.label, allowSelect = false)
                Dialogs.sheet { MediaActionSheet(target) }
            }
        }
    }
}

''')
    s=once(s,'fun albumKind(a: Album) = if (a.songs.size in 2..6) "EP" else "album"','fun albumKind(a: Album) = when (a.songs.size) { 1 -> "single"; 2, 3 -> "EP"; else -> "album" }')
    return s

def library(s):
    s=once(s,'"Favorite Songs", plural(favs.keys.count { it in by }, "song")) { Nav.open(Page.Favorites) }','"Favorite Songs", plural(favs.keys.count { it in by }, "song"), onLong = { Dialogs.sheet { FavoritesActionSheet() } }) { Nav.open(Page.Favorites) }')
    s=once(s,'name, plural(ids.count { it in by }, "song")) { Nav.open(Page.PlaylistP(name)) }','name, plural(ids.count { it in by }, "song"), onLong = { Dialogs.sheet { PlaylistActionSheet(name) } }) { Nav.open(Page.PlaylistP(name)) }')
    s=once(s,'private fun PlRow(art: @Composable () -> Unit, title: String, sub: String?, onClick: () -> Unit) {','private fun PlRow(art: @Composable () -> Unit, title: String, sub: String?, onLong: (() -> Unit)? = null, onClick: () -> Unit) {')
    # Replace only PlRow's press modifier (other rows have the same base styling).
    s=once(s,'Row(Modifier.fillMaxWidth().press(0.98f) { onClick() }.padding(horizontal = 18.dp, vertical = 8.dp)', 'Row(Modifier.fillMaxWidth().press(0.98f, onLong = onLong) { onClick() }.padding(horizontal = 18.dp, vertical = 8.dp)')
    s=once(s,'Head(if (ls.scrolled) name else "", ls.scrolled, back = true) { IB(if (fav) Ic.HeartFill else Ic.Heart, on = fav) { Store.toggleFavArtist(name) } }','Head(if (ls.scrolled) name else "", ls.scrolled, back = true) { IB(if (fav) Ic.HeartFill else Ic.Heart, on = fav) { Store.toggleFavArtist(name) }; IB(Ic.More) { Dialogs.sheet { ArtistSheet(name) } } }')
    s=between(s,'            IB(Ic.More) {\n                Dialogs.sheet {\n                    SheetScroll {\n                        SheetHead(cover, name, plural(list.size, "song"), name)', '\n        }\n    }\n}\n\n@Composable\nfun FavoritesPage()', '''            IB(Ic.More) { Dialogs.sheet { PlaylistActionSheet(name, onRemoved = { Nav.back() }, onRenamed = { Nav.back() }) } }''')
    s=once(s,'Head(if (ls.scrolled) "Favorite Songs" else "", ls.scrolled, back = true)','Head(if (ls.scrolled) "Favorite Songs" else "", ls.scrolled, back = true) { IB(Ic.More) { Dialogs.sheet { FavoritesActionSheet() } } }')
    s=once(s,'Column(Modifier.width(150.dp).press(0.96f) { Ctl.play(ctx, hitSongs, hitSongs.indexOf(s), "Search") }) {','''Column(Modifier.width(150.dp).clip(RoundedCornerShape(12.dp)).background(if (s.id in Sel.ids) mix(accent, 0.35f, C.bg) else Color.Transparent).press(0.96f, onLong = { Dialogs.sheet { SongSheet(s, source = hitSongs, label = "Search") } }) { if (Sel.ids.isNotEmpty()) Sel.toggle(s.id, hitSongs, "Search", null) else Ctl.play(ctx, hitSongs, hitSongs.indexOf(s), "Search") }) {''')
    s=once(s,'}, p, null) { Nav.open(Page.PlaylistP(p)) }','}, p, null, onLong = { Dialogs.sheet { PlaylistActionSheet(p) } }) { Nav.open(Page.PlaylistP(p)) }')
    # Keep every pre-existing page function. Replace just the two terminal sheets.
    a='@Composable\nfun AlbumSheet(a: Album, onRemoved: () -> Unit = {}) {'
    if s.count(a)!=1 or s.count('fun ArtistSheet(name: String)')!=1: raise ValueError('Album/Artist sheet anchors changed')
    s=s[:s.index(a)]+'''@Composable
fun AlbumSheet(a: Album, onRemoved: () -> Unit = {}) {
    MediaActionSheet(MediaTarget(MediaKind.ALBUM, a.title, a.songs, a.cover?.cover.orEmpty(), artist = a.artist, onRemoved = onRemoved)) {
        Act(Ic.Search, "Look Up Album Info…") { Dialogs.sheet { LookupAlbum(a, false) } }
        Act(Ic.Image, "Find Cover Automatically", if (a.cover == null) "This album has no cover yet" else "Replaces the current cover") { Tasks.findCovers(listOf(a)) }
        Act(Ic.Image, "Choose Cover Online…") { Dialogs.sheet { LookupAlbum(a, true) } }
    }
}

@Composable
fun ArtistSheet(name: String) {
    val songs by Store.songs.collectAsState()
    val mine = remember(songs, name) { Store.artists(songs)[name] ?: emptyList() }
    val info = Store.artistInfo(name)
    val photo = info?.optString("image")?.takeIf { Store.coverFile(it).exists() } ?: mine.firstOrNull { it.cover.isNotEmpty() }?.cover.orEmpty()
    val noCover = remember(mine) { Store.albums(mine).filter { it.cover == null } }
    MediaActionSheet(MediaTarget(MediaKind.ARTIST, name, mine, photo, artist = name)) {
        if (noCover.isNotEmpty()) Act(Ic.Image, "Find Missing Covers", plural(noCover.size, "album") + " without a cover") { Tasks.findCovers(noCover) }
    }
}

@Composable
fun PlaylistActionSheet(name: String, onRemoved: () -> Unit = {}, onRenamed: () -> Unit = {}) {
    val pls by Store.playlists.collectAsState(); val songs by Store.songs.collectAsState()
    val by = remember(songs) { songs.associateBy { it.id } }
    val list = (pls[name] ?: emptyList()).mapNotNull { by[it] }
    MediaActionSheet(MediaTarget(MediaKind.PLAYLIST, name, list, playlist = name, onRemoved = onRemoved, onRenamed = onRenamed))
}

@Composable
fun FavoritesActionSheet() {
    val favs by Store.favs.collectAsState(); val songs by Store.songs.collectAsState()
    val list = remember(favs, songs) { Store.favorites() }
    MediaActionSheet(MediaTarget(MediaKind.FAVORITES, "Favorite Songs", list))
}
'''
    return s

def player(s):
    s=between(s,'@Composable\nfun NpSheet(s: Song) {','object NpState {','''@Composable
fun NpSheet(s: Song) {
    MediaActionSheet(MediaTarget(MediaKind.SONG, s.title, listOf(s), allowSelect = false, nowPlaying = true))
}
''')
    s=once(s,'Column(Modifier.weight(1f)) { T(s.title, 15.sp, W650, if (now) a else C.text); T(s.artist, 13.sp, color = C.sub) }','''Column(Modifier.weight(1f)) { T(s.title, 15.sp, W650, if (now) a else C.text); T(s.artist, 13.sp, color = C.sub) }
                IB(Ic.More, C.sub) {
                    val remove: (() -> Unit)? = if (!now && !Sphere.remote.value) ({
                        if (Ctl.queue.value.getOrNull(i)?.id == s.id && i > NativePlayer.state.value.index) Ctl.removeAt(ctx, i)
                        else Toasts.show("Queue changed; open the menu again")
                    }) else null
                    Dialogs.sheet { MediaActionSheet(MediaTarget(MediaKind.SONG, s.title, listOf(s), allowSelect = false, nowPlaying = now, onQueueRemove = remove)) }
                }''')
    return s

def exporter(s):
    s=once(s,'suspend fun make(s: Song, fmt: ExFmt, kbps: Int, onProgress: (Float) -> Unit): File', 'suspend fun make(s: Song, fmt: ExFmt, kbps: Int, outputDir: File? = null, onProgress: (Float) -> Unit): File')
    s=once(s,'val dir = File(Store.app.cacheDir, "export").apply { mkdirs(); listFiles()?.forEach { it.delete() } }','val dir = (outputDir ?: File(Store.app.cacheDir, "export/${java.util.UUID.randomUUID()}" )).apply { mkdirs() }')
    # Original single-song entry point stays compatible with any other callers.
    s=between(s,'@Composable\nfun ExportSheet(s: Song) {','\n}', '''@Composable
fun ExportSheet(s: Song) {
    CohesiveExportSheet(MediaTarget(MediaKind.SONG, s.title, listOf(s)))''')
    return s

def packs(s):
    s=once(s,'suspend fun build(title: String, songs: List<Song>, playlist: String?): File','suspend fun build(title: String, songs: List<Song>, playlist: String?, outputDir: File? = null, shouldStop: () -> Boolean = { false }, onTrack: (Int) -> Unit = {}): File')
    s=once(s,'val out = File(Store.app.cacheDir, "share/${safeName(title, "Music")}-musicpack.zip")','val out = File(outputDir ?: File(Store.app.cacheDir, "share/${java.util.UUID.randomUUID()}"), "${safeName(title, "Music")}-musicpack.zip")')
    s=once(s,'Store.busy.value = "Packing ${i + 1} of ${songs.size}…"','if (shouldStop()) return@forEachIndexed\n                if (outputDir == null) Store.busy.value = "Packing ${i + 1} of ${songs.size}…"')
    s=once(s,'                list.put(o)','                list.put(o); onTrack(i + 1)')
    s=once(s,'        Store.busy.value = ""','        if (outputDir == null) Store.busy.value = ""')
    return s

def activity(s):
    return once(s,'            if (busy.isNotEmpty()) Box(', '            ExportJobChip()\n            if (busy.isNotEmpty()) Box(')
def settings(s):
    return once(s,'        Act(Ic.Trash, "Remove All Music…"','        Act(Ic.Download, "Exports", "Progress, prepared files and recent export errors") { Dialogs.sheet { ExportStatusSheet() } }\n        Act(Ic.Trash, "Remove All Music…"')

FUNCS={'Ui.kt':ui,'Library.kt':library,'PlayerUi.kt':player,'Exporter.kt':exporter,'Packs.kt':packs,'NextActivity.kt':activity,'SettingsScreen.kt':settings}

# Follow-up applied after the original Cohesive integration; safe to rerun.
FIX_MARK = '// SELECTION-2.29.1: rotation and collection selection\n'
FIX_VERSION = '2.29.1'
FIX_NAME = 'The Cohesive Update'
FIX_NOTES = [
    'Fixed the landscape-to-portrait crash by preventing animated rail padding from going negative; the rail still animates when motion is enabled.',
    'Song selection responds as soon as you lift your finger, without waiting for a possible double tap. Double-tap favorites still work outside selection mode.',
    'Select an album or artist to select every local song in that collection, including tracks hidden by filters. Overlapping collections never duplicate songs.',
    'Selected artwork follows its actual Material Expressive shape with an accent-colored outline and checkmark. Partially selected collections show a dash.',
    'Selection survives moving between pages and tabs. Back closes menus or navigates back instead of clearing selection; use X to exit selection mode.',
    'Select All adds songs from the most recently used collection or list without losing earlier selections. Playlist-only removal is offered only when all selected songs belong to that playlist.'
]

def ui_fix(s):
    s=between(s,'object Sel {','/** bottom sheets', '''object Sel {
    val ids = mutableStateListOf<String>()
    private val picked by derivedStateOf { ids.toHashSet() }
    var source by mutableStateOf<List<String>>(emptyList()); private set
    var label by mutableStateOf("Songs"); private set
    var playlist by mutableStateOf<String?>(null); private set
    fun status(list: List<Song>): Int {
        if (ids.isEmpty() || list.isEmpty()) return 0
        val count = list.count { it.id in picked }
        return if (count == 0) 0 else if (count == list.size) 2 else 1
    }
    private fun context(list: List<Song>, name: String, inPlaylist: String?) {
        source = list.map { it.id }.distinct(); label = name
        playlist = inPlaylist?.takeIf { p ->
            val members = Store.playlists.value[p].orEmpty().toHashSet()
            ids.all { it in members }
        }
    }
    private fun add(selected: Collection<String>) {
        val seen = ids.toHashSet(); ids.addAll(selected.filter { seen.add(it) })
    }
    fun begin(list: List<Song>, name: String, inPlaylist: String?, selected: List<String>) {
        val allowed = list.map { it.id }.toHashSet(); add(selected.filter { it in allowed })
        context(list, name, inPlaylist)
    }
    fun toggle(id: String, list: List<Song>, name: String, inPlaylist: String?) {
        if (id in picked) ids.remove(id) else ids.add(id)
        context(list, name, inPlaylist)
    }
    fun toggleGroup(group: List<Song>, scope: List<Song>, name: String) {
        val members = group.map { it.id }.toHashSet()
        if (members.isEmpty()) return
        if (members.all { it in picked }) ids.removeAll(members) else add(group.map { it.id })
        context(scope, name, null)
    }
    fun selectAll() {
        val existing = Store.songs.value.map { it.id }.toHashSet()
        add(source.filter { it in existing })
        playlist = playlist?.takeIf { p -> val members = Store.playlists.value[p].orEmpty().toHashSet(); ids.all { it in members } }
    }
}

''')
    s=once(s,'val list = Sel.source.filter { it in Sel.ids }.mapNotNull { by[it] }','val list = Sel.ids.mapNotNull { by[it] }')
    s=once(s,'        IB(Ic.Close) { Sel.ids.clear() }\n        Column(Modifier.weight(1f).padding(start = 4.dp))','        if (Nav.stack.isNotEmpty()) IB(Ic.Back) { Nav.back() }\n        IB(Ic.Close) { Sel.ids.clear() }\n        Column(Modifier.weight(1f).padding(start = 4.dp))')
    old='''            .combinedClickable(onLongClick = { Hap.press(); Sel.toggle(s.id, list, label, playlist) }, onDoubleClick = { if (!selecting) { val on = Store.toggleFav(s.id); if (on) Hap.success() else Hap.tap(); likeToast(on) } }) { if (selecting) { Sel.toggle(s.id, list, label, playlist); if (s.id in Sel.ids) Hap.tick() else Hap.soft() } else { Hap.tap(); Ctl.play(ctx, list, list.indexOf(s).coerceAtLeast(0), label) } }'''
    new='''            .then(if (selecting) Modifier.clickable { Sel.toggle(s.id, list, label, playlist); if (s.id in Sel.ids) Hap.tick() else Hap.soft() }
                else Modifier.combinedClickable(onLongClick = { Hap.press(); Sel.toggle(s.id, list, label, playlist) }, onDoubleClick = { val on = Store.toggleFav(s.id); if (on) Hap.success() else Hap.tap(); likeToast(on) }) { Hap.tap(); Ctl.play(ctx, list, list.indexOf(s).coerceAtLeast(0), label) })'''
    s=once(s,old,new)
    s=once(s,'Art(s.cover, artSz, phName = s.album.ifEmpty { s.title })','Art(s.cover, artSz, phName = s.album.ifEmpty { s.title }, selection = if (picked) 2 else 0)')
    s=once(s,'if (now) { Box(Modifier.matchParentSize().clip(if (Cfg.artShape.use() == 3)','if (now && !picked) { Box(Modifier.matchParentSize().clip(if (Cfg.artShape.use() == 3)')
    s=once(s,'                if (picked) Box(Modifier.matchParentSize().clip(RoundedCornerShape(9.dp)).background(mix(a, 0.35f, Color.Transparent)).border(3.dp, a, RoundedCornerShape(9.dp)), contentAlignment = Alignment.Center) { Icon(Ic.Check, size = 18.dp, strokeWidth = 3f) }\n','')
    s=once(s,'            if (s.id in favs) Icon(Ic.HeartFill, size = 16.dp, tint = a)','            if (picked && (textOnly || !showArt)) Icon(Ic.Check, size = 20.dp, tint = a, strokeWidth = 3f)\n            if (s.id in favs) Icon(Ic.HeartFill, size = 16.dp, tint = a)')
    # Make the artwork helper itself draw the selection using precisely its resolved shape.
    s=once(s,'phName: String = "", square: Boolean = true) {','phName: String = "", square: Boolean = true, selection: Int = 0) {')
    s=once(s,'    val f = if (cover.isNotEmpty()) Store.coverFile(cover) else null\n    if (f != null && f.exists()) {','    val f = if (cover.isNotEmpty()) Store.coverFile(cover) else null\n    @Composable fun DrawArt(m: Modifier) {\n    if (f != null && f.exists()) {')
    s=once(s,'\n}\n\n/** .empty */','''
    }
    if (selection == 0) DrawArt(m) else Box(m) {
        DrawArt(Modifier.matchParentSize())
        Box(Modifier.matchParentSize().background(accent.copy(alpha = 0.22f)).border(3.dp, accent, shp), contentAlignment = Alignment.Center) {
            Box(Modifier.size(28.dp).clip(CircleShape).background(accent), contentAlignment = Alignment.Center) {
                if (selection == 2) Icon(Ic.Check, size = 18.dp, tint = C.bg, strokeWidth = 3f)
                else T("–", 20.sp, W800, C.bg)
            }
        }
    }
}

/** .empty */''')
    s=between(s,'@Composable\nfun AlbumCard(', '@Composable\nfun Shelf(', '''@Composable
fun AlbumCard(a: Album, modifier: Modifier = Modifier, selectionScope: List<Song>? = null, selectionLabel: String = a.title) {
    val held = remember { mutableStateOf(false) }
    val library by Store.songs.collectAsState()
    val group = remember(library, a.key) { library.filter { it.albumKey == a.key } }
    val selecting = Sel.ids.isNotEmpty()
    val status = Sel.status(group)
    Column(modifier.watchHeld(held).press(0.96f,
        onLong = if (selecting) null else ({ Dialogs.sheet { AlbumSheet(a) } }),
        onDouble = if (selecting) null else ({ val on = !a.songs.all { Store.isFav(it.id) }; Store.setFav(a.songs.map { it.id }, on); likeToast(on) })
    ) { if (selecting) Sel.toggleGroup(group, selectionScope ?: group, selectionLabel) else Nav.open(Page.AlbumP(a.key)) }) {
        val bloom by animateFloatAsState(if (held.value && Prefs.motion.value) 1f else 0f, Motion.spatialSlow(), label = "bloom")
        val cover = a.cover?.cover.orEmpty()
        Art(cover, null, Modifier.fillMaxWidth(), if (Cfg.artShape.use() == 3) playfulShape(cover.ifEmpty { a.title }, 0.8f * bloom) else artShapeDefault(), Ic.Disc, a.title, selection = status)
        T(a.title, 14.sp, W700, color = if (status != 0) accent else C.text, modifier = Modifier.padding(top = 8.dp))
        T(a.artist, 13.sp, color = C.sub)
    }
}
''')
    # All visible albums in a shelf (not just the filtered track subset) form its Select All scope.
    s=once(s,'    Shelf(title) { LazyRow(contentPadding = PaddingValues(start = 18.dp, end = 18.dp, bottom = 6.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) { items(albums, key = { it.key }) { AlbumCard(it, Modifier.width(150.dp)) } } }','''    val library by Store.songs.collectAsState()
    val scope = remember(library, albums) { val keys = albums.map { it.key }.toHashSet(); library.filter { it.albumKey in keys } }
    Shelf(title) { LazyRow(contentPadding = PaddingValues(start = 18.dp, end = 18.dp, bottom = 6.dp), horizontalArrangement = Arrangement.spacedBy(14.dp)) { items(albums, key = { it.key }) { AlbumCard(it, Modifier.width(150.dp), scope, title) } } }''')
    return s

def library_fix(s):
    s=once(s,'    Box(Modifier.fillMaxSize()) {\n        LazyVerticalGrid(GridCells.Adaptive','    val selectionScope = remember(songs, albums) { val keys = albums.map { it.key }.toHashSet(); songs.filter { it.albumKey in keys } }\n    Box(Modifier.fillMaxSize()) {\n        LazyVerticalGrid(GridCells.Adaptive')
    s=once(s,'gitems(albums, key = { it.key }) { AlbumCard(it) }','gitems(albums, key = { it.key }) { AlbumCard(it, selectionScope = selectionScope, selectionLabel = "Albums") }')
    s=once(s,'    Box(Modifier.fillMaxSize()) {\n        LazyColumn(state = ls, contentPadding = PaddingValues(top = topPad(), bottom = LocalBottom.current)) {\n            if (songs.isEmpty()) item { AddMusicEmpty() }\n            items(artists, key = { it.key }) { (name, l) ->','''    val allArtists = remember(songs) { Store.artists(songs) }
    val selectionScope = remember(artists, allArtists) { artists.flatMap { allArtists[it.key].orEmpty() }.distinctBy { it.id } }
    Box(Modifier.fillMaxSize()) {
        LazyColumn(state = ls, contentPadding = PaddingValues(top = topPad(), bottom = LocalBottom.current)) {
            if (songs.isEmpty()) item { AddMusicEmpty() }
            items(artists, key = { it.key }) { (name, l) ->
                val group = allArtists[name].orEmpty(); val selecting = Sel.ids.isNotEmpty(); val status = Sel.status(group)''')
    s=once(s,'Row(Modifier.fillMaxWidth().press(0.98f, onLong = { Dialogs.sheet { ArtistSheet(name) } }, onDouble = { Store.toggleFavArtist(name); likeToast(name.lowercase() in Store.favArtists.value, "favorite artists") }) { Nav.open(Page.ArtistP(name)) }.padding','''Row(Modifier.fillMaxWidth().press(0.98f, onLong = if (selecting) null else ({ Dialogs.sheet { ArtistSheet(name) } }), onDouble = if (selecting) null else ({ Store.toggleFavArtist(name); likeToast(name.lowercase() in Store.favArtists.value, "favorite artists") })) { if (selecting) Sel.toggleGroup(group, selectionScope, "Artists") else Nav.open(Page.ArtistP(name)) }.padding''')
    s=once(s,'56.dp, shape = playfulShape(name), ph = Ic.Person, phName = name)','56.dp, shape = playfulShape(name), ph = Ic.Person, phName = name, selection = status)')
    s=once(s,'Art(s.cover, null, Modifier.fillMaxWidth(), phName = s.album); T(s.title','Art(s.cover, null, Modifier.fillMaxWidth(), phName = s.album, selection = if (s.id in Sel.ids) 2 else 0); T(s.title')
    s=once(s,'Column(Modifier.width(150.dp).press(0.96f, onLong = { Dialogs.sheet { ArtistSheet(n) } }) { Nav.open(Page.ArtistP(n)) }, horizontalAlignment = Alignment.CenterHorizontally) {','''val fullArtists = remember(songs) { Store.artists(songs) }
                            val group = fullArtists[n].orEmpty(); val selecting = Sel.ids.isNotEmpty(); val status = Sel.status(group)
                            val scope = remember(hitArtists, fullArtists) { hitArtists.flatMap { fullArtists[it.key].orEmpty() }.distinctBy { it.id } }
                            Column(Modifier.width(150.dp).press(0.96f, onLong = if (selecting) null else ({ Dialogs.sheet { ArtistSheet(n) } })) { if (selecting) Sel.toggleGroup(group, scope, "Search artists") else Nav.open(Page.ArtistP(n)) }, horizontalAlignment = Alignment.CenterHorizontally) {''')
    s=once(s,'Modifier.fillMaxWidth(), playfulShape(n), Ic.Person, n)','Modifier.fillMaxWidth(), playfulShape(n), Ic.Person, n, selection = status)')
    # No double-tap recognition on search songs (already true); keep long-press menu outside selection.
    s=once(s,'onLong = { Dialogs.sheet { SongSheet(s, source = hitSongs, label = "Search") } })','onLong = if (Sel.ids.isNotEmpty()) null else ({ Dialogs.sheet { SongSheet(s, source = hitSongs, label = "Search") } }))')
    return s

def activity_fix(s):
    s=once(s,'val railPad by animateDpAsState(if (land) Rail + 22.dp else 0.dp, Motion.spatial(), label = "rail")','val railPad by animateDpAsState(if (land) Rail + 22.dp else 0.dp, Motion.move(), label = "rail")')
    s=once(s,'.padding(end = railPad)', '.padding(end = railPad.coerceAtLeast(0.dp))')
    s=once(s,'BackHandler(enabled = full || Nav.stack.isNotEmpty() || Sel.ids.isNotEmpty()) {\n        Hap.soft(); when { full -> full = false; Sel.ids.isNotEmpty() -> Sel.ids.clear(); else -> Nav.back() }','BackHandler(enabled = full || Nav.stack.isNotEmpty()) {\n        Hap.soft(); if (full) full = false else Nav.back()')
    return s

def actions_fix(s):
    s=once(s,'''if (target.allowSelect && target.kind != MediaKind.SELECTION) Act(Ic.Select, "Select Songs") {
                    Sel.begin(target.source, target.sourceLabel, target.playlist, ids); NpState.open.value = false
                }''','''if (target.allowSelect && target.kind != MediaKind.SELECTION) {
                    val label = when (target.kind) { MediaKind.ALBUM -> "Select Album"; MediaKind.ARTIST -> "Select Artist"; else -> "Select Songs" }
                    Act(Ic.Select, label) {
                        val group = when (target.kind) {
                            MediaKind.ALBUM -> library.filter { it.albumKey == local.firstOrNull()?.albumKey }
                            MediaKind.ARTIST -> Store.artists(library)[name].orEmpty()
                            else -> local
                        }
                        val source = if (target.kind == MediaKind.ALBUM || target.kind == MediaKind.ARTIST) group else target.source
                        Sel.begin(source, target.sourceLabel, target.playlist, group.map { it.id }); NpState.open.value = false
                    }
                }''')
    return s

FIX_FUNCS = {'Ui.kt': ui_fix, 'Library.kt': library_fix, 'NextActivity.kt': activity_fix, 'CohesiveActions.kt': actions_fix}


PERF_VERSION = '2.29.2'
PERF_NAME = 'The Cohesive Update'
PERF_MARK = '// SCROLL-2.29.2: progressive artwork and smoother lists\n'
PERF_NOTES = [
    'Album and song artwork now shows a cached, softly blurred low-resolution preview while the sharp cover loads. A three-dot wave indicates loading and fades away when the sharp cover is ready.',
    'First-time artwork loads show a matching colored placeholder instead of a blank tile. Small previews are generated off the UI thread, shared between songs and albums with the same cover, and reused from a bounded memory/disk cache.',
    'Artwork decoding is sized to the actual view, with limited concurrency and a slightly larger bounded image memory cache. Off-screen image requests are cancelled by the composition.',
    'Reduced scrolling work: album membership is indexed once per library change instead of scanning the full library for every visible album; artist search groups are computed once per result set.',
    'List headers only recompose when their scrolled state changes, and song selection and favorite highlights observe individual row state. Paused equalizer indicators no longer run an unused animation.',
    'Existing expressive artwork shapes, accent colors, selection outlines and motion preferences are preserved. Loading dots stop moving with reduced motion or battery saver.'
]

def perf_ui(s):
    s=once(s, 'import coil.request.ImageRequest', '''import coil.request.ImageRequest
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.painter.BitmapPainter
import kotlinx.coroutines.sync.withPermit''')
    s=once(s, '    private val picked by derivedStateOf { ids.toHashSet() }', '''    private val picked by derivedStateOf { ids.toHashSet() }
    fun contains(id: String): Boolean = id in picked''')
    s=between(s, '/** cover art, or the placeholder:', '/** .empty */', '''/** Tiny cover previews are generated on demand, off the UI thread, and shared by every screen. */
private data class CoverPreview(val stamp: String, val bitmap: Bitmap?)
private object CoverPreviews {
    private val memory = object : android.util.LruCache<String, CoverPreview>(4 * 1024 * 1024) {
        override fun sizeOf(key: String, value: CoverPreview): Int = (value.bitmap?.allocationByteCount ?: 0) + 256
    }
    private val slots = kotlinx.coroutines.sync.Semaphore(2)
    private val writes = java.util.concurrent.atomic.AtomicInteger()
    fun peek(path: String): CoverPreview? = memory.get(path)
    suspend fun load(ctx: Context, file: File): CoverPreview? = withContext(Dispatchers.IO) {
        slots.withPermit {
            if (!file.isFile || file.length() <= 0) { memory.remove(file.path); return@withPermit null }
            val stamp = "${file.lastModified()}-${file.length()}"
            memory.get(file.path)?.takeIf { it.stamp == stamp }?.let { return@withPermit it }
            val dir = File(ctx.cacheDir, "cover-previews-v1")
            val id = java.security.MessageDigest.getInstance("SHA-256").digest(file.path.toByteArray()).take(12).joinToString("") { "%02x".format(it.toInt() and 255) }
            val disk = File(dir, "$id-$stamp.jpg")
            val bitmap = try {
                val saved = if (disk.isFile) android.graphics.BitmapFactory.decodeFile(disk.path) else null
                saved ?: run {
                    val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    android.graphics.BitmapFactory.decodeFile(file.path, bounds)
                    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) null else {
                        var sample = 1
                        while (maxOf(bounds.outWidth, bounds.outHeight) / sample > 96) sample *= 2
                        val small = android.graphics.BitmapFactory.decodeFile(file.path, android.graphics.BitmapFactory.Options().apply {
                            inSampleSize = sample; inPreferredConfig = Bitmap.Config.RGB_565
                        })
                        small?.let { b ->
                            // A 20-pixel source, bilinearly enlarged, is a soft preview without a GPU blur pass.
                            val factor = 20f / maxOf(b.width, b.height)
                            val tiny = Bitmap.createScaledBitmap(b, (b.width * factor).roundToInt().coerceAtLeast(1), (b.height * factor).roundToInt().coerceAtLeast(1), true)
                            val soft = Bitmap.createScaledBitmap(tiny, tiny.width * 2, tiny.height * 2, true)
                            if (b !== tiny && b !== soft) b.recycle()
                            if (tiny !== soft) tiny.recycle()
                            runCatching {
                                dir.mkdirs()
                                val temp = File.createTempFile("preview-", ".tmp", dir)
                                try { temp.outputStream().use { out -> check(soft.compress(Bitmap.CompressFormat.JPEG, 76, out)) }; temp.renameTo(disk) }
                                finally { temp.delete() }
                                if (writes.incrementAndGet() % 128 == 0) prune(dir)
                            }
                            soft
                        }
                    }
                }
            } catch (_: Exception) { null }
            CoverPreview(stamp, bitmap).also { memory.put(file.path, it) }
        }
    }
    private fun prune(dir: File) {
        val entries = dir.listFiles()?.filter { it.name.endsWith(".jpg") } ?: return
        var bytes = entries.sumOf { it.length() }; var count = entries.size
        if (bytes <= 16L * 1024 * 1024 && count <= 12000) return
        for (f in entries.sortedBy { it.lastModified() }) {
            if (bytes <= 12L * 1024 * 1024 && count <= 10000) break
            val n = f.length(); if (f.delete()) { bytes -= n; count-- }
        }
    }
}

/** Draw the wave directly into a small canvas, not three animated layouts. */
@Composable
private fun ArtworkLoadingDots(modifier: Modifier = Modifier) {
    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
    val phase: State<Float> = if (motion && !saving) {
        val t = rememberInfiniteTransition(label = "art-loading")
        t.animateFloat(0f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing)), label = "wave")
    } else remember { mutableStateOf(0f) }
    Canvas(modifier.size(width = 29.dp, height = 16.dp)) {
        drawRoundRect(Color.Black.copy(alpha = 0.40f), cornerRadius = CornerRadius(size.height / 2))
        val radius = size.height * 0.105f
        for (i in 0..2) {
            val wave = if (motion && !saving) kotlin.math.sin((phase.value * 2f * Math.PI - i * 0.8).toDouble()).toFloat() else 0f
            drawCircle(Color.White.copy(alpha = 0.82f + wave * 0.15f), radius, Offset(size.width * (0.25f + 0.25f * i), size.height * 0.5f - wave * size.height * 0.17f))
        }
    }
}

@Composable
private fun ProgressiveArtwork(file: File, ph: Ic, iconSize: Dp, modifier: Modifier = Modifier) {
    val ctx = LocalContext.current.applicationContext
    // key() at the caller prevents a recycled lazy item from briefly displaying the previous cover.
    var preview by remember { mutableStateOf(CoverPreviews.peek(file.path)) }
    var checked by remember { mutableStateOf(preview != null) }
    var ready by remember { mutableStateOf(preview != null) }
    LaunchedEffect(file.path) {
        val p = CoverPreviews.load(ctx, file)
        preview = p; checked = true
        // A fast fling often discards a card before this point. Don't queue an expensive sharp decode for it.
        if (!ready && p != null) kotlinx.coroutines.delay(65)
        ready = p != null
    }
    val p = preview
    key(p?.stamp) {
        var complete by remember { mutableStateOf(false) }
        var failed by remember { mutableStateOf(false) }
        var showDots by remember { mutableStateOf(false) }
        val loading = !complete && !failed && (!checked || p != null)
        LaunchedEffect(loading) {
            showDots = false
            if (loading) { kotlinx.coroutines.delay(90); showDots = true }
        }
        val painter = remember(p?.bitmap) { p?.bitmap?.let { BitmapPainter(it.asImageBitmap()) } }
        Box(modifier, contentAlignment = Alignment.Center) {
            if (painter == null && !complete) Icon(ph, size = iconSize, tint = Color.White.copy(alpha = 0.55f))
            if (ready && p != null) {
                val useMotion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
                // AsyncImage resolves the real measured view size, instead of requesting a fixed 260dp for every card.
                val req = remember(file.path, p.stamp, useMotion, saving) {
                    ImageRequest.Builder(ctx).data(file).memoryCacheKey("${file.path}:${p.stamp}")
                        .crossfade(if (useMotion && !saving) 130 else 0).build()
                }
                AsyncImage(model = req, contentDescription = null, modifier = Modifier.matchParentSize(),
                    placeholder = painter, error = painter, fallback = painter, contentScale = ContentScale.Crop,
                    onSuccess = { complete = true; failed = false }, onError = { failed = true })
            } else if (painter != null) {
                Image(painter, null, Modifier.matchParentSize(), contentScale = ContentScale.Crop)
            }
            if (showDots && loading) ArtworkLoadingDots()
        }
    }
}

/** Cover art and its selection overlay always use the same Material Expressive shape. */
@Composable
fun Art(cover: String, size: Dp?, modifier: Modifier = Modifier, shape: Shape = artShapeDefault(), ph: Ic = Ic.Note, phName: String = "", square: Boolean = true, selection: Int = 0) {
    val shp = if (square && shape !is MorphShape && Cfg.artShape.use() == 3) playfulShape(cover.ifEmpty { phName }) else shape
    val m = (if (size != null) modifier.size(size) else if (square) modifier.aspectRatio(1f) else modifier).clip(shp)
    val f = remember(cover) { if (cover.isNotEmpty()) Store.coverFile(cover) else null }
    val c = remember(phName, cover) { nameColor(phName.ifEmpty { cover }) }
    val brush = remember(c) { Brush.linearGradient(listOf(mix(c, 0.7f, Color.Black), mix(c, 0.35f, Color.Black))) }
    Box(m.background(brush), contentAlignment = Alignment.Center) {
        if (f == null) {
            Icon(ph, size = size?.times(0.38f) ?: 42.dp, tint = Color.White.copy(alpha = 0.55f))
        } else key(f.path) {
            ProgressiveArtwork(f, ph, size?.times(0.38f) ?: 42.dp, Modifier.matchParentSize())
        }
        if (selection != 0) Box(Modifier.matchParentSize().background(accent.copy(alpha = 0.22f)).border(3.dp, accent, shp), contentAlignment = Alignment.Center) {
            Box(Modifier.size(28.dp).clip(CircleShape).background(accent), contentAlignment = Alignment.Center) {
                if (selection == 2) Icon(Ic.Check, size = 18.dp, tint = C.bg, strokeWidth = 3f)
                else T("–", 20.sp, W800, C.bg)
            }
        }
    }
}

''')
    # Optimize repeated membership lookups without changing selection semantics.
    s=once(s, '    val group = remember(library, a.key) { library.filter { it.albumKey == a.key } }', '    val group = remember(library, a.key) { AlbumMembership.of(library)[a.key].orEmpty() }')
    s=once(s, '// ------------------------------------------------------------------ cards\n', '''// ------------------------------------------------------------------ cards
/** One immutable index per library snapshot, shared across lazy grids and shelves. */
private object AlbumMembership {
    private var source: List<Song>? = null
    private var groups: Map<String, List<Song>> = emptyMap()
    @Synchronized fun of(library: List<Song>): Map<String, List<Song>> {
        if (source !== library) { groups = library.groupBy { it.albumKey }; source = library }
        return groups
    }
}
''')
    # Only observe the selected/favorite status of the specific row.
    start=s.index('fun SongRow('); end=s.index('fun likeToast(', start)
    row=s[start:end]
    row=once(row,'    val favs by Store.favs.collectAsState()', '''    val favState = Store.favs.collectAsState()
    val favorite by remember(s.id) { derivedStateOf { s.id in favState.value } }''')
    row=once(row,'    val selecting = Sel.ids.isNotEmpty(); val picked = s.id in Sel.ids','''    val selecting by remember { derivedStateOf { Sel.ids.isNotEmpty() } }
    val picked by remember(s.id) { derivedStateOf { Sel.contains(s.id) } }''')
    row=once(row,'if (s.id in favs) Icon(', 'if (favorite) Icon(')
    s=s[:start]+row+s[end:]
    s=once(s, '    val t = rememberInfiniteTransition(label = "eq")\n    val hs = (0 until 3).map { i -> t.animateFloat(0.3f, 1f, infiniteRepeatable(tween(420 + i * 130, easing = LinearEasing), RepeatMode.Reverse), label = "b$i") }', '''    val hs = if (playing) {
        val t = rememberInfiniteTransition(label = "eq")
        (0 until 3).map { i -> t.animateFloat(0.3f, 1f, infiniteRepeatable(tween(420 + i * 130, easing = LinearEasing), RepeatMode.Reverse), label = "b$i") }
    } else emptyList()''')
    return s

def perf_library(s):
    # Read scroll offsets through derived state: only the header's threshold matters.
    if s.count('val ls = rememberLazyListState()') != 7 or s.count('val gs = rememberLazyGridState()') != 1:
        raise ValueError('Unexpected lazy-list state declarations')
    s=s.replace('ls.scrolled','listScrolled').replace('gs.scrolled','gridScrolled')
    s=s.replace('val ls = rememberLazyListState()', 'val ls = rememberLazyListState()\n    val listScrolled by remember(ls) { derivedStateOf { ls.scrolled } }')
    s=once(s,'val gs = rememberLazyGridState()', 'val gs = rememberLazyGridState()\n    val gridScrolled by remember(gs) { derivedStateOf { gs.scrolled } }')
    s=once(s, '    val hitArtists = remember(songs, t) { if (t.isEmpty()) emptyList() else Store.artists(songs).entries.filter { it.key.contains(t, true) }.take(20) }', '''    val fullArtists = remember(songs) { Store.artists(songs) }
    val hitArtists = remember(fullArtists, t) { if (t.isEmpty()) emptyList() else fullArtists.entries.filter { it.key.contains(t, true) }.take(20) }''')
    s=once(s, '    val hitPls = pls.keys.filter { t.isNotEmpty() && it.contains(t, true) }', '''    val hitPls = remember(pls, t) { pls.keys.filter { t.isNotEmpty() && it.contains(t, true) } }
    val artistScope = remember(hitArtists, fullArtists) { hitArtists.flatMap { fullArtists[it.key].orEmpty() }.distinctBy { it.id } }''')
    s=once(s, '                            val fullArtists = remember(songs) { Store.artists(songs) }\n','')
    s=once(s, '                            val scope = remember(hitArtists, fullArtists) { hitArtists.flatMap { fullArtists[it.key].orEmpty() }.distinctBy { it.id } }\n','')
    s=once(s,'Sel.toggleGroup(group, scope, "Search artists")','Sel.toggleGroup(group, artistScope, "Search artists")')
    return s

def perf_activity(s):
    # Only image work is throttled, not the player's audio or the rest of the app.
    s=once(s,'                .memoryCache { MemoryCache.Builder(this).maxSizePercent(0.08).build() }','''                .memoryCache { MemoryCache.Builder(this).maxSizePercent(0.12).build() }
                .dispatcher(Dispatchers.IO.limitedParallelism(3))''')
    return s

PERF_FUNCS = {'Ui.kt': perf_ui, 'Library.kt': perf_library, 'NextActivity.kt': perf_activity}


LYRIC_VERSION = '2.29.3'
LYRIC_NAME = 'The Cohesive Update'
LYRIC_MARK = '// COHESIVE-2.29.3: lyric focus marker and native fling scrolling\n'
LYRIC_NOTES = [
    'A tiny Material Expressive accent shape marks the primary currently sung line in synced lyrics, without shifting the lyric text or its word timing.',
    'Manual lyric scrolling now has native momentum: flick to glide through lines, touch again to stop or change direction, and tap a line to seek as before.',
    'Auto-follow waits until dragging and momentum scrolling have finished, then gently returns to the current lyric after a short pause.',
    'The existing lyric curve, overlapping ad-libs, word highlights, gap dots and previous Cohesive Update improvements remain intact.'
]

def lyric_carousel(s):
    s=once(s,'import androidx.compose.foundation.gestures.detectVerticalDragGestures', '''import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.rememberScrollableState
import androidx.compose.foundation.gestures.scrollable''')
    s=once(s,'import androidx.compose.ui.input.pointer.pointerInput\n','')
    s=once(s,'import kotlinx.coroutines.launch\n','')
    s=between(s,'    val scroll = remember { Animatable(focusRow.toFloat()) }','    val dens = LocalDensity.current.density', '''    val scroll = remember(lines) { Animatable(focusRow.toFloat()) }
    val wheel = remember(lines) { Animatable(focus.target) }
    var browsing by remember(lines) { mutableStateOf(false) }
    var manual by remember(lines) { mutableFloatStateOf(focusRow.toFloat()) }
    var avgH by remember(lines) { mutableFloatStateOf(100f) }
    val lastRow = (rows.size - 1).coerceAtLeast(0).toFloat()
    // Compose's scrollable handles drag velocity, decay, cancellation and scroll bounds.
    // Keep finger/physics updates synchronous: no coroutine per pointer movement.
    val dragState = rememberScrollableState { delta ->
        if (!browsing) {
            manual = scroll.value.coerceIn(0f, lastRow)
            browsing = true
            Hap.soft()
        }
        val before = manual
        val height = avgH.coerceAtLeast(1f)
        manual = (before - delta / height).coerceIn(0f, lastRow)
        (before - manual) * height
    }
    val bf by animateFloatAsState(if (browsing) 1f else 0f, Motion.move(260), label = "bf")
    LaunchedEffect(focus, lines) { wheel.animateTo(focus.target, spring(0.62f, 103f)) }
    LaunchedEffect(focusRow, browsing, lines) {
        if (!browsing) {
            val far = abs(focusRow - scroll.value) > 3
            scroll.animateTo(focusRow.toFloat(), spring(0.78f, if (far) 55f else 80f))
        }
    }
    // The timer is independent of the playback focus. Never fight an ongoing drag or fling.
    LaunchedEffect(browsing, dragState.isScrollInProgress, lines) {
        if (browsing && !dragState.isScrollInProgress) {
            delay(2500)
            if (!dragState.isScrollInProgress) {
                scroll.snapTo(manual.coerceIn(0f, lastRow))
                if (!dragState.isScrollInProgress) browsing = false
            }
        }
    }
''')
    s=once(s,'    val shift = Cfg.lyricShift.use().toLong()', '''    val shift = Cfg.lyricShift.use().toLong()
    val markerColor = accent
    val markerTop = (12.dp + with(LocalDensity.current) { (fontSize * 1.22f).sp.toDp() } / 2f - 4.dp).coerceAtLeast(0.dp)
    val markerShape = remember { playfulShape("lyric-active-line") }''')
    s=once(s,'''                Box(base.clickable(remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, null) { Hap.tick(); onSeek(row.line) }.padding(start = 34.dp, end = 22.dp, top = 12.dp, bottom = 12.dp)) {
                    if (lit && sweep && ln.words.isNotEmpty() && ln.text.isNotBlank()) LiveLine(ln, live, fontSize, center, shift)
                    else Text(ln.text.ifBlank { "♪" }, Modifier.fillMaxWidth(), color = Color.White, fontSize = fontSize.sp, fontWeight = W800, lineHeight = (fontSize * 1.22f).sp, letterSpacing = (-0.4).sp,
                        textAlign = if (center) TextAlign.Center else TextAlign.Start, maxLines = 6)
                }''', '''                Box(base.clickable(remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, null) { Hap.tick(); onSeek(row.line) }) {
                    Box(Modifier.fillMaxWidth().padding(start = 34.dp, end = 22.dp, top = 12.dp, bottom = 12.dp)) {
                        if (lit && sweep && ln.words.isNotEmpty() && ln.text.isNotBlank()) LiveLine(ln, live, fontSize, center, shift)
                        else Text(ln.text.ifBlank { "♪" }, Modifier.fillMaxWidth(), color = Color.White, fontSize = fontSize.sp, fontWeight = W800, lineHeight = (fontSize * 1.22f).sp, letterSpacing = (-0.4).sp,
                            textAlign = if (center) TextAlign.Center else TextAlign.Start, maxLines = 6)
                    }
                    if (focus.gap < 0 && focus.main == row.line) {
                        // Existing 34dp gutter: the 8dp marker does not change text measurements.
                        Box(Modifier.align(Alignment.TopStart).padding(start = 20.dp, top = markerTop).size(8.dp).background(markerColor, markerShape))
                    }
                }''')
    s=between(s,'    }.pointerInput(rows.size) {','    }) { ms, c ->', '''    }.scrollable(state = dragState, orientation = Orientation.Vertical, reverseDirection = false)
''')
    s=once(s,'    }) { ms, c ->','    ) { ms, c ->')
    s=once(s,'val sv = scroll.value.coerceIn(0f, (ps.size - 1).toFloat())','val sv = (if (browsing) manual else scroll.value).coerceIn(0f, (ps.size - 1).toFloat())')
    return s

LYRIC_FUNCS = {'LyricsCarousel.kt': lyric_carousel}


MARKER_VERSION = '2.29.4'
MARKER_NAME = 'The Cohesive Update'
MARKER_MARK = '// COHESIVE-2.29.4: traveling, morphing and spinning lyric marker\n'
MARKER_NOTES = [
    'The tiny Material Expressive lyric indicator now glides between the actual positions of successive focused lines instead of reappearing in a new row.',
    'It continuously rotates while music plays, adds a turn on each new lyric, and smoothly morphs its outline between six expressive shapes.',
    'Rapid line changes retarget the animation from its current shape and position; pausing stops the continuous spin, and instrumental gaps fade the marker away.',
    'Motion Effects off keeps a static marker. Momentum scrolling, lyric following, word timing and the existing curved layout are preserved.'
]

def marker_carousel(s):
    s=once(s,'import androidx.compose.animation.core.tween\nimport androidx.compose.foundation.Canvas\nimport androidx.compose.foundation.clickable\nimport androidx.compose.foundation.background\nimport androidx.compose.foundation.gestures.Orientation\nimport androidx.compose.foundation.gestures.rememberScrollableState\nimport androidx.compose.foundation.gestures.scrollable\n','import androidx.compose.animation.core.tween\nimport androidx.compose.foundation.Canvas\nimport androidx.compose.foundation.clickable\nimport androidx.compose.foundation.gestures.Orientation\nimport androidx.compose.foundation.gestures.rememberScrollableState\nimport androidx.compose.foundation.gestures.scrollable\n')
    s=once(s,'import androidx.compose.ui.graphics.Brush\nimport androidx.compose.ui.graphics.Color\nimport androidx.compose.ui.graphics.CompositingStrategy\nimport androidx.compose.ui.graphics.TransformOrigin\nimport androidx.compose.ui.graphics.graphicsLayer\nimport androidx.compose.ui.platform.LocalDensity\n','import androidx.compose.ui.graphics.Brush\nimport androidx.compose.ui.graphics.Color\nimport androidx.compose.ui.graphics.CompositingStrategy\nimport androidx.compose.ui.graphics.Path\nimport androidx.compose.ui.graphics.TransformOrigin\nimport androidx.compose.ui.graphics.graphicsLayer\nimport androidx.compose.ui.platform.LocalDensity\n')
    s=once(s,'import androidx.compose.ui.unit.dp\nimport androidx.compose.ui.unit.sp\nimport kotlinx.coroutines.delay\nimport kotlin.math.abs\nimport kotlin.math.cos\nimport kotlin.math.exp\n','import androidx.compose.ui.unit.dp\nimport androidx.compose.ui.unit.sp\nimport kotlinx.coroutines.delay\nimport kotlin.math.PI\nimport kotlin.math.sin\nimport kotlin.math.abs\nimport kotlin.math.cos\nimport kotlin.math.exp\n')
    s=once(s,"}\n\nprivate class Row(val line: Int, val gap: Boolean)\n\n/** how far (dp) the wheel's curve has slid a line that is two away from the one being sung */\nprivate val NEAR_SHIFT = (1f - cos(1f)) * 64f\n","}\n\nprivate class Row(val line: Int, val gap: Boolean)\n\n// Radial contours use corresponding points, so the outline itself can interpolate between\n// scallop counts instead of crossfading two different shapes. Deep enough to read at 8dp.\nprivate const val LYRIC_MARKER_POINTS = 96\nprivate val lyricMarkerProfiles = listOf(4 to 0.30f, 7 to 0.22f, 3 to 0.34f,\n    6 to 0.28f, 5 to 0.30f, 8 to 0.20f).map { (lobes, depth) ->\n    FloatArray(LYRIC_MARKER_POINTS) { i ->\n        val a = 2.0 * PI * i / LYRIC_MARKER_POINTS\n        1f - depth * (0.5f - 0.5f * cos(lobes * a).toFloat())\n    }\n}\nprivate val lyricMarkerCos = FloatArray(LYRIC_MARKER_POINTS) { i -> cos(2.0 * PI * i / LYRIC_MARKER_POINTS).toFloat() }\nprivate val lyricMarkerSin = FloatArray(LYRIC_MARKER_POINTS) { i -> sin(2.0 * PI * i / LYRIC_MARKER_POINTS).toFloat() }\nprivate fun lyricMarkerProfile(line: Int) = lyricMarkerProfiles[line.coerceAtLeast(0) % lyricMarkerProfiles.size]\nprivate class LyricMarkerMorph(val from: FloatArray, val to: FloatArray, val line: Int,\n    val startTurn: Float = 0f, val turn: Float = 0f)\n\n/** how far (dp) the wheel's curve has slid a line that is two away from the one being sung */\nprivate val NEAR_SHIFT = (1f - cos(1f)) * 64f\n")
    s=once(s,'    val fontSize = Cfg.lyricSize.use(); val center = Cfg.lyricAlign.use() == 1\n    val shift = Cfg.lyricShift.use().toLong()\n    val markerColor = accent\n    val markerTop = (12.dp + with(LocalDensity.current) { (fontSize * 1.22f).sp.toDp() } / 2f - 4.dp).coerceAtLeast(0.dp)\n    val markerShape = remember { playfulShape("lyric-active-line") }\n    val gutter = with(LocalDensity.current) { 18.dp.roundToPx() }\n    val posF = when (Cfg.lyricPos.use()) { 0 -> 0.27f; 2 -> 0.62f; else -> 0.42f }\n\n','    val fontSize = Cfg.lyricSize.use(); val center = Cfg.lyricAlign.use() == 1\n    val shift = Cfg.lyricShift.use().toLong()\n    val markerColor = accent\n    val markerBaseline = with(LocalDensity.current) { (12.dp + (fontSize * 1.22f).sp.toDp() / 2f).toPx() }\n    val markerMotion by Prefs.motion.collectAsState()\n    val markerPlayer = com.auraos.music.NativePlayer.state.collectAsState()\n    val markerPlaying by remember(markerPlayer) { derivedStateOf { markerPlayer.value.playing } }\n    val markerVisible = focus.gap < 0 && focus.main >= 0\n    val markerOpacity = animateFloatAsState(if (markerVisible) 1f else 0f,\n        if (markerMotion) tween(140) else androidx.compose.animation.core.snap(), label = "lyricMarkerOpacity")\n    // A single marker moves through the same row coordinates as the lyric carousel.\n    val markerRow = remember(lines) { Animatable(focusRow.toFloat()) }\n    val markerPhase = remember(lines) { Animatable(1f) }\n    var markerMorph by remember(lines) {\n        val line = focus.main.coerceAtLeast(0)\n        val shape = lyricMarkerProfile(line)\n        mutableStateOf(LyricMarkerMorph(shape, shape, line))\n    }\n    var markerSpin by remember(lines) { mutableFloatStateOf(0f) }\n    LaunchedEffect(focusRow, markerVisible, markerMotion, lines) {\n        if (markerVisible) {\n            if (!markerMotion) markerRow.snapTo(focusRow.toFloat())\n            else markerRow.animateTo(focusRow.toFloat(), tween(340, easing = Motion.EaseInOut))\n        }\n    }\n    LaunchedEffect(focus.main, markerMotion, lines) {\n        val line = focus.main\n        if (line < 0) return@LaunchedEffect\n        val target = lyricMarkerProfile(line)\n        if (!markerMotion) {\n            markerMorph = LyricMarkerMorph(target, target, line)\n            markerPhase.snapTo(1f)\n        } else if (markerMorph.line != line) {\n            // Retarget from the outline and angle currently on screen, including interrupted morphs.\n            val previous = markerMorph\n            val fraction = markerPhase.value.coerceIn(0f, 1f)\n            val current = FloatArray(LYRIC_MARKER_POINTS) { i -> previous.from[i] + (previous.to[i] - previous.from[i]) * fraction }\n            val angle = (previous.startTurn + previous.turn * fraction) % 360f\n            markerPhase.snapTo(0f)\n            markerMorph = LyricMarkerMorph(current, target, line, angle, 115f)\n            markerPhase.animateTo(1f, tween(380, easing = Motion.EaseInOut))\n        } else if (markerPhase.value < 1f) {\n            markerPhase.animateTo(1f, tween(380, easing = Motion.EaseInOut))\n        }\n    }\n    // Only drawing reads the continuously changing angle, not the lyric text or measurement.\n    LaunchedEffect(markerPlaying, markerMotion, markerVisible, lines) {\n        if (markerPlaying && markerMotion && markerVisible) {\n            var last = 0L\n            while (true) withFrameNanos { frame ->\n                if (last != 0L) markerSpin = (markerSpin + ((frame - last).coerceIn(0L, 50_000_000L) / 1_000_000_000f) * 60f) % 360f\n                last = frame\n            }\n        }\n    }\n    val gutter = with(LocalDensity.current) { 18.dp.roundToPx() }\n    val posF = when (Cfg.lyricPos.use()) { 0 -> 0.27f; 2 -> 0.62f; else -> 0.42f }\n\n')
    s=once(s,'                        else Text(ln.text.ifBlank { "♪" }, Modifier.fillMaxWidth(), color = Color.White, fontSize = fontSize.sp, fontWeight = W800, lineHeight = (fontSize * 1.22f).sp, letterSpacing = (-0.4).sp,\n                            textAlign = if (center) TextAlign.Center else TextAlign.Start, maxLines = 6)\n                    }\n                    if (focus.gap < 0 && focus.main == row.line) {\n                        // Existing 34dp gutter: the 8dp marker does not change text measurements.\n                        Box(Modifier.align(Alignment.TopStart).padding(start = 20.dp, top = markerTop).size(8.dp).background(markerColor, markerShape))\n                    }\n                }\n            }\n        }\n    }, modifier = Modifier.fillMaxSize().graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }.drawWithContent {\n','                        else Text(ln.text.ifBlank { "♪" }, Modifier.fillMaxWidth(), color = Color.White, fontSize = fontSize.sp, fontWeight = W800, lineHeight = (fontSize * 1.22f).sp, letterSpacing = (-0.4).sp,\n                            textAlign = if (center) TextAlign.Center else TextAlign.Start, maxLines = 6)\n                    }\n                }\n            }\n        }\n        // The last measurable is the only marker. Its size never changes the row measurements.\n        val markerPath = remember { Path() }\n        Canvas(Modifier.size(12.dp)) {\n            val opacity = markerOpacity.value.coerceIn(0f, 1f)\n            if (opacity > 0.001f) {\n                val shape = markerMorph\n                val f = markerPhase.value.coerceIn(0f, 1f)\n                val angle = if (markerMotion) (markerSpin + shape.startTurn + shape.turn * f) else 0f\n                val rad = angle * PI / 180.0\n                val ca = cos(rad).toFloat(); val sa = sin(rad).toFloat()\n                val radius = 4.dp.toPx()\n                markerPath.reset()\n                for (i in 0 until LYRIC_MARKER_POINTS) {\n                    val r = radius * (shape.from[i] + (shape.to[i] - shape.from[i]) * f)\n                    val x = this.center.x + r * (lyricMarkerCos[i] * ca - lyricMarkerSin[i] * sa)\n                    val y = this.center.y + r * (lyricMarkerCos[i] * sa + lyricMarkerSin[i] * ca)\n                    if (i == 0) markerPath.moveTo(x, y) else markerPath.lineTo(x, y)\n                }\n                markerPath.close()\n                drawPath(markerPath, markerColor, alpha = opacity)\n            }\n        }\n    }, modifier = Modifier.fillMaxSize().graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }.drawWithContent {\n')
    s=once(s,'        drawRect(Brush.horizontalGradient(0f to Color.Black, 0.96f to Color.Black, 1f to Color.Transparent), blendMode = BlendMode.DstIn)\n    }.scrollable(state = dragState, orientation = Orientation.Vertical, reverseDirection = false)\n    ) { ms, c ->\n        val ps = ms.map { it.measure(c.copy(minWidth = c.maxWidth + gutter * 2, maxWidth = c.maxWidth + gutter * 2, minHeight = 0, maxHeight = androidx.compose.ui.unit.Constraints.Infinity)) }\n        val h = c.maxHeight.toFloat()\n        val tops = FloatArray(ps.size); var acc = 0f\n        ps.forEachIndexed { i, p -> tops[i] = acc; acc += p.height }\n','        drawRect(Brush.horizontalGradient(0f to Color.Black, 0.96f to Color.Black, 1f to Color.Transparent), blendMode = BlendMode.DstIn)\n    }.scrollable(state = dragState, orientation = Orientation.Vertical, reverseDirection = false)\n    ) { ms, c ->\n        val ps = ms.dropLast(1).map { it.measure(c.copy(minWidth = c.maxWidth + gutter * 2, maxWidth = c.maxWidth + gutter * 2, minHeight = 0, maxHeight = androidx.compose.ui.unit.Constraints.Infinity)) }\n        val markerSize = 12.dp.roundToPx().coerceAtLeast(1)\n        val marker = ms.last().measure(androidx.compose.ui.unit.Constraints.fixed(markerSize, markerSize))\n        val h = c.maxHeight.toFloat()\n        val tops = FloatArray(ps.size); var acc = 0f\n        ps.forEachIndexed { i, p -> tops[i] = acc; acc += p.height }\n')
    s=once(s,'            fun anchor(k: Int) = h * posF - ps[k].height / 2f - tops[k]\n            val top = anchor(lo) + (anchor(hi) - anchor(lo)) * fr        // continuous: never jumps mid-move\n            ps.forEachIndexed { i, p -> val y = top + tops[i]; if (y < h && y + p.height > 0) p.placeRelative(-gutter, y.roundToInt()) }\n        }\n    }\n}\n',"            fun anchor(k: Int) = h * posF - ps[k].height / 2f - tops[k]\n            val top = anchor(lo) + (anchor(hi) - anchor(lo)) * fr        // continuous: never jumps mid-move\n            ps.forEachIndexed { i, p -> val y = top + tops[i]; if (y < h && y + p.height > 0) p.placeRelative(-gutter, y.roundToInt()) }\n            val mv = markerRow.value.coerceIn(0f, (ps.size - 1).toFloat())\n            val ml = mv.toInt(); val mh = min(ps.size - 1, ml + 1); val mf = mv - ml\n            fun markerAt(k: Int) = tops[k] + markerBaseline.coerceIn(0f, ps[k].height.toFloat())\n            val my = top + markerAt(ml) + (markerAt(mh) - markerAt(ml)) * mf - marker.height / 2f\n            // The carousel's gutter and scrolling coordinates are shared; no per-row marker can teleport.\n            if (my < h && my + marker.height > 0f) marker.placeRelative(0, my.roundToInt(), zIndex = 1f)\n        }\n    }\n}\n")
    return s


SMOOTH_VERSION = '2.29.5'
SMOOTH_NAME = 'The Cohesive Update'
SMOOTH_MARK = '// COHESIVE-2.29.5: isolate player rendering and defer offscreen work\n'
SMOOTH_NOTES = ['Smoother player opening: heavy visual effects and neighboring pages are deferred until the opening animation finishes.', 'Player spectrum samples update drawing only, rather than recomposing the entire player. Visualizer and fog run on a bounded 30 fps clock while navigation and gestures remain at display refresh rate.', 'Playback position no longer invalidates the entire player, cover, play controls or song swiper. Hidden lyric pages stop their timing and marker animation loops until visible again.', 'The library background pauses when completely covered by the player. Cover accent and palette extraction stay off the UI thread. Existing expressive shapes, visuals, momentum scrolling and lyric marker remain.']
SMOOTH_HASHES = {'PlayerUi.kt': '54c63dd66bf237a1b68ebbb8f1d79815e3a45bfa', 'NextActivity.kt': 'f3d99d3b63dd7f31d983966e3a424578fe9c57ff', 'LyricsCarousel.kt': 'a500f90fd469637c52e2be0013fd432c7568addc'}

def smooth_playerui(s):
    s=once(s,'/** the spectrum, polled only while something on screen draws it */\n@Composable\nfun rememberLevels(on: Boolean, bars: Int = 48, freeze: Boolean = false): State<FloatArray> {\n    val st = remember { mutableStateOf(FloatArray(bars)) }\n    val frozen by rememberUpdatedState(freeze)\n    LaunchedEffect(on) {\n        if (!on) { st.value = FloatArray(bars); return@LaunchedEffect }\n        NativePlayer.viz(true)\n        try {\n            val prev = FloatArray(bars)\n            while (isActive) {\n                if (frozen) { withFrameNanos { }; continue }   // paused: the last picture stays on screen\n                val b = NativePlayer.levels()\n                if (b != null && b.isNotEmpty()) {\n                    val n = minOf(b.size, 256); val out = FloatArray(bars)\n                    for (i in 0 until bars) {\n                        val a = Math.pow(n.toDouble(), i / bars.toDouble()).toInt().coerceIn(0, n - 1); val z = Math.pow(n.toDouble(), (i + 1) / bars.toDouble()).toInt().coerceIn(a + 1, n)\n                        var m = 0; for (k in a until z) m = max(m, b[k].toInt() and 255)\n                        out[i] = max(m / 255f, prev[i] * 0.91f); prev[i] = out[i]\n                    }\n                    st.value = out\n                }\n                withFrameNanos { }\n            }\n        } finally { NativePlayer.viz(VizHold.keep) }\n    }\n','/** the spectrum, polled only while something on screen draws it */\n@Composable\nfun rememberLevels(on: Boolean, bars: Int = 48, freeze: Boolean = false): State<FloatArray> {\n    // Spectrum work is intentionally independent of display refresh rate.\n    val st = remember(bars) { mutableStateOf(FloatArray(bars)) }\n    val frozen by rememberUpdatedState(freeze)\n    LaunchedEffect(on, bars) {\n        if (!on) { st.value = FloatArray(bars); return@LaunchedEffect }\n        NativePlayer.viz(true)\n        try {\n            val prev = FloatArray(bars)\n            var lastN = -1\n            val starts = IntArray(bars); val ends = IntArray(bars)\n            while (isActive) {\n                if (frozen) { delay(100); continue }   // paused: the last picture stays on screen\n                val b = NativePlayer.levels()\n                if (b != null && b.isNotEmpty()) {\n                    val n = minOf(b.size, 256); val out = FloatArray(bars)\n                    if (n != lastN) {\n                        lastN = n\n                        for (i in 0 until bars) {\n                            starts[i] = Math.pow(n.toDouble(), i / bars.toDouble()).toInt().coerceIn(0, n - 1)\n                            ends[i] = Math.pow(n.toDouble(), (i + 1) / bars.toDouble()).toInt().coerceIn(starts[i] + 1, n)\n                        }\n                    }\n                    for (i in 0 until bars) {\n                        val a = starts[i]; val z = ends[i]\n                        var m = 0; for (k in a until z) m = max(m, b[k].toInt() and 255)\n                        out[i] = max(m / 255f, prev[i] * 0.83f); prev[i] = out[i]\n                    }\n                    st.value = out\n                }\n                delay(33) // audio visualization ~30 fps; the UI and gestures still run at display refresh rate\n            }\n        } finally { NativePlayer.viz(VizHold.keep) }\n    }\n')
    s=once(s,' */\n@Composable\nfun SongSwiper(modifier: Modifier, gap: Dp = 16.dp, onDouble: (() -> Unit)? = null, onTap: (() -> Unit)? = null, curve: Boolean = false, content: @Composable (Song) -> Unit) {\n    val st by NativePlayer.state.collectAsState(); val q by Ctl.queue.collectAsState()\n    val rep by Prefs.repeat.collectAsState()\n    val i = st.index\n    val cur = q.getOrNull(i) ?: return\n    val prev = q.getOrNull(i - 1) ?: if (rep == 1) q.lastOrNull()?.takeIf { q.size > 1 } else null\n    val next = q.getOrNull(i + 1) ?: if (rep == 1) q.firstOrNull()?.takeIf { q.size > 1 } else null\n',' */\n@Composable\nfun SongSwiper(modifier: Modifier, gap: Dp = 16.dp, onDouble: (() -> Unit)? = null, onTap: (() -> Unit)? = null, curve: Boolean = false, content: @Composable (Song) -> Unit) {\n    val st = NativePlayer.state.collectAsState(); val q by Ctl.queue.collectAsState()\n    val rep by Prefs.repeat.collectAsState()\n    val i by remember(st) { derivedStateOf { st.value.index } }\n    val cur = q.getOrNull(i) ?: return\n    val prev = q.getOrNull(i - 1) ?: if (rep == 1) q.lastOrNull()?.takeIf { q.size > 1 } else null\n    val next = q.getOrNull(i + 1) ?: if (rep == 1) q.firstOrNull()?.takeIf { q.size > 1 } else null\n')
    s=once(s,' */\n@Composable\nfun PlayerPanel(cur: Song, onClose: () -> Unit) {\n    val st by NativePlayer.state.collectAsState()\n    val d = LocalDensity.current\n    val fv = Morph.f.value\n    val scr = Morph.screen; val mini = Morph.mini\n    val h = scr.height.coerceAtLeast(1f)\n    val top = h * (1f - fv)\n',' */\n@Composable\nfun PlayerPanel(cur: Song, onClose: () -> Unit) {\n    val d = LocalDensity.current\n    val fv = Morph.f.value.coerceIn(0f, 1f)\n    val scr = Morph.screen; val mini = Morph.mini\n    val h = scr.height.coerceAtLeast(1f)\n    val top = h * (1f - fv)\n')
    s=once(s,'            if (!grow) Box(Modifier.fillMaxWidth().padding(top = 8.dp).graphicsLayer { alpha = 1f - smooth(0.6f, 0.9f, fv) }, contentAlignment = Alignment.TopCenter) {\n                Box(Modifier.size(36.dp, 4.dp).clip(RoundedCornerShape(2.dp)).background(Color.White.copy(alpha = 0.35f)))\n            }\n        } else if (!Morph.carrying) Box(Modifier.fillMaxWidth().height(with(d) { mini.height.toDp() })) { MiniRow(cur, st, swipe = false) }\n    }\n    }\n}\n','            if (!grow) Box(Modifier.fillMaxWidth().padding(top = 8.dp).graphicsLayer { alpha = 1f - smooth(0.6f, 0.9f, fv) }, contentAlignment = Alignment.TopCenter) {\n                Box(Modifier.size(36.dp, 4.dp).clip(RoundedCornerShape(2.dp)).background(Color.White.copy(alpha = 0.35f)))\n            }\n        } else if (!Morph.carrying) Box(Modifier.fillMaxWidth().height(with(d) { mini.height.toDp() })) { MiniRow(cur, NativePlayer.state.collectAsState().value, swipe = false) }\n    }\n    }\n}\n')
    s=once(s,'@Composable\nfun FullPlayer(s: Song, fade: () -> Float, hideCover: Boolean, onClose: () -> Unit) {\n    val a = accent\n    val st by NativePlayer.state.collectAsState()\n    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()\n    val bgStyle = Cfg.bgStyle.use(); val vizStyle = Cfg.vizStyle.use(); val vizBars = Cfg.vizBars.use()\n    val live = motion && !saving\n','@Composable\nfun FullPlayer(s: Song, fade: () -> Float, hideCover: Boolean, onClose: () -> Unit) {\n    val a = accent\n    val playing = rememberPlayerPlaying()\n    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()\n    val bgStyle = Cfg.bgStyle.use(); val vizStyle = Cfg.vizStyle.use(); val vizBars = Cfg.vizBars.use()\n    val live = motion && !saving\n')
    s=once(s,"    // Observe: the lyrics page turns into a big visualizer (it is drawn even when the background visualizer is switched off)\n    val observe = Cfg.observe.use() && NpState.page.intValue == 0 && !land\n    val keepViz by Prefs.vizPaused.collectAsState()\n    val levels by rememberLevels(live && (st.playing || keepViz) && (bgStyle == 0 || vizStyle != 4 || observe), vizBars, freeze = !st.playing)\n    val ctxD = LocalContext.current\n    // the cover's colours are there from the very first frame (worked out ahead of time; if not, off the main thread), so the player\n    // fades in already coloured instead of black\n","    // Observe: the lyrics page turns into a big visualizer (it is drawn even when the background visualizer is switched off)\n    val observe = Cfg.observe.use() && NpState.page.intValue == 0 && !land\n    val keepViz by Prefs.vizPaused.collectAsState()\n    // Read spectrum samples in the canvas, never in FullPlayer's composition.\n    val settledOpen by remember { derivedStateOf { Morph.f.value >= 0.995f && !Morph.carrying && !Morph.closing } }\n    var ready by remember { mutableStateOf(false) }\n    LaunchedEffect(settledOpen) {\n        if (!settledOpen) { ready = false; return@LaunchedEffect }\n        delay(180)\n        ready = true\n    }\n    val levels = rememberLevels(ready && live && (playing || keepViz) && (bgStyle == 0 || vizStyle != 4 || observe), vizBars, freeze = !playing)\n    val spectrum: () -> FloatArray = remember(levels) { { levels.value } }\n    val ctxD = LocalContext.current\n    // the cover's colours are there from the very first frame (worked out ahead of time; if not, off the main thread), so the player\n    // fades in already coloured instead of black\n")
    s=once(s,'    val c1 = pal?.first ?: a; val c2 = pal?.second ?: a\n    // the first frames of the opening only draw what is cheap; the blurred cover, fog, visualizer and the neighbouring pages\n    // are added once the panel is nearly open, so nothing heavy is built while it is moving\n    var ready by remember { mutableStateOf(false) }\n    LaunchedEffect(Unit) { snapshotFlow { Morph.f.value >= 0.86f }.first { it }; ready = true }\n    LaunchedEffect(live, vizStyle, bgStyle) {\n        Diag.log("player: ${Tasks.motionWhy(ctxD)} · background=$bgStyle visualizer=$vizStyle bars=$vizBars")\n    }\n','    val c1 = pal?.first ?: a; val c2 = pal?.second ?: a\n    // the first frames of the opening only draw what is cheap; the blurred cover, fog, visualizer and the neighbouring pages\n    // are added once the panel is nearly open, so nothing heavy is built while it is moving\n    LaunchedEffect(live, vizStyle, bgStyle) {\n        Diag.log("player: ${Tasks.motionWhy(ctxD)} · background=$bgStyle visualizer=$vizStyle bars=$vizBars")\n    }\n')
    s=once(s,'        }\n        // the moving fog and the visualizer melt in over the colours that are already there (nothing pops in)\n        if (ready && live && bgStyle == 0) FadeIn(900) {\n            Fog(s, levels, st.playing)\n            Box(Modifier.fillMaxSize().background(Brush.radialGradient(listOf(Color.Transparent, Color.Black.copy(alpha = 0.35f)))))\n        }\n        if (ready && live && (vizStyle != 4 || observe)) FadeIn(700) {\n            val hf by animateFloatAsState(if (observe) 0.8f else Cfg.vizHeight.use(), spring(0.85f, 140f), label = "vizh")\n            val boost by animateFloatAsState(if (observe) 1f else 0f, Motion.effects(), label = "vizb")\n            VizBg(levels, if (Cfg.vizColor.use() == 1) (c1) else a, Modifier.fillMaxWidth().fillMaxHeight(hf).align(Alignment.BottomCenter), boost)\n        }\n      }\n      if (land) NpLand(s, fade, hideCover, onClose) else NpPages(s, fade, ready, hideCover, onClose)\n','        }\n        // the moving fog and the visualizer melt in over the colours that are already there (nothing pops in)\n        if (ready && live && bgStyle == 0) FadeIn(900) {\n            Fog(spectrum, playing, c1, c2)\n            Box(Modifier.fillMaxSize().background(Brush.radialGradient(listOf(Color.Transparent, Color.Black.copy(alpha = 0.35f)))))\n        }\n        if (ready && live && (vizStyle != 4 || observe)) FadeIn(700) {\n            val hf by animateFloatAsState(if (observe) 0.8f else Cfg.vizHeight.use(), spring(0.85f, 140f), label = "vizh")\n            val boost by animateFloatAsState(if (observe) 1f else 0f, Motion.effects(), label = "vizb")\n            VizBg(spectrum, if (Cfg.vizColor.use() == 1) (c1) else a, Modifier.fillMaxWidth().fillMaxHeight(hf).align(Alignment.BottomCenter), boost)\n        }\n      }\n      if (land) NpLand(s, fade, hideCover, onClose) else NpPages(s, fade, ready, hideCover, onClose)\n')
    s=once(s,"/** the song's cover: swipe to skip, tap to turn it over, double-tap to like. Fills what it's given (up to [maxSide]). */\n@Composable\nprivate fun NpCover(s: Song, hideCover: Boolean, maxSide: Dp, swipeToPages: Boolean = false) {\n    val st by NativePlayer.state.collectAsState()\n    val shape = Cfg.coverShape.use(); val rad = Cfg.coverRadius.use(); val csz = Cfg.coverSize.use()\n    val cs: Shape = when (shape) { 1 -> CircleShape; 2 -> RoundedCornerShape(2.dp); 3 -> playfulShape(s.cover.ifEmpty { s.album.ifEmpty { s.title } }); else -> RoundedCornerShape(rad.dp) }\n    var heart by remember { mutableStateOf(false) }\n","/** the song's cover: swipe to skip, tap to turn it over, double-tap to like. Fills what it's given (up to [maxSide]). */\n@Composable\nprivate fun NpCover(s: Song, hideCover: Boolean, maxSide: Dp, swipeToPages: Boolean = false) {\n    val playing = rememberPlayerPlaying()\n    val shape = Cfg.coverShape.use(); val rad = Cfg.coverRadius.use(); val csz = Cfg.coverSize.use()\n    val cs: Shape = when (shape) { 1 -> CircleShape; 2 -> RoundedCornerShape(2.dp); 3 -> playfulShape(s.cover.ifEmpty { s.album.ifEmpty { s.title } }); else -> RoundedCornerShape(rad.dp) }\n    var heart by remember { mutableStateOf(false) }\n")
    s=once(s,'        var flipped by remember(s.id) { mutableStateOf(false) }\n        val rot by animateFloatAsState(if (flipped) 180f else 0f, Motion.spatialSlow(), label = "flip")\n        val dens = LocalDensity.current.density\n        Box(Modifier.size(side).graphicsLayer { alpha = if (hideCover) 0f else 1f; val k = if (st.playing) 1f else 0.92f; scaleX = k; scaleY = k; rotationY = rot; cameraDistance = 14f * dens }, contentAlignment = Alignment.Center) {\n            val plain = swipeToPages && Cfg.coverSwipe.use() == 1\n            if (rot <= 90f && plain) Box(Modifier.fillMaxSize().coverShadow(50.dp, cs).pointerInput(s.id) { detectTapGestures(onDoubleTap = { if (!Store.isFav(s.id)) Store.toggleFav(s.id); Hap.success(); heart = true }, onTap = { Hap.soft(); flipped = true }) }) { Art(s.cover, null, Modifier.fillMaxSize(), cs, phName = s.album) }\n            else if (rot <= 90f) SongSwiper(Modifier.fillMaxSize(), 28.dp, onDouble = { if (!Store.isFav(s.id)) Store.toggleFav(s.id); Hap.success(); heart = true },\n','        var flipped by remember(s.id) { mutableStateOf(false) }\n        val rot by animateFloatAsState(if (flipped) 180f else 0f, Motion.spatialSlow(), label = "flip")\n        val dens = LocalDensity.current.density\n        Box(Modifier.size(side).graphicsLayer { alpha = if (hideCover) 0f else 1f; val k = if (playing) 1f else 0.92f; scaleX = k; scaleY = k; rotationY = rot; cameraDistance = 14f * dens }, contentAlignment = Alignment.Center) {\n            val plain = swipeToPages && Cfg.coverSwipe.use() == 1\n            if (rot <= 90f && plain) Box(Modifier.fillMaxSize().coverShadow(50.dp, cs).pointerInput(s.id) { detectTapGestures(onDoubleTap = { if (!Store.isFav(s.id)) Store.toggleFav(s.id); Hap.success(); heart = true }, onTap = { Hap.soft(); flipped = true }) }) { Art(s.cover, null, Modifier.fillMaxSize(), cs, phName = s.album) }\n            else if (rot <= 90f) SongSwiper(Modifier.fillMaxSize(), 28.dp, onDouble = { if (!Store.isFav(s.id)) Store.toggleFav(s.id); Hap.success(); heart = true },\n')
    s=once(s,'private fun NpControls(playSize: Dp, modifier: Modifier) {\n    val ctx = LocalContext.current\n    val a = accent\n    val st by NativePlayer.state.collectAsState()\n    val rep by Prefs.repeat.collectAsState(); val shuf by Prefs.shuffle.collectAsState()\n    val style = Cfg.playStyle.use()\n    Row(modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {\n','private fun NpControls(playSize: Dp, modifier: Modifier) {\n    val ctx = LocalContext.current\n    val a = accent\n    val playing = rememberPlayerPlaying()\n    val rep by Prefs.repeat.collectAsState(); val shuf by Prefs.shuffle.collectAsState()\n    val style = Cfg.playStyle.use()\n    Row(modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {\n')
    s=once(s,'        val bg = if (style == 0 || style == 1) a else Color.Transparent\n        val fg = if (style == 2) Color.White else C.onAccent\n        // like the desktop: a soft square while paused that blooms into a slowly turning cookie while it plays\n        val morph by rememberMorph(st.playing); val spin by rememberSpin(st.playing)\n        val shp = MorphShape(morph.coerceIn(0f, 1.2f))\n        Box(Modifier.size(playSize).scale(pps), contentAlignment = Alignment.Center) {\n            // a soft glow behind it (drawn, not a system shadow: a shadow that follows a shape changing every frame is heavy on the GPU)\n','        val bg = if (style == 0 || style == 1) a else Color.Transparent\n        val fg = if (style == 2) Color.White else C.onAccent\n        // like the desktop: a soft square while paused that blooms into a slowly turning cookie while it plays\n        val morph by rememberMorph(playing); val spin by rememberSpin(playing && LocalPlayerPageActive.current)\n        val shp = MorphShape(morph.coerceIn(0f, 1.2f))\n        Box(Modifier.size(playSize).scale(pps), contentAlignment = Alignment.Center) {\n            // a soft glow behind it (drawn, not a system shadow: a shadow that follows a shape changing every frame is heavy on the GPU)\n')
    s=once(s,'            Box(Modifier.matchParentSize().graphicsLayer { rotationZ = spin }.clip(shp).background(bg)\n                .then(if (style == 2) Modifier.border(2.5.dp, Color.White, shp) else Modifier))\n            Box(Modifier.matchParentSize().clip(CircleShape).clickable(ppSrc, null) { Hap.press(); NativePlayer.toggle() }, contentAlignment = Alignment.Center) {\n                Icon(if (st.playing) Ic.Pause else Ic.Play, size = playSize * 0.45f, tint = fg)\n            }\n        }\n        IB(Ic.Next, size = 28.dp) { NativePlayer.next() }\n        IB(if (rep == 2) Ic.RepeatOne else Ic.Repeat, if (rep > 0) a else Color.White.copy(alpha = 0.55f), 22.dp) { Ctl.cycleRepeat() }\n    }\n}\n\n/** the player in portrait: lyrics are one swipe to the left of it, and the artist is one swipe to the right */\n','            Box(Modifier.matchParentSize().graphicsLayer { rotationZ = spin }.clip(shp).background(bg)\n                .then(if (style == 2) Modifier.border(2.5.dp, Color.White, shp) else Modifier))\n            Box(Modifier.matchParentSize().clip(CircleShape).clickable(ppSrc, null) { Hap.press(); NativePlayer.toggle() }, contentAlignment = Alignment.Center) {\n                Icon(if (playing) Ic.Pause else Ic.Play, size = playSize * 0.45f, tint = fg)\n            }\n        }\n        IB(Ic.Next, size = 28.dp) { NativePlayer.next() }\n        IB(if (rep == 2) Ic.RepeatOne else Ic.Repeat, if (rep > 0) a else Color.White.copy(alpha = 0.55f), 22.dp) { Ctl.cycleRepeat() }\n    }\n}\n\n// Kept-alive pager neighbors retain their layout but do not run invisible lyric clocks.\nval LocalPlayerPageActive = compositionLocalOf { true }\n@Composable\ninternal fun rememberPlayerPlaying(): Boolean {\n    val state = NativePlayer.state.collectAsState()\n    val playing by remember(state) { derivedStateOf { state.value.playing } }\n    return playing\n}\n\n/** the player in portrait: lyrics are one swipe to the left of it, and the artist is one swipe to the right */\n')
    s=once(s,'    val a = accent\n    val pager = androidx.compose.foundation.pager.rememberPagerState(initialPage = 1) { 3 }\n    val scope = rememberCoroutineScope()\n    val go: (Int) -> Unit = { p -> scope.launch { pager.slideTo(p) } }\n    var last by remember { mutableStateOf(1) }\n    LaunchedEffect(pager.settledPage) { if (pager.settledPage != last) { last = pager.settledPage; Hap.soft() } }\n    LaunchedEffect(pager) { snapshotFlow { pager.currentPage }.collect { NpState.page.intValue = it } }\n    DisposableEffect(Unit) { onDispose { NpState.page.intValue = 1 } }\n    Box(Modifier.fillMaxSize()) {\n        Box(Modifier.fillMaxSize().graphicsLayer { alpha = fade() }) {\n            androidx.compose.foundation.pager.HorizontalPager(pager, Modifier.fillMaxSize(), beyondViewportPageCount = if (ready) 1 else 0) { page ->\n                Box(Modifier.fillMaxSize().graphicsLayer {\n                    val off = kotlin.math.abs(pager.currentPage - page + pager.currentPageOffsetFraction).coerceIn(0f, 1f)\n                    alpha = 1f - 0.65f * off; val k = 1f - 0.04f * off; scaleX = k; scaleY = k\n                }) {\n                    when (page) { 0 -> NpLyricsPage(s, onClose, go); 1 -> NpPortrait(s, hideCover, onClose, go); else -> NpArtistPage(s, onClose, go) }\n                }\n            }\n        }\n','    val a = accent\n    val pager = androidx.compose.foundation.pager.rememberPagerState(initialPage = 1) { 3 }\n    val scope = rememberCoroutineScope()\n    val go: (Int) -> Unit = remember(pager, scope) { { p -> scope.launch { pager.slideTo(p) }; Unit } }\n    var warmed by remember { mutableStateOf(false) }\n    LaunchedEffect(ready) { if (ready) { delay(250); warmed = true } }\n    var last by remember { mutableStateOf(1) }\n    LaunchedEffect(pager.settledPage) { if (pager.settledPage != last) { last = pager.settledPage; Hap.soft() } }\n    LaunchedEffect(pager) { snapshotFlow { pager.currentPage }.collect { NpState.page.intValue = it } }\n    DisposableEffect(Unit) { onDispose { NpState.page.intValue = 1 } }\n    Box(Modifier.fillMaxSize()) {\n        Box(Modifier.fillMaxSize().graphicsLayer { alpha = fade() }) {\n            androidx.compose.foundation.pager.HorizontalPager(pager, Modifier.fillMaxSize(), beyondViewportPageCount = if (warmed) 1 else 0) { page ->\n                Box(Modifier.fillMaxSize().graphicsLayer {\n                    val off = kotlin.math.abs(pager.currentPage - page + pager.currentPageOffsetFraction).coerceIn(0f, 1f)\n                    alpha = 1f - 0.65f * off; val k = 1f - 0.04f * off; scaleX = k; scaleY = k\n                }) {\n                    val active by remember(pager, page) { derivedStateOf { pager.currentPage == page || (pager.isScrollInProgress && pager.targetPage == page) } }\n                    CompositionLocalProvider(LocalPlayerPageActive provides active) {\n                        when (page) { 0 -> NpLyricsPage(s, onClose, go); 1 -> NpPortrait(s, hideCover, onClose, go); else -> NpArtistPage(s, onClose, go) }\n                    }\n                }\n            }\n        }\n')
    s=once(s,'    val busy by ForcedAligner.busyId.collectAsState(); val waiting by ForcedAligner.waiting.collectAsState(); val failedIds by ForcedAligner.failed.collectAsState()\n    val progress by ForcedAligner.progress.collectAsState()\n    val syncing = busy == s.id || s.id in waiting\n    LaunchedEffect(s.id, v, l?.synced?.size) { if (l != null && l.synced.isNotEmpty() && !l.instrumental) ForcedAligner.startNow(s) }\n    val timed = remember(s.id, v, syncing) { ForcedAligner.isTimed(s) }\n    var sawSync by remember(s.id) { mutableStateOf(false) }\n    var justDone by remember(s.id) { mutableStateOf(false) }\n','    val busy by ForcedAligner.busyId.collectAsState(); val waiting by ForcedAligner.waiting.collectAsState(); val failedIds by ForcedAligner.failed.collectAsState()\n    val progress by ForcedAligner.progress.collectAsState()\n    val syncing = busy == s.id || s.id in waiting\n    val pageActive = LocalPlayerPageActive.current\n    LaunchedEffect(s.id, v, l?.synced?.size, pageActive) { if (pageActive && l != null && l.synced.isNotEmpty() && !l.instrumental) ForcedAligner.startNow(s) }\n    val timed = remember(s.id, v, syncing) { ForcedAligner.isTimed(s) }\n    var sawSync by remember(s.id) { mutableStateOf(false) }\n    var justDone by remember(s.id) { mutableStateOf(false) }\n')
    s=once(s,' */\n@Composable\nfun Fog(s: Song, levels: FloatArray, playing: Boolean) {\n    val pal = remember(s.cover) { (if (s.cover.isNotEmpty()) Accents.pal(Store.coverFile(s.cover)) else null) ?: (Color(150, 110, 140) to Color(70, 70, 95)) }\n    val ca by animateColorAsState(pal.first, tween(1500), label = "fa"); val cb by animateColorAsState(pal.second, tween(1500), label = "fb")\n    var t by remember { mutableStateOf(0f) }\n    val st = remember { FloatArray(5) }       // bassS, avg, flash, fx, fy\n    LaunchedEffect(Unit) { val t0 = System.nanoTime(); while (true) { withFrameNanos { n -> t = (n - t0) / 1e9f } } }\n    Canvas(Modifier.fillMaxSize().graphicsLayer { compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen }) {\n        val bass = if (playing && levels.isNotEmpty()) levels.take(4).average().toFloat() else 0f\n        st[0] += (bass - st[0]) * 0.25f\n        val spike = bass - st[1]; st[1] += (bass - st[1]) * 0.06f\n        if (playing && spike > 0.13f && bass > 0.42f && st[2] < 0.25f) { st[2] = minOf(1f, 0.55f + spike * 2.2f); st[3] = 0.15f + Math.random().toFloat() * 0.7f; st[4] = 0.08f + Math.random().toFloat() * 0.55f }\n',' */\n@Composable\nfun Fog(s: Song, levels: FloatArray, playing: Boolean) {\n    val f = remember(s.cover) { s.cover.takeIf { it.isNotEmpty() }?.let { Store.coverFile(it) } }\n    val pal by produceState(Accents.palCached(f), f) { if (value == null && f != null) value = withContext(Dispatchers.Default) { Accents.pal(f) } }\n    Fog({ levels }, playing, pal?.first ?: Color(150, 110, 140), pal?.second ?: Color(70, 70, 95))\n}\n\n@Composable\nprivate fun Fog(spectrum: () -> FloatArray, playing: Boolean, first: Color, second: Color) {\n    val ca by animateColorAsState(first, tween(1500), label = "fa"); val cb by animateColorAsState(second, tween(1500), label = "fb")\n    var t by remember { mutableStateOf(0f) }\n    val st = remember { FloatArray(5) }       // bassS, avg, flash, fx, fy\n    LaunchedEffect(Unit) { val t0 = System.nanoTime(); while (true) { t = (System.nanoTime() - t0) / 1e9f; delay(33) } }\n    Canvas(Modifier.fillMaxSize().graphicsLayer { compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen }) {\n        val levels = spectrum()\n        val count = minOf(4, levels.size)\n        var sum = 0f; for (i in 0 until count) sum += levels[i]\n        val bass = if (playing && count > 0) sum / count else 0f\n        st[0] += (bass - st[0]) * 0.25f\n        val spike = bass - st[1]; st[1] += (bass - st[1]) * 0.06f\n        if (playing && spike > 0.13f && bass > 0.42f && st[2] < 0.25f) { st[2] = minOf(1f, 0.55f + spike * 2.2f); st[3] = 0.15f + Math.random().toFloat() * 0.7f; st[4] = 0.08f + Math.random().toFloat() * 0.55f }\n')
    s=once(s,'\n/** the full-screen visualizer behind the player: bars, mirror, wave or dots, in the colour you chose (Customize) */\n@Composable\nfun VizBg(levels: FloatArray, color: Color, modifier: Modifier, boost: Float = 0f) {\n    val style = Cfg.vizStyle.use(); val colMode = Cfg.vizColor.use(); val op = Cfg.vizOpacity.use()\n    Canvas(modifier.graphicsLayer { alpha = op + (1f - op) * boost; compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen }) {\n        val n = levels.size.coerceAtLeast(1); val bw = size.width / n\n        fun col(i: Int): Color = when (colMode) { 2 -> Color.hsv((i * 360f / n + 0f) % 360f, 0.55f, 1f); 3 -> Color.White; else -> color }\n        for (i in 0 until n) {\n','\n/** the full-screen visualizer behind the player: bars, mirror, wave or dots, in the colour you chose (Customize) */\n@Composable\nfun VizBg(levels: FloatArray, color: Color, modifier: Modifier, boost: Float = 0f) = VizBg({ levels }, color, modifier, boost)\n\n@Composable\nprivate fun VizBg(spectrum: () -> FloatArray, color: Color, modifier: Modifier, boost: Float = 0f) {\n    val style = Cfg.vizStyle.use(); val colMode = Cfg.vizColor.use(); val op = Cfg.vizOpacity.use()\n    Canvas(modifier.graphicsLayer { alpha = op + (1f - op) * boost; compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.Offscreen }) {\n        val levels = spectrum()\n        val n = levels.size.coerceAtLeast(1); val bw = size.width / n\n        fun col(i: Int): Color = when (colMode) { 2 -> Color.hsv((i * 360f / n + 0f) % 360f, 0.55f, 1f); 3 -> Color.White; else -> color }\n        for (i in 0 until n) {\n')
    return s

def smooth_nextactivity(s):
    s=once(s,"        val cur = q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s }\n        // the whole app takes the playing song's cover colour (like --accent)\n        val follow by Prefs.coverAccent.collectAsState(); val fixed by Prefs.accent.collectAsState()\n        val fromCover = remember(cur?.cover) { cur?.cover?.takeIf { it.isNotEmpty() }?.let { Accents.of(Store.coverFile(it)) } }\n        val wall by Prefs.wallAccent.collectAsState()\n        val ctx = androidx.compose.ui.platform.LocalContext.current\n        // Material You: the colour Android picked from the wallpaper (Android 12+)\n","        val cur = q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s }\n        // the whole app takes the playing song's cover colour (like --accent)\n        val follow by Prefs.coverAccent.collectAsState(); val fixed by Prefs.accent.collectAsState()\n        val coverId = cur?.cover\n        val fromCover by produceState<androidx.compose.ui.graphics.Color?>(null, coverId, follow) {\n            if (!follow || coverId.isNullOrEmpty()) { value = null; return@produceState }\n            value = withContext(Dispatchers.Default) { Accents.of(Store.coverFile(coverId)) }\n        }\n        val wall by Prefs.wallAccent.collectAsState()\n        val ctx = androidx.compose.ui.platform.LocalContext.current\n        // Material You: the colour Android picked from the wallpaper (Android 12+)\n")
    s=once(s,'    LaunchedEffect(pager.settledPage, pager.isScrollInProgress) { if (!pager.isScrollInProgress) Pager.user.value = false }\n    LaunchedEffect(pager.settledPage, pager.isScrollInProgress) { if (!pager.isScrollInProgress && Nav.tab.value != pager.settledPage) { Nav.tab.value = pager.settledPage; Hap.tick() } }   // only where a swipe lands\n    Box(Modifier.fillMaxSize().background(C.bg)) {\n        Aurora(motion && !saving)\n        ShapesBg(Modifier.fillMaxSize())\n        val leavesOn = Cfg.leaves.use() && motion && !saving\n        LeafClockDriver(leavesOn)\n        if (leavesOn && Nav.stack.isEmpty()) FallingLeaves()\n        val land = isLand()\n','    LaunchedEffect(pager.settledPage, pager.isScrollInProgress) { if (!pager.isScrollInProgress) Pager.user.value = false }\n    LaunchedEffect(pager.settledPage, pager.isScrollInProgress) { if (!pager.isScrollInProgress && Nav.tab.value != pager.settledPage) { Nav.tab.value = pager.settledPage; Hap.tick() } }   // only where a swipe lands\n    Box(Modifier.fillMaxSize().background(C.bg)) {\n        val playerCoversLibrary by remember { derivedStateOf { Morph.f.value >= 0.995f && !Morph.closing && !Morph.carrying } }\n        // Once the opaque player covers the library, stop hidden seasonal/background animation work.\n        Aurora(motion && !saving && !playerCoversLibrary)\n        if (!playerCoversLibrary) ShapesBg(Modifier.fillMaxSize())\n        val leavesOn = Cfg.leaves.use() && motion && !saving && !playerCoversLibrary\n        LeafClockDriver(leavesOn)\n        if (leavesOn && Nav.stack.isEmpty()) FallingLeaves()\n        val land = isLand()\n')
    s=once(s,'            }\n        }\n        if (land) LandDock(cur, Nav.tab.value, { i -> Hap.tick(); Nav.stack.clear(); Nav.tab.value = i }) { full = true }\n        if (cur != null && Morph.f.value > 0.001f) PlayerPanel(cur) { full = false }\n        if (cur != null && Morph.carrying) FloatingMini(cur)\n        OnboardingOverlay()\n        SheetHost()\n','            }\n        }\n        if (land) LandDock(cur, Nav.tab.value, { i -> Hap.tick(); Nav.stack.clear(); Nav.tab.value = i }) { full = true }\n        val panelVisible by remember { derivedStateOf { Morph.f.value > 0.001f } }\n        if (cur != null && panelVisible) PlayerPanel(cur) { full = false }\n        if (cur != null && Morph.carrying) FloatingMini(cur)\n        OnboardingOverlay()\n        SheetHost()\n')
    return s

def smooth_lyricscarousel(s):
    s=once(s,'    val rowOfLine = remember(rows) { IntArray(n + 1) { 0 }.also { a -> rows.forEachIndexed { r, row -> if (!row.gap) a[row.line] = r } } }\n    val rowOfGap = remember(rows) { IntArray(n + 1) { 0 }.also { a -> rows.forEachIndexed { r, row -> if (row.gap) a[row.line] = r } } }\n    var tick by remember { mutableLongStateOf(live()) }\n    LaunchedEffect(Unit) { while (true) { tick = live(); delay(100) } }\n    val focus by remember(lines, gaps) { derivedStateOf { LyricTiming.focus(lines, gaps, tick + 200) } }\n    val focusRow = if (focus.gap >= 0) rowOfGap[focus.gap.coerceIn(0, n)] else rowOfLine[max(focus.main, 0).coerceIn(0, n)]\n\n','    val rowOfLine = remember(rows) { IntArray(n + 1) { 0 }.also { a -> rows.forEachIndexed { r, row -> if (!row.gap) a[row.line] = r } } }\n    val rowOfGap = remember(rows) { IntArray(n + 1) { 0 }.also { a -> rows.forEachIndexed { r, row -> if (row.gap) a[row.line] = r } } }\n    var tick by remember { mutableLongStateOf(live()) }\n    val pageActive = LocalPlayerPageActive.current\n    LaunchedEffect(pageActive, lines) { if (pageActive) while (true) { tick = live(); delay(100) } }\n    val focus by remember(lines, gaps) { derivedStateOf { LyricTiming.focus(lines, gaps, tick + 200) } }\n    val focusRow = if (focus.gap >= 0) rowOfGap[focus.gap.coerceIn(0, n)] else rowOfLine[max(focus.main, 0).coerceIn(0, n)]\n\n')
    s=once(s,'        }\n    }\n    // Only drawing reads the continuously changing angle, not the lyric text or measurement.\n    LaunchedEffect(markerPlaying, markerMotion, markerVisible, lines) {\n        if (markerPlaying && markerMotion && markerVisible) {\n            var last = 0L\n            while (true) withFrameNanos { frame ->\n                if (last != 0L) markerSpin = (markerSpin + ((frame - last).coerceIn(0L, 50_000_000L) / 1_000_000_000f) * 60f) % 360f\n','        }\n    }\n    // Only drawing reads the continuously changing angle, not the lyric text or measurement.\n    LaunchedEffect(markerPlaying, markerMotion, markerVisible, lines, pageActive) {\n        if (pageActive && markerPlaying && markerMotion && markerVisible) {\n            var last = 0L\n            while (true) withFrameNanos { frame ->\n                if (last != 0L) markerSpin = (markerSpin + ((frame - last).coerceIn(0L, 50_000_000L) / 1_000_000_000f) * 60f) % 360f\n')
    s=once(s,'private fun LiveLine(line: Online.Line, now: () -> Long, fontSize: Float, center: Boolean, shift: Long) {\n    val sh by rememberUpdatedState(shift)\n    val t = remember { mutableLongStateOf(now() + 50 + shift) }\n    LaunchedEffect(line) { while (true) androidx.compose.runtime.withFrameNanos { t.longValue = now() + 50 + sh } }\n    val ws = line.words\n    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = if (center) Arrangement.Center else Arrangement.Start, verticalArrangement = Arrangement.spacedBy((fontSize * 0.06f).dp)) {\n        ws.forEachIndexed { i, w ->\n','private fun LiveLine(line: Online.Line, now: () -> Long, fontSize: Float, center: Boolean, shift: Long) {\n    val sh by rememberUpdatedState(shift)\n    val t = remember { mutableLongStateOf(now() + 50 + shift) }\n    val pageActive = LocalPlayerPageActive.current\n    val playing = rememberPlayerPlaying()\n    LaunchedEffect(line, pageActive, playing) {\n        if (pageActive) while (true) {\n            if (playing) androidx.compose.runtime.withFrameNanos { t.longValue = now() + 50 + sh }\n            else { t.longValue = now() + 50 + sh; delay(100) }\n        }\n    }\n    val ws = line.words\n    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = if (center) Arrangement.Center else Arrangement.Start, verticalArrangement = Arrangement.spacedBy((fontSize * 0.06f).dp)) {\n        ws.forEachIndexed { i, w ->\n')
    s=once(s,'@Composable\nprivate fun GapDots(range: LongRange, live: Boolean, done: Boolean, now: () -> Long, center: Boolean) {\n    val t = remember { mutableLongStateOf(0L) }\n    if (live) LaunchedEffect(range) { while (true) androidx.compose.runtime.withFrameNanos { t.longValue = now() + 50 } }\n    Box(Modifier.fillMaxWidth(), contentAlignment = if (center) Alignment.Center else Alignment.CenterStart) {\n        Canvas(Modifier.padding(vertical = 12.dp).size(88.dp, 24.dp)) {\n            val p = if (live) ((t.longValue - range.first).toFloat() / max(500L, range.last - range.first)).coerceIn(0f, 1f) else if (done) 1f else 0f\n','@Composable\nprivate fun GapDots(range: LongRange, live: Boolean, done: Boolean, now: () -> Long, center: Boolean) {\n    val t = remember { mutableLongStateOf(0L) }\n    val pageActive = LocalPlayerPageActive.current\n    val playing = rememberPlayerPlaying()\n    if (live && pageActive) LaunchedEffect(range, playing) {\n        while (true) {\n            if (playing) androidx.compose.runtime.withFrameNanos { t.longValue = now() + 50 }\n            else { t.longValue = now() + 50; delay(100) }\n        }\n    }\n    Box(Modifier.fillMaxWidth(), contentAlignment = if (center) Alignment.Center else Alignment.CenterStart) {\n        Canvas(Modifier.padding(vertical = 12.dp).size(88.dp, 24.dp)) {\n            val p = if (live) ((t.longValue - range.first).toFloat() / max(500L, range.last - range.first)).coerceIn(0f, 1f) else if (done) 1f else 0f\n')
    return s

SMOOTH_FUNCS = {'PlayerUi.kt': smooth_playerui, 'NextActivity.kt': smooth_nextactivity, 'LyricsCarousel.kt': smooth_lyricscarousel}

SWIPE_VERSION = '2.29.6'
SWIPE_NAME = 'The Cohesive Update'
SWIPE_MARK = '// COHESIVE-2.29.6: atomic song swipe handoff and stable artwork slots\n'
SWIPE_NOTES = [
    'Fixed a timing race that could flash another song’s artwork and title when swiping the media bar to skip tracks.',
    'The incoming song keeps its artwork identity as it moves into the current slot. Swipe position resets atomically with the queue index, including repeat wraparound and duplicate tracks.',
    'Stale gesture animations are cancelled when playback changes tracks. The original swipe motion, haptics, progressive artwork loading and previous performance improvements remain intact.'
]

def swipe_player(s):
    start=s.index('fun SongSwiper(')
    end=s.index("/** the media bar's row",start)
    block=s[start:end]
    block=once(block,'    val scope = rememberCoroutineScope()\n    val dx = remember { Animatable(0f) }\n    var w by remember { mutableStateOf(1f) }\n    val g = with(LocalDensity.current) { gap.toPx() }\n    LaunchedEffect(cur.id) { dx.snapTo(0f) }',"    // When the queue index changes, the new slot is already centred on its first frame.\n    // Cancel the previous track's settling/reset jobs rather than resetting after a draw.\n    val scope = key(i, cur.id) { rememberCoroutineScope() }\n    val dx = remember(i, cur.id) { Animatable(0f) }\n    val direction by remember(dx) { derivedStateOf { when { dx.value > 0f -> 1; dx.value < 0f -> -1; else -> 0 } } }\n    var w by remember { mutableStateOf(1f) }\n    val g = with(LocalDensity.current) { gap.toPx() }\n    val doubleTap by rememberUpdatedState(onDouble)\n    val singleTap by rememberUpdatedState(onTap)")
    block=once(block,'.pointerInput(Unit) {','.pointerInput(dx, curve, g) {')
    block=once(block,'Modifier.pointerInput(onTap != null) {\n            detectTapGestures(onDoubleTap = onDouble?.let { f -> { _: Offset -> f() } }, onTap = onTap?.let { f -> { _: Offset -> f() } })','Modifier.pointerInput(onTap != null, onDouble != null) {\n            detectTapGestures(onDoubleTap = if (onDouble != null) ({ _: Offset -> doubleTap?.invoke(); Unit }) else null,\n                onTap = if (onTap != null) ({ _: Offset -> singleTap?.invoke(); Unit }) else null)')
    block=once(block,'        if (prev != null && dx.value > 0f) Box(Modifier.matchParentSize().slot(-1)) { content(prev) }\n        Box(Modifier.matchParentSize().slot(0)) { content(cur) }\n        if (next != null && dx.value < 0f) Box(Modifier.matchParentSize().slot(1)) { content(next) }',"        // Key by the actual queue occurrence, not by its relative screen slot. The incoming\n        // card moves from +/-1 to 0 without recycling a different song's painter or title.\n        // Only the visible neighbour is composed; offset updates remain in layout/draw.\n        for (k in -1..1) {\n            val song = when (k) {\n                -1 -> if (direction > 0) prev else null\n                0 -> cur\n                else -> if (direction < 0) next else null\n            } ?: continue\n            val queueIndex = when {\n                k < 0 && i == 0 -> q.lastIndex\n                k > 0 && i == q.lastIndex -> 0\n                else -> i + k\n            }\n            key(queueIndex, song.id) {\n                Box(Modifier.matchParentSize().slot(k)) { content(song) }\n            }\n        }")
    return s[:start]+block+s[end:]


FULLCOVER_VERSION = '2.29.7'
FULLCOVER_NAME = 'The Cohesive Update'
FULLCOVER_MARK = '// COHESIVE-2.29.7: fullscreen cover loading indicator\n'
FULLCOVER_NOTES = [
    'The fullscreen player now shows the same progressive loading treatment as the rest of Strata while the high-resolution current-song artwork is still loading.',
    'A larger three-dot wave stays visible over the low-quality preview in the fullscreen cover until the sharp image finishes loading, so the current song never looks stalled or blank.',
    'Mini-player, list artwork, swipe handoff fixes and all previous Cohesive Update improvements are preserved.'
]

def fullscreen_ui(s):
    s=once(s,'private fun ArtworkLoadingDots(modifier: Modifier = Modifier) {','private fun ArtworkLoadingDots(modifier: Modifier = Modifier, prominent: Boolean = false) {')
    s=once(s,'    Canvas(modifier.size(width = 29.dp, height = 16.dp)) {','    Canvas(modifier.size(width = if (prominent) 38.dp else 29.dp, height = if (prominent) 22.dp else 16.dp)) {')
    s=once(s,'        drawRoundRect(Color.Black.copy(alpha = 0.40f), cornerRadius = CornerRadius(size.height / 2))','        drawRoundRect(Color.Black.copy(alpha = if (prominent) 0.52f else 0.40f), cornerRadius = CornerRadius(size.height / 2))')
    s=once(s,'private fun ProgressiveArtwork(file: File, ph: Ic, iconSize: Dp, modifier: Modifier = Modifier) {','private fun ProgressiveArtwork(file: File, ph: Ic, iconSize: Dp, modifier: Modifier = Modifier, prominentLoading: Boolean = false) {')
    s=once(s,'            if (showDots && loading) ArtworkLoadingDots()','            if (showDots && loading) ArtworkLoadingDots(prominent = prominentLoading)')
    s=once(s,'fun Art(cover: String, size: Dp?, modifier: Modifier = Modifier, shape: Shape = artShapeDefault(), ph: Ic = Ic.Note, phName: String = "", square: Boolean = true, selection: Int = 0) {','fun Art(cover: String, size: Dp?, modifier: Modifier = Modifier, shape: Shape = artShapeDefault(), ph: Ic = Ic.Note, phName: String = "", square: Boolean = true, selection: Int = 0, prominentLoading: Boolean = false) {')
    s=once(s,'            ProgressiveArtwork(f, ph, size?.times(0.38f) ?: 42.dp, Modifier.matchParentSize())','            ProgressiveArtwork(f, ph, size?.times(0.38f) ?: 42.dp, Modifier.matchParentSize(), prominentLoading = prominentLoading)')
    return s


def fullscreen_player(s):
    s=once(s,'{ Art(s.cover, null, Modifier.fillMaxSize(), cs, phName = s.album) }','{ Art(s.cover, null, Modifier.fillMaxSize(), cs, phName = s.album, prominentLoading = true) }')
    s=once(s,'Box(Modifier.fillMaxSize().coverShadow(50.dp, cs)) { Art(x.cover, null, Modifier.fillMaxSize(), cs, phName = x.album) }','Box(Modifier.fillMaxSize().coverShadow(50.dp, cs)) { Art(x.cover, null, Modifier.fillMaxSize(), cs, phName = x.album, prominentLoading = true) }')
    return s


SHAPE_VERSION = '2.29.8'
SHAPE_NAME = 'The Cohesive Update'
SHAPE_MARK = '// COHESIVE-2.29.8: shape-fitted song details and expressive player paging\n'
SHAPE_NOTES = [
    'Redesigned the flipped fullscreen cover: an accent-colored outline, centered title and artist, and compact metadata arranged in a shape-aware layout.',
    'Song details fit inside the actual artwork silhouette, including circular and expressive shapes. Text scales with available space, wraps instead of being clipped, and additional details remain scrollable.',
    'Fullscreen Lyrics, Current Song and Artist pages smoothly shrink toward 74% when unfocused and grow back to full size as they approach the center. The scale follows your swipe directly with eased motion and a bottom-weighted pivot.',
    'Tab taps use interruptible, eased paging. Reduced-motion preferences, cover flip, swipe-to-skip, artwork previews and previous performance improvements are preserved.'
]


def expressive_player(s):
    s=once(s, 'import androidx.compose.ui.graphics.Shape\n', 'import androidx.compose.ui.graphics.Shape\nimport androidx.compose.ui.graphics.Path\nimport androidx.compose.ui.graphics.TransformOrigin\nimport androidx.compose.ui.graphics.asAndroidPath\n')
    s=once(s, 'import androidx.compose.ui.platform.LocalDensity\n', 'import androidx.compose.ui.platform.LocalDensity\nimport androidx.compose.ui.platform.LocalLayoutDirection\n')
    s=once(s, '    val cs: Shape = when (shape) { 1 -> CircleShape; 2 -> RoundedCornerShape(2.dp); 3 -> playfulShape(s.cover.ifEmpty { s.album.ifEmpty { s.title } }); else -> RoundedCornerShape(rad.dp) }', '''    // Resolve the same shape Art previously drew, then use it on BOTH faces.
    // A neighboring song also has its own shape instead of borrowing the current one.
    val libraryShape = Cfg.artShape.use()
    fun faceShape(song: Song): Shape {
        val configured: Shape = when (shape) {
            1 -> CircleShape; 2 -> RoundedCornerShape(2.dp)
            3 -> playfulShape(song.cover.ifEmpty { song.album.ifEmpty { song.title } })
            else -> RoundedCornerShape(rad.dp)
        }
        return if (libraryShape == 3 && configured !is MorphShape) playfulShape(song.cover.ifEmpty { song.album }) else configured
    }
    val cs = remember(shape, rad, libraryShape, s.cover, s.album, s.title) { faceShape(s) }''')
    s=once(s, '{ Art(s.cover, null, Modifier.fillMaxSize(), cs, phName = s.album, prominentLoading = true) }', '{ Art(s.cover, null, Modifier.fillMaxSize(), cs, phName = s.album, square = false, prominentLoading = true) }')
    s=once(s, '                Box(Modifier.fillMaxSize().coverShadow(50.dp, cs)) { Art(x.cover, null, Modifier.fillMaxSize(), cs, phName = x.album, prominentLoading = true) }', '''                val incomingShape = remember(shape, rad, libraryShape, x.cover, x.album, x.title) { faceShape(x) }
                Box(Modifier.fillMaxSize().coverShadow(50.dp, incomingShape)) {
                    Art(x.cover, null, Modifier.fillMaxSize(), incomingShape, phName = x.album, square = false, prominentLoading = true)
                }''')
    s=once(s, '{ CoverBack(s) }', '{ CoverBack(s, cs) }')
    s=once(s, '''    val go: (Int) -> Unit = remember(pager, scope) { { p -> scope.launch { pager.slideTo(p) }; Unit } }
    var warmed by remember { mutableStateOf(false) }''', '''    val motion by Prefs.motion.collectAsState()
    val go: (Int) -> Unit = remember(pager, scope) { { p ->
        scope.launch {
            val target = p.coerceIn(0, 2)
            if (!Prefs.motion.value) pager.scrollToPage(target)
            else {
                val hops = kotlin.math.abs(target - pager.currentPage).coerceIn(1, 2)
                pager.animateScrollToPage(target, animationSpec = Motion.move(310 + 110 * hops))
            }
        }; Unit
    } }
    var warmed by remember { mutableStateOf(false) }''')
    s=once(s, '''                    val off = kotlin.math.abs(pager.currentPage - page + pager.currentPageOffsetFraction).coerceIn(0f, 1f)
                    alpha = 1f - 0.65f * off; val k = 1f - 0.04f * off; scaleX = k; scaleY = k''', '''                    // The only driver is pager position. No delayed per-page springs, remeasure,
                    // or animation launched from scrolling. Slow in/out without lagging a finger.
                    val off = kotlin.math.abs(pager.currentPage - page + pager.currentPageOffsetFraction).coerceIn(0f, 1f)
                    val eased = if (motion) off * off * (3f - 2f * off) else 0f
                    val k = 1f - 0.26f * eased
                    transformOrigin = TransformOrigin(0.5f, 0.94f)
                    scaleX = k; scaleY = k
                    alpha = 1f - 0.30f * eased''')
    start=s.index('/** the back of the cover: the song\'s details over its blurred, mirrored artwork (#np .face.back) */')
    if s[start:].count('fun CoverBack(')!=1: raise ValueError('Unexpected cover-back source')
    old=s[start:]
    if not old.rstrip().endswith('}'): raise ValueError('Unexpected end of PlayerUi.kt')
    # Preserve every unrelated player function: CoverBack is the terminal function in the audited file.
    return s[:start]+'''/** Find a centered text rectangle fully inside the real cover outline. The small
 * safety margin includes the outline stroke. Only recomputed on shape/size changes,
 * never during a swipe or a graphics-layer flip. */
private fun coverBackFit(shape: Shape, width: Int, height: Int, density: Density, direction: LayoutDirection): Pair<Float, Float> {
    if (width < 2 || height < 2) return 0.5f to 0.5f
    val outline = shape.createOutline(Size(width.toFloat(), height.toFloat()), direction, density)
    val path = when (outline) {
        is Outline.Generic -> outline.path
        is Outline.Rounded -> Path().apply { addRoundRect(outline.roundRect) }
        is Outline.Rectangle -> Path().apply { addRect(outline.rect) }
    }
    val region = android.graphics.Region()
    region.setPath(path.asAndroidPath(), android.graphics.Region(0, 0, width, height))
    if (region.isEmpty) return 0.35f to 0.35f
    val test = android.graphics.Region()
    val marginX = maxOf(1, (width * 0.035f).roundToInt())
    val marginY = maxOf(1, (height * 0.035f).roundToInt())
    fun inside(w: Float, h: Float): Boolean {
        val l = ((width * (1f - w) / 2f).roundToInt() - marginX).coerceAtLeast(0)
        val r = ((width * (1f + w) / 2f).roundToInt() + marginX).coerceAtMost(width)
        val t = ((height * (1f - h) / 2f).roundToInt() - marginY).coerceAtLeast(0)
        val b = ((height * (1f + h) / 2f).roundToInt() + marginY).coerceAtMost(height)
        test.set(l, t, r, b)
        test.op(region, android.graphics.Region.Op.DIFFERENCE)
        return test.isEmpty
    }
    var bestW = 0.2f; var bestH = 0.2f; var best = -1f
    // Search several heights and binary-search their maximum safe widths. Prefer a
    // balanced rectangle rather than a long narrow strip, so two columns can fit.
    for (step in 5..18) {
        val h = step * 0.05f
        var lo = 0f; var hi = 0.90f
        repeat(9) { val mid = (lo + hi) / 2f; if (inside(mid, h)) lo = mid else hi = mid }
        if (lo < 0.12f) continue
        val aspect = (lo * width) / (h * height)
        val balance = if (aspect < 0.75f) (aspect / 0.75f).coerceIn(0.35f, 1f) else if (aspect > 1.6f) (1.6f / aspect).coerceIn(0.35f, 1f) else 1f
        val score = lo * h * balance
        if (score > best) { best = score; bestW = lo; bestH = h }
    }
    return bestW to bestH
}

/** The reverse face is a tinted info card, not text clipped to a decorative shape. */
@Composable
fun CoverBack(s: Song, shape: Shape = RoundedCornerShape(18.dp)) {
    val a = accent
    val library by Store.songs.collectAsState()
    val rows = remember(s, library) {
        val j = s.j
        val al = library.count { it.albumKey == s.albumKey && s.album.isNotBlank() }
        fun o(k: String) = j.optString(k).takeIf { it.isNotBlank() && it != "0" && it != "null" } ?: ""
        listOf(
            "Album" to s.album,
            "Length" to (if (s.durMs > 0) fmt(s.durMs) else ""),
            "Format" to o("codec").ifBlank { s.ext.uppercase(java.util.Locale.ROOT) },
            "Track" to (if (s.track > 0) "${s.track}${if (al > 0) " of $al" else ""}" else ""),
            "Released" to s.year, "Genre" to s.genre,
            "Album artist" to (if (s.albumartist.isNotBlank() && s.albumartist != s.artist) s.albumartist else ""),
            "Disc" to (if (s.disc > 0) "${s.disc}" else ""),
            "BPM" to o("bpm"), "Composer" to o("composer"), "Label" to o("label"),
            "Copyright" to o("copyright"), "ISRC" to o("isrc"),
            "File size" to (j.optLong("size").takeIf { it > 0 }?.let { fmtSize(it) } ?: ""),
            "Added" to (j.optLong("added").takeIf { it > 0 }?.let { java.text.DateFormat.getDateInstance().format(java.util.Date(it)) } ?: "")
        ).filter { it.second.isNotBlank() }
    }
    val bg = remember(a) { Brush.verticalGradient(listOf(mix(a, 0.24f, Color(0xFF111014)), mix(a, 0.09f, Color(0xFF0B0A0D)))) }
    val density = LocalDensity.current
    val direction = LocalLayoutDirection.current
    BoxWithConstraints(Modifier.fillMaxSize().clip(shape).background(bg), contentAlignment = Alignment.Center) {
        val w = with(density) { maxWidth.roundToPx() }
        val h = with(density) { maxHeight.roundToPx() }
        val fit = remember(shape, w, h, density, direction) { coverBackFit(shape, w, h, density, direction) }
        val safeW = maxWidth * fit.first
        val safeH = maxHeight * fit.second
        val typeScale = (minOf(safeW.value, safeH.value) / 175f).coerceIn(0.72f, 1.18f)
        val columns = if (safeW.value >= 142f * density.fontScale) 2 else 1
        val scroll = key(s.id) { rememberScrollState() }
        // The bounded viewport is wholly inside the silhouette. Long titles, large
        // system text, and extra tags scroll within it rather than disappearing at edges.
        Column(Modifier.size(safeW, safeH).verticalScroll(scroll), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy((7f * typeScale).dp, Alignment.CenterVertically)) {
            T(s.title.ifBlank { "Unknown Title" }, (20f * typeScale).sp, W800, a, Modifier.fillMaxWidth(), lines = Int.MAX_VALUE, align = TextAlign.Center)
            T(s.artist.ifBlank { "Unknown Artist" }, (12.5f * typeScale).sp, W650, Color.White.copy(alpha = 0.85f), Modifier.fillMaxWidth(), lines = Int.MAX_VALUE, align = TextAlign.Center)
            if (rows.isNotEmpty()) {
                Box(Modifier.fillMaxWidth().height(1.dp).background(a.copy(alpha = 0.30f)))
                rows.chunked(columns).forEach { group ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy((9f * typeScale).dp)) {
                        group.forEach { (label, value) ->
                            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                                T(label, (10.5f * typeScale).sp, W650, a.copy(alpha = 0.9f), Modifier.fillMaxWidth(), lines = Int.MAX_VALUE, align = TextAlign.Center)
                                T(value, (13f * typeScale).sp, W700, Color.White, Modifier.fillMaxWidth(), lines = Int.MAX_VALUE, align = TextAlign.Center)
                            }
                        }
                        repeat(columns - group.size) { Spacer(Modifier.weight(1f)) }
                    }
                }
            }
        }
        // A draw-only border follows the same outline as the artwork, not a rectangle.
        Box(Modifier.matchParentSize().border(2.dp, a.copy(alpha = 0.88f), shape))
    }
}
'''



THEME_VERSION = '2.29.9'
THEME_NAME = 'The Cohesive Update'
THEME_MARK = '// COHESIVE-2.29.9: shape-matched play controls and horizontal settings navigation\n'
THEME_NOTES = [
    'The fullscreen play/pause control now uses the same expressive shape family as the current song\'s cover, so the player button matches the art instead of falling back to a generic shape.',
    'The mini-player media bar now uses the same shape-aware play button, keeping the dock and fullscreen player visually connected to the current song theme.',
    'Song-themed controls now resolve through one shared shape path, reducing missing or mismatched expressive shapes across the player experience.',
    'Settings and its subpages now follow a left-to-right swipe back to the screen underneath. Short drags settle back in place; vertical scrolling and existing sheet gestures stay unchanged.'
]


def themed_player(s):
    s=once(s, 'private fun NpControls(playSize: Dp, modifier: Modifier) {', 'private fun NpControls(song: Song, playSize: Dp, modifier: Modifier) {')
    s=s.replace('NpControls((76 * cs).dp, Modifier.fillMaxWidth().padding(top = (8 * sp).dp).height((84 * cs).dp))', 'NpControls(s, (76 * cs).dp, Modifier.fillMaxWidth().padding(top = (8 * sp).dp).height((84 * cs).dp))')
    s=s.replace('NpControls(64.dp, Modifier.fillMaxWidth().padding(top = 4.dp).height(72.dp))', 'NpControls(s, 64.dp, Modifier.fillMaxWidth().padding(top = 4.dp).height(72.dp))')
    s=s.replace('NpControls(60.dp, Modifier.fillMaxWidth().height(68.dp))', 'NpControls(s, 60.dp, Modifier.fillMaxWidth().height(68.dp))')
    s=once(s, '''private fun NpControls(song: Song, playSize: Dp, modifier: Modifier) {
    val ctx = LocalContext.current
    val a = accent
    val playing = rememberPlayerPlaying()
''', '''private fun NpControls(song: Song, playSize: Dp, modifier: Modifier) {
    val ctx = LocalContext.current
    val a = accent
    val playing = rememberPlayerPlaying()
    val albumShape = SongThemeShape(song)
''')
    s=once(s, '''        // like the desktop: a soft square while paused that blooms into a slowly turning cookie while it plays
        val morph by rememberMorph(playing); val spin by rememberSpin(playing && LocalPlayerPageActive.current)
        val shp = MorphShape(morph.coerceIn(0f, 1.2f))
''', '''        val spin by rememberSpin(playing && LocalPlayerPageActive.current)
        val shp = albumShape
''')
    s=once(s, '            Box(Modifier.matchParentSize().clip(CircleShape).clickable(ppSrc, null) { Hap.press(); NativePlayer.toggle() }, contentAlignment = Alignment.Center) {', '            Box(Modifier.matchParentSize().clip(shp).clickable(ppSrc, null) { Hap.press(); NativePlayer.toggle() }, contentAlignment = Alignment.Center) {')
    helper_marker='@Composable\nfun MiniRow(s: Song, st: NativePlayer.St, swipe: Boolean = true) {'
    helper_code='''@Composable
private fun SongThemeShape(song: Song): Shape {
    val coverShape = Cfg.coverShape.use()
    val coverRadius = Cfg.coverRadius.use()
    val artMode = Cfg.artShape.use()
    return remember(song.id, song.cover, song.album, song.title, coverShape, coverRadius, artMode) {
        run {
            val configured: Shape = when (coverShape) {
                1 -> CircleShape
                2 -> RoundedCornerShape(2.dp)
                3 -> playfulShape(song.cover.ifEmpty { song.album.ifEmpty { song.title } })
                else -> RoundedCornerShape(coverRadius.dp)
            }
            if (artMode == 3 && configured !is MorphShape) playfulShape(song.cover.ifEmpty { song.album }) else configured
        }
    }
}

@Composable
private fun MiniPlayButton(song: Song, playing: Boolean, onClick: () -> Unit) {
    val a = accent
    val shape = SongThemeShape(song)
    val src = remember { androidx.compose.foundation.interaction.MutableInteractionSource() }
    val pressed by src.collectIsPressedAsState()
    val pps by animateFloatAsState(if (pressed) 0.9f else 1f, Motion.spatialFast(), label = "mini_pp")
    Box(Modifier.size(42.dp).scale(pps), contentAlignment = Alignment.Center) {
        Box(
            Modifier.matchParentSize().clip(shape)
                .background(mix(a, 0.86f, C.surface3))
                .border(1.dp, Color.White.copy(alpha = 0.08f), shape)
                .clickable(src, null) { Hap.press(); onClick() },
            contentAlignment = Alignment.Center
        ) {
            Icon(if (playing) Ic.Pause else Ic.Play, size = 20.dp, tint = C.onAccent)
        }
    }
}

'''
    if helper_code not in s:
        s=once(s, helper_marker, helper_code + helper_marker)
    s=once(s, '        IB(if (st.playing) Ic.Pause else Ic.Play) { Hap.press(); NativePlayer.toggle() }', '        MiniPlayButton(s, st.playing) { NativePlayer.toggle() }')
    return s



def themed_navigation(s):
    s=once(s,'import androidx.compose.foundation.gestures.animateScrollBy\n','import androidx.compose.foundation.gestures.animateScrollBy\nimport androidx.compose.foundation.gestures.detectHorizontalDragGestures\nimport androidx.compose.animation.core.animate\nimport androidx.compose.ui.input.pointer.pointerInput\nimport androidx.compose.ui.input.pointer.util.VelocityTracker\n')
    s=once(s,'/** the bottom layer: the living background, the four tabs and the pages opened over them (what the glass looks through) */', '''/** The foreground header and the background page share the same swipe translation. */
private object SettingsSwipe {
    var owner by mutableStateOf<Pair<Int, Page>?>(null)
    var x by mutableFloatStateOf(0f)
    fun clear(key: Pair<Int, Page>) { if (owner == key) { owner = null; x = 0f } }
}

/** the bottom layer: the living background, the four tabs and the pages opened over them (what the glass looks through) */''')
    s=once(s,'''                AnimatedVisibility(shown && !out, enter = slideInHorizontally(Motion.enter(320)) { it / 3 } + fadeIn(Motion.enter(200)), exit = slideOutHorizontally(Motion.exit(200)) { it / 3 } + fadeOut(Motion.exit(160))) {
                    Box(Modifier.fillMaxSize().background(C.bg)) { if (leavesOn && i == Nav.stack.lastIndex) FallingLeaves(); CompositionLocalProvider(LocalPageIndex provides i) {''', '''                val settings = p is Page.Settings || p is Page.SettingsSection
                val active = settings && !out && i == Nav.stack.lastIndex && Dialogs.cur.value == null && !NpState.open.value
                val owner = i to p
                var dragX by remember { mutableFloatStateOf(0f) }
                val gestureScope = rememberCoroutineScope()
                var settling by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
                val density = LocalDensity.current
                DisposableEffect(owner) { onDispose { settling?.cancel(); SettingsSwipe.clear(owner) } }
                fun moveTo(x: Float) {
                    dragX = x
                    SettingsSwipe.owner = owner
                    SettingsSwipe.x = x
                }
                // No vertical interception: scrollable settings and their horizontal child
                // controls get the normal Compose gesture priority before this parent.
                val gesture = if (active) Modifier.pointerInput(owner, density) {
                    val velocity = VelocityTracker()
                    var width = 1f
                    val minSwipe = with(density) { 24.dp.toPx() }
                    val fastSwipe = with(density) { 900.dp.toPx() }
                    fun settle(commit: Boolean) {
                        settling?.cancel()
                        settling = gestureScope.launch {
                            val target = if (commit) width else 0f
                            animate(dragX, target, animationSpec = Motion.move(if (commit) 210 else 250)) { value, _ -> moveTo(value.coerceIn(0f, width)) }
                            if (commit && Nav.stack.lastIndex == i && Nav.stack.lastOrNull() == p) {
                                Hap.soft(); Nav.back()
                            } else dragX = 0f
                            SettingsSwipe.clear(owner)
                        }
                    }
                    detectHorizontalDragGestures(
                        onDragStart = { point ->
                            settling?.cancel(); width = size.width.toFloat().coerceAtLeast(1f)
                            velocity.resetTracking(); moveTo(dragX.coerceIn(0f, width))
                        },
                        onDragEnd = {
                            val vx = velocity.calculateVelocity().x
                            settle(dragX >= width * 0.28f || (dragX >= minSwipe && vx > fastSwipe))
                        },
                        onDragCancel = { settle(false) }
                    ) { change, dx ->
                        change.consume()
                        velocity.addPosition(change.uptimeMillis, change.position)
                        moveTo((dragX + dx).coerceIn(0f, width))
                    }
                } else Modifier
                AnimatedVisibility(shown && !out, enter = slideInHorizontally(Motion.enter(320)) { it / 3 } + fadeIn(Motion.enter(200)), exit = slideOutHorizontally(Motion.exit(200)) { it / 3 } + fadeOut(Motion.exit(160))) {
                    Box(Modifier.fillMaxSize().then(gesture)) {
                    Box(Modifier.fillMaxSize().graphicsLayer { translationX = dragX }.background(C.bg)) { if (leavesOn && i == Nav.stack.lastIndex) FallingLeaves(); CompositionLocalProvider(LocalPageIndex provides i) {''')
    s=once(s,'''                            is Page.SettingsSection -> SettingsSectionPage(p.id)
                        }
                    } }
                }
            }
        }''','''                            is Page.SettingsSection -> SettingsSectionPage(p.id)
                        }
                    } }
                    }
                }
            }
        }''')
    s=once(s,'''            PageHeads.specs[top]?.let { h -> key(top, Nav.stack.last()) { HeadBar(h.title, h.scrolled, true, h.actions) } }''','''            PageHeads.specs[top]?.let { h -> key(top, Nav.stack.last()) {
                val pageKey = top to Nav.stack.last()
                Box(Modifier.fillMaxWidth().graphicsLayer {
                    translationX = if (SettingsSwipe.owner == pageKey) SettingsSwipe.x else 0f
                }) { HeadBar(h.title, h.scrolled, true, h.actions) }
            } }''')
    return s

ECOSYSTEM_VERSION = '2.30.0'
ECOSYSTEM_NAME = 'The Settings Ecosystem Update'
ECOSYSTEM_MARK = '// ECOSYSTEM-2.30.0: grouped settings and semantic design system\n'
ECOSYSTEM_NOTES = [
    'A redesigned Settings hub groups Library & Media, Player & Playback, and Interface & System. Each section has its own focused page, concise introduction and consistent navigation.',
    'Semantic Material Expressive icon badges, compact grouped containers, subtle dividers, and a unified theme-aware dark palette replace the scattered individual cards.',
    'Consistent switches, segmented choices, inline sliders and value labels across the settings ecosystem. Existing controls retain their original preference bindings.',
    'Search is available from Settings and every settings section, including additional entries for downloads, exports, motion, player styling and lyrics. Results open the relevant section or tool.',
    'Downloads has one dedicated home for queue, speed and library storage tools. Player preview uses the same shape for the cover and play button, matching the current player design.',
    'Settings uses a static background to reduce unnecessary rendering. All previous Cohesive Update features and left-to-right settings navigation are retained.'
]

# Keep the original preference bindings and all feature-specific blocks. Only shared
# presentation, the hub, search, and redundant navigation are changed.
def ecosystem_hub(s):
    s=once(s, 'import androidx.compose.foundation.shape.CircleShape\n', 'import androidx.compose.foundation.shape.CircleShape\nimport androidx.compose.foundation.shape.GenericShape\n')
    # Semantic badge silhouettes. Stable instances; no per-frame path animation.
    s=once(s, '// ------------------------------------------------------------------ small building blocks\n', '''// ------------------------------------------------------------------ small building blocks

/** Rounded polygon in normalized coordinates; supports concave silhouettes such as a folder tab. */
private fun settingsPolygon(vararg vertices: Pair<Float, Float>): Shape = GenericShape { size, _ ->
    val n = vertices.size
    for (i in 0 until n) {
        val p = vertices[i]; val prev = vertices[(i + n - 1) % n]; val next = vertices[(i + 1) % n]
        val ax = (p.first * 0.83f + prev.first * 0.17f) * size.width
        val ay = (p.second * 0.83f + prev.second * 0.17f) * size.height
        val bx = (p.first * 0.83f + next.first * 0.17f) * size.width
        val by = (p.second * 0.83f + next.second * 0.17f) * size.height
        if (i == 0) moveTo(ax, ay) else lineTo(ax, ay)
        quadraticBezierTo(p.first * size.width, p.second * size.height, bx, by)
    }
    close()
}
private val SettingsFolder = settingsPolygon(0.04f to 0.18f, 0.42f to 0.18f, 0.54f to 0.30f, 0.96f to 0.30f, 0.96f to 0.88f, 0.04f to 0.88f)
private val SettingsShield = settingsPolygon(0.07f to 0.08f, 0.93f to 0.08f, 0.93f to 0.63f, 0.50f to 0.99f, 0.07f to 0.63f)
private val SettingsTriangle = settingsPolygon(0.08f to 0.06f, 0.98f to 0.50f, 0.08f to 0.94f)
private val SettingsHex = settingsPolygon(0.50f to 0.02f, 0.95f to 0.26f, 0.95f to 0.74f, 0.50f to 0.98f, 0.05f to 0.74f, 0.05f to 0.26f)
private val SettingsWave = MorphShape(1f, 7, 0.15f)
private val SettingsPalette = MorphShape(1f, 4, 0.12f)
private val SettingsPill = RoundedCornerShape(50)
private val SettingsSoft = RoundedCornerShape(12.dp)
private fun settingsBadgeShape(sg: SG): Shape = when (sg) {
    SG.Folder, SG.Library, SG.Scan -> SettingsFolder
    SG.Download, SG.Upload, SG.Update -> SettingsShield
    SG.Layout, SG.Buttons -> SettingsTriangle
    SG.Viz, SG.Lyrics, SG.Pulse, SG.Motion -> SettingsWave
    SG.Look, SG.Colour, SG.Shapes, SG.Customize -> SettingsPalette
    SG.Playback, SG.Music -> SettingsPill
    SG.Sphere -> SettingsHex
    SG.Info, SG.Account, SG.Language -> CircleShape
    else -> SettingsSoft
}
@Composable
internal fun SettingsBadge(sg: SG, modifier: Modifier = Modifier) {
    val shape = settingsBadgeShape(sg)
    // Keep the glyph upright and centered even when the silhouette is asymmetric.
    Box(modifier.size(36.dp).clip(shape).background(mix(accent, 0.17f, C.surface3)), contentAlignment = Alignment.Center) {
        Box(Modifier.offset(x = if (sg == SG.Layout || sg == SG.Buttons) (-2).dp else 0.dp), contentAlignment = Alignment.Center) {
            SIcon(sg, 18.dp, accent)
        }
    }
}
''')
    s=once(s, 'Row(modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(C.surface2).padding(4.dp)) {', 'Row(modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(C.surface3.copy(alpha = 0.65f)).padding(4.dp)) {')
    s=once(s, 'Box(Modifier.weight(1f).height(38.dp).clip(RoundedCornerShape(18.dp)).background(if (on) mix(a, 0.30f, C.surface3) else Color.Transparent)', 'Box(Modifier.weight(1f).heightIn(min = 40.dp).clip(RoundedCornerShape(18.dp)).background(if (on) mix(a, 0.27f, C.surface3) else Color.Transparent)')
    s=once(s, 'T(o, 14.sp, if (on) W700 else W550, if (on) C.text else C.sub)', 'T(o, 13.sp, if (on) W700 else W550, if (on) C.text else C.sub, lines = 2, align = TextAlign.Center)')
    s=once(s, '@Composable internal fun Div() = Box(Modifier.padding(start = 74.dp, end = 16.dp).fillMaxWidth().height(1.dp).background(Color.White.copy(alpha = 0.05f)))', '@Composable internal fun Div() = Box(Modifier.padding(start = 62.dp, end = 14.dp).fillMaxWidth().height(1.dp).background(C.line))')
    s=once(s, 'Row(Modifier.fillMaxWidth().heightIn(min = 62.dp).then(if (onClick != null) Modifier.clickable { Hap.tap(); onClick() } else Modifier).padding(horizontal = 16.dp, vertical = 11.dp),\n        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {\n        SIconTile(sg, 44.dp, 24.dp)', 'Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).then(if (onClick != null) Modifier.clickable { Hap.tap(); onClick() } else Modifier).padding(horizontal = 14.dp, vertical = 9.dp),\n        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {\n        SettingsBadge(sg)')
    s=once(s, 'Column(Modifier.weight(1f)) { T(title, 15.5.sp, W650); if (sub.isNotEmpty()) T(sub, 13.sp, color = C.sub, lines = 3) }', 'Column(Modifier.weight(1f)) { T(title, 15.sp, W650, lines = 2); if (sub.isNotEmpty()) T(sub, 12.sp, color = C.sub, lines = 5, modifier = Modifier.padding(top = 2.dp)) }')
    s=once(s, 'if (value != null) T(value, 15.sp, W600, C.sub)', 'if (value != null) T(value, 13.sp, W600, C.sub, modifier = Modifier.widthIn(max = 100.dp), lines = 2, align = TextAlign.End)')
    s=once(s, 'private fun open(id: String) = Nav.open(Page.SettingsSection(id))', 'private fun open(id: String) { if (Nav.stack.lastOrNull() != Page.SettingsSection(id)) Nav.open(Page.SettingsSection(id)) }')
    s=once(s, 'Found(SG.Download, "Concurrent downloads", "Library & Tabs", "download songs at once workers speed") { open("library") },', 'Found(SG.Download, "Concurrent downloads", "Downloads", "download songs at once workers speed") { open("downloads") },\n    Found(SG.Folder, "Offline storage and library tools", "Downloads", "storage compression missing covers genres clean up saved files") { Dialogs.sheet { LibrarySheet() } },\n    Found(SG.Upload, "Exports", "Library & Tabs", "export share audio zip music packs lyrics metadata progress stop") { Dialogs.sheet { ExportStatusSheet() } },\n    Found(SG.Playback, "Rewind or skip back", "Playback", "previous headphones restart rewind seconds") { open("playback") },\n    Found(SG.Buttons, "Media bar controls", "Appearance", "mini player progress next artist cover shape") { open("buttons") },\n    Found(SG.Layout, "Fullscreen mode", "Appearance", "status bar navigation bar immersive") { open("appearance") },\n    Found(SG.Lyrics, "Speech model and lyric timing", "Visualizer & Lyrics", "word sync speech alignment bluetooth delay timing position") { open("vizlyrics") },\n    Found(SG.Feel, "Scroll timer and haptics", "Touch", "vibration tucked sideways media bar timer") { open("touch") },\n    Found(SG.Update, "Update notifications and release history", "About", "notification what is new version changelog") { open("about") },')
    s=between(s, '@Composable\nfun SettingsPage() {', '// ------------------------------------------------------------------ section pages', '''@Composable
private fun SettingsIntro(text: String) {
    T(text, 13.sp, color = C.sub, lines = 3, modifier = Modifier.padding(start = 18.dp, end = 18.dp, top = 2.dp, bottom = 10.dp))
}

@Composable
private fun SettingsSearch(q: String, set: (String) -> Unit, onResult: () -> Unit) {
    SearchBox(q, set, "Search settings", modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp))
    val index = remember { searchIndex() }
    val found = remember(q, index) {
        val words = q.trim().lowercase().split(Regex("\\\\s+")).filter { it.isNotEmpty() }
        if (words.isEmpty()) emptyList() else index.filter { f ->
            val hay = "${f.title} ${f.where} ${f.keys}".lowercase()
            words.all { it in hay }
        }
    }
    if (q.isBlank()) SettingsIntro("Search across all settings, not just this page.")
    else if (found.isEmpty()) SettingsIntro("Nothing matches “$q”")
    else Group("Search results") {
        found.forEachIndexed { i, f ->
            if (i > 0) Div()
            SRow(f.sg, f.title, f.where, chevron = true, onClick = { onResult(); f.go() })
        }
    }
}

@Composable
fun SettingsPage() {
    val ls = rememberLazyListState()
    var searching by remember { mutableStateOf(false) }
    var q by remember { mutableStateOf("") }
    val a = accent
    LaunchedEffect(searching) { if (searching) ls.scrollToItem(0) }
    val bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 22.dp
    Box(Modifier.fillMaxSize().background(C.bg)) {
        LazyColumn(state = ls, contentPadding = PaddingValues(top = topPad(), bottom = bottom)) {
            item { SettingsIntro("Customize your experience.") }
            if (searching) item { SettingsSearch(q, { q = it }) { searching = false; q = "" } }
            else {
                item {
                    Group("Library & Media") {
                        SRow(SG.Folder, "Library & Tabs", "Manage your music and library tabs", chevron = true, onClick = { open("library") }); Div()
                        SRow(SG.Download, "Downloads", "Queue, speed and storage", chevron = true, onClick = { open("downloads") })
                    }
                }
                item {
                    Group("Player & Playback") {
                        SRow(SG.Layout, "Player Layout & Look", "Customize the player experience", chevron = true, onClick = { open("player") }); Div()
                        SRow(SG.Viz, "Visualizer & Lyrics", "Configure visualizer and lyrics", chevron = true, onClick = { open("vizlyrics") }); Div()
                        SRow(SG.Playback, "Playback", "Crossfade and equalizer", chevron = true, onClick = { open("playback") })
                    }
                }
                item {
                    Group("Interface & System") {
                        SRow(SG.Look, "Appearance", "Buttons, colors, shapes and motion", chevron = true, onClick = { open("appearance") }); Div()
                        SRow(SG.Sphere, "Strata Sphere", "Play and sync with your computer", chevron = true, onClick = { open("sphere") }); Div()
                        SRow(SG.Info, "About", "Updates, accounts and diagnostics", chevron = true, onClick = { open("about") })
                    }
                }
            }
        }
        Head("Settings", ls.scrolled, back = true) { IB(if (searching) Ic.Close else Ic.Search, tint = if (searching) a else C.text) { searching = !searching; q = "" } }
    }
}

''')
    s=between(s, '@Composable\nfun SettingsSectionPage(id: String) {', 'private fun libraryBlocks():', '''@Composable
fun SettingsSectionPage(id: String) {
    val ls = rememberLazyListState()
    var searching by remember(id) { mutableStateOf(false) }
    var q by remember(id) { mutableStateOf("") }
    val title = when (id) {
        "library" -> "Library & Tabs"; "player" -> "Player Layout"; "vizlyrics" -> "Visualizer & Lyrics"; "appearance" -> "Appearance"; "buttons" -> "Buttons"
        "colors" -> "Colors"; "shapes" -> "Shapes"; "motion" -> "Motion"; "touch" -> "Touch"; "playback" -> "Playback"; "downloads" -> "Downloads"; "sphere" -> "Strata Sphere"; else -> "About"
    }
    val subtitle = when (id) {
        "library" -> "Manage your library and tab views."
        "downloads" -> "Manage offline music, download queues and speed."
        "player" -> "Configure the player, artwork and controls."
        "vizlyrics" -> "Adjust the visualizer and lyric experience."
        "appearance" -> "Choose the look, feel and language of Strata."
        "buttons" -> "Customize the controls in the player and media bar."
        "colors" -> "Choose an accent or follow the current album cover."
        "shapes" -> "Customize artwork and corner shapes."
        "motion" -> "Adjust animations, effects and battery behavior."
        "touch" -> "Customize gestures, haptics and media bar behavior."
        "playback" -> "Fine-tune the audio engine and playback controls."
        "sphere" -> "Connect, control and sync with your computer."
        else -> "Version, updates, accounts and diagnostics."
    }
    val blocks: List<@Composable () -> Unit> = remember(id) { when (id) {
        "library" -> libraryBlocks(); "player" -> playerBlocks(); "vizlyrics" -> vizLyricsBlocks(); "appearance" -> appearanceBlocks(); "buttons" -> buttonsBlocks()
        "colors" -> colorBlocks(); "shapes" -> shapeBlocks(); "motion" -> motionBlocks(); "touch" -> touchBlocks(); "playback" -> playbackBlocks()
        "downloads" -> downloadBlocks() + listOf<@Composable () -> Unit>({
            Group("Storage") { SRow(SG.Folder, "Offline storage", "Downloaded music, covers, compression and exports", chevron = true, onClick = { Dialogs.sheet { LibrarySheet() } }) }
        })
        "sphere" -> sphereBlocks(); else -> aboutBlocks()
    } }
    val a = accent
    LaunchedEffect(searching) { if (searching) ls.scrollToItem(0) }
    val bottom = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 22.dp
    Box(Modifier.fillMaxSize().background(C.bg)) {
        LazyColumn(state = ls, contentPadding = PaddingValues(top = topPad(), bottom = bottom)) {
            item { SettingsIntro(subtitle) }
            if (searching) item { SettingsSearch(q, { q = it }) { searching = false; q = "" } }
            else items(blocks.size) { blocks[it]() }
        }
        Head(title, ls.scrolled, back = true) { IB(if (searching) Ic.Close else Ic.Search, tint = if (searching) a else C.text) { searching = !searching; q = "" } }
    }
}

''')
    s=once(s, '        Group("Tabs") {', '        Group("Tab visibility & order") {')
    s=once(s, '            val st by Cfg.startTab.v.collectAsState()\n            SChoice("Open on"', '        }\n        Group("Startup & behavior") {\n            val st by Cfg.startTab.v.collectAsState()\n            SChoice("Open on"')
    s=once(s, '    { Group("Downloads") { SPick(SG.Download, "Concurrent Downloads", (1..8).map { "$it" }, Cfg.dlWorkers.use() - 1, sub = "How many songs to download at once") { Cfg.dlWorkers.set(it + 1) } } }', '    { Group("Downloads") { SRow(SG.Download, "Download settings", "Manage queues, speed and storage", chevron = true, onClick = { open("downloads") }) } }')
    s=once(s, '        Group("Downloads") {\n            SPick(SG.Download, "Concurrent Downloads", (1..8).map { "$it" }, Cfg.dlWorkers.use() - 1, sub = "How many songs to download at once") { Cfg.dlWorkers.set(it + 1) }\n            Div()\n            SSwitch(SG.Pulse, "Discord Rich Presence"', '        Group("Discord") {\n            SSwitch(SG.Pulse, "Discord Rich Presence"')
    # Preview the current cover-matched player control, not the obsolete independent button shape.
    s=once(s, 'val ps = Cfg.playStyle.use(); val shape = Cfg.btnShape.use()', 'val ps = Cfg.playStyle.use()')
    s=once(s, '    val cShape = Cfg.coverShape.use(); val th = Cfg.seekThick.use()\n', '''    val cShape = Cfg.coverShape.use(); val th = Cfg.seekThick.use()
    val artMode = Cfg.artShape.use(); val coverRadius = Cfg.coverRadius.use()
    val previewShape = remember(cShape, artMode, coverRadius) {
        if (artMode == 3 || cShape == 3) playfulShape("preview")
        else when (cShape) { 1 -> CircleShape; 2 -> RoundedCornerShape(2.dp); else -> RoundedCornerShape((coverRadius * 0.45f).dp) }
    }
''')
    s=once(s, '.clip(when (cShape) { 1 -> CircleShape; 2 -> androidx.compose.ui.graphics.RectangleShape; 3 -> playfulShape("preview"); else -> RoundedCornerShape((Cfg.coverRadius.use() * 0.45f).dp) })', '.clip(previewShape)')
    s=once(s, 'val bg = if (ps == 1) a else if (ps == 2) Color.Transparent else Color.White', 'val bg = if (ps == 2) Color.Transparent else a')
    s=once(s, 'Box(Modifier.size(sz).clip(btnShapeOf(shape, sz)).background(bg).then(if (ps == 2) Modifier.border(2.dp, Color.White, btnShapeOf(shape, sz)) else Modifier)', 'Box(Modifier.size(sz).clip(previewShape).background(bg).then(if (ps == 2) Modifier.border(2.dp, Color.White, previewShape) else Modifier)')
    s=once(s, 'tint = if (ps == 1) C.onAccent else if (ps == 2) Color.White else Color(0xFF111111)', 'tint = if (ps == 2) Color.White else C.onAccent')
    s=once(s, '        Group(null) {\n            SSwitch(SG.Cover, "Show Album Art"', '        Group("Visible elements") {\n            SSwitch(SG.Cover, "Show Album Art"')
    s=once(s, '        Label("Layout Style")\n        Column(Modifier.padding(horizontal = 14.dp)) { Segmented(listOf("Compact", "Normal", "Roomy"), Cfg.npSpacing.use(), { Cfg.npSpacing.set(it) }) }', '        Group("Layout style") { SChoice("Spacing", listOf("Compact", "Normal", "Roomy"), Cfg.npSpacing.use()) { Cfg.npSpacing.set(it) } }')
    # Previous update made the independent button-shape setting obsolete; keep its stored value,
    # expose the actual cover shape selector (above) and the live appearance preference instead.
    s=once(s, '            SChoice("Button Style", listOf("Rounded", "Circle", "Sharp"), Cfg.btnShape.use()) { Cfg.btnShape.set(it) }', '            SRow(SG.Buttons, "Play button shape", "Matches the current song’s cover")\n            SChoice("Button appearance", listOf("Filled", "Outline"), if (Cfg.playStyle.use() == 2) 1 else 0) { Cfg.playStyle.set(if (it == 1) 2 else 1) }')
    s=once(s, '        Group(null) {\n            val on = Cfg.vizStyle.use() != 4', '        Group("Visualizer") {\n            val on = Cfg.vizStyle.use() != 4')
    s=once(s, '        Group("Look") {\n            val ls2 = Cfg.lyricSize.use()', '        Group("Look & timing") {\n            val ls2 = Cfg.lyricSize.use()')
    s=once(s, '{ Label("Lyrics Position"); Column(Modifier.padding(horizontal = 14.dp)) { Segmented(listOf("Top", "Center", "Bottom"), Cfg.lyricPos.use(), { Cfg.lyricPos.set(it) }) } }', '{ Group("Lyrics position") { SChoice("Focused line", listOf("Top", "Center", "Bottom"), Cfg.lyricPos.use()) { Cfg.lyricPos.set(it) } } }')
    s=once(s, '        // Language comes first: every language is written in itself, so anyone can find theirs\n        Group(null) {', '        // Language comes first: every language is written in itself, so anyone can find theirs\n        Group("Language & display") {')
    s=once(s, '        Group(null) {\n            SRow(SG.Buttons, "Buttons"', '        Group("Theme & shapes") {\n            SRow(SG.Buttons, "Buttons"')
    s=once(s, '        Group(null) {\n            SRow(SG.Motion, "Motion"', '        Group("Motion & interaction") {\n            SRow(SG.Motion, "Motion"')
    s=once(s, '    Group(null) {\n        SSlider("Crossfade"', '    Group("Audio engine") {\n        SSlider("Crossfade"')
    s=once(s, '        SRow(SG.Viz, "Equalizer", value = eqName, chevron = true, onClick = { Dialogs.sheet { EqSheet() } })\n    }', '    }\n    Group("Equalizer") {\n        SRow(SG.Viz, "Equalizer", value = eqName, chevron = true, onClick = { Dialogs.sheet { EqSheet() } })\n    }')
    s=once(s, '        Group("More") {\n            SRow(SG.Account, "YouTube Account"', '        Group("Accounts & diagnostics") {\n            SRow(SG.Account, "YouTube Account"')
    return s


def ecosystem_screen(s):
    s=between(s, '@Composable\nfun Group(title: String?', '/** .item */', '''@Composable
fun Group(title: String?, content: @Composable ColumnScope.() -> Unit) {
    val radius = Cfg.cardRadius.use().dp
    val shape = RoundedCornerShape(radius)
    Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp).fillMaxWidth().clip(shape).background(C.surface).border(1.dp, C.line, shape)) {
        if (title != null) T(title.uppercase(), 11.sp, W750, C.sub, spacing = 0.55.sp, lines = 2, modifier = Modifier.padding(start = 14.dp, end = 14.dp, top = 13.dp, bottom = 4.dp))
        content()
        Spacer(Modifier.height(4.dp))
    }
}
''')
    s=once(s, 'Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).then(if (onClick != null) Modifier.clickable { Hap.tap(); onClick() } else Modifier).padding(horizontal = 18.dp, vertical = 14.dp),\n        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {\n        Icon(ic, tint = C.sub)', 'Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).then(if (onClick != null) Modifier.clickable { Hap.tap(); onClick() } else Modifier).padding(horizontal = 14.dp, vertical = 9.dp),\n        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {\n        Box(Modifier.size(36.dp).clip(RoundedCornerShape(12.dp)).background(mix(accent, 0.17f, C.surface3)), contentAlignment = Alignment.Center) { Icon(ic, size = 20.dp, tint = accent) }')
    s=once(s, 'Column(Modifier.weight(1f)) { T(title, 15.sp, W650); if (sub.isNotEmpty()) T(sub, 13.sp, color = C.sub, lines = 3) }', 'Column(Modifier.weight(1f)) { T(title, 15.sp, W650, lines = 2); if (sub.isNotEmpty()) T(sub, 12.sp, color = C.sub, lines = 5, modifier = Modifier.padding(top = 2.dp)) }')
    return s



DISCORD_VERSION = '2.30.1'
DISCORD_NAME = 'The Settings Ecosystem Update'
DISCORD_MARK = '// ECOSYSTEM-2.30.1: Discord settings card\n'
DISCORD_NOTES = [
    'Redesigned the Discord settings card in Appearance with matching rounded expressive badges, a recognizable Discord logo and a wrench icon.',
    'Improved the title and status hierarchy, divider alignment, accent-colored toggle and customization row, with readable wrapping for long descriptions.',
    'Rich Presence, live status, account settings and existing customization behavior are preserved.'
]

def discord_hub(s):
    s=once(s, 'import androidx.compose.ui.graphics.drawscope.Stroke\n', 'import androidx.compose.ui.graphics.drawscope.Stroke\nimport androidx.compose.ui.graphics.drawscope.scale\nimport androidx.compose.ui.graphics.vector.PathParser\n')
    s=once(s, 'private fun appearanceBlocks(): List<@Composable () -> Unit> = listOf(', '''/** Dedicated Discord glyphs: one stable expressive silhouette and two distinct icons. */
@Composable
private fun DiscordSettingsBadge(customize: Boolean) {
    val badge = mix(accent, 0.46f, C.surface3)
    val ink = C.text
    val glyph = remember(customize) {
        val data = if (customize) {
            "M14.7 4.2 A5.8 5.8 0 0 0 7.4 11.5 L2.9 16.1 A2.6 2.6 0 0 0 6.6 19.8 L11.1 15.3 A5.8 5.8 0 0 0 18.5 8 L14.6 11.9 L11.7 9 Z"
        } else {
            "M20.3 4.5 C18.6 3.7 16.8 3.1 15 2.8 L14.3 4.3 C12.8 4 11.2 4 9.7 4.3 L9 2.8 C7.2 3.1 5.4 3.7 3.7 4.5 C0.7 9 0 13.4 0.5 17.7 C2.5 19.2 4.5 20.2 6.6 20.8 L8 18.5 C7.2 18.2 6.4 17.8 5.6 17.3 L6.2 16.8 C9.8 18.5 14.2 18.5 17.8 16.8 L18.4 17.3 C17.6 17.8 16.8 18.2 16 18.5 L17.4 20.8 C19.5 20.2 21.5 19.2 23.5 17.7 C24 13.4 23.3 9 20.3 4.5 Z"
        }
        PathParser().parsePathString(data).toPath()
    }
    Box(Modifier.size(38.dp).clip(SettingsWave).background(badge), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(21.dp)) {
            scale(size.width / 24f, size.height / 24f, pivot = Offset.Zero) {
                if (customize) drawPath(glyph, ink, style = Stroke(width = 1.8f, cap = androidx.compose.ui.graphics.StrokeCap.Round, join = androidx.compose.ui.graphics.StrokeJoin.Round))
                else {
                    drawPath(glyph, ink)
                    drawOval(badge, topLeft = Offset(6.1f, 10.1f), size = Size(4.0f, 4.7f))
                    drawOval(badge, topLeft = Offset(13.9f, 10.1f), size = Size(4.0f, 4.7f))
                }
            }
        }
    }
}

@Composable
private fun DiscordSettingsRow(customize: Boolean, title: String, sub: String, onClick: () -> Unit, trailing: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 66.dp).clickable { Hap.tap(); onClick() }.padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(13.dp)) {
        DiscordSettingsBadge(customize)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            T(title, 15.5.sp, W750, lines = 3)
            if (sub.isNotBlank()) T(sub, 13.sp, color = C.sub, lines = 8, lh = 18.sp)
        }
        trailing()
    }
}

private fun appearanceBlocks(): List<@Composable () -> Unit> = listOf(''')
    s=once(s, '''        val loggedIn by DiscordRpc.loggedIn.collectAsState()
        val status by DiscordRpc.status.collectAsState()
        Group("Discord") {
            SSwitch(SG.Pulse, "Discord Rich Presence", status, rpc) { Prefs.setDiscordRpc(it) }
            Div()
            SRow(SG.Customize, "Customize Discord Status", "Activity name, format, live timeline and pause behavior", chevron = true, onClick = { Dialogs.sheet { DiscordCustomizeSheet() } })
        }''', '''        val status by DiscordRpc.status.collectAsState()
        Group("Discord") {
            DiscordSettingsRow(false, "Discord Rich Presence", status, onClick = { Prefs.setDiscordRpc(!rpc) }) {
                Switch(rpc) { Prefs.setDiscordRpc(it) }
            }
            Box(Modifier.padding(start = 65.dp, end = 14.dp).fillMaxWidth().height(1.dp).background(C.line))
            DiscordSettingsRow(true, "Customize Discord Status", "Activity name, format, live timeline and pause behavior", onClick = { Dialogs.sheet { DiscordCustomizeSheet() } }) {
                Icon(Ic.Chevron, Modifier.rotate(-90f), 18.dp, C.sub)
            }
        }''')
    return s



NAV_VERSION = '2.30.2'
NAV_NAME = 'The Settings Ecosystem Update'
NAV_MARK = '// STRATA-2.30.2: independent navigation entries and horizontal collection back gestures\n'
NAV_NOTES = [
    'Swipe right to return from artist, album, playlist and Favorites pages, just like Settings. Short swipes settle back into place; longer swipes and quick flicks go back one page.',
    'Each opened collection has its own navigation identity, including repeated visits to the same artist or album. Earlier pages remain mounted with their scroll position and local UI state.',
    'Page headers are keyed to individual navigation entries; stale callbacks and missing collections cannot close an unrelated page. Selection remains intact when navigating back.'
]

def navigation_ui(s):
    s=once(s, 'sealed class Page {', '''sealed class Page {
    // Data class equality describes the destination, not an individual visit.
    val visitId: Long = nextVisit.incrementAndGet()
    companion object { private val nextVisit = java.util.concurrent.atomic.AtomicLong(0L) }''')
    s=once(s, '    fun open(p: Page) { Hap.tap(); leaving.value = null; stack.add(p) }', '''    fun keyAt(index: Int, p: Page): Pair<Int, Long> = index to p.visitId
    val topKey: Pair<Int, Long>? get() = stack.lastOrNull()?.let { keyAt(stack.lastIndex, it) }
    fun isCurrent(key: Pair<Int, Long>?): Boolean = key != null && topKey == key
    fun backIfCurrent(key: Pair<Int, Long>?): Boolean = if (isCurrent(key)) back() else false
    fun open(p: Page) {
        Hap.tap(); leaving.value = null
        // Every collection visit is pushed, even when its route equals a previous visit.
        val visit = when (p) {
            is Page.AlbumP -> p.copy()
            is Page.ArtistP -> p.copy()
            is Page.PlaylistP -> p.copy()
            is Page.SettingsSection -> p.copy()
            else -> p
        }
        stack.add(visit)
    }''')
    s=once(s,'val LocalPageIndex = staticCompositionLocalOf { -1 }','val LocalPageIndex = staticCompositionLocalOf { -1 }\nval LocalPageKey = staticCompositionLocalOf<Pair<Int, Long>?> { null }')
    s=once(s,'object PageHeads { val specs = mutableStateMapOf<Int, HeadSpec>() }','object PageHeads { val specs = mutableStateMapOf<Pair<Int, Long>, HeadSpec>() }')
    s=once(s,'''    val page = LocalPageIndex.current
    if (page >= 0) {
        SideEffect { PageHeads.specs[page] = HeadSpec(title, scrolled, actions) }
        DisposableEffect(page) { onDispose { PageHeads.specs.remove(page) } }''','''    val page = LocalPageKey.current
    if (page != null) {
        SideEffect { PageHeads.specs[page] = HeadSpec(title, scrolled, actions) }
        DisposableEffect(page) { onDispose { PageHeads.specs.remove(page) } }''')
    return s

def navigation_activity(s):
    s=once(s,'private object SettingsSwipe {\n    var owner by mutableStateOf<Pair<Int, Page>?>(null)','private object PageSwipe {\n    var owner by mutableStateOf<Pair<Int, Long>?>(null)')
    s=once(s,'fun clear(key: Pair<Int, Page>)','fun clear(key: Pair<Int, Long>)')
    s=s.replace('SettingsSwipe.', 'PageSwipe.')
    s=once(s,'            key(i, p) {','            key(i, p.visitId) {')
    s=once(s,'''                val settings = p is Page.Settings || p is Page.SettingsSection
                val active = settings && !out && i == Nav.stack.lastIndex && Dialogs.cur.value == null && !NpState.open.value
                val owner = i to p''','''                val owner = Nav.keyAt(i, p)
                val dismissible = p is Page.Settings || p is Page.SettingsSection || p is Page.AlbumP || p is Page.ArtistP || p is Page.PlaylistP || p is Page.Favorites
                val active = dismissible && !out && Nav.isCurrent(owner) && Dialogs.cur.value == null && !NpState.open.value''')
    s=once(s,'if (commit && Nav.stack.lastIndex == i && Nav.stack.lastOrNull() == p) {','if (commit && Nav.isCurrent(owner)) {')
    s=once(s,'Hap.soft(); Nav.back()\n                            } else dragX = 0f','Hap.soft(); Nav.backIfCurrent(owner)\n                            } else dragX = 0f')
    s=once(s,'CompositionLocalProvider(LocalPageIndex provides i) {','CompositionLocalProvider(LocalPageIndex provides i, LocalPageKey provides owner) {')
    s=once(s,'''            val top = Nav.stack.lastIndex
            PageHeads.specs[top]?.let { h -> key(top, Nav.stack.last()) {
                val pageKey = top to Nav.stack.last()''','''            val pageKey = Nav.topKey
            if (pageKey != null) PageHeads.specs[pageKey]?.let { h -> key(pageKey) {''')
    # Avoid horizontal gestures reaching the underlying library pager when a page is open.
    s=once(s,'HorizontalPager(pager, Modifier.fillMaxSize()) { page ->','HorizontalPager(pager, Modifier.fillMaxSize(), userScrollEnabled = Nav.stack.isEmpty()) { page ->')
    return s

def navigation_library(s):
    s=once(s,'''    if (a == null) { LaunchedEffect(Unit) { Nav.back() }; return }''','''    val visit = LocalPageKey.current
    if (a == null) {
        val current = Nav.isCurrent(visit)
        LaunchedEffect(visit, current) { if (current) Nav.backIfCurrent(visit) }
        return
    }''')
    s=once(s,'Dialogs.sheet { AlbumSheet(a) { Nav.back() } }','Dialogs.sheet { AlbumSheet(a) { Nav.backIfCurrent(visit) } }')
    s=once(s,'''    if (ids == null) { LaunchedEffect(Unit) { Nav.back() }; return }''','''    val visit = LocalPageKey.current
    if (ids == null) {
        val current = Nav.isCurrent(visit)
        LaunchedEffect(visit, current) { if (current) Nav.backIfCurrent(visit) }
        return
    }''')
    s=once(s,'PlaylistActionSheet(name, onRemoved = { Nav.back() }, onRenamed = { Nav.back() })','PlaylistActionSheet(name, onRemoved = { Nav.backIfCurrent(visit) }, onRenamed = { Nav.backIfCurrent(visit) })')
    return s

PLAYBACK_VERSION = '2.30.3'
PLAYBACK_NAME = 'The Settings Ecosystem Update'
PLAYBACK_MARK = '// STRATA-2.30.3: responsive track changes and expressive library paging\n'
PLAYBACK_NOTES = [
    'Queue metadata preparation and session serialization move off the UI thread. Superseded queue preparations are cancelled and session writes are serialized.',
    'Album-based theme colors now resolve once across both UI layers and commit after the track handoff instead of animating every library row for every frame. Lyric prioritization no longer starts twice.',
    'Playback history is updated off the UI thread, and notification artwork is bounded to 512 pixels and prepared asynchronously. Full-resolution in-app artwork is unchanged.',
    'Albums, Artists, Songs and Playlists now use the fullscreen player’s finger-driven scale and opacity easing, with the same 74% unfocused size. Navigation headers and dock stay anchored; reduced-motion and back gestures are preserved.',
    'Album and artist page accent extraction no longer blocks composition, and the dock’s playback-position refresh is isolated from the tab bar.'
]


def responsive_activity(s):
    s=once(s,'setContent { Themed { BgApp() } }','setContent { Themed(drivesTheme = true) { BgApp() } }')
    s=once(s,'import androidx.compose.ui.graphics.graphicsLayer\n','import androidx.compose.ui.graphics.graphicsLayer\nimport androidx.compose.ui.graphics.TransformOrigin\n')
    s=once(s,'fun Themed(content: @Composable () -> Unit) {','fun Themed(drivesTheme: Boolean = false, content: @Composable () -> Unit) {')
    s=once(s,'@Composable\nfun Themed(drivesTheme:', '''// The app has two Compose roots. Only one resolves the track theme and schedules lyrics.
private object TrackTheme { var coverColor by mutableStateOf<Color?>(null) }

@Composable
fun Themed(drivesTheme:''')
    s=once(s,'''        val cur = q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s }
        // the whole app takes the playing song's cover colour (like --accent)''','''        val cur = remember(songs, q, curIdx) { q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s } }
        // the whole app takes the playing song's cover colour (like --accent)''')
    s=once(s,'''        val fromCover by produceState<androidx.compose.ui.graphics.Color?>(null, coverId, follow) {
            if (!follow || coverId.isNullOrEmpty()) { value = null; return@produceState }
            value = withContext(Dispatchers.Default) { Accents.of(Store.coverFile(coverId)) }
        }''','''        if (drivesTheme) {
            LaunchedEffect(coverId, follow) {
                if (!follow || coverId.isNullOrEmpty()) { TrackTheme.coverColor = null; return@LaunchedEffect }
                // Retain the old hue during a rapid skip. Publish only the last resolved cover.
                delay(120)
                TrackTheme.coverColor = withContext(Dispatchers.Default) { Accents.of(Store.coverFile(coverId)) }
            }
            LaunchedEffect(cur?.id) {
                delay(350)
                cur?.let { ForcedAligner.prioritize(it) }
            }
        }
        val fromCover = TrackTheme.coverColor''')
    s=once(s,'''        val acc by animateColorAsState(target, Motion.move(600), label = "acc")
        SideEffect { C.seed = acc }
        // the cover's two background colours are worked out now, in the background, so the player never stops to do it when it opens
        LaunchedEffect(cur?.id) { cur?.let { ForcedAligner.prioritize(it) } }
        LaunchedEffect(cur?.cover) { cur?.cover?.takeIf { it.isNotEmpty() }?.let { c -> kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { Accents.pal(Store.coverFile(c)) } } }''','''        // The global seed is read by every row, every glass surface and both roots.
        // Commit it once rather than forcing full-screen recomposition at display refresh rate.
        val acc = target
        if (drivesTheme) SideEffect { if (C.seed != acc) C.seed = acc }''')
    s=once(s,'''        HorizontalPager(pager, Modifier.fillMaxSize(), userScrollEnabled = Nav.stack.isEmpty()) { page ->
            when (order.getOrElse(page) { 2 }) { 0 -> AlbumsScreen(); 1 -> ArtistsScreen(); 2 -> SongsScreen(); else -> PlaylistsScreen() }
        }''','''        HorizontalPager(pager, Modifier.fillMaxSize(), userScrollEnabled = Nav.stack.isEmpty()) { page ->
            // Same motion language as the fullscreen player. Read the offset only in the layer.
            Box(Modifier.fillMaxSize().graphicsLayer {
                val off = kotlin.math.abs(pager.currentPage - page + pager.currentPageOffsetFraction).coerceIn(0f, 1f)
                val eased = if (motion && !saving) off * off * (3f - 2f * off) else 0f
                val k = 1f - 0.26f * eased
                transformOrigin = TransformOrigin(0.5f, 0.94f)
                scaleX = k; scaleY = k
                alpha = 1f - 0.30f * eased
            }) {
                when (order.getOrElse(page) { 2 }) { 0 -> AlbumsScreen(); 1 -> ArtistsScreen(); 2 -> SongsScreen(); else -> PlaylistsScreen() }
            }
        }''')
    s=once(s,'''    val acc = accent
    val liquid by Prefs.liquid.collectAsState()''','''    val confirmedId by remember { derivedStateOf { stS.value.id } }
    val acc = accent
    val liquid by Prefs.liquid.collectAsState()''')
    s=once(s,'''    val cur = q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s }
    val confirmedId''','''    val cur = remember(songs, q, curIdx) { q.getOrNull(curIdx)?.let { s -> songs.firstOrNull { it.id == s.id } ?: s } }
    val confirmedId''')
    s=once(s,'''    var lastId by remember { mutableStateOf("") }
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
    }''','''    var lastId by remember { mutableStateOf("") }
    LaunchedEffect(cur?.id, confirmedId) {
        val c = cur ?: return@LaunchedEffect
        if (c.id != confirmedId) return@LaunchedEffect // queue preparation may precede the engine handoff
        if (lastId.isNotEmpty() && lastId != c.id && Sleep.endOfSong.value) { Sleep.endOfSong.value = false; NativePlayer.toggle() }
        if (lastId.isNotEmpty() && lastId != c.id) {
            val playedAt = System.currentTimeMillis()
            // Keep each play even if another skip cancels this composable's effect.
            Store.scope.launch {
                delay(400)
                Store.update(listOf(c.id)) { put("plays", optInt("plays") + 1); put("lastPlayed", maxOf(optLong("lastPlayed"), playedAt)) }
            }
        }
        lastId = c.id
        Ctl.save()
    }
    LaunchedEffect(cur?.id, cur?.cover, confirmedId) {
        val c = cur ?: return@LaunchedEffect
        if (c.id != confirmedId) return@LaunchedEffect
        delay(180)
        val bytes = if (c.cover.isEmpty()) null else withContext(Dispatchers.IO) { sessionArtwork(Store.coverFile(c.cover)) }
        if (NativePlayer.state.value.id == c.id) NativePlayer.artwork(c.id, bytes)
    }''')
    anchor='/** the controls layer: tab headers, selection bar, messages, the dock, the player panel, menus and dialogs */'
    s=once(s,anchor,'''/** Only Android's media-session artwork is bounded; the in-app cover stays full resolution. */
private fun sessionArtwork(file: java.io.File): ByteArray? = runCatching {
    val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
    android.graphics.BitmapFactory.decodeFile(file.path, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return@runCatching null
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / sample > 1024) sample *= 2
    val bitmap = android.graphics.BitmapFactory.decodeFile(file.path, android.graphics.BitmapFactory.Options().apply { inSampleSize = sample }) ?: return@runCatching null
    try {
        val scale = minOf(1f, 512f / maxOf(bitmap.width, bitmap.height))
        val small = if (scale < 1f) android.graphics.Bitmap.createScaledBitmap(bitmap, (bitmap.width * scale).roundToInt().coerceAtLeast(1), (bitmap.height * scale).roundToInt().coerceAtLeast(1), true) else bitmap
        try { java.io.ByteArrayOutputStream().use { out -> if (small.compress(android.graphics.Bitmap.CompressFormat.JPEG, 85, out)) out.toByteArray() else null } }
        finally { if (small !== bitmap) small.recycle() }
    } finally { bitmap.recycle() }
}.getOrNull()

'''+anchor)
    return s


def responsive_prefs(s):
    s=once(s,'import kotlinx.coroutines.launch\n','import kotlinx.coroutines.launch\nimport kotlinx.coroutines.Job\nimport kotlinx.coroutines.SupervisorJob\nimport kotlinx.coroutines.withContext\n')
    s=once(s,'''    private val scope = CoroutineScope(Dispatchers.Main)
    private val file get() = File(Store.root, "session.json")''','''    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val sessionScope = CoroutineScope(SupervisorJob() + Dispatchers.IO.limitedParallelism(1))
    private var loadJob: Job? = null
    private var saveJob: Job? = null
    private val file get() = File(Store.root, "session.json")''')
    s=once(s,'''    private fun load(ctx: Context, l: List<Song>, i: Int, pos: Long, play: Boolean, keep: Boolean = false) {
        queue.value = l
        scope.launch {
            NativePlayer.loadItems(ctx, l.map { itemOf(it) }, i, pos, play, keep)
            NativePlayer.repeat(Prefs.repeat.value)
        }
        save()
    }''','''    private fun load(ctx: Context, l: List<Song>, i: Int, pos: Long, play: Boolean, keep: Boolean = false) {
        queue.value = l
        loadJob?.cancel()
        loadJob = scope.launch {
            val items = withContext(Dispatchers.Default) { l.map { itemOf(it) } }
            // The Media3 engine remains on its own required application thread.
            NativePlayer.loadItems(ctx, items, i, pos, play, keep)
            NativePlayer.repeat(Prefs.repeat.value)
            NativePlayer.refresh()
            save()
        }
    }''')
    s=once(s,'''    fun save() {
        val st = NativePlayer.state.value
        val j = JSONObject().put("queue", JSONArray(queue.value.take(2000).map { it.id })).put("index", st.index).put("t", st.pos / 1000.0)
            .put("shuffle", Prefs.shuffle.value).put("repeat", listOf("off", "all", "one")[Prefs.repeat.value]).put("ctx", context.value)
        Store.scope.launch { try { file.writeText(j.toString()) } catch (_: Exception) { } }
    }''','''    @Synchronized fun save() {
        val st = NativePlayer.state.value
        val songs = queue.value; val shuffled = Prefs.shuffle.value
        val repeat = Prefs.repeat.value; val label = context.value
        saveJob?.cancel()
        saveJob = sessionScope.launch {
            try {
                val j = JSONObject().put("queue", JSONArray(songs.take(2000).map { it.id })).put("index", st.index).put("t", st.pos / 1000.0)
                    .put("shuffle", shuffled).put("repeat", listOf("off", "all", "one")[repeat.coerceIn(0, 2)]).put("ctx", label)
                val dest = file; val tmp = File(dest.path + ".tmp")
                tmp.writeText(j.toString()); if (!tmp.renameTo(dest)) { dest.writeText(j.toString()); tmp.delete() }
            } catch (_: Exception) { }
        }
    }''')
    return s


def responsive_library(s):
    s=once(s,'    val c = remember(cover) { Accents.of(if (cover.isEmpty()) null else Store.coverFile(cover)) } ?: accent','''    val resolved by produceState<androidx.compose.ui.graphics.Color?>(null, cover) {
        value = if (cover.isEmpty()) null else kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) { Accents.of(Store.coverFile(cover)) }
    }
    val c = resolved ?: accent''')
    return s


def responsive_player(s):
    a=s.index('fun Dock(cur: Song?'); b=s.index('val OpenSpring',a)
    chunk=s[a:b]
    chunk=once(chunk,'    val st by NativePlayer.state.collectAsState()\n','')
    chunk=once(chunk,'                MiniBar(cur, st, onOpen)','                DockMini(cur, onOpen)')
    s=s[:a]+chunk+s[b:]
    s=once(s,'@Composable\ninternal fun MiniBar(s: Song, st: NativePlayer.St, onOpen: () -> Unit) {','''// Playback clock invalidates only this child, not the library's tab/dock layout.
@Composable
private fun DockMini(s: Song, onOpen: () -> Unit) {
    val st by NativePlayer.state.collectAsState()
    MiniBar(s, st, onOpen)
}

@Composable
internal fun MiniBar(s: Song, st: NativePlayer.St, onOpen: () -> Unit) {''')
    return s


OVERLAY_VERSION = '2.30.4'
OVERLAY_NAME = 'The Settings Ecosystem Update'
OVERLAY_MARK = '// STRATA-2.30.4: layered navigation and lazy page rendering\n'
OVERLAY_NOTES = [
    'Library and settings pages now swipe away with increasing left-corner curvature, a clockwise tilt and a slight scale-down. The media bar and tabs stay visible while browsing.',
    'Artist and album pages opened from Now Playing stack above the player; going back reveals the same player instead of closing it.',
    'Seasonal particles retain their positions when covered and resume from the same clock when the library is revealed.',
    'The mini-player play/pause shape rotates during playback, while its glyph stays upright. Motion and battery-saving preferences are respected.',
    'Main library tabs prepare grouping, sorting and selection indexes on a worker, cache recent results, and compose only visible lazy rows. Lyric parsing runs off the UI thread and the synced carousel renders a bounded window around the current scroll position.'
]

def overlay_ui(s):
    s=once(s,'val Page?.hidesDock: Boolean get() = this is Page.Settings || this is Page.Scanner || this is Page.SettingsSection','val Page?.hidesDock: Boolean get() = this is Page.Scanner')
    s=once(s,'    val tab = mutableStateOf(0)\n','''    val tab = mutableStateOf(0)
    private val playerVisits = mutableStateListOf<Long>()
    fun abovePlayer(p: Page): Boolean = p.visitId in playerVisits
    val playerOverlay: Boolean get() = stack.lastOrNull()?.let { abovePlayer(it) } == true
''')
    s=once(s,'        stack.add(visit)\n','''        // A route opened while Now Playing is open belongs to its foreground stack.
        // Keep the underlying player mounted, including its current pager position.
        val above = NpState.open.value || playerOverlay
        playerVisits.retainAll(stack.map { it.visitId }.toSet())
        if (above && visit.visitId !in playerVisits) playerVisits.add(visit.visitId)
        stack.add(visit)
''')
    s=once(s,'    val page = LocalPageKey.current\n    if (page != null) {','    val page = LocalPageKey.current\n    if (page != null && !LocalInlinePageHead.current) {')
    s=once(s,'val LocalPageKey = staticCompositionLocalOf<Pair<Int, Long>?> { null }','''val LocalPageKey = staticCompositionLocalOf<Pair<Int, Long>?> { null }
val LocalInlinePageHead = staticCompositionLocalOf { false }''')
    # The glass host uses global rectangles; transformed inline headers must travel with their page, not leave a glass pane behind.
    s=once(s,'        Box(Modifier.matchParentSize().layout { m, c ->','''        if (LocalInlinePageHead.current) {
            Box(Modifier.matchParentSize().clip(RoundedCornerShape(bottomStart = 24.dp, bottomEnd = 24.dp)).background(C.surface.copy(alpha = barA * 0.96f)))
        } else Box(Modifier.matchParentSize().layout { m, c ->''')
    return s


def overlay_activity(s):
    s=once(s,'import androidx.compose.runtime.*\n','''import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
''')
    s=once(s,'    val scope = rememberCoroutineScope()\n    LaunchedEffect(Unit) { Pager.animateTo','    val tabStates = rememberSaveableStateHolder()\n    val scope = rememberCoroutineScope()\n    LaunchedEffect(Unit) { Pager.animateTo')
    s=once(s,'        val leavesOn = Cfg.leaves.use() && motion && !saving && !playerCoversLibrary\n        LeafClockDriver(leavesOn)\n        if (leavesOn && Nav.stack.isEmpty()) FallingLeaves()','''        val leavesOn = Cfg.leaves.use()
        // Do not remove the particle layer while another page is over it. The shared clock
        // stops, and its last frame is still present when the page starts sliding away.
        LeafClockDriver(leavesOn && motion && !saving && !playerCoversLibrary && Nav.stack.isEmpty() && Nav.leaving.value == null)
        if (leavesOn) FallingLeaves()''')
    s=once(s,'        Aurora(motion && !saving && !playerCoversLibrary)','        Aurora(motion && !saving && !playerCoversLibrary && Nav.stack.isEmpty())')
    s=once(s,'        HorizontalPager(pager, Modifier.fillMaxSize(), userScrollEnabled = Nav.stack.isEmpty()) { page ->','        HorizontalPager(pager, Modifier.fillMaxSize(), userScrollEnabled = Nav.stack.isEmpty(), beyondViewportPageCount = 0, key = { order.getOrElse(it) { 2 } }) { page ->')
    s=once(s,'                when (order.getOrElse(page) { 2 }) { 0 -> AlbumsScreen(); 1 -> ArtistsScreen(); 2 -> SongsScreen(); else -> PlaylistsScreen() }','''                val tabId = order.getOrElse(page) { 2 }
                tabStates.SaveableStateProvider(tabId) {
                    when (tabId) { 0 -> AlbumsScreen(); 1 -> ArtistsScreen(); 2 -> SongsScreen(); else -> PlaylistsScreen() }
                }''')
    # Extract the existing gesture/stack renderer so the exact same page can be drawn above the player.
    start=s.index('        val gone = Nav.leaving.value\n',s.index('fun BgApp()'))
    end=s.index('\n        }\n        }\n    }\n}\n\n/** Only Android',start)
    chunk=s[start:end]
    chunk=once(chunk,'        (Nav.stack.mapIndexed { i, p -> Triple(i, p, false) } + listOfNotNull(gone?.takeIf { it.first >= Nav.stack.size }?.let { Triple(it.first, it.second, true) })).forEach { (i, p, out) ->','''        (Nav.stack.mapIndexed { i, p -> Triple(i, p, false) } + listOfNotNull(gone?.takeIf { it.first >= Nav.stack.size }?.let { Triple(it.first, it.second, true) }))
            .filter { (_, p, _) -> Nav.abovePlayer(p) == abovePlayer }.forEach { (i, p, out) ->''')
    chunk=once(chunk,'val active = dismissible && !out && Nav.isCurrent(owner) && Dialogs.cur.value == null && !NpState.open.value','val active = dismissible && !out && Nav.isCurrent(owner) && Dialogs.cur.value == null && (abovePlayer || !NpState.open.value)')
    chunk=once(chunk,'                val density = LocalDensity.current\n','''                val density = LocalDensity.current
                val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
                var swipeWidth by remember { mutableFloatStateOf(1f) }
                val committed = remember { mutableStateOf(false) }
''')
    chunk=once(chunk,'val target = if (commit) width else 0f','val target = if (commit) width * 1.25f else 0f')
    chunk=once(chunk,'{ value, _ -> moveTo(value.coerceIn(0f, width)) }','{ value, _ -> moveTo(value.coerceIn(0f, target.coerceAtLeast(width))) }')
    chunk=once(chunk,'Hap.soft(); Nav.backIfCurrent(owner)','committed.value = true; Hap.soft(); Nav.backIfCurrent(owner)')
    chunk=once(chunk,'settling?.cancel(); width = size.width.toFloat().coerceAtLeast(1f)','settling?.cancel(); width = size.width.toFloat().coerceAtLeast(1f); swipeWidth = width')
    chunk=once(chunk,'enter = slideInHorizontally(Motion.enter(320)) { it / 3 } + fadeIn(Motion.enter(200)), exit = slideOutHorizontally(Motion.exit(200)) { it / 3 } + fadeOut(Motion.exit(160))','enter = slideInHorizontally(Motion.enter(320)) { it } + fadeIn(Motion.enter(200)), exit = slideOutHorizontally(Motion.exit(200)) { if (committed.value) 0 else it } + fadeOut(Motion.exit(160))')
    chunk=once(chunk,'                    Box(Modifier.fillMaxSize().graphicsLayer { translationX = dragX }.background(C.bg)) { if (leavesOn && i == Nav.stack.lastIndex) FallingLeaves(); CompositionLocalProvider(LocalPageIndex provides i, LocalPageKey provides owner) {','''                    Box(Modifier.fillMaxSize().graphicsLayer {
                        val fraction = (dragX / swipeWidth.coerceAtLeast(1f)).coerceIn(0f, 1f)
                        val f = if (motion && !saving) fraction * fraction * (3f - 2f * fraction) else 0f
                        translationX = dragX
                        transformOrigin = TransformOrigin(1f, 0.5f)
                        rotationZ = 11f * f
                        scaleX = 1f - 0.11f * f; scaleY = 1f - 0.11f * f
                        val radius = (116f * f).dp
                        shape = RoundedCornerShape(topStart = radius, bottomStart = radius, topEnd = 0.dp, bottomEnd = 0.dp)
                        clip = true
                    }.background(C.bg)) { CompositionLocalProvider(LocalPageIndex provides i, LocalPageKey provides owner, LocalInlinePageHead provides true) {''')
    # Keep state for stacked pages but dispose expensive covered page compositions; saveable list states return on back.
    # For continuity keep the immediate predecessor mounted during a gesture.
    s=s[:start]+'''        // Root header is behind the sliding overlay, so it is revealed naturally on dismissal.
        if (Nav.stack.any { !Nav.abovePlayer(it) } || Nav.leaving.value?.second?.let { !Nav.abovePlayer(it) } == true) {
            val tid = order.getOrElse(Nav.tab.value) { 2 }
            CompositionLocalProvider(LocalInlinePageHead provides true) {
                HeadBar(TabsCfg.NAMES[tid], TabScroll.v[tid], false) { Tools(sortTab = tid) }
            }
        }
        StackWindows(false)
'''+s[end:]
    insert=s.index('/** Only Android')
    s=s[:insert]+'''/** Shared full-size page stack: library below the dock, player-origin windows above Now Playing. */
@Composable
private fun StackWindows(abovePlayer: Boolean) {
'''+chunk+'''\n}\n\n'''+s[insert:]
    s=once(s,'        Hap.soft(); if (full) full = false else Nav.back()','        Hap.soft(); if (Nav.playerOverlay) Nav.back() else if (full) full = false else Nav.back()')
    a=s.index('        if (Nav.stack.isEmpty()) {',s.index('fun FgApp()'))
    b=s.index('\n        }\n        AnimatedVisibility(Sel.ids',a)
    s=s[:a]+'''        if (Nav.stack.none { !Nav.abovePlayer(it) } && Nav.leaving.value?.second?.let { !Nav.abovePlayer(it) } != true) {
            val tid = TabsCfg.order.collectAsState().value.getOrElse(Nav.tab.value) { 2 }
            Head(TabsCfg.NAMES[tid], TabScroll.v[tid]) { Tools(sortTab = tid) }
        }'''+s[b:]
    s=once(s,'        if (cur != null && Morph.carrying) FloatingMini(cur)','''        if (cur != null && Morph.carrying) FloatingMini(cur)
        // Artist/album windows from the fullscreen player do not alter Morph or NpState.
        // Their own inline headers move and clip with their content.
        if (Nav.playerOverlay || Nav.leaving.value?.second?.let { Nav.abovePlayer(it) } == true) StackWindows(true)''')
    return s


def overlay_library(s):
    marker='@Composable\nfun AlbumsScreen() {'
    helper='''// Cache recent immutable tab models, not composed rows or decoded bitmaps. The cache is
// owned by the main thread; all expensive grouping/sorting takes place on Default.
private object LibraryTabModels {
    val recent = LinkedHashMap<List<Any?>, Any>()
    fun put(key: List<Any?>, value: Any) {
        recent.remove(key); recent[key] = value
        while (recent.size > 12) recent.remove(recent.keys.first())
    }
}

@Composable
private fun <T : Any> libraryModelState(keys: List<Any?>, initial: T, compute: () -> T): Pair<T, Boolean> {
    @Suppress("UNCHECKED_CAST")
    val cached = remember(keys) { LibraryTabModels.recent[keys] as? T }
    // Keep the previous model visible during refreshes (play-count changes, edits, etc.).
    // A previously visited tab can show its cache immediately after re-entering.
    val result by produceState<Pair<T, Boolean>>(Pair(cached ?: initial, cached != null), keys) {
        if (cached != null) value = Pair(cached, true)
        else {
            val snapshot = androidx.compose.runtime.snapshots.Snapshot.takeSnapshot()
            val model = try {
                kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) {
                    snapshot.enter { compute() }
                }
            } finally { snapshot.dispose() }
            LibraryTabModels.put(keys, model); value = Pair(model, true)
        }
    }
    return result
}

@Composable
internal fun <T : Any> libraryModel(keys: List<Any?>, initial: T, compute: () -> T): T = libraryModelState(keys, initial, compute).first

@Composable
private fun TabLoading() {
    Box(Modifier.fillMaxWidth().padding(28.dp), contentAlignment = Alignment.Center) {
        T("Loading…", 14.sp, W600, C.sub)
    }
}

@Composable
private fun filterModelKey(): List<Any?> = listOf(Filt.genre.toList(), Filt.artist.toList(), Filt.decade.toList(), Filt.length.toList(), Filt.favs.value, Filt.recent.value)

'''
    s=once(s,marker,helper+marker)
    a=s.index('    val albums = remember(songs, sortK',s.index('fun AlbumsScreen()'))
    b=s.index('    Box(Modifier.fillMaxSize())',a)
    s=s[:a]+'''    val filterKey = filterModelKey()
    val (model, loaded) = libraryModelState(listOf("albums", songs, sortK, sortD, favs, filterKey), Pair(emptyList<Album>(), emptyList<Song>())) {
        val albums = Sorting.albums(Store.albums(songs.filter { Filt.pass(it, favs.keys) }))
        val keys = albums.map { it.key }.toHashSet()
        albums to songs.filter { it.albumKey in keys }
    }
    val (albums, selectionScope) = model
'''+s[b:]
    a=s.index('    val artists = remember(songs',s.index('fun ArtistsScreen()'))
    b=s.index('    Box(Modifier.fillMaxSize())',a)
    s=s[:a]+'''    val filterKey = filterModelKey()
    val (model, loaded) = libraryModelState(listOf("artists", songs, favA, favs, sortK, sortD, filterKey), Triple(emptyList<Map.Entry<String, List<Song>>>(), emptyMap<String, List<Song>>(), emptyList<Song>())) {
        val all = Store.artists(songs)
        val artists = Sorting.artists(Store.artists(songs.filter { Filt.pass(it, favs.keys) }).entries.toList(), favA)
        Triple(artists, all, artists.flatMap { all[it.key].orEmpty() }.distinctBy { it.id })
    }
    val (artists, allArtists, selectionScope) = model
'''+s[b:]
    a=s.index('    val list = remember(songs, sortK',s.index('fun SongsScreen()'))
    b=s.index('    Box(Modifier.fillMaxSize())',a)
    s=s[:a]+'''    val filterKey = filterModelKey()
    val (list, loaded) = libraryModelState(listOf("songs", songs, sortK, sortD, favs, filterKey), emptyList<Song>()) {
        Sorting.songs(songs.filter { Filt.pass(it, favs.keys) })
    }
    val total = remember(list) { list.sumOf { it.durMs } }
'''+s[b:]
    s=once(s,'            if (songs.isEmpty()) item(span = { GridItemSpan(maxLineSpan) }) { AddMusicEmpty() }','            if (songs.isEmpty()) item(span = { GridItemSpan(maxLineSpan) }) { AddMusicEmpty() }\n            else if (!loaded) item(span = { GridItemSpan(maxLineSpan) }) { TabLoading() }')
    # There are two identical empty-list lines; scope each replacement to its function.
    for name in ('ArtistsScreen', 'SongsScreen'):
        x=s.index('fun '+name+'()'); y=s.index('\n@Composable',x)
        ch=s[x:y]
        ch=once(ch,'            if (songs.isEmpty()) item { AddMusicEmpty() }','            if (songs.isEmpty()) item { AddMusicEmpty() }\n            else if (!loaded) item { TabLoading() }')
        s=s[:x]+ch+s[y:]
    s=once(s,'fmtLong(list.sumOf { it.durMs })} · ${Sorting.label(2)}','fmtLong(total)} · ${Sorting.label(2)}')
    a=s.index('fun PlaylistsScreen()'); b=s.index('\n@Composable',a)
    chunk=s[a:b]
    chunk=once(chunk,'val by = remember(songs) { songs.associateBy { it.id } }','val by = libraryModel(listOf("playlist-index", songs), emptyMap<String, Song>()) { songs.associateBy { it.id } }')
    chunk=once(chunk,'val plNames = remember(pls, sortK, sortD) { Sorting.playlists(pls.keys.toList()) { n -> pls[n]?.size ?: 0 } }','val (plNames, namesLoaded) = libraryModelState(listOf("playlist-names", pls, sortK, sortD), emptyList<String>()) { Sorting.playlists(pls.keys.toList()) { n -> pls[n]?.size ?: 0 } }')
    chunk=once(chunk,'            items(plNames, key = { it }) { name ->','            if (!namesLoaded && pls.isNotEmpty()) item { TabLoading() }\n            items(plNames, key = { it }) { name ->')
    s=s[:a]+chunk+s[b:]
    return s


def overlay_player(s):
    s=once(s,'    val shape = SongThemeShape(song)\n    val src = remember','''    val shape = SongThemeShape(song)
    val motion by Prefs.motion.collectAsState(); val saving by Prefs.saving.collectAsState()
    // The outline turns, not the pause/play glyph. The spin runs only when this dock is visible.
    var angle by remember { mutableFloatStateOf(0f) }
    val spinning = playing && motion && !saving && !NpState.open.value
    LaunchedEffect(spinning) {
        if (spinning) {
            var last = 0L
            while (true) withFrameNanos { frame ->
                if (last != 0L) angle = (angle + (frame - last).coerceIn(0L, 50_000_000L) / 1_000_000_000f * 24f) % 360f
                last = frame
            }
        }
    }
    val src = remember''')
    old='''        Box(
            Modifier.matchParentSize().clip(shape)
                .background(mix(a, 0.86f, C.surface3))
                .border(1.dp, Color.White.copy(alpha = 0.08f), shape)
                .clickable(src, null) { Hap.press(); onClick() },
            contentAlignment = Alignment.Center
        ) {
            Icon(if (playing) Ic.Pause else Ic.Play, size = 20.dp, tint = C.onAccent)
        }'''
    new='''        Box(Modifier.matchParentSize().graphicsLayer { rotationZ = angle }.clip(shape)
            .background(mix(a, 0.86f, C.surface3)).border(1.dp, Color.White.copy(alpha = 0.08f), shape))
        Box(Modifier.matchParentSize().clickable(src, null) { Hap.press(); onClick() }, contentAlignment = Alignment.Center) {
            Icon(if (playing) Ic.Pause else Ic.Play, size = 20.dp, tint = C.onAccent)
        }'''
    s=once(s,old,new)
    s=once(s,'{ onClose(); Nav.open(Page.ArtistP(name)) }','{ Nav.open(Page.ArtistP(name)) }')
    s=once(s,'{ onClose(); Nav.open(Page.AlbumP(al.key)) }','{ Nav.open(Page.AlbumP(al.key)) }')
    s=once(s,'{ onClose(); Nav.open(Page.ArtistP(primaryArtist(s.artist).ifBlank { s.albumArtist })) }','{ Nav.open(Page.ArtistP(primaryArtist(s.artist).ifBlank { s.albumArtist })) }')
    # Pause offscreen animation as soon as a swipe begins, not after both pages are built.
    s=once(s,'pager.currentPage == page || (pager.isScrollInProgress && pager.targetPage == page)','pager.settledPage == page && !pager.isScrollInProgress && !Nav.playerOverlay')
    s=once(s,'    var ly by remember(s.id, v) { mutableStateOf(Online.cachedLyrics(s.id)) }\n    var loading by remember(s.id, v) { mutableStateOf(ly == null) }','    var ly by remember(s.id, v) { mutableStateOf<Online.Lyrics?>(null) }\n    var loading by remember(s.id, v) { mutableStateOf(true) }')
    s=once(s,'    LaunchedEffect(s.id, v) { if (ly == null) { ly = withContext(Dispatchers.IO) { try { Online.fetchLyrics(s) } catch (_: Exception) { failed = true; null } }; loading = false } }','''    LaunchedEffect(s.id, v) {
        try { ly = withContext(Dispatchers.IO) { Online.cachedLyrics(s.id) ?: Online.fetchLyrics(s) } }
        catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (_: Exception) { failed = true }
        loading = false
    }''')
    # Artist data is expensive on first composition. Build only when this page is composed.
    a=s.index('private fun NpArtistPage('); b=s.index('\n/**',a)
    ch=s[a:b]
    ch=once(ch,'val mine = remember(songs, name) { Store.artists(songs)[name] ?: emptyList() }','val mine = libraryModel(listOf("np-artist", songs, name), emptyList<Song>()) { Store.artists(songs)[name].orEmpty() }')
    ch=once(ch,'val albums = remember(mine) { Store.albums(mine).sortedByDescending { it.year.ifBlank { "0" } } }','val albums = libraryModel(listOf("np-albums", mine), emptyList<Album>()) { Store.albums(mine).sortedByDescending { it.year.ifBlank { "0" } } }')
    s=s[:a]+ch+s[b:]
    return s


def overlay_lyrics(s):
    s=once(s,'    androidx.compose.ui.layout.Layout(content = {\n        rows.forEach { row ->','''    // A bounded window around the scroll coordinate. The old Layout composed and measured
    // the entire song on every first entry, even though only a handful of lines were visible.
    val bucket by remember(rows) { derivedStateOf { ((if (browsing) manual else scroll.value).coerceIn(0f, lastRow).toInt() / 8) * 8 } }
    val firstRow = (bucket - 14).coerceAtLeast(0)
    val endRow = (bucket + 22).coerceAtMost(rows.size)
    androidx.compose.ui.layout.Layout(content = {
        for (rowIndex in firstRow until endRow) key(rowIndex) {
            val row = rows[rowIndex]''')
    s=once(s,'val sv = (if (browsing) manual else scroll.value).coerceIn(0f, (ps.size - 1).toFloat())','val sv = ((if (browsing) manual else scroll.value) - firstRow).coerceIn(0f, (ps.size - 1).toFloat())')
    s=once(s,'            val mv = markerRow.value.coerceIn(0f, (ps.size - 1).toFloat())','''            val localMarker = markerRow.value - firstRow
            if (localMarker < 0f || localMarker > ps.size - 1f) return@layout
            val mv = localMarker.coerceIn(0f, (ps.size - 1).toFloat())''')
    # Don't keep hidden row scroll/morph animation running while transitioning away.
    s=once(s,'LaunchedEffect(focus, lines) { wheel.animateTo(focus.target, spring(0.62f, 103f)) }','LaunchedEffect(focus, lines, pageActive) { if (pageActive) wheel.animateTo(focus.target, spring(0.62f, 103f)) }')
    s=once(s,'LaunchedEffect(focusRow, browsing, lines) {\n        if (!browsing) {','LaunchedEffect(focusRow, browsing, lines, pageActive) {\n        if (pageActive && !browsing) {')
    return s


def overlay_actions(s):
    s=once(s,'Act(Ic.Disc, "Go to Album") { NpState.open.value = false; Nav.open(Page.AlbumP(one.albumKey)) }','Act(Ic.Disc, "Go to Album") { Nav.open(Page.AlbumP(one.albumKey)) }')
    s=once(s,'Act(Ic.Person, "Go to Artist") { NpState.open.value = false; Nav.open(Page.ArtistP(primaryArtist(one.artist).ifBlank { one.albumArtist })) }','Act(Ic.Person, "Go to Artist") { Nav.open(Page.ArtistP(primaryArtist(one.artist).ifBlank { one.albumArtist })) }')
    return s


# 2.30.5 — lightweight native timing, no speech model in the Android app.
VOICE_VERSION = '2.30.5'
VOICE_NAME = 'The Settings Ecosystem Update'
VOICE_MARK = '// STRATA-2.30.5: native acoustic lyric timing'
VOICE_NOTES = [
    'Removed the downloadable speech model and its ONNX Runtime dependency. The native word-timing engine works entirely on-device without a model download.',
    'Improved native vocal isolation and consonant-sensitive onset detection, with a robust local threshold to reduce false triggers from loud percussion.',
    'Improved monotonic syllable alignment: confident acoustic matches anchor the timing, while weaker matches fall back to a speech-duration estimate. Short pauses no longer stretch word highlights unnecessarily.',
    'Preserve original enhanced LRC word timestamps from providers and imported lyrics; re-time older locally generated lyrics from their retained source on demand.',
    'Cancel superseded decoding and timing work when skipping songs, and remove the old model cache in the background. Keep the existing lyric controls, offsets and diagnostics.'
]

def native_voice(s):
    # Center weighting remains strong for a centered mix but has a floor for widened or doubled vocals.
    s=once(s,'vm[(size_t)t * NB + k] = mag[(size_t)t * NB + k] * mh * s * s;',
        'vm[(size_t)t * NB + k] = mag[(size_t)t * NB + k] * mh * (0.08f + 0.92f * s * s);')
    # Reuse previous compressed bins (one log per bin instead of two), cap transients,
    # and favor the formant range without dropping consonant information.
    s=once(s,'    for (int t = 0; t < T; t++) {\n        double e = 0;', '''    float previous[NB] = {0};
    for (int t = 0; t < T; t++) {
        double e = 0;''')
    s=once(s,'''        if (t > 0) for (int k = f0; k <= f1; k++) {
            double d = log1p(0.05 * vm[(size_t)t * NB + k]) - log1p(0.05 * vm[(size_t)(t - 1) * NB + k]);
            if (d > 0) fl += d;
        }''','''        for (int k = f0; k <= f1; k++) {
            float now = log1pf(0.05f * vm[(size_t)t * NB + k]);
            float d = now - previous[k]; previous[k] = now;
            if (t > 0 && d > 0) {
                double hz = (k + KLO) * binhz;
                float w = hz < 350 ? 0.35f : (hz < 3000 ? 1.0f : 0.65f);
                fl += w * fminf(d, 0.75f);
            }
        }''')
    # A loud transient should not determine the threshold for the entire line.
    s=once(s,'''    float fmax = 1e-6f;
    for (int t = s; t <= e; t++) if (v->flux[t] > fmax) fmax = v->flux[t];''','''    float fmax = 1e-6f;
    float mean = 0.0f;
    for (int t = s; t <= e; t++) mean += v->flux[t];
    mean /= (float)(e - s + 1);
    for (int t = s; t <= e; t++) if (v->flux[t] > fmax) fmax = v->flux[t];
    float ref = fmax < mean * 3.0f ? fmax : fmax * 0.25f + mean * 2.25f;
    if (ref < 1e-6f) ref = 1e-6f;''')
    s=once(s,'        if (x < fluxFrac * fmax) continue;', '''        if (x <= 1e-6f || x < fluxFrac * ref) continue;
        if (!v->voiced[t] && !(t + 1 < T && v->voiced[t + 1]) && !(t + 2 < T && v->voiced[t + 2])) continue;''')
    s=once(s,'strength[Nc] = x / fmax > 1 ? 1 : x / fmax;', 'strength[Nc] = x / ref > 1 ? 1 : x / ref;')
    # Use bounded timing penalties and prefer strong nearby matches over distant guesses.
    s=once(s,'double scale = 1.5 * (dur / (Ns > 0 ? Ns : 1)) + 0.1;', 'double scale = fmin(0.32, fmax(0.09, 0.90 * dur / (Ns > 0 ? Ns : 1) + 0.035));')
    s=once(s,'if (nmatch >= (Ns * 2 + 4) / 5 && nmatch >= 2) {','if (nmatch >= (Ns * 3 + 4) / 5 && nmatch >= 2) {')
    # Original code retained partial DP matches even if quality was too low. Restore the prior in that case.
    s=once(s,'''            prev = j;
        }
    }
    // a start that lands in silence''','''            prev = j;
        }
    } else {
        for (int j = 0; j < Ns; j++) tsyl[j] = exp_t[j];
    }
    // a start that lands in silence''')
    # Prevent forward-only silence correction from collapsing a long string of syllables into the last frame.
    s=once(s,'''    for (int j = 1; j < Ns; j++) if (tsyl[j] < tsyl[j - 1] + 0.04) tsyl[j] = tsyl[j - 1] + 0.04;''','''    double gap = fmin(0.04, fmax(0.0, (te - ts) / (Ns + 1)));
    for (int j = 0; j < Ns; j++) {
        double lo = j == 0 ? ts : tsyl[j - 1] + gap;
        double hi = te - (Ns - j) * gap;
        if (hi < lo) hi = lo;
        tsyl[j] = fmin(hi, fmax(lo, tsyl[j]));
    }''')
    return s

def lightweight_aligner(s):
    s=once(s,'const val GEN = 4','const val GEN = 5')
    s=once(s,'private val judged = HashMap<String, Int>()','private val judged = java.util.concurrent.ConcurrentHashMap<String, Int>()')
    s=once(s,'''        // (a song timed before the speech model was on this phone is timed again once it is)
        val wantsSpeech = speechWanted() && !rec.optBoolean("speechTried")
        if ((rec.optInt("alignGen", 0) >= GEN && !wantsSpeech) || rec.optBoolean("instrumental") || rec.optBoolean("none")) return no()''','''        if (rec.optInt("alignGen", 0) >= GEN || rec.optBoolean("instrumental") || rec.optBoolean("none")) return no()''')
    # Native provider timestamps must not be touched even when stored in syncedSrc.
    s=once(s,'''        return if (Online.parseLrc(src).size >= 2) true else no()''','''        val lines = Online.parseLrc(src)
        return if (lines.size >= 2 && lines.any { it.text.isNotBlank() && !it.tagged }) true else no()''')
    # Preserve enhanced timestamps for provider/import unless user explicitly requests re-sync.
    s=once(s,'''        r.put("syncedSrc", src); r.put("synced", src); r.remove("aligned"); r.remove("alignGen")''','''        // A manual resync starts from the line stamps, even if the source supplied word tags.
        val plain = Online.parseLrc(src).joinToString("\\n") { "[${WordTiming.stamp(it.ms / 1000.0)}]${it.text}" }
        r.put("syncedSrc", plain); r.put("synced", plain); r.remove("aligned"); r.remove("alignGen")''')
    # Cancel stale requests before expensive work; restore worker-thread priority afterwards.
    s=between(s,'    private fun stepAside(urgent: Boolean)', '    private fun bumpLater()', '''    private fun stepAside(urgent: Boolean, id: String) {
        if ((!urgent && urgentN.get() > 0) || (urgent && latestUrgent != null && latestUrgent != id)) throw Yielded()
    }

    private suspend fun run(s: Song, urgent: Boolean): Boolean {
        val rec = recOf(s.id) ?: return false
        val src = sourceOf(rec)
        fun fail(why: String): Boolean {
            Diag.log("word timing ${s.title}: $why")
            if (recOf(s.id) === rec && sourceOf(rec) == src) {
                rec.put("alignGen", GEN); Store.save(); _failed.value = _failed.value + s.id
            }
            return false
        }
        val tid = android.os.Process.myTid()
        val priority = android.os.Process.getThreadPriority(tid)
        try {
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND)
            stepAside(urgent, s.id)
            val lines = if (src != null) Online.parseLrc(src) else emptyList()
            if (src == null || lines.size < 2) return fail("no timed lines to work from")
            if (!Voice.load()) return fail("the timing engine isn't available on this phone")
            val offsets = Store.settings().optJSONObject("offsets")
            val offset = offsets?.optDouble(s.id, 0.0)?.takeIf { it.isFinite() } ?: 0.0
            val t0 = System.currentTimeMillis()
            // Decode once, without intermediate model passes. Cancel at decoder progress callbacks.
            val pcm = PcmLoader.load(File(Store.app.filesDir, s.path), { _progress.value = 0.02f + 0.33f * it; stepAside(urgent, s.id) })
            val t1 = System.currentTimeMillis()
            stepAside(urgent, s.id)
            if (pcm.n < PcmLoader.RATE * 8) return fail("the song is too short")
            val timed = WordTiming.align(pcm, lines, offset) { _progress.value = it; stepAside(urgent, s.id) }
                ?: return fail("no line could be lined up with the singing")
            stepAside(urgent, s.id)
            // Never overwrite lyrics that the listener imported or changed while the worker was running.
            if (recOf(s.id) !== rec || sourceOf(rec) != src || (offsets?.optDouble(s.id, 0.0)?.takeIf { it.isFinite() } ?: 0.0) != offset) return false
            rec.put("syncedSrc", src); rec.put("synced", timed.render(null).trimEnd()); rec.put("aligned", true)
            rec.put("alignGen", GEN); rec.remove("speech"); rec.remove("speechTried")
            offsets?.remove(s.id)
            Store.save()
            Diag.log("word timing ${s.title}: native v$GEN, read ${t1 - t0} ms, align ${System.currentTimeMillis() - t1} ms, placed ${timed.placed}/${lines.size}, shift ${WordTiming.sign(timed.shift)}")
            _failed.value = _failed.value - s.id
            bumpLater()
            return true
        } catch (_: Yielded) {
            return false
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            return fail(e.message ?: e.javaClass.simpleName)
        } finally {
            try { android.os.Process.setThreadPriority(tid, priority) } catch (_: Exception) { }
        }
    }

''')
    # Respect cancellation when the multi-piece decoder calls its progress callback; do not fall back to full decode on cancellation.
    return s

def native_wordtiming(s):
    # True enhanced-LRC lines should keep their own timing, even in a mixed tagged/untagged lyric file.
    s=once(s,'if (w != null && parts.isNotEmpty()) {','if (w != null && parts.isNotEmpty() && !line.tagged) {')
    s=once(s,'val shift = (offset + residual).coerceIn(-3.0, 3.0)', 'val shift = if (lines.any { it.tagged }) offset else (offset + residual).coerceIn(-3.0, 3.0)')
    # Allow rapid rap words to retain their order without overrunning very short lines.
    s=once(s,'''                    for (k in ss.indices) {
                        ss[k] = max(ss[k] + 0.03, first)
                        if (k > 0) ss[k] = max(ss[k], ss[k - 1] + 0.06)        // words never pile up on the same instant
                    }''','''                    val minGap = min(0.045, max(0.0, (lastOK - first) / max(1, ss.size)))
                    for (k in ss.indices) {
                        ss[k] = max(ss[k], first)
                        if (k > 0) ss[k] = max(ss[k], ss[k - 1] + minGap)
                    }''')
    s=once(s,'val stop = min(max(ee[k] + 0.03, ss[k] + 0.1), nextStart)','val stop = min(max(ee[k], ss[k] + 0.045), max(ss[k], nextStart))')
    s=once(s,'                    val lastOK = max(sl.first, sl.second - 0.12)\n                    val first = max(sl.first, prevStamp)','                    val first = max(sl.first, prevStamp)\n                    val lastOK = max(first, sl.second - 0.05)')
    # Don't let an ad-lib's end push forward the next main lyric line.
    s=once(s,'if (q > 0) { found[i] = true; done++; prevEnd = endOut[0] }','if (q > 0) { found[i] = true; done++; if (!isAdlib(line.text)) prevEnd = endOut[0] }')
    return s

def no_model_settings(s):
    return between(s,'            SSwitch(SG.Lyrics, "Listen for the words",', '            SRow(SG.Library, "LRC Providers",', '''            SRow(SG.Lyrics, "Native lyric timing", "Offline vocal and syllable alignment. No speech model or download required.", value = "On-device"); Div()
''')

def no_model_activity(s):
    return once(s,'        Store.init(this)', '''        Store.init(this)
        Store.scope.launch { SpeechModel.removeLegacyCache() }''')

def retire_model(s):
    # Leave only a small migration helper at the former model's location. No model/network/inference code remains.
    return '''package com.auraos.music.next

import java.io.File

internal object SpeechModel {
    fun removeLegacyCache() {
        try { File(Store.app.filesDir, "speech").deleteRecursively() } catch (_: Exception) { }
    }
}
'''

def no_model_report(s):
    a='        r.append("Speech model:'
    if s.count(a)!=1: raise ValueError('missing report anchor')
    start=s.index(a);end=s.index('\n',start)
    return s[:start]+'''        r.append("Timing engine: native acoustic alignment v${ForcedAligner.GEN} · no speech model · Bluetooth delay ${if (AudioRoute.bluetooth.value) "${AudioRoute.delayMs()} ms" else "none (no Bluetooth output)"}\\n")'''+s[end:]

def native_selftest(s):
    return between(s,'    /** Speech model test, started by CI:', '\n}', '''    /** Native timing integration test. The existing CI entry point is retained, but no download is needed. */
    fun asr(ctx: Context, arg: String) {
        val dir = ctx.getExternalFilesDir("asrtest") ?: return
        if (arg == "init") { Log.w("Strata", "ASRTEST dir=${dir.absolutePath}"); return }
        thread(name = "native-timing-test") {
            try {
                val pcm = PcmLoader.load(File(dir, "speech.m4a"))
                check(Voice.load()) { "native voice unavailable" }
                val voice = Voice.nAnalyze(pcm.left, pcm.right, pcm.n, PcmLoader.RATE)
                check(voice != 0L) { "no acoustic analysis" }
                val t = System.currentTimeMillis()
                try {
                    val all = ArrayList<Double>()
                    for (base in listOf(0.5, 3.5, 6.5)) {
                        val starts = DoubleArray(4); val ends = DoubleArray(4); val end = DoubleArray(1)
                        val q = Voice.nAlignLine(voice, base - 0.15, base + 2.2, 0.0, base, 0.2, IntArray(4) { 1 }, IntArray(4), starts, ends, end)
                        check(q > 0 && starts.all { it.isFinite() } && (1 until starts.size).all { starts[it] > starts[it - 1] }) { "invalid timing at $base" }
                        check(starts.indices.all { ends[it].isFinite() && ends[it] >= starts[it] }) { "invalid word end" }
                        all.addAll(starts.toList())
                    }
                    Log.w("Strata", "ASRTEST native_ms=${System.currentTimeMillis() - t} starts=${all.joinToString(",") { "%.3f".format(java.util.Locale.US, it) }}")
                } finally { Voice.nFree(voice) }
            } catch (e: Throwable) { Log.w("Strata", "ASRTEST error=${e.javaClass.simpleName}: ${e.message}") }
            finally { Log.w("Strata", "ASRTEST done") }
        }
    }
''')

def no_onnx(s):
    s=once(s,'    nextImplementation "com.microsoft.onnxruntime:onnxruntime-android:1.20.0"\n','')
    s=once(s,'    nextImplementation "org.apache.commons:commons-compress:1.21"\n','')
    return s



FRONT_VERSION = '2.30.6'
FRONT_NAME = 'The Settings Ecosystem Update'
FRONT_MARK = '// STRATA-2.30.6: foreground window stacking'
FRONT_NOTES = [
    'Library and settings windows now sit above the media bar, tab buttons and underlying player controls, rather than being covered by the dock.',
    'The dock and underlying page remain mounted and are revealed during the curved, tilted swipe-back animation.',
    'Back navigation closes the topmost window before dismissing the fullscreen player. Collection selection remains accessible.',
    'All previous lyric engine and performance improvements are retained.'
]

def front_activity(s):
    # There is now one window stack, all in the foreground Compose root. The
    # library and persistent dock keep their existing positions and lifecycle.
    start=s.index('        // Root header is behind the sliding overlay,')
    end=s.index('\n        StackWindows(false)', start)+len('\n        StackWindows(false)')
    s=s[:start]+s[end:]
    s=once(s, '/** Shared full-size page stack: library below the dock, player-origin windows above Now Playing. */', '/** Full-size windows above the dock and Now Playing, with stable entries across navigation. */')
    s=once(s, 'private fun StackWindows(abovePlayer: Boolean) {', 'private fun StackWindows() {')
    s=once(s, '            .filter { (_, p, _) -> Nav.abovePlayer(p) == abovePlayer }.forEach { (i, p, out) ->', '            .forEach { (i, p, out) ->')
    s=once(s, ' && (abovePlayer || !NpState.open.value)', '')
    # Hit-test the page itself even when no horizontal-dismiss gesture is enabled.
    # Do not consume events: sliders, scrolling and other child controls keep priority.
    s=once(s, '                    Box(Modifier.fillMaxSize().then(gesture)) {', '''                    Box(Modifier.fillMaxSize().pointerInput(owner) {
                        awaitPointerEventScope { while (true) { awaitPointerEvent() } }
                    }.then(gesture)) {''')
    s=once(s, 'LocalPageKey provides owner, LocalInlinePageHead provides true)', '''LocalPageKey provides owner, LocalInlinePageHead provides true,
                        LocalBottom provides (WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding() + 24.dp))''')
    s=once(s, 'Hap.soft(); if (Nav.playerOverlay) Nav.back() else if (full) full = false else Nav.back()', 'Hap.soft(); if (Nav.stack.isNotEmpty()) Nav.back() else if (full) full = false')
    # The root header should stay drawn behind the new foreground stack, not be
    # recreated in the background root on every open/close.
    s=once(s, '''        if (Nav.stack.none { !Nav.abovePlayer(it) } && Nav.leaving.value?.second?.let { !Nav.abovePlayer(it) } != true) {
            val tid = TabsCfg.order.collectAsState().value.getOrElse(Nav.tab.value) { 2 }
            Head(TabsCfg.NAMES[tid], TabScroll.v[tid]) { Tools(sortTab = tid) }
        }''', '''            val tid = TabsCfg.order.collectAsState().value.getOrElse(Nav.tab.value) { 2 }
            Head(TabsCfg.NAMES[tid], TabScroll.v[tid]) { Tools(sortTab = tid) }''')
    sel='        AnimatedVisibility(Sel.ids.isNotEmpty(), enter = slideInVertically(Motion.enter(260)) { -it }, exit = slideOutVertically(Motion.exit(180)) { -it }) { SelectionBar() }'
    s=once(s, sel+'\n', '')
    s=once(s, '''        // Artist/album windows from the fullscreen player do not alter Morph or NpState.
        // Their own inline headers move and clip with their content.
        if (Nav.playerOverlay || Nav.leaving.value?.second?.let { Nav.abovePlayer(it) } == true) StackWindows(true)''', '''        // All opened windows are drawn last, over the dock and player. Their
        // own inline headers travel with the window; dialogs stay above them.
        StackWindows()
        // Keep the active multi-selection toolbar usable on collection pages.
        AnimatedVisibility(Sel.ids.isNotEmpty() && (!full || Nav.stack.isNotEmpty()), enter = slideInVertically(Motion.enter(260)) { -it }, exit = slideOutVertically(Motion.exit(180)) { -it }) { SelectionBar() }''')
    return s

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=pathlib.Path,default=ROOT);p.add_argument('--check',action='store_true');p.add_argument('--artifact',type=pathlib.Path);p.add_argument('--allow-changed-base',action='store_true',help='Advanced: only if you have manually reviewed the source changes; exact anchors are still required.')
    a=p.parse_args(); root=a.root.resolve(); outputs={}; allfiles=[]
    for name, transform in FUNCS.items():
        rel=BASE/name; path=root/rel; data=path.read_bytes(); text=data.decode('utf-8'); allfiles.append(rel)
        if MARK.strip() in text: continue
        expected=HASHES.get(name)
        if expected and blob(data)!=expected and not a.allow_changed_base: raise ValueError(f'{rel} changed since the audited native-next snapshot (expected {expected}; got {blob(data)}). Refusing to overwrite newer code.')
        result=transform(text)
        # Put marker after file-level @file annotations, in front of package declaration.
        result=once(result,'package com.auraos.music.next',MARK+'package com.auraos.music.next')
        outputs[rel]=result.encode('utf-8')
    for name in ('CohesiveActions.kt','CohesiveExports.kt'):
        rel=BASE/name
        if not (root/rel).is_file(): raise ValueError(f'Missing new source file: {rel}')
        allfiles.append(rel)
    rel_data=json.loads((root/RELEASE).read_text(encoding='utf-8')); releases=rel_data['releases'];allfiles.append(RELEASE)
    if releases[0]['version'] not in (VERSION,FIX_VERSION,PERF_VERSION,LYRIC_VERSION,MARKER_VERSION,SMOOTH_VERSION, SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        if releases[0]['version']!='2.28.0': raise ValueError(f"Expected 2.28.0; found {releases[0]['version']}. Refusing to overwrite release history.")
        releases.insert(0,{'version':VERSION,'name':NAME,'date':'2026-12-15','notes':NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    # Apply the follow-up against staged 2.29.0 output, not the pre-integration source.
    for name, transform in FIX_FUNCS.items():
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if FIX_MARK.strip() in source: continue
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',FIX_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == VERSION:
        releases.insert(0,{'version':FIX_VERSION,'name':FIX_NAME,'date':'2026-12-15','notes':FIX_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (FIX_VERSION, PERF_VERSION, LYRIC_VERSION, MARKER_VERSION, SMOOTH_VERSION, SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, transform in PERF_FUNCS.items():
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if PERF_MARK.strip() in source: continue
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',PERF_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == FIX_VERSION:
        releases.insert(0,{'version':PERF_VERSION,'name':PERF_NAME,'date':'2026-12-15','notes':PERF_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (PERF_VERSION, LYRIC_VERSION, MARKER_VERSION, SMOOTH_VERSION, SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, transform in LYRIC_FUNCS.items():
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if LYRIC_MARK.strip() in source: continue
        if blob(data) != 'f977aa6b7a33d0a465186c7cd9075003d11b1aa3' and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since audited snapshot; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',LYRIC_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == PERF_VERSION:
        releases.insert(0,{'version':LYRIC_VERSION,'name':LYRIC_NAME,'date':'2026-12-15','notes':LYRIC_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (LYRIC_VERSION, MARKER_VERSION, SMOOTH_VERSION, SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    rel=BASE/'LyricsCarousel.kt'
    if rel not in allfiles: allfiles.append(rel)
    data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
    source=data.decode('utf-8')
    if MARKER_MARK.strip() not in source:
        if blob(data) != 'd60c7595324f734c4ccc7ee56519626bebbaaad0' and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.29.3 build; refusing to overwrite newer code.')
        result=marker_carousel(source)
        outputs[rel]=once(result,'package com.auraos.music.next',MARKER_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == LYRIC_VERSION:
        releases.insert(0,{'version':MARKER_VERSION,'name':MARKER_NAME,'date':'2026-12-15','notes':MARKER_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (MARKER_VERSION, SMOOTH_VERSION, SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, transform in SMOOTH_FUNCS.items():
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if SMOOTH_MARK.strip() in source: continue
        if blob(data) != SMOOTH_HASHES[name] and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.29.4 build; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',SMOOTH_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == MARKER_VERSION:
        releases.insert(0,{'version':SMOOTH_VERSION,'name':SMOOTH_NAME,'date':'2026-12-16','notes':SMOOTH_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (SMOOTH_VERSION, SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    rel=BASE/'PlayerUi.kt'
    if rel not in allfiles: allfiles.append(rel)
    data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
    source=data.decode('utf-8')
    if SWIPE_MARK.strip() not in source:
        if blob(data) != 'b4d1ed7dee55ee08dc72f240cd727e427ff30e51' and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.29.5 build; refusing to overwrite newer code.')
        result=swipe_player(source)
        outputs[rel]=once(result,'package com.auraos.music.next',SWIPE_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == SMOOTH_VERSION:
        releases.insert(0,{'version':SWIPE_VERSION,'name':SWIPE_NAME,'date':'2026-12-16','notes':SWIPE_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (SWIPE_VERSION, FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, expected, transform in (('Ui.kt','06714494d9628d6c281c7385e96ba5078511692e', fullscreen_ui), ('PlayerUi.kt','c082efef5a2f929e951446358fba6970931a9dc6', fullscreen_player)):
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if FULLCOVER_MARK.strip() in source: continue
        if blob(data) != expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.29.6 build; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',FULLCOVER_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == SWIPE_VERSION:
        releases.insert(0,{'version':FULLCOVER_VERSION,'name':FULLCOVER_NAME,'date':'2026-12-16','notes':FULLCOVER_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (FULLCOVER_VERSION, SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    rel=BASE/'PlayerUi.kt'
    if rel not in allfiles: allfiles.append(rel)
    data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
    source=data.decode('utf-8')
    if SHAPE_MARK.strip() not in source:
        if blob(data) != 'd1dcc3dd2319b28d3b4ca5dfb5999cc3e6475214' and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the prepared 2.29.7 source; refusing to overwrite newer code.')
        result=expressive_player(source)
        outputs[rel]=once(result,'package com.auraos.music.next',SHAPE_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == FULLCOVER_VERSION:
        releases.insert(0,{'version':SHAPE_VERSION,'name':SHAPE_NAME,'date':'2026-12-16','notes':SHAPE_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (SHAPE_VERSION, THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, expected, transform in (('PlayerUi.kt','b7f823f1b3bc775c351806e9d6e4d7f4839ecb9f', themed_player), ('NextActivity.kt','b9fe0627d141084788a9fefac4a3b8917eb10330', themed_navigation)):
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if THEME_MARK.strip() in source: continue
        if blob(data) != expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.29.8 build; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',THEME_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == SHAPE_VERSION:
        releases.insert(0,{'version':THEME_VERSION,'name':THEME_NAME,'date':'2026-12-16','notes':THEME_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (THEME_VERSION, ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    # The settings hub is an original repository source file. Verify its Git blob before patching.
    for name, expected, transform in (
        ('SettingsHub.kt', '29ae64e2b821a5b2201d3f9d136267c708df7fc2', ecosystem_hub),
        ('SettingsScreen.kt', 'ccef61586e0c37b474d582066509ec7972d96594', ecosystem_screen),
    ):
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if ECOSYSTEM_MARK.strip() in source: continue
        if blob(data) != expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the audited 2.29.9 build; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',ECOSYSTEM_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == THEME_VERSION:
        releases.insert(0,{'version':ECOSYSTEM_VERSION,'name':ECOSYSTEM_NAME,'date':'2026-12-16','notes':ECOSYSTEM_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (ECOSYSTEM_VERSION, DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    rel=BASE/'SettingsHub.kt'
    data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
    source=data.decode('utf-8')
    if DISCORD_MARK.strip() not in source:
        if blob(data) != '583edf776248eade98140a8b5192c389cf355a72' and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.30.0 build; refusing to overwrite newer code.')
        result=discord_hub(source)
        outputs[rel]=once(result,'package com.auraos.music.next',DISCORD_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == ECOSYSTEM_VERSION:
        releases.insert(0,{'version':DISCORD_VERSION,'name':DISCORD_NAME,'date':'2026-12-16','notes':DISCORD_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (DISCORD_VERSION, NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, expected, transform in (
        ('Ui.kt', 'd19b2456b0b97b8bd1d34dd0c37f78b5f320c5b8', navigation_ui),
        ('NextActivity.kt', '9c3a4ad2854a4345009149a00f42eef0cca06d34', navigation_activity),
        ('Library.kt', 'e3199939e046d423833e3754263618f0a5bfaf48', navigation_library),
    ):
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if NAV_MARK.strip() in source: continue
        if blob(data) != expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the prepared 2.30.1 source; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',NAV_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == DISCORD_VERSION:
        releases.insert(0,{'version':NAV_VERSION,'name':NAV_NAME,'date':'2026-12-16','notes':NAV_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (NAV_VERSION, PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, expected, transform in (
        ('NextActivity.kt', '27a0083fcf42126ab0858d6f98a861bf93485146', responsive_activity),
        ('Library.kt', '2f55da68e646580010dd68f38e9c7fd2a611efcb', responsive_library),
        ('PlayerUi.kt', 'af58fcb882b54749fb5ffef4fa0d7ce14ad7fcd9', responsive_player),
        ('Prefs.kt', 'e5c4760a537371ade09fd399ebfb9393fa01bc10', responsive_prefs),
    ):
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if PLAYBACK_MARK.strip() in source: continue
        if blob(data) != expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the audited 2.30.2 source; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',PLAYBACK_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == NAV_VERSION:
        releases.insert(0,{'version':PLAYBACK_VERSION,'name':PLAYBACK_NAME,'date':'2026-12-16','notes':PLAYBACK_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (PLAYBACK_VERSION, OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    for name, expected, transform in (
        ('Ui.kt', 'b4a0b418da0ca321cb43c062ae46a7644d5e5e99', overlay_ui),
        ('NextActivity.kt', '7c190641ae299eb5888ed88bf562361ed8844c26', overlay_activity),
        ('Library.kt', 'e05e2d68612502b40142481424d90561d8eb6c76', overlay_library),
        ('PlayerUi.kt', 'a7a392d69f42111d53fecc2d3aeca225df833f6f', overlay_player),
        ('LyricsCarousel.kt', '493e44446c158239a888eb69f751aa026b5bfd22', overlay_lyrics),
        ('CohesiveActions.kt', 'ef50ffa19d8f19e5081834965055c31ef50ea37d', overlay_actions),
    ):
        rel=BASE/name
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if OVERLAY_MARK.strip() in source: continue
        if blob(data) != expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the verified 2.30.3 source; refusing to overwrite newer code.')
        result=transform(source)
        outputs[rel]=once(result,'package com.auraos.music.next',OVERLAY_MARK+'package com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == PLAYBACK_VERSION:
        releases.insert(0,{'version':OVERLAY_VERSION,'name':OVERLAY_NAME,'date':'2026-12-16','notes':OVERLAY_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (OVERLAY_VERSION, VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    # Voice engine changes include native C and the build dependency list.
    for rel, expected, transform in (
        (BASE/'ForcedAligner.kt', 'be72ce109b8cb61b57bb660814f4f104f240a3c3', lightweight_aligner),
        (BASE/'WordTiming.kt', '82fd2b2fba4396f831a6a848ecea4fa7fab8ea51', native_wordtiming),
        (BASE/'SettingsHub.kt', 'ec6b91466275c44e2760557d0b040608e299288b', no_model_settings),
        (BASE/'NextActivity.kt', 'e3389bc221fe90fd0e6b283009f8ab3a59fd7c7a', no_model_activity),
        (BASE/'SpeechModel.kt', 'e013248e9bf5330320bbfc6dfd895bfc9b687c2d', retire_model),
        (BASE/'TimingReport.kt', '9ce9e8b860071227a948fd018f62c51bae91625b', no_model_report),
        (BASE/'SelfTest.kt', '788c60b8a781403720edeb080a4aaf63f9fe4762', native_selftest),
        (pathlib.Path('android/app/src/next/cpp/voice/strata_voice.c'), 'e799347e9b25226d0576e1424e570dbc8b719869', native_voice),
        (pathlib.Path('android/app/build.gradle'), '91bdff751d0069d51ae5a0a998da722793b123eb', no_onnx),
    ):
        if rel not in allfiles: allfiles.append(rel)
        data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
        source=data.decode('utf-8')
        if VOICE_MARK in source: continue
        if blob(data)!=expected and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the audited 2.30.4 source; refusing to overwrite newer code.')
        result=transform(source)
        if rel.suffix == '.kt':
            result=once(result,'package com.auraos.music.next',VOICE_MARK+'\npackage com.auraos.music.next')
        else: result=VOICE_MARK+'\n'+result
        outputs[rel]=result.encode('utf-8')
    if releases[0]['version'] == OVERLAY_VERSION:
        releases.insert(0,{'version':VOICE_VERSION,'name':VOICE_NAME,'date':'2026-12-16','notes':VOICE_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] not in (VOICE_VERSION, FRONT_VERSION):
        raise ValueError('Unexpected release version; refusing to downgrade.')
    rel=BASE/'NextActivity.kt'
    data=outputs[rel] if rel in outputs else (root/rel).read_bytes()
    source=data.decode('utf-8')
    if FRONT_MARK not in source:
        if blob(data) != 'ffa3673ae2724f2a1e484de5b7e7264a5622e20c' and not a.allow_changed_base:
            raise ValueError(f'{rel} changed since the prepared 2.30.5 source; refusing to overwrite newer code.')
        outputs[rel]=once(front_activity(source),'package com.auraos.music.next',FRONT_MARK+'\npackage com.auraos.music.next').encode('utf-8')
    if releases[0]['version'] == VOICE_VERSION:
        releases.insert(0,{'version':FRONT_VERSION,'name':FRONT_NAME,'date':'2026-12-16','notes':FRONT_NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
    elif releases[0]['version'] != FRONT_VERSION:
        raise ValueError('Unexpected release version; refusing to downgrade.')
    print(f'Validated {len(allfiles)} source/release paths; {len(outputs)} need integration.')
    if a.check: return
    # Stage every result before replacing any file.
    for rel,data in outputs.items():
        path=root/rel; temp=path.with_name(path.name+'.cohesive-tmp');temp.write_bytes(data);os.replace(temp,path)
    if a.artifact:
        dest=a.artifact.resolve();dest.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for rel in allfiles: z.write(root/rel,rel.as_posix())
        print(f'Full drop-in replacement files: {dest}')
    print(f'Strata Music {FRONT_VERSION} — {FRONT_NAME} ready for the Android build.')
if __name__=='__main__':
    try: main()
    except Exception as e: print(f'COHESIVE UPDATE STOPPED: {e}',file=sys.stderr);sys.exit(1)
