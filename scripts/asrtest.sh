#!/bin/bash
# Native acoustic timing test, replaces model download test. App installed by smoke.sh.
set -euo pipefail
P=com.auraos.music.next
mkdir -p at
# Three lines of known vowel-like onsets, with quieter bass and short stereo percussion.
python3 - <<'PY'
import math, wave, struct
sr=22050
starts=[b+j*.42 for b in (.5,3.5,6.5) for j in range(4)]
with wave.open('at/native.wav','wb') as w:
    w.setparams((2,2,sr,0,'NONE','not compressed'))
    data=bytearray()
    for i in range(sr*10):
        t=i/sr
        v=0.
        for b in starts:
            d=t-b
            if 0 <= d < .27:
                env=min(1,d/.025,(.27-d)/.035)
                v+=env*(.27*math.sin(2*math.pi*440*t)+.15*math.sin(2*math.pi*880*t)+.09*math.sin(2*math.pi*1320*t))
        bass=.018*math.sin(2*math.pi*110*t)
        d=t%.6
        hit=.055*math.sin(2*math.pi*2900*t)*math.exp(-d*120) if d<.035 else 0
        data+=struct.pack('<hh',int(32767*(v+bass+hit)),int(32767*(v+bass-hit)))
    w.writeframes(data)
PY
ffmpeg -v error -y -i at/native.wav -c:a aac -b:a 128k at/speech.m4a
adb shell am start -n $P/com.auraos.music.next.NextActivity --es asrTest init >/dev/null
sleep 2
D=/sdcard/Android/data/$P/files/asrtest
adb shell mkdir -p "$D"
adb push at/speech.m4a "$D/" >/dev/null
adb logcat -c
adb shell am start -n $P/com.auraos.music.next.NextActivity --es asrTest run >/dev/null
for i in $(seq 1 60); do
  sleep 2
  if adb logcat -d -s Strata:W | grep 'ASRTEST done' >/dev/null; then break; fi
done
adb logcat -d -s Strata:W | grep ASRTEST > atlog.txt || true
cat atlog.txt
python3 - <<'PY'
import re, math, statistics
s=open('atlog.txt').read()
assert 'error=' not in s, s
assert 'ASRTEST done' in s, 'native timing test timed out'
m=re.search(r'native_ms=(\d+) starts=([\d.,-]+)',s)
assert m, 'missing native timing result'
st=[float(x) for x in m.group(2).split(',')]
expected=[b+j*.42 for b in (.5,3.5,6.5) for j in range(4)]
assert len(st)==len(expected) and all(math.isfinite(x) for x in st)
assert all(b>a for a,b in zip(st,st[1:])), st
err=[abs(x-y) for x,y in zip(st,expected)]
print(f'Native timing {m.group(1)} ms; synthetic onset median error {statistics.median(err)*1000:.0f} ms, max {max(err)*1000:.0f} ms')
assert statistics.median(err)<=.25 and max(err)<=.50, err
PY
