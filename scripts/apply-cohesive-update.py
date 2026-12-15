#!/usr/bin/env python3
"""Apply Strata Music 2.29.0 to the verified native-next snapshot.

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
    if releases[0]['version']!=VERSION:
        if releases[0]['version']!='2.28.0': raise ValueError(f"Expected 2.28.0; found {releases[0]['version']}. Refusing to overwrite release history.")
        releases.insert(0,{'version':VERSION,'name':NAME,'date':'2026-12-15','notes':NOTES})
        outputs[RELEASE]=(json.dumps(rel_data,ensure_ascii=False,indent=1)+'\n').encode()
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
    print(f'Strata Music {VERSION} — {NAME} ready for the Android build.')
if __name__=='__main__':
    try: main()
    except Exception as e: print(f'COHESIVE UPDATE STOPPED: {e}',file=sys.stderr);sys.exit(1)
