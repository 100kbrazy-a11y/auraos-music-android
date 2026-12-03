#!/bin/bash
# Opens Strata Music Next in the emulator with the sample library, visits every main screen and prints small screenshots
# into the log (base64 between ==IMG name== / ==END== markers), plus any crash.
P=com.auraos.music.next
adb install -r Strata-Music-Next.apk
adb shell pm grant $P android.permission.POST_NOTIFICATIONS || true
adb logcat -c
(adb logcat -v brief '*:W' > live.txt 2>/dev/null &)
adb shell am start -n $P/com.auraos.music.next.NextActivity --ez seedDemo true --ez liquid false
sleep 25
adb shell dumpsys meminfo com.auraos.music.next | head -20
center() {  # center of the first node whose text is $1
  adb shell uiautomator dump /sdcard/u.xml >/dev/null 2>&1; adb pull /sdcard/u.xml u.xml >/dev/null 2>&1
  python3 - "$1" <<'PY'
import re,sys
t=open('u.xml',encoding='utf-8').read()
for m in re.finditer(r'<node [^>]*>', t):
    n=m.group(0)
    if f'text="{sys.argv[1]}"' in n:
        a,b,c,d=map(int,re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',n).groups()); print((a+c)//2,(b+d)//2); break
PY
}
tapt() { xy=$(center "$1"); [ -n "$xy" ] && adb shell input tap $xy; sleep ${2:-3}; }
shot() { adb exec-out screencap -p > "$1.png"; }
back() { adb shell input keyevent 4; sleep 2; }
go() { adb shell am start -n $P/com.auraos.music.next.NextActivity --es open "$1" >/dev/null; sleep ${2:-3}; }
go tab:0; shot 01-albums
go tab:1; shot 02-artists
go tab:2; shot 03-songs
go tab:3; shot 04-playlists
go album:Afterglow; shot 05-album
go artist:Kairo; shot 06-artist
go songmenu:Daydream; shot 12-songmenu
go filter; shot 14-filter
go search; adb shell input text blue; sleep 3; shot 11-search
go settings; shot 10-settings
adb shell input swipe 540 1900 540 600 400; sleep 2; shot 13-settings2
go tab:2; go "play:Blue 2" 4; shot 07-mini
go player 4; shot 08-player
go npmenu; shot 09-npmenu
go lyrics 5; shot 16-lyrics
go queue; shot 17-queue
go player 4; adb shell input tap 540 1884; sleep 3; shot 18-paused; adb shell input tap 540 1884; sleep 3; adb shell input tap 540 1884; sleep 2; adb shell input tap 540 1884; sleep 3; echo "APP PID after tapping play: $(adb shell pidof $P)"; go toggle 3; go toggle 3; adb shell input keyevent 85; sleep 2; adb shell input keyevent 85; sleep 2
go prev 2; adb shell input keyevent 88; sleep 2; shot 19-playing
go speed 3; shot 20-speed
go set:pitch 2; go speed 3; shot 21-pitch
go set:dots 1; go player 4; shot 22-dots; go set:dots 1
go set:vizpause 1; go player 2; go toggle 3; shot 23-vizpaused; go toggle 2; go set:vizpause 1
go set:full 1; go tab:0 3; shot 24-fullscreen; go section:look 3; shot 24b-fullscreen-settings; go set:full 1
go section:sphere 6; shot 25-sphere
go tab:0 2; go set:remote 4; shot 28-remote-mini; echo '==SESSION=='; adb shell dumpsys media_session | grep -iE 'description=|state=PlaybackState|package=com.auraos' | head -8; echo '==ENDSESSION=='; go player 4; shot 29-remote-player; go set:local 3; shot 30-local-again
go set:remote 2; sleep 6;  go set:playon 3; shot 31-playon; go set:close 2
go section:sphere 6; shot 32-sphere-paired; go set:local 2
go section:playback 3; shot 26-playback
go section:colors 3; shot 27-colors
go tab:0 2; go season:1 4; shot 40-autumn; go season:2 4; shot 41-winter; go season:3 4; shot 42-spring; go season:4 4; shot 43-summer; go season:0 2
pidof_app=$(adb shell pidof $P); echo "APP PID after tests: ${pidof_app:-DEAD}"
adb shell am force-stop $P; sleep 2
adb shell am start -n $P/com.auraos.music.next.NextActivity --ez liquid true; sleep 20
shot 12-liquid; adb shell input tap 540 1300; sleep 5; shot 13-liquid2
adb get-state || echo "EMULATOR GONE after liquid glass"
adb shell input keyevent 4 >/dev/null 2>&1; sleep 1; echo '==ANR=='; adb root >/dev/null 2>&1; sleep 2; adb shell 'for f in /data/anr/*; do if grep -q "Cmd line: com.auraos" $f; then echo "FILE $f"; grep -E "^\"[^\"]+\" .*(Runnable|Native)" $f | head -20; grep -A60 "^\"main\"" $f | head -70; fi; done' 2>&1 | head -160; echo '==ENDANR==';
echo '==LOG=='; grep -A40 'FATAL EXCEPTION' live.txt | head -120; grep -E 'AndroidRuntime|Strata|OutOfMemory' live.txt | grep -v BLAST | head -40; echo '==ENDLOG=='
for f in [0-9]*.png; do
  [ -s "$f" ] || continue
  python3 -c "from PIL import Image; import sys; i=Image.open(sys.argv[1]).convert('RGB'); i=i.resize((360, int(i.height*360/i.width))); i.save(sys.argv[2], quality=70)" "$f" "${f%.png}.jpg"
  echo "==IMG ${f%.png}=="; base64 -w 0 "${f%.png}.jpg"; echo; echo "==END=="
done
