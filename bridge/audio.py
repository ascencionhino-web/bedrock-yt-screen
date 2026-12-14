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
NB = 24
F_LO, F_HI = 70.0, 7000.0
DB_RANGE = 48.0
NOISE_GAIN = 1.0         # ajuste elegido en el juego: Shhh 100
COMPRESS = 0.75          # 1 = sin comprimir; 0.75 = lo que estaba 20 dB abajo queda 15 dB abajo
AGC_RELEASE = 0.95       # por cuadro de 50 ms (antes 0.995)
AGC_FLOOR = 0.1          # -20 dB
BASS_GAIN = 1.5          # ajuste elegido en el juego: Graves 150
TREBLE_GAIN = 3.0        # Agudos 300 (sin efecto con 15 bandas)
VOICE_GAIN = 4.0         # Voz 400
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
        self.peak_long = 1e-3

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
                tonal = float(np.clip(peak / e, 0, 1)) ** 0.5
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
            if CENTERS[b] < 280:
                amp *= BASS_GAIN                     # barrita "Graves"
            elif CENTERS[b] <= 1500:
                amp *= VOICE_GAIN                    # barrita "Voz"
            else:
                amp *= TREBLE_GAIN                   # barrita "Agudos"
            sine[b] = amp * tonal
            noise[b] = amp * np.sqrt(max(0.0, 1 - tonal ** 2)) * NOISE_GAIN   # barrita "Shhh" del juego
        top = max(sine.max(), noise.max())
        # control automático de volumen: se acomoda a lo fuerte al momento y en ~1 s vuelve a subir
        # lo bajito (antes tardaba varios segundos y las voces bajas se perdían); nunca sube más de
        # 20 dB sobre lo más fuerte reciente, para no inflar el ruido de fondo en silencios
        self.peak_long = max(top, self.peak_long * 0.9995)
        self.ref = max(top, self.ref * AGC_RELEASE, self.peak_long * AGC_FLOOR, 1e-4)

        def q_vol(x):
            db = 20 * np.log10(x / self.ref + 1e-9) * COMPRESS   # comprime: lo bajito sube, lo fuerte igual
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
