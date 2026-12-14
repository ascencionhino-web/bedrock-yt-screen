"""Genera el diccionario de patrones 8x8 (codebook) y el atlas de texturas.

Salidas (deben venir del MISMO run, por eso CI las genera juntas):
  bridge/codebook.npy                     -> lo usa el puente para codificar
  packs/RP/textures/entity/yt_atlas.png   -> lo usa el juego para dibujar
  packs/RP/textures/entity/yt_white.png   -> capa base (color A)
"""
import os
import numpy as np
from PIL import Image
from skimage import data, transform
from sklearn.cluster import MiniBatchKMeans

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K = 1024          # patrones -> atlas de 32x32 mosaicos
T = 8             # mosaico de 8x8 px
SEED = 1234


def gray(img):
    img = np.asarray(img, dtype=np.float32)
    if img.ndim == 3:
        img = img[..., :3].mean(-1)
    if img.max() <= 1.0:
        img = img * 255.0
    return img


def tiles_of(L):
    h, w = (L.shape[0] // T) * T, (L.shape[1] // T) * T
    L = L[:h, :w]
    return L.reshape(h // T, T, w // T, T).transpose(0, 2, 1, 3).reshape(-1, T * T)


def normalize(t):
    mn = t.min(1, keepdims=True)
    mx = t.max(1, keepdims=True)
    return (t - mn) / (mx - mn + 8.0)


def natural_tiles():
    names = ["astronaut", "coffee", "chelsea", "rocket", "camera", "immunohistochemistry",
             "hubble_deep_field", "retina", "cat", "page", "text", "moon", "horse", "brick",
             "grass", "gravel", "colorwheel", "logo", "clock"]
    out = []
    for n in names:
        fn = getattr(data, n, None)
        if fn is None:
            continue
        try:
            g = gray(fn())
        except Exception:
            continue
        for s in (0.25, 0.4, 0.6, 1.0):
            h, w = max(16, int(g.shape[0] * s)), max(16, int(g.shape[1] * s))
            gs = transform.resize(g, (h, w), anti_aliasing=True, preserve_range=True)
            out.append(tiles_of(gs))
    return np.concatenate(out)


def synthetic_tiles(rng, n):
    """Bordes, gradientes y curvas: lo típico en video (texto, siluetas, UI)."""
    yy, xx = np.mgrid[0:T, 0:T].astype(np.float32) - (T - 1) / 2
    out = np.empty((n, T * T), np.float32)
    for i in range(n):
        ang = rng.uniform(0, np.pi * 2)
        d = xx * np.cos(ang) + yy * np.sin(ang) - rng.uniform(-4, 4)
        kind = rng.integers(0, 4)
        if kind == 0:      # borde duro
            p = (d > 0).astype(np.float32)
        elif kind == 1:    # borde suave
            p = 1 / (1 + np.exp(-d * rng.uniform(0.5, 3)))
        elif kind == 2:    # gradiente
            p = d
        else:              # línea fina
            p = np.exp(-(d ** 2) / rng.uniform(0.3, 2))
        out[i] = p.ravel()
    return out


def main():
    rng = np.random.default_rng(SEED)
    nat = normalize(natural_tiles())
    nat = nat[nat.max(1) > 0.05]          # quitar planos (ya está el patrón 0)
    syn = normalize(synthetic_tiles(rng, 60000))
    X = np.concatenate([nat, syn]).astype(np.float32)
    rng.shuffle(X)
    print(f"entrenando con {len(X)} mosaicos")
    km = MiniBatchKMeans(n_clusters=K - 1, random_state=SEED, n_init=3, batch_size=8192, max_iter=200)
    km.fit(X)
    cb = np.clip(km.cluster_centers_, 0, 1).astype(np.float32)
    cb = np.concatenate([np.zeros((1, T * T), np.float32), cb])   # 0 = plano
    # cuantizar a 8 bits igual que la textura, para que el puente vea lo mismo que el juego
    cb = np.round(cb * 255) / 255
    np.save(os.path.join(ROOT, "bridge", "codebook.npy"), cb)

    atlas = np.zeros((32 * T, 32 * T, 4), np.uint8)
    atlas[..., :3] = 255
    for p in range(K):
        r, c = divmod(p, 32)
        atlas[r * T:(r + 1) * T, c * T:(c + 1) * T, 3] = (cb[p].reshape(T, T) * 255).round().astype(np.uint8)
    tex = os.path.join(ROOT, "packs", "RP", "textures", "entity")
    os.makedirs(tex, exist_ok=True)
    Image.fromarray(atlas, "RGBA").save(os.path.join(tex, "yt_atlas.png"))
    Image.new("RGBA", (16, 16), (255, 255, 255, 255)).save(os.path.join(tex, "yt_white.png"))
    print("listo: codebook.npy + yt_atlas.png")


if __name__ == "__main__":
    main()
