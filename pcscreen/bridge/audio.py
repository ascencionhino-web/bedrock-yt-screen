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
NOISE_GAIN = 1.2         # ajuste elegido en el juego: Shhh 100
COMPRESS = 0.75          # 1 = sin comprimir; 0.75 = lo que estaba 20 dB abajo queda 15 dB abajo
AGC_RELEASE = 0.95       # por cuadro de 50 ms (antes 0.995)
AGC_FLOOR = 0.1          # -20 dB
BASS_GAIN = 3.0          # ajuste elegido en el juego: Graves 150
TREBLE_GAIN = 3.0        # Agudos 300 (sin efecto con 15 bandas)
VOICE_GAIN = 0.25         # Voz 400
P_LO, P_HI = 0.8, 1.25   # rango de tono alrededor del centro de cada banda
MODE = "tonos"           # "tonos" (el de antes) o "notas" (prueba: notas fijas)
# Calibrado contra YouTube (grabación real de Minecraft vs original): el modo tonos con 6 "shhh" de agudos
# (1274-7887 Hz), las 8 bandas graves solo como tono, y el volumen de cada franja igualado al original.
CALIBRADO = True
CAL_GT = [0.559, 0.461, 0.469, 0.58, 0.597, 0.48, 0.728, 1.109, 0.759, 0.834, 0.914, 0.988, 0.831, 1.016, 1.129]   # 15 bandas de tono
CAL_GH = [0.633, 0.465, 0.379, 0.378, 0.432, 0.478]                     # 6 ruidos de agudos
CAL_EDGES = np.array([1274.0, 2021.9, 2655.4, 3487.4, 4580.1, 6015.2, 7900.0])
NOTE_MIDI = np.arange(28, 119)                    # 91 notas, 41 Hz a 7.4 kHz (igual que tools/make_sounds.py)
NOTE_F = 440.0 * 2 ** ((NOTE_MIDI - 69) / 12)
NOISE_VOICE = False      # "Shhh en la voz" (300-2500 Hz); apagado = como cuando se eligió el ajuste
VOICE_BOOST = 0.0        # barrita "Realce de voz" (0 = apagado = como antes; 1 = máximo)
NOTES_MAX = 10           # ajuste elegido en el juego
NOISE_EDGES = np.geomspace(300, 7900, 13)         # 12 ruidos: voz (300-2500 Hz) y agudos (la voz se entiende por el 'shhh')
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
        # realce de voz
        self.vp = 0.0                                   # qué tan seguro está de que hay voz (0-1, suavizado)
        self.venv = []                                  # energía de la zona de voz, último ~1 s
        self.vmask = (freqs >= 80) & (freqs <= 2600)
        self.vband = (freqs >= 300) & (freqs <= 3400)
        self.f0c = np.arange(85.0, 320.0, 2.5)          # tonos base posibles de una voz
        self.hidx = np.clip(np.round(self.f0c[:, None] * np.arange(1, 9)[None, :] * NFFT / SR).astype(int), 0, len(freqs) - 1)

    def _voice(self, spec):
        """Detecta voz por cómo suena (armónicos parejos + sílabas), no por volumen. Devuelve (prob, f0)."""
        mag0 = np.sqrt(spec)
        # se le quita lo que suena parejo (música de fondo, zumbidos): queda lo que cambia, como la voz
        if not hasattr(self, "mavg"):
            self.mavg = mag0.copy()
        self.mavg = self.mavg * 0.93 + mag0 * 0.07
        mag = np.maximum(mag0 - self.mavg * 0.9, 0)
        base = mag0[self.vmask].mean() * 0.5 + mag[self.vmask].mean() + 1e-9
        # armónicos: la voz tiene un tono base y sus múltiplos (escalones parejos)
        hm = np.maximum(mag[self.hidx], np.maximum(mag[np.maximum(self.hidx - 1, 0)], mag[np.minimum(self.hidx + 1, len(mag) - 1)]))
        score = hm[:, :6].mean(1) / base
        j = int(np.argmax(score))
        harm = float(np.clip((score[j] - 1.6) / 2.0, 0, 1))
        # sílabas: la energía de la voz sube y baja varias veces por segundo; la música va más pareja
        self.venv.append(np.log10((mag[self.vband] ** 2).sum() + spec[self.vband].sum() * 1e-3 + 1e-12))
        if len(self.venv) > 20:
            self.venv.pop(0)
        mod = float(np.clip((np.std(np.diff(self.venv)) - 0.08) / 0.25, 0, 1)) if len(self.venv) > 5 else 0.0
        raw = harm * (0.1 + 0.9 * mod)
        self.vp = max(raw, self.vp * 0.85) if raw > self.vp else self.vp * 0.85 + raw * 0.15   # entra rápido, sale en ~0.3 s
        return self.vp, float(self.f0c[j])

    def _frame_notes(self, pcm):
        self.buf = np.concatenate([self.buf[len(pcm):], pcm])
        spec = np.abs(np.fft.rfft(self.buf * self.win)) ** 2
        if not hasattr(self, "nbins"):
            fr = self.freqs
            self.nbins = []
            for f in NOTE_F:
                m = np.where((fr >= f * 2 ** (-1 / 24)) & (fr < f * 2 ** (1 / 24)))[0]
                if len(m) == 0:
                    m = np.array([int(np.argmin(np.abs(fr - f)))])
                self.nbins.append(m)
            self.hbins = [np.where((fr >= l) & (fr < h))[0] for l, h in zip(NOISE_EDGES[:-1], NOISE_EDGES[1:])]
        ngain = np.where(NOTE_F < 280, BASS_GAIN, np.where(NOTE_F <= 1500, VOICE_GAIN, 1.0))   # ajustes en vivo
        amp = np.array([np.sqrt(spec[m].sum()) for m in self.nbins]) * ngain
        keep = np.argsort(amp)[-NOTES_MAX:]               # solo suenan las 20 notas más fuertes
        notes = np.zeros_like(amp)
        notes[keep] = amp[keep]
        # el "shhh" (consonantes) con ventana corta de 64 ms: las palabras cortas no se embarran
        if not hasattr(self, "win_s"):
            self.win_s = np.hanning(NFFT // 2).astype(np.float32)
            frs = np.fft.rfftfreq(NFFT // 2, 1 / SR)
            self.hbins_s = [np.where((frs >= l) & (frs < h))[0] for l, h in zip(NOISE_EDGES[:-1], NOISE_EDGES[1:])]
        spec_s = np.abs(np.fft.rfft(self.buf[-(NFFT // 2):] * self.win_s)) ** 2 * 2   # *2: misma escala que la larga
        hiss = np.array([np.sqrt(spec_s[m].sum()) for m in self.hbins_s]) * NOISE_GAIN
        if not NOISE_VOICE:
            hiss[NOISE_EDGES[1:] <= 2600] = 0        # como la 0.7.3: "shhh" solo en los agudos
        top = max(notes.max(), hiss.max())
        self.peak_long = max(top, self.peak_long * 0.9995)
        self.ref = max(top, self.ref * AGC_RELEASE, self.peak_long * AGC_FLOOR, 1e-4)

        def q_vol(x):
            db = 20 * np.log10(x / self.ref + 1e-9) * COMPRESS
            return np.where(db < -DB_RANGE, 0, np.clip(np.round((db + DB_RANGE) / DB_RANGE * 63), 1, 63)).astype(int)
        qv = np.concatenate([q_vol(notes), q_vol(hiss)])
        return "".join(B64[v] for v in qv)                 # 103 caracteres

    def frame(self, pcm):
        """pcm: HOP muestras float32 [-1,1]. Devuelve la cadena de 72 caracteres (97 en modo notas)."""
        if MODE == "notas":
            return self._frame_notes(pcm)
        self.buf = np.concatenate([self.buf[len(pcm):], pcm])
        spec = np.abs(np.fft.rfft(self.buf * self.win)) ** 2
        sine, noise, pitch = np.zeros(NB), np.zeros(NB), np.ones(NB)
        vs = 0.0
        if VOICE_BOOST > 0:
            vp, f0 = self._voice(spec)
            vs = VOICE_BOOST * vp
            hf = f0 * np.arange(1, 40)                  # armónicos de la voz
        for b, idx in enumerate(self.bins):
            p = spec[idx]
            e = p.sum() + 1e-12
            k = int(np.argmax(p))
            invoice = 150 <= CENTERS[b] <= 3500
            if vs > 0 and invoice and len(idx) > 3:
                # en las bandas de voz, el tono sigue al armónico de la voz aunque la música sea más fuerte
                fr = self.freqs[idx]
                near = np.min(np.abs(fr[:, None] - hf[None, :]), 1) < max(12.0, f0 * 0.06)
                if near.any():
                    pv = np.where(near, p, 0)
                    kv = int(np.argmax(pv))
                    if pv[kv] > p[k] * (1 - vs) * 0.25:
                        k = kv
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
            if CALIBRADO:
                amp *= (0.6 if CENTERS[b] < 280 else (0.25 if CENTERS[b] <= 1500 else 1.0)) * (CAL_GT[b] if b < 15 else 1.0)
            elif CENTERS[b] < 280:
                amp *= BASS_GAIN                     # barrita "Graves"
            elif CENTERS[b] <= 1500:
                amp *= VOICE_GAIN                    # barrita "Voz"
            else:
                amp *= TREBLE_GAIN                   # barrita "Agudos"
            if vs > 0:
                if invoice:
                    amp *= 1 + 1.5 * vs                  # la voz pasa al frente (hasta +8 dB)
                    tonal = tonal + (1 - tonal) * 0.6 * vs   # menos ruido revuelto encima de la voz
                else:
                    amp *= 1 - 0.5 * vs                  # lo demás se hace a un lado
            sine[b] = amp * tonal
            noise[b] = amp * np.sqrt(max(0.0, 1 - tonal ** 2)) * (1.2 if CALIBRADO else NOISE_GAIN)   # barrita "Shhh"
            if CALIBRADO and b < 8:
                noise[b] = 0.0                       # graves solo como tono (deja lugar a los agudos)
        hiss = np.zeros(0)
        if CALIBRADO:
            if not hasattr(self, "win_c"):
                self.win_c = np.hanning(NFFT // 2).astype(np.float32)
                frs = np.fft.rfftfreq(NFFT // 2, 1 / SR)
                self.cbins = [np.where((frs >= l) & (frs < h))[0] for l, h in zip(CAL_EDGES[:-1], CAL_EDGES[1:])]
            sc = np.abs(np.fft.rfft(self.buf[-(NFFT // 2):] * self.win_c)) ** 2 * 2
            # 120 en la barrita Shhh = calibrado exacto; menos = menos estática en los agudos
            hiss = np.array([np.sqrt(sc[m].sum()) for m in self.cbins]) * 1.2 * 0.55 * np.array(CAL_GH) * (NOISE_GAIN / 1.2)
            if vs > 0:
                hiss[:3] *= 1 + 0.5 * vs                   # 1.3-3.5 kHz: las consonantes de la voz
                hiss[3:] *= 1 - 0.4 * vs
        top = max(sine.max(), noise.max(), hiss.max() if len(hiss) else 0)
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
        out = "".join(B64[qs[i]] + B64[qp[i]] + B64[qn[i]] for i in range(NB))
        if CALIBRADO:
            out += "".join(B64[v] for v in q_vol(hiss))       # 72 + 6 = 78 caracteres
        return out


def silence():
    return "A" * (len(NOTE_F) + len(NOISE_EDGES) - 1 if MODE == "notas" else NB * 3 + (6 if CALIBRADO else 0))


def decode(s):
    """Para pruebas: devuelve (vol_tono, tono, vol_ruido) como en el addon."""
    L = {c: i for i, c in enumerate(B64)}
    out = []
    for i in range(NB):
        qs, qp, qn = L[s[3 * i]], L[s[3 * i + 1]], L[s[3 * i + 2]]
        v = lambda q: 0.0 if q == 0 else 10 ** ((q / 63 * DB_RANGE - DB_RANGE) / 20)
        out.append((v(qs), P_LO * (P_HI / P_LO) ** (qp / 63), v(qn)))
    return out
