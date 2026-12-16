"""Codifica un frame RGB 256x144 en 32x18 mosaicos: patrón (10 bits) + color A + color B (RGB666, 18 bits c/u).

En el juego cada mosaico se dibuja como:  color = A*(1-alfa) + B*alfa,  alfa = patrón del atlas.
Formato de salida: 8 caracteres base64 por mosaico (2 patrón, 3 A, 3 B), fila por fila.
"""
import numpy as np

T = 8
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_B64 = np.frombuffer(B64.encode(), np.uint8)


SUAVE = 1.8        # desenfoque antes de codificar: los bordes entre mosaicos se notan mucho menos (0 = apagado)


def _kernel(sig):
    r = int(sig * 2.5 + 0.5)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sig) ** 2).astype(np.float32)
    return k / k.sum(), r


def blur(img, sig):
    """Desenfoque gaussiano separable (solo numpy)."""
    k, r = _kernel(sig)
    x = np.pad(img, ((r, r), (r, r), (0, 0)), mode="edge")
    h, w = img.shape[:2]
    y = sum(k[i] * x[:, i:i + w] for i in range(2 * r + 1))
    return sum(k[i] * y[i:i + h] for i in range(2 * r + 1))


class Encoder:
    def __init__(self, codebook, cols=32, rows=18):
        self.cb = codebook.astype(np.float32)            # (K, 64)
        self.cb2 = (self.cb ** 2).sum(1)                  # |c|^2
        self.cols, self.rows = cols, rows

    def tiles(self, img):
        r, c = self.rows, self.cols
        return img.reshape(r, T, c, T, 3).transpose(0, 2, 1, 3, 4).reshape(r * c, T * T, 3)

    def encode_arrays(self, img):
        f = img.astype(np.float32)
        if SUAVE:
            f = blur(f, SUAVE)
        X = self.tiles(f)                                # (N,64,3)
        L = X.mean(-1)
        mn = L.min(1, keepdims=True)
        mx = L.max(1, keepdims=True)
        P = (L - mn) / (mx - mn + 8.0)
        # vecino más cercano: |p|^2 - 2 p.c + |c|^2
        d = self.cb2[None, :] - 2.0 * (P @ self.cb.T)
        idx = d.argmin(1)
        a = self.cb[idx]                                  # (N,64)
        u, v = 1.0 - a, a
        uu, vv, uv = (u * u).sum(1), (v * v).sum(1), (u * v).sum(1)
        uX = (u[:, :, None] * X).sum(1)
        vX = (v[:, :, None] * X).sum(1)
        det = uu * vv - uv * uv
        ok = det > 1e-3
        detc = np.where(ok, det, 1.0)[:, None]
        A = (vv[:, None] * uX - uv[:, None] * vX) / detc
        B = (uu[:, None] * vX - uv[:, None] * uX) / detc
        mean = X.mean(1)
        A = np.where(ok[:, None], A, mean)
        B = np.where(ok[:, None], B, mean)
        idx = np.where(ok, idx, 0)
        A = np.clip(np.round(A / 255.0 * 63), 0, 63).astype(np.int64)
        B = np.clip(np.round(B / 255.0 * 63), 0, 63).astype(np.int64)
        a15 = (A[:, 0] << 12) | (A[:, 1] << 6) | A[:, 2]
        b15 = (B[:, 0] << 12) | (B[:, 1] << 6) | B[:, 2]
        return idx.astype(np.int64), a15, b15

    def tile_strings(self, p, a, b):
        """Lista de 8 caracteres por mosaico."""
        s = self._digits(p, a, b)
        return [s[i * 8:i * 8 + 8] for i in range(len(p))]

    def recon_tiles(self, p, a, b):
        """Lo que dibuja el juego, por mosaico: (N,64,3)."""
        def rgb(c):
            return np.stack([(c >> 12) & 63, (c >> 6) & 63, c & 63], 1) / 63.0 * 255
        al = self.cb[p][:, :, None]
        return rgb(a)[:, None, :] * (1 - al) + rgb(b)[:, None, :] * al

    def wide_strings(self, p, a, b):
        """Modo denso: 4 caracteres Unicode (12 bits c/u, desde U+4E00) por mosaico en vez de 8."""
        p, a, b = (np.asarray(x, np.int64) for x in (p, a, b))
        c0 = (p << 2) | (a >> 16)
        c1 = (a >> 4) & 4095
        c2 = ((a & 15) << 8) | (b >> 10)
        c3 = (b & 1023) << 2
        base = 0x4E00
        return ["".join(chr(base + int(v)) for v in t) for t in zip(c0, c1, c2, c3)]

    def encode(self, img):
        return self._digits(*self.encode_arrays(img))

    def _digits(self, p, a, b):
        digits = np.stack([
            (p >> 6) & 63, p & 63,
            (a >> 12) & 63, (a >> 6) & 63, a & 63,
            (b >> 12) & 63, (b >> 6) & 63, b & 63,
        ], 1)
        return _B64[digits].tobytes().decode()

    def decode_preview(self, p, a, b):
        """Reconstruye lo que verá el juego (para pruebas)."""
        def rgb(c):
            return np.stack([(c >> 12) & 63, (c >> 6) & 63, c & 63], 1) / 63.0 * 255
        al = self.cb[p][:, :, None]
        out = rgb(a)[:, None, :] * (1 - al) + rgb(b)[:, None, :] * al
        r, c = self.rows, self.cols
        return out.reshape(r, c, T, T, 3).transpose(0, 2, 1, 3, 4).reshape(r * T, c * T, 3)
