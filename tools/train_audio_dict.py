"""Entrena el diccionario universal de audio (pedacitos de sonido real).

Corre en GitHub Actions (ubuntu): descarga colecciones públicas (voces, sonidos, música),
las parte en franjas de frecuencia y en pedacitos de 100 ms, y elige por k-means los
K pedacitos más representativos de cada franja. Guarda dict/audio_dict.npz:
  grains_b{i}: K x 1600 (float16, ya con ventana, RMS 1)
  feats_b{i} : K x F   (forma espectral normalizada, para buscar el más parecido)
"""
import os, sys, glob, random, subprocess, tarfile, zipfile, urllib.request
import numpy as np
from scipy.signal import butter, sosfilt
from sklearn.cluster import MiniBatchKMeans

SR, G, HOP = 16000, 1600, 800
BANDS = [(0, 300), (300, 1000), (1000, 3000), (3000, 7900)]
K = int(os.environ.get("DICT_K", "512"))
MAX_MIN = float(os.environ.get("DICT_MIN", "40"))      # minutos por colección
WIN = np.hanning(G)
random.seed(1); np.random.seed(1)

def fetch(url, out):
    if os.path.exists(out):
        return True
    try:
        print("descargando", url, flush=True)
        urllib.request.urlretrieve(url, out)
        return True
    except Exception as e:
        print("  falló:", e, flush=True)
        return False

def load(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True)
    return np.frombuffer(r.stdout, np.float32)

def collect(files, minutes):
    random.shuffle(files)
    out, tot = [], 0
    for f in files:
        x = load(f)
        if len(x) < G * 2:
            continue
        x = x[: SR * 30]                                 # máx 30 s por archivo (más variedad)
        out.append(x); tot += len(x)
        if tot > minutes * 60 * SR:
            break
    print(f"  {len(out)} archivos, {tot / SR / 60:.1f} min", flush=True)
    return out

def band_sos(lo, hi):
    if lo == 0:
        return butter(6, hi, "lp", fs=SR, output="sos")
    return butter(6, [lo, hi], "bp", fs=SR, output="sos")

def sel(freqs, a, b):
    m = (freqs >= a) & (freqs < b)
    if not m.any():                                   # franja más angosta que un bin: el bin más cercano
        m = np.zeros(len(freqs), bool); m[np.argmin(abs(freqs - (a + b) / 2))] = True
    return m

def feats(F, lo, hi, nf=16):
    S = np.abs(np.fft.rfft(F * WIN, axis=1))
    freqs = np.fft.rfftfreq(G, 1 / SR)
    edges = np.geomspace(max(lo, 40), hi, nf + 1)
    B = np.stack([S[:, sel(freqs, a, b)].mean(1) + 1e-7 for a, b in zip(edges[:-1], edges[1:])], 1)
    L = np.log(B)
    return (L - L.mean(1, keepdims=True)).astype(np.float32)

def main():
    os.makedirs("data", exist_ok=True); os.makedirs("dict", exist_ok=True)
    clips = []
    # voces: LibriSpeech dev-clean (audiolibros, muchas voces)
    if fetch("https://www.openslr.org/resources/12/dev-clean.tar.gz", "data/ls.tgz"):
        if not glob.glob("data/LibriSpeech/**/*.flac", recursive=True):
            tarfile.open("data/ls.tgz").extractall("data")
        clips += collect(glob.glob("data/LibriSpeech/**/*.flac", recursive=True), MAX_MIN)
    # sonidos: ESC-50 (golpes, animales, ambiente)
    if fetch("https://github.com/karolpiczak/ESC-50/archive/refs/heads/master.zip", "data/esc.zip"):
        if not glob.glob("data/ESC-50-master/audio/*.wav"):
            zipfile.ZipFile("data/esc.zip").extractall("data")
        clips += collect(glob.glob("data/ESC-50-master/audio/*.wav"), MAX_MIN / 2)
    # música: GTZAN (10 géneros)
    if fetch("https://huggingface.co/datasets/marsyas/gtzan/resolve/main/data/genres.tar.gz", "data/gtzan.tgz"):
        try:
            if not glob.glob("data/genres/**/*.wav", recursive=True):
                tarfile.open("data/gtzan.tgz").extractall("data")
            clips += collect(glob.glob("data/genres/**/*.wav", recursive=True), MAX_MIN)
        except Exception as e:
            print("  gtzan falló:", e)
    if not clips:
        sys.exit("sin audio para entrenar")
    out = {}
    for bi, (lo, hi) in enumerate(BANDS):
        sos = band_sos(lo, hi)
        frames = []
        for x in clips:
            y = sosfilt(sos, x).astype(np.float32)
            n = (len(y) - G) // HOP
            idx = np.arange(n)[:, None] * HOP + np.arange(G)[None, :]
            F = y[idx]
            e = np.sqrt((F ** 2).mean(1))
            F = F[e > 1e-3]                                # quita silencios
            frames.append(F)
        F = np.concatenate(frames)
        if len(F) > 300000:
            F = F[np.random.choice(len(F), 300000, replace=False)]
        X = feats(F, lo, hi)
        print(f"franja {lo}-{hi} Hz: {len(F)} pedacitos", flush=True)
        km = MiniBatchKMeans(K, batch_size=4096, n_init=3, random_state=0).fit(X)
        cen = km.cluster_centers_
        lab = km.labels_
        grains = np.zeros((K, G), np.float32); fts = np.zeros_like(cen)
        for k in range(K):
            m = np.where(lab == k)[0]
            if len(m) == 0:
                m = np.array([np.argmin(((X - cen[k]) ** 2).sum(1))])
            j = m[np.argmin(((X[m] - cen[k]) ** 2).sum(1))]   # el pedacito real más cercano al centro
            g = F[j] * WIN
            grains[k] = g / (np.sqrt((g ** 2).mean()) + 1e-9)
            fts[k] = X[j]
        out[f"grains_b{bi}"] = grains.astype(np.float16)
        out[f"feats_b{bi}"] = fts.astype(np.float32)
    out["bands"] = np.array(BANDS, np.float32)
    np.savez_compressed("dict/audio_dict.npz", **out)
    print("listo:", os.path.getsize("dict/audio_dict.npz") // 1024, "KB")

if __name__ == "__main__":
    main()
