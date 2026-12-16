"""Genera los sonidos base del audio en vivo: por cada banda, un tono puro (sN) y un ruido de banda (nN).
El puente analiza el audio de YouTube y, 20 veces por segundo, dice el volumen de cada uno y el tono exacto.
Requiere ffmpeg con libvorbis en el PATH. Salida: packs/RP/sounds/pc/*.ogg + sounds/sound_definitions.json
"""
import json, os, subprocess, tempfile
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SR = 32000
NB = 24
NUSE = 24   # Minecraft suena ~32 sonidos a la vez: solo se usan las 15 bandas de abajo (tono+ruido = 30), como en la 0.3.0
F_LO, F_HI = 70.0, 7000.0


def centers():
    return F_LO * (F_HI / F_LO) ** (np.arange(NB) / (NB - 1))


def write_ogg(path, x):
    x = np.clip(x, -1, 1)
    pcm = (x * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    "-c:a", "libvorbis", "-q:a", "5", path], input=pcm, check=True)


def main():
    out = os.path.join(ROOT, "packs", "RP", "sounds", "pc")
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(7)
    c = centers()
    ratio = (F_HI / F_LO) ** (1 / (NB - 1))
    defs = {}
    t1 = np.arange(SR) / SR                     # 1 s
    for i, fc in enumerate(c):
        if i >= NUSE:
            break
        f = round(fc)                            # entero -> ciclos exactos en 1 s -> loop sin clic
        # cada tono arranca en otro punto de su onda: así los picos no coinciden y no satura
        s = np.sin(2 * np.pi * f * t1 + rng.uniform(0, 2 * np.pi)) * (0.25 * np.sqrt(2))     # RMS 0.25
        write_ogg(os.path.join(out, f"s{i}.ogg"), s)
        n = 2 * SR                               # ruido de 2 s filtrado por FFT (periódico -> loop sin clic)
        spec = np.fft.rfft(rng.standard_normal(n))
        fr = np.fft.rfftfreq(n, 1 / SR)
        lo, hi = fc / np.sqrt(ratio), fc * np.sqrt(ratio)
        spec[(fr < lo) | (fr >= hi)] = 0
        x = np.fft.irfft(spec, n)
        x *= 0.25 / (np.sqrt(np.mean(x ** 2)) + 1e-9)
        write_ogg(os.path.join(out, f"n{i}.ogg"), x)
        for kind in ("s", "n"):
            defs[f"pc.{kind}{i}"] = {
                "category": "record", "min_distance": 24.0, "max_distance": 64.0,
                "sounds": [{"name": f"sounds/pc/{kind}{i}", "stream": False, "volume": 1.0,
                            "load_on_low_memory": True}]}
    # modo notas: 91 notas fijas (tono puro, 1 s, ciclos enteros) y 6 ruidos de agudos
    t1 = np.arange(SR) / SR
    for i, midi in enumerate(range(28, 119)):
        f = round(440.0 * 2 ** ((midi - 69) / 12))
        ph = rng.uniform(0, 2 * np.pi)
        x = np.sin(2 * np.pi * f * t1 + ph)
        if f < 150:
            # truco de bocinas chicas: el 2º y 3º armónico hacen que el oído "oiga" el grave
            # aunque la bocina del cel no lo pueda sonar
            x = x + 0.6 * np.sin(2 * np.pi * 2 * f * t1 + 2 * ph) + 0.35 * np.sin(2 * np.pi * 3 * f * t1 + 3 * ph)
            x *= 1 / np.max(np.abs(x))
        write_ogg(os.path.join(out, f"m{i}.ogg"), x * 0.7)   # +6 dB: con 10 notas sonaba bajito
        defs[f"pc.m{i}"] = {"category": "record", "min_distance": 24.0, "max_distance": 64.0,
                            "sounds": [{"name": f"sounds/pc/m{i}", "stream": False, "volume": 1.0, "load_on_low_memory": True}]}
    edges = np.geomspace(300, 7900, 13)
    for j in range(12):
        n = SR * 2
        spec = np.fft.rfft(rng.standard_normal(n)); fr = np.fft.rfftfreq(n, 1 / SR)
        spec[(fr < edges[j]) | (fr >= edges[j + 1])] = 0
        x = np.fft.irfft(spec, n); x *= 0.4 / (np.sqrt(np.mean(x ** 2)) + 1e-9)
        write_ogg(os.path.join(out, f"h{j}.ogg"), x)
        defs[f"pc.h{j}"] = {"category": "record", "min_distance": 24.0, "max_distance": 64.0,
                            "sounds": [{"name": f"sounds/pc/h{j}", "stream": False, "volume": 1.0, "load_on_low_memory": True}]}
    # modo calibrado: 6 "shhh" de agudos (1274-7887 Hz)
    cal = [1274.0, 2021.9, 2655.4, 3487.4, 4580.1, 6015.2, 7900.0]
    for j in range(6):
        n = SR * 2
        spec = np.fft.rfft(rng.standard_normal(n)); fr = np.fft.rfftfreq(n, 1 / SR)
        spec[(fr < cal[j]) | (fr >= cal[j + 1])] = 0
        x = np.fft.irfft(spec, n); x *= 0.4 / (np.sqrt(np.mean(x ** 2)) + 1e-9)
        write_ogg(os.path.join(out, f"a{j}.ogg"), x)
        defs[f"pc.a{j}"] = {"category": "record", "min_distance": 24.0, "max_distance": 64.0,
                            "sounds": [{"name": f"sounds/pc/a{j}", "stream": False, "volume": 1.0, "load_on_low_memory": True}]}
    # efecto vinilo: fondo suave y parejo (crujido + soplido cálido) que disimula lo robótico,
    # como la malla CRT disimula los cuadritos. 8 s en bucle sin cortes.
    n = SR * 8
    spec = np.fft.rfft(rng.standard_normal(n)); fr = np.fft.rfftfreq(n, 1 / SR)
    spec = spec / np.sqrt(np.maximum(fr, 20))            # ruido rosa (más suave que el blanco)
    spec[fr > 6000] *= 0.3                                # cálido: pocos agudos
    spec *= np.clip((fr - 150) / 250, 0, 1)               # fino: sin graves (no tapa los graves del audio)
    hiss = np.fft.irfft(spec, n); hiss *= 0.025 / np.sqrt(np.mean(hiss ** 2))
    crk = np.zeros(n)
    for _ in range(int(8 * 22)):                          # ~22 chasquidos por segundo, más finitos
        i = rng.integers(0, n); amp = rng.uniform(0.03, 0.18) * rng.choice([-1, 1])
        L = int(rng.integers(4, 14)); env = np.exp(-np.arange(L) / (L / 4))
        idx = (i + np.arange(L)) % n
        crk[idx] += amp * env * rng.standard_normal(L) * 0.5
    write_ogg(os.path.join(out, "vinilo.ogg"), hiss + crk)
    defs["pc.vinilo"] = {"category": "record", "min_distance": 24.0, "max_distance": 64.0,
                         "sounds": [{"name": "sounds/pc/vinilo", "stream": False, "volume": 1.0, "load_on_low_memory": True}]}
    sd = os.path.join(ROOT, "packs", "RP", "sounds", "sound_definitions.json")
    json.dump({"format_version": "1.20.20", "sound_definitions": defs}, open(sd, "w"), indent=1)
    print("listo", len(defs), "sonidos; centros:", [round(x) for x in c])


if __name__ == "__main__":
    main()
