"""Genera los sonidos base del audio en vivo: por cada banda, un tono puro (sN) y un ruido de banda (nN).
El puente analiza el audio de YouTube y, 20 veces por segundo, dice el volumen de cada uno y el tono exacto.
Requiere ffmpeg con libvorbis en el PATH. Salida: packs/RP/sounds/yt/*.ogg + sounds/sound_definitions.json
"""
import json, os, subprocess, tempfile
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SR = 32000
NB = 28
KIND = ["s"] * 22 + ["n"] * 6   # Minecraft suena ~32 sonidos a la vez: 28 en total
F_LO, F_HI = 90.0, 6000.0


def centers():
    return F_LO * (F_HI / F_LO) ** (np.arange(NB) / (NB - 1))


def write_ogg(path, x):
    x = np.clip(x, -1, 1)
    pcm = (x * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    "-c:a", "libvorbis", "-q:a", "5", path], input=pcm, check=True)


def main():
    out = os.path.join(ROOT, "packs", "RP", "sounds", "yt")
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(7)
    c = centers()
    ratio = (F_HI / F_LO) ** (1 / (NB - 1))
    defs = {}
    t1 = np.arange(SR) / SR                     # 1 s
    for i, fc in enumerate(c):
        f = round(fc)                            # entero -> ciclos exactos en 1 s -> loop sin clic
        # tono con un poco de armónicos (suena menos a robot que un tono puro); RMS 0.25
        s = np.sin(2 * np.pi * f * t1) + 0.15 * np.sin(2 * np.pi * 2 * f * t1 + 1) + 0.05 * np.sin(2 * np.pi * 3 * f * t1 + 2)
        s *= 0.25 / np.sqrt(np.mean(s ** 2))
        if KIND[i] == "s":
            write_ogg(os.path.join(out, f"s{i}.ogg"), s)
        n = 2 * SR                               # ruido de 2 s filtrado por FFT (periódico -> loop sin clic)
        spec = np.fft.rfft(rng.standard_normal(n))
        fr = np.fft.rfftfreq(n, 1 / SR)
        lo, hi = fc / np.sqrt(ratio), fc * np.sqrt(ratio)
        spec[(fr < lo) | (fr >= hi)] = 0
        x = np.fft.irfft(spec, n)
        x *= 0.25 / (np.sqrt(np.mean(x ** 2)) + 1e-9)
        if KIND[i] == "n":
            write_ogg(os.path.join(out, f"n{i}.ogg"), x)
        for kind in KIND[i]:
            defs[f"yt.{kind}{i}"] = {
                "category": "record", "min_distance": 24.0, "max_distance": 64.0,
                "sounds": [{"name": f"sounds/yt/{kind}{i}", "stream": False, "volume": 1.0,
                            "load_on_low_memory": True}]}
    sd = os.path.join(ROOT, "packs", "RP", "sounds", "sound_definitions.json")
    json.dump({"format_version": "1.20.20", "sound_definitions": defs}, open(sd, "w"), indent=1)
    print("listo", len(defs), "sonidos; centros:", [round(x) for x in c])


if __name__ == "__main__":
    main()
