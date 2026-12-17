package com.auraos.music.next

import android.content.Context

/** CI only: `am start --es open <screen>` jumps straight to a screen for the side-by-side screenshots. */
object Tour {
    fun open(ctx: Context, o: String) {
        val k = o.substringBefore(":"); val v = o.substringAfter(":", "")
        Dialogs.close(); NpState.open.value = false; Nav.stack.clear(); Prefs.setNpLyrics(false)
        val songs = Store.songs.value
        val byTitle = songs.sortedBy { it.title.lowercase() }
        when (k) {
            "tab" -> Nav.tab.value = v.toInt()
            "album" -> Store.albums().firstOrNull { it.title == v }?.let { Nav.open(Page.AlbumP(it.key)) }
            "artist" -> Nav.open(Page.ArtistP(v))
            "settings" -> Nav.open(Page.Settings)
            "search" -> Nav.open(Page.Search)
            "scanner" -> Nav.open(Page.Scanner)
            "section" -> { Nav.open(Page.Settings); Nav.open(Page.SettingsSection(v)) }
            "intro" -> Onboard.start()
            "filter" -> Dialogs.sheet { FilterSheet() }
            "songmenu" -> songs.firstOrNull { it.title == v }?.let { s -> Dialogs.sheet { SongSheet(s) } }
            "play" -> songs.firstOrNull { it.title == v }?.let { s -> Ctl.play(ctx, byTitle, byTitle.indexOf(s), "Songs", false) }
            "player" -> NpState.open.value = true
            "speed" -> { NpState.open.value = true; Dialogs.sheet { SpeedSheet() } }
            "toggle" -> com.auraos.music.NativePlayer.toggle()
            "prev" -> com.auraos.music.NativePlayer.prev()
            "set" -> when (v) {   // settings the tests flip
                "dots" -> Prefs.setCompactTabs(!Prefs.compactTabs.value); "full" -> Prefs.setFullscreen(!Prefs.fullscreen.value)
                "vizpause" -> Prefs.setVizPaused(!Prefs.vizPaused.value); "remote" -> Sphere.demoRemote(); "close" -> Dialogs.close(); "playon" -> Store.songs.value.take(12).let { l -> if (l.isNotEmpty()) PlayOn.ask(Store.app, "album", "Afterglow", l, false) }; "local" -> Sphere.setRemote(false); "pitch" -> { Prefs.setSpeedPitch(false); Prefs.setPitch(3f); Prefs.rememberSong(true) }
            }
            "season" -> { Cfg.leaves.set(true); Cfg.season.set(v.toInt()); Prefs.setMotion(true) }   // 0 = by date, 1..4 = autumn..summer
            "lyrics" -> { Prefs.setNpLyrics(true); NpState.open.value = true }
            "queue" -> { NpState.open.value = true; Dialogs.sheet { QueueSheet() } }
            "npmenu" -> { NpState.open.value = true; Ctl.queue.value.getOrNull(com.auraos.music.NativePlayer.state.value.index)?.let { s -> Dialogs.sheet { NpSheet(s) } } }
        }
    }
}
