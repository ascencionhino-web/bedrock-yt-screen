"""Audio en vivo dentro de Minecraft por síntesis.

Cada 50 ms se analiza el audio y, para cada una de 24 bandas, se manda:
  - volumen del tono puro (la parte "musical" de la banda) y su tono exacto
  - volumen del ruido de banda (la parte "soplada": consonantes, platillos, etc.)
El addon tiene esos 48 sonidos en loop y solo les cambia volumen/tono (SoundInstance, 26.60+).
Formato: 3 caracteres base64 por banda (volumen tono, tono, volumen ruido) = 72 caracteres.
"""
import numpy as np

SR = 16000
HOP = SR // 20           # 50 ms
NFFT = 2048
NB = 16
F_LO, F_HI = 80.0, 7000.0
DB_RANGE = 48.0
GATE = 32.0              # por debajo de esto, silencio (quitaba el "fondo" robótico en partes quietas)
P_LO, P_HI = 0.8, 1.25   # rango de tono alrededor del centro de cada banda
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

CENTERS = F_LO * (F_HI / F_LO) ** (np.arange(NB) / (NB - 1))
# Minecraft solo suena ~32 sonidos a la vez: graves = solo tono, agudos = solo ruido, medios = ambos (25 en total)
KIND = np.where(CENTERS < 220, "s", np.where(CENTERS > 2600, "n", "sn"))
# realce de voz: +6 dB entre ~300 y 3500 Hz (las voces se oían bajitas junto a la música), graves -3 dB
VOICE_GAIN = np.where((CENTERS > 280) & (CENTERS < 3600), 2.0, np.where(CENTERS < 150, 0.7, 1.0))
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
        self.ps = np.zeros(NB)
        self.pn = np.zeros(NB)

    def frame(self, pcm):
        """pcm: HOP muestras float32 [-1,1]. Devuelve la cadena de 72 caracteres."""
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
                # más estricto: solo es "tono" si el pico domina de verdad (si no, sonaba a zumbido robótico)
                tonal = float(np.clip((peak / e - 0.35) / 0.65, 0, 1))
            if CENTERS[b] > 2500:
                tonal *= 0.4                         # en agudos casi todo es ruido (s, platillos)
            # frecuencia del pico (interpolación parabólica)
            kk = idx[k]
            if 0 < kk < len(spec) - 1:
                a, bb, c = np.log(spec[kk - 1] + 1e-12), np.log(spec[kk] + 1e-12), np.log(spec[kk + 1] + 1e-12)
                d = 0.5 * (a - c) / (a - 2 * bb + c + 1e-12)
            else:
                d = 0.0
            f = (kk + float(np.clip(d, -0.5, 0.5))) * SR / NFFT
            pitch[b] = np.clip(f / CENTERS[b], P_LO, P_HI)
            amp = np.sqrt(e) * VOICE_GAIN[b]
            if KIND[b] == "s":
                tonal = 1.0
            elif KIND[b] == "n":
                tonal = 0.0
            sine[b] = amp * tonal
            noise[b] = amp * np.sqrt(max(0.0, 1 - tonal ** 2))
        # suavizado: sube rápido, baja más lento (evita el "aleteo" a 20 Hz)
        sine = np.maximum(sine, self.ps * 0.7)
        noise = np.maximum(noise, self.pn * 0.7)
        self.ps, self.pn = sine, noise
        top = max(sine.max(), noise.max())
        self.ref = max(top, self.ref * 0.995, 1e-4)        # control automático de volumen (sube rápido, baja lento)

        def q_vol(x):
            db = 20 * np.log10(x / self.ref + 1e-9)
            return np.where(db < -GATE, 0, np.clip(np.round((db + DB_RANGE) / DB_RANGE * 63), 1, 63)).astype(int)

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
