"""Audio en vivo dentro de Minecraft por síntesis.

Cada 50 ms se analiza el audio y, para cada una de 28 bandas (90 a 6000 Hz), se manda:
  - volumen del tono puro (la parte "musical" de la banda) y su tono exacto
  - volumen del ruido de banda (la parte "soplada": consonantes, platillos, etc.)
Minecraft solo suena ~32 sonidos a la vez, así que se usan 28: 22 tonos (90-2400 Hz, la voz)
y 6 ruidos (2800-6000 Hz: s, ch, platillos). El addon tiene esos 28 sonidos en loop y solo les cambia volumen/tono (SoundInstance, 26.60+).
Formato: 3 caracteres base64 por banda (volumen tono, tono, volumen ruido) = 84 caracteres.
"""
import numpy as np

SR = 16000
HOP = SR // 20           # 50 ms
NFFT = 2048
NB = 28
F_LO, F_HI = 90.0, 6000.0
KIND = ["s"] * 22 + ["n"] * 6     # igual que en el addon (audio.js) y tools/make_sounds.py
# ecualización medida contra el original (los agudos salían ~4 dB más bajos)
EQ = np.array([0.92] * 19 + [1.13, 1.23, 1.37] + [1.6] * 6)
DB_RANGE = 48.0
NOISE_GAIN = 0.5         # -6 dB al ruido (el 'shhh'); se cambia en vivo con 'ruido N' en la consola
PITCH_HOLD = 0.06        # ~6%: cambios de tono menores no se mandan
VOICE_GAIN = 1.4         # realce de la voz (300-3400 Hz); 1 = sin realce
TONAL_POW = 0.5          # quitar zumbido: 0 = nada, 1 = mucho (más alto baja los tonos sin nota clara)
RELEASE = 0.66           # caída del volumen por cuadro (50 ms); 'cola N' en la consola lo cambia
P_LO, P_HI = 0.8, 1.25   # rango de tono alrededor del centro de cada banda
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

CENTERS = F_LO * (F_HI / F_LO) ** (np.arange(NB) / (NB - 1))
_RATIO = (F_HI / F_LO) ** (1 / (NB - 1))


class Analyzer:
    def __init__(self):
        self.buf = np.zeros(NFFT, np.float32)
        self.win = np.hanning(NFFT).astype(np.float32)
        freqs = np.fft.rfftfreq(NFFT, 1 / SR)
        self.freqs = freqs
        self.bins = []
        for fc in CENTERS:
            lo, hi = fc / np.sqrt(_RATIO), fc * np.sqrt(_RATIO)
            idx = np.where((freqs >= lo) & (freqs < hi))[0]
            if len(idx) == 0:                       # bandas graves más angostas que un bin
                idx = np.array([int(np.argmin(np.abs(freqs - fc)))])
            self.bins.append(idx)
        self.ref = 1e-3
        self.prev_s = np.zeros(NB)
        self.prev_n = np.zeros(NB)
        self.prev_p = np.ones(NB)

    def frame(self, pcm):
        """pcm: HOP muestras float32 [-1,1]. Devuelve la cadena de 84 caracteres."""
        self.buf = np.concatenate([self.buf[len(pcm):], pcm])
        spec = np.abs(np.fft.rfft(self.buf * self.win)) ** 2
        sine, noise, pitch = np.zeros(NB), np.zeros(NB), np.ones(NB)
        for b, idx in enumerate(self.bins):
            p = spec[idx]
            e = p.sum() + 1e-12
            k = int(np.argmax(p))
            peak = p[max(0, k - 1):k + 2].sum()
            if len(idx) <= 3:
                tonal = 1.0                          # banda muy angosta: todo es "tono"
            else:
                tonal = float(np.clip(peak / e, 0, 1)) ** TONAL_POW
            # frecuencia del pico (interpolación parabólica)
            kk = idx[k]
            if 0 < kk < len(spec) - 1:
                a, bb, c = np.log(spec[kk - 1] + 1e-12), np.log(spec[kk] + 1e-12), np.log(spec[kk + 1] + 1e-12)
                d = 0.5 * (a - c) / (a - 2 * bb + c + 1e-12)
            else:
                d = 0.0
            f = (kk + float(np.clip(d, -0.5, 0.5))) * SR / NFFT
            pitch[b] = np.clip(f / CENTERS[b], P_LO, P_HI)
            amp = np.sqrt(e)
            if KIND[b] == "s":
                sine[b] = amp * tonal * EQ[b] * (VOICE_GAIN if 300 <= CENTERS[b] <= 3400 else 1.0)           # si la banda no tiene un tono claro, se baja (quita el zumbido)
            else:
                noise[b] = amp * NOISE_GAIN * EQ[b]      # agudos: ruido (s, ch); 'ruido N' lo ajusta
        # tono estable: no se mueve por cambios chicos (el temblor sonaba a robot)
        keep = np.abs(np.log(pitch / self.prev_p)) < PITCH_HOLD
        pitch = np.where(keep, self.prev_p, pitch)
        self.prev_p = pitch
        # el volumen baja suave en vez de cortarse de golpe
        sine = np.maximum(sine, self.prev_s * RELEASE)
        noise = np.maximum(noise, self.prev_n * RELEASE)
        self.prev_s, self.prev_n = sine, noise
        top = max(sine.max(), noise.max())
        self.ref = max(top, self.ref * 0.995, 1e-4)        # control automático de volumen (sube rápido, baja lento)

        def q_vol(x):
            db = 20 * np.log10(x / self.ref + 1e-9)
            return np.where(db < -DB_RANGE, 0, np.clip(np.round((db + DB_RANGE) / DB_RANGE * 63), 1, 63)).astype(int)

        qs, qn = q_vol(sine), q_vol(noise)
        qp = np.clip(np.round(np.log(pitch / P_LO) / np.log(P_HI / P_LO) * 63), 0, 63).astype(int)
        return "".join(B64[qs[i]] + B64[qp[i]] + B64[qn[i]] for i in range(NB))


def silence():
    return "A" * (NB * 3)


def decode(s):
    """Para pruebas: devuelve (vol_tono, tono, vol_ruido) como en el addon."""
    L = {c: i for i, c in enumerate(B64)}
    out = []
    for i in range(NB):
        qs, qp, qn = L[s[3 * i]], L[s[3 * i + 1]], L[s[3 * i + 2]]
        v = lambda q: 0.0 if q == 0 else 10 ** ((q / 63 * DB_RANGE - DB_RANGE) / 20)
        out.append((v(qs), P_LO * (P_HI / P_LO) ** (qp / 63), v(qn)))
    return out
