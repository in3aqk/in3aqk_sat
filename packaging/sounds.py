"""Genera i suoni degli avvisi in data/. Si rilancia solo per cambiarli."""
import wave
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
RATE = 22050
MORSE = {"S": "...", "A": ".-", "T": "-", "P": ".--.", "C": "-.-."}


def tone(hz, sec):
    t = np.arange(int(RATE * sec)) / RATE
    ramp = np.clip(np.minimum(t, sec - t) / .006, 0, 1)      # attacco morbido, senza schiocchi
    return np.sin(2 * np.pi * hz * t) * ramp


def silence(sec):
    return np.zeros(int(RATE * sec))


def morse(text, hz, dot=.06):
    out = []
    for ch in text:
        for sign in MORSE[ch]:
            out += [tone(hz, dot if sign == "." else 3 * dot), silence(dot)]
        out.append(silence(2 * dot))
    return np.concatenate(out)


def save(name, samples):
    with wave.open(str(DATA / f"{name}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((samples * .5 * 32767).astype("<i2").tobytes())


save("soon", np.concatenate([tone(660, .16), silence(.05), tone(880, .28)]))
save("sat", morse("SAT", 750))
save("pc", morse("PC", 560))
