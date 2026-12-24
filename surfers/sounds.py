"""Sound effects, synthesised with the standard library the first time the game runs."""
import array
import math
import random
import wave
from pathlib import Path

from panda3d.core import Filename
from ursina import application

RATE = 22050
FOLDER = Path(__file__).parent / 'sounds'
TAU = math.tau


def _render(seconds, wave_at, attack=.004):
    """wave_at(t, noise) -> sample. Adds a click-free attack and tail."""
    rng, out, low = random.Random(1), [], 0.0
    n = int(seconds * RATE)
    for i in range(n):
        t = i / RATE
        low += (rng.uniform(-1, 1) - low) * .35               # softened white noise
        out.append(wave_at(t, low) * min(1, t / attack) * min(1, (n - i) / (RATE * .01)))
    peak = max(map(abs, out)) or 1
    return array.array('h', (int(v / peak * 26000) for v in out))


def _sweep(t, start, end, length):
    """Phase of a tone gliding linearly between two frequencies."""
    return TAU * (start * t + (end - start) * t * t / (2 * length))


def _bell(t, freq, decay, partials=((1, 1), (2.01, .5), (3.9, .22))):
    return sum(a * math.sin(TAU * freq * k * t) * math.exp(-t * decay * k ** .6) for k, a in partials)


def _notes(t, freqs, gap, decay):
    return sum(_bell(t - i * gap, f, decay) for i, f in enumerate(freqs) if t >= i * gap)


def _voice(pitch, loud, formants, breath=.3, rough=0.0):
    """A small throat model for the hound: a buzzing source shaped by resonances.

    pitch(t) is in Hz, loud(t) in 0..1; formants are (Hz, bandwidth, gain); `rough`
    wobbles the pitch for growls. The result keeps state between samples.
    """
    state, phase = [[0.0, 0.0] for _ in formants], [0.0]

    def sample(t, noise):
        if t == 0:
            phase[0] = 0.0
            for s in state:
                s[:] = 0.0, 0.0
        phase[0] = (phase[0] + pitch(t) * (1 + rough * math.sin(TAU * 27 * t) + rough * noise) / RATE) % 1
        source = (1 - 2 * phase[0]) * (1 - breath) + noise * 3 * breath
        out = 0.0
        for s, (freq, width, gain) in zip(state, formants):   # two-pole resonator each
            r = math.exp(-math.pi * width / RATE)
            y = source * (1 - r) + 2 * r * math.cos(TAU * freq / RATE) * s[0] - r * r * s[1]
            s[:] = y, s[0]
            out += y * gain
        return math.tanh(out * loud(t) * 1.6)
    return sample


def _hit(t, length, snap=.012):
    """Loudness of one bark: a hard onset and a quick fall."""
    return min(1, t / snap) * max(0, 1 - t / length) ** 1.4


_SNOUT = ((520, 140, 1), (1150, 200, .8), (2500, 350, .35))
_WHINE = ((900, 160, 1), (2100, 260, .5))
_CHEST = ((260, 110, 1), (640, 160, .7), (1500, 300, .2))


_CLANG = ((1, 1), (1.52, .8), (2.31, .6), (3.17, .4), (4.7, .3))
RECIPES = {
    'coin': (.22, lambda t, n: _bell(t, 1480, 17)),
    'jump': (.24, lambda t, n: math.sin(_sweep(t, 210, 560, .24)) * math.exp(-t * 9) + n * .7 * math.exp(-t * 14)),
    'land': (.16, lambda t, n: math.sin(_sweep(t, 130, 60, .16)) * math.exp(-t * 26) + n * math.exp(-t * 45)),
    'roll': (.34, lambda t, n: n * math.sin(math.pi * t / .34) * (.6 + .4 * math.sin(TAU * 17 * t))),
    'lane': (.16, lambda t, n: n * math.sin(math.pi * t / .16) ** 2),
    'step': (.07, lambda t, n: n * math.exp(-t * 70)),
    'stumble': (.45, lambda t, n: _bell(t, 240, 9, _CLANG) + n * 2 * math.exp(-t * 30)),
    'crash': (.9, lambda t, n: n * 3 * math.exp(-t * 6) + _bell(t, 92, 5, _CLANG)),
    'board': (.6, lambda t, n: (math.sin(_sweep(t, 160, 640, .6)) + .5 * math.sin(_sweep(t, 241, 962, .6))) * math.sin(math.pi * t / .6)),
    'break': (.7, lambda t, n: _notes(t, (2100, 2790, 1730, 3300, 1390), .045, 11) + n * 2 * math.exp(-t * 12)),
    'power': (.6, lambda t, n: _notes(t, (392, 587, 784, 988), .08, 8)),
    'trick': (.5, lambda t, n: _notes(t, (659, 988), .09, 7)),
    'woof': (.26, _voice(lambda t: 150 + 210 * math.exp(-t * 14), lambda t: _hit(t, .24), _CHEST + _SNOUT[1:], .3, .05)),
    'yap': (.18, _voice(lambda t: 290 + 330 * math.exp(-t * 18), lambda t: _hit(t, .17), _SNOUT, .28, .04)),
    'growl': (1.1, _voice(lambda t: 74 + 16 * math.sin(math.pi * t / 1.1), lambda t: math.sin(math.pi * t / 1.1) ** .6, _CHEST, .3, .22)),
    'pant': (.62, _voice(lambda t: 90, lambda t: abs(math.sin(TAU * t / .62)) ** 1.5, ((1300, 500, 1), (2600, 700, .7)), .97)),
    'whine': (.75, _voice(lambda t: 620 + 260 * math.sin(math.pi * t / .75) - 160 * t, lambda t: math.sin(math.pi * t / .75), _WHINE, .1, .02)),
    'howl': (1.7, _voice(lambda t: 260 + 190 * min(1, t / .45) - 130 * max(0, t - 1) + 7 * math.sin(TAU * 5 * t),
                         lambda t: min(1, t / .2) * min(1, (1.7 - t) / .6), ((480, 120, 1), (900, 180, .5)), .08)),
    'chuff': (.3, lambda t, n: n * min(1, t / .03) * math.exp(-t * 11) + .25 * math.sin(TAU * 62 * t) * math.exp(-t * 16)),
    'takeoff': (.9, lambda t, n: n * 2 * math.sin(math.pi * t / .9) + .5 * math.sin(_sweep(t, 90, 330, .9)) * math.sin(math.pi * t / .9)),
    'flap': (.3, lambda t, n: n * math.sin(math.pi * t / .3) ** 2 * (1 + math.sin(TAU * 21 * t))),
    'horn': (1.0, lambda t, n: sum(math.tanh(2 * math.sin(TAU * f * t)) for f in (277, 349, 415)) * math.sin(math.pi * t) ** .5),
}
VOLUME = {'step': .16, 'lane': .3, 'roll': .4, 'coin': .35, 'horn': .22, 'land': .5, 'jump': .4, 'board': .5,
          'woof': .75, 'yap': .6, 'growl': .5, 'pant': .3, 'whine': .4, 'howl': .5, 'chuff': .3, 'takeoff': .5, 'flap': .45}


class Sounds:
    def __init__(self):
        FOLDER.mkdir(exist_ok=True)
        self.muted = False
        self.clips, self.turn = {}, {}
        for name, (seconds, wave_at) in RECIPES.items():
            path = FOLDER / f'{name}.wav'
            if not path.exists():
                with wave.open(str(path), 'wb') as f:
                    f.setnchannels(1), f.setsampwidth(2), f.setframerate(RATE)
                    f.writeframes(_render(seconds, wave_at).tobytes())
            # Several copies, so quick repeats overlap instead of cutting each other off.
            copies = 4 if name in ('coin', 'step', 'woof', 'yap', 'chuff') else 1
            self.clips[name] = [application.base.loader.loadSfx(Filename.fromOsSpecific(str(path))) for _ in range(copies)]
            for clip in self.clips[name]:
                clip.setVolume(VOLUME.get(name, .6))
            self.turn[name] = 0

    def play(self, name, pitch=1.0, volume=1.0):
        if self.muted:
            return
        clips = self.clips[name]
        self.turn[name] = (self.turn[name] + 1) % len(clips)
        clip = clips[self.turn[name]]
        clip.setPlayRate(pitch)
        clip.setVolume(VOLUME.get(name, .6) * volume)
        clip.play()
