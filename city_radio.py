"""Original instrumental radio, pre-rendered and cached outside the scanner loop."""
import math
import os
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

PROFILES = {
    "trap": (140, 45, [0,-3,-5,-2], [12,15,19,15,10,12,7,10], [0,6,10,13], [4,12], [0,2,4,6,8,10,12,14]),
    "drill": (144, 42, [0,-2,3,-5], [12,19,15,14,7,10,15,12], [0,3,7,10,14], [6,12], [0,3,4,7,8,10,13,15]),
    "late-night": (92, 48, [0,5,3,7], [7,10,12,15,14,10,7,3], [0,5,8,11], [4,12], [0,2,4,6,8,10,12,14]),
}
_LOCK = threading.Lock()
_DIR = Path(tempfile.gettempdir()) / "hazway-radio-v2"
_SR = 22050

def radio_file(station):
    if station not in PROFILES:
        raise KeyError(station)
    _DIR.mkdir(parents=True, exist_ok=True)
    path = _DIR / (station + ".wav")
    if path.is_file():
        return path
    with _LOCK:
        if path.is_file():
            return path
        bpm, base, progression, melody, kicks, snares, hats = PROFILES[station]
        q = 60 / bpm / 4
        bars = 64
        n = round(bars * 16 * q * _SR)
        mix = np.zeros(n, dtype=np.float32)
        rng = np.random.default_rng(923)
        tau = 2 * math.pi

        def add(t, d, fn):
            start = round(t * _SR)
            size = min(round(d * _SR), n-start)
            if size <= 0:
                return
            x = np.arange(size, dtype=np.float32) / _SR
            mix[start:start+size] += fn(x)

        def tone(t, d, midi, amp, keys=False, slide=0):
            f = 440 * 2 ** ((midi-69)/12)
            def shape(x):
                e = np.minimum(1, x/.009) * np.clip((d-x)/.065, 0, 1) * np.exp(-x/(d*.8))
                phase = tau*f*(x+slide*x*x/(2*d))
                v = np.sin(phase)
                if keys:
                    v = .72*v + .21*np.sin(phase*2) + .07*np.sin(phase*3)
                return amp*e*v
            add(t, d, shape)

        def kick(t):
            add(t, .28, lambda x: .62*np.exp(-x/.078)*np.sin(tau*(45*x+100*.026*(1-np.exp(-x/.026)))))

        def noise(t, d, amp, hat):
            def shape(x):
                raw = rng.uniform(-1, 1, len(x)).astype(np.float32)
                prev = np.roll(raw, 1)
                return (raw-prev)*.5*amp*np.exp(-x/.023) if hat else (.65*raw+.35*prev)*amp*np.exp(-x/.052)
            add(t, d, shape)

        for bar in range(bars):
            section = bar//8
            root = base + progression[(bar//2)%4]
            intro = bar < 2
            breakdown = section in (3, 6) and bar%8 < 2
            for i in range(16):
                t = (bar*16+i)*q + (i%2)*q*(.09 if station=="late-night" else .025)
                if i in (0,8):
                    for j, note in enumerate([0,3,7,10]):
                        tone(t+j*.014, q*7.5, root+12+note, .055/(1+j*.15), True)
                if i in (0,3,8,11):
                    note = melody[(bar*3+i//4)%len(melody)]
                    tone(t, q*3.6, root+note, .14, True)
                    if section%2:
                        tone(t+.012, q*3, root+note+12, .03, True)
                if i in kicks and not breakdown:
                    kick(t)
                    tone(t, q*min(5,16-i), root-12, .31, slide=.27 if station=="drill" and i>=10 else 0)
                if i in snares and not intro:
                    noise(t,.17,.25,False)
                    tone(t,.10,48,.08)
                if i in hats:
                    noise(t,.06,.085 if i%4==0 else .045,True)
                    if bar%4==3 and i>=12 and not breakdown:
                        noise(t+q*.5,.027,.045,True)
        # Smooth loop boundary; use headroom and audible opening.
        fade = min(n//2, round(.04*_SR))
        mix[:fade] *= np.linspace(0,1,fade,dtype=np.float32)
        mix[-fade:] *= np.linspace(1,0,fade,dtype=np.float32)
        peak = max(.001,float(np.max(np.abs(mix))))
        pcm = (np.clip(mix*min(1.8,.92/peak),-1,1)*32767).astype("<i2")
        tmp = path.with_suffix(".tmp")
        try:
            with wave.open(str(tmp),"wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(_SR)
                w.writeframes(pcm.tobytes())
            os.replace(tmp,path)
        finally:
            if tmp.exists():
                tmp.unlink()
        return path
