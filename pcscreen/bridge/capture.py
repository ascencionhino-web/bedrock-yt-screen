"""Pantalla PC: captura la pantalla (o una ventana) de esta PC en vivo y recibe mouse/teclado del juego."""
import ctypes
import os
import subprocess
import sys
import threading
import time

import numpy as np

import audio as audiomod

W, H = 256, 144
NOWIN = 0x08000000 if sys.platform == "win32" else 0
IS_WIN = sys.platform == "win32"

if IS_WIN:
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDPIAware()          # coordenadas en píxeles reales (igual que la captura)
    except Exception:
        pass

    class _KI(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _MI(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _U(ctypes.Union):
        _fields_ = [("ki", _KI), ("mi", _MI), ("pad", ctypes.c_byte * 32)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]


VK = {"z": 0x5A, "x": 0x58, "c": 0x43, "enter": 0x0D, "back": 0x08, "esc": 0x1B, "tab": 0x09, "space": 0x20, "up": 0x26, "down": 0x28,
      "left": 0x25, "right": 0x27, "win": 0x5B, "f11": 0x7A, "alt": 0x12, "shift": 0x10, "ctrl": 0x11,
      "w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44, "e": 0x45, "q": 0x51}


def _send_inputs(items):
    arr = (_INPUT * len(items))(*items)
    user32.SendInput(len(items), arr, ctypes.sizeof(_INPUT))


def key(vk, up=False):
    if not IS_WIN:
        return
    i = _INPUT(type=1)
    i.u.ki = _KI(wVk=vk, wScan=0, dwFlags=2 if up else 0, time=0, dwExtraInfo=0)
    _send_inputs([i])


def tap(name):
    if name == "alttab":
        key(VK["alt"]); key(VK["tab"]); key(VK["tab"], True); time.sleep(0.05); key(VK["alt"], True)
        return
    vk = VK.get(name)
    if vk:
        key(vk); time.sleep(0.02); key(vk, True)


def type_text(text):
    if not IS_WIN:
        return
    items = []
    for ch in text:
        for up in (False, True):
            i = _INPUT(type=1)
            i.u.ki = _KI(wVk=0, wScan=ord(ch), dwFlags=0x0004 | (2 if up else 0), time=0, dwExtraInfo=0)
            items.append(i)
    if items:
        _send_inputs(items)


def mouse_to(x, y):
    if IS_WIN:
        user32.SetCursorPos(int(x), int(y))


def click(right=False):
    if not IS_WIN:
        return
    down, up = (0x0008, 0x0010) if right else (0x0002, 0x0004)
    user32.mouse_event(down, 0, 0, 0, 0)
    time.sleep(0.03)
    user32.mouse_event(up, 0, 0, 0, 0)


def list_windows():
    """[(hwnd, título)] de las ventanas visibles con título."""
    out = []
    if not IS_WIN:
        return out
    cb_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                b = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, b, n + 1)
                if b.value.strip():
                    out.append((hwnd, b.value))
        return True
    user32.EnumWindows(cb_t(cb), 0)
    return out


def window_rect(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def list_monitors():
    """[(x, y, w, h)] de cada monitor; el 1 es el principal y los demás de izquierda a derecha."""
    if not IS_WIN:
        return [(0, 0, 1920, 1080)]
    mons = []
    proc_t = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.RECT), ctypes.c_double)

    def cb(hmon, hdc, lprc, data):
        r = lprc.contents
        mons.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1
    user32.EnumDisplayMonitors(None, None, proc_t(cb), 0)
    prim = [m for m in mons if m[0] == 0 and m[1] == 0]
    rest = sorted([m for m in mons if m not in prim], key=lambda m: (m[0], m[1]))
    return prim + rest


def desktop_rect():
    if not IS_WIN:
        return 0, 0, 1920, 1080
    g = user32.GetSystemMetrics
    return g(76), g(77), g(78), g(79)


class Pad:
    """Control de Xbox 360 virtual (ViGEmBus)."""

    def __init__(self):
        self.g = None
        try:
            import vgamepad as vg
            self.vg = vg
            self.g = vg.VX360Gamepad()
            print("[+] control de Xbox virtual listo (elígelo en tu emulador)")
        except Exception as e:
            print("[!] no hay control de Xbox virtual: instala INSTALAR_CONTROL_VIRTUAL_ViGEmBus.exe (viene en el zip) y reinicia el exe.", e)

    def state(self, x, y, bits):
        if not self.g:
            return                                  # sin teclado: solo control de Xbox
        B = self.vg.XUSB_BUTTON
        g = self.g
        g.left_joystick_float(x_value_float=x, y_value_float=y)
        for cond, b in ((y > 0.5, B.XUSB_GAMEPAD_DPAD_UP), (y < -0.5, B.XUSB_GAMEPAD_DPAD_DOWN),
                        (x < -0.5, B.XUSB_GAMEPAD_DPAD_LEFT), (x > 0.5, B.XUSB_GAMEPAD_DPAD_RIGHT),
                        (bits & 1, B.XUSB_GAMEPAD_A), (bits & 2, B.XUSB_GAMEPAD_B)):
            (g.press_button if cond else g.release_button)(button=b)
        g.update()

    def button(self, name):
        if not self.g:
            return
        B = self.vg.XUSB_BUTTON
        m = {"start": B.XUSB_GAMEPAD_START, "back": B.XUSB_GAMEPAD_BACK, "x": B.XUSB_GAMEPAD_X,
             "y": B.XUSB_GAMEPAD_Y, "lb": B.XUSB_GAMEPAD_LEFT_SHOULDER, "rb": B.XUSB_GAMEPAD_RIGHT_SHOULDER}
        b = m.get(name)
        if b is None:
            return
        self.g.press_button(button=b); self.g.update(); time.sleep(0.08)
        self.g.release_button(button=b); self.g.update()


class CapturePlayer:
    """Misma forma que el Player de YouTube (get_img / get_audio), pero con la pantalla en vivo."""

    def __init__(self, enc, fps, tool):
        self.enc, self.fps, self.tool = enc, fps, tool
        self.cb = enc.cb
        self.W, self.H = W, H
        self.max_tiles = 576
        self.lock = threading.Lock()
        self.frame_no = 0
        self.img = np.zeros((H, W, 3), np.uint8)
        self.frame = enc.encode(self.img)
        self.aframe_no, self.aframe = 0, audiomod.silence()
        self.paused = False
        self.status = "detenido"
        self.url = None
        self.gen = 0
        self.proc = None
        self.rect = desktop_rect()
        self.hwnd = None

    # ---- compatibilidad con el puente de YouTube ----
    def pause(self): return False
    def resume(self): return False
    def seek(self, d): return False
    def position(self): return 0.0

    def stop(self):
        self.gen += 1
        if self.proc:
            try:
                self.proc.kill()
            except Exception:
                pass
            self.proc = None
        with self.lock:
            self.aframe_no += 1
            self.aframe = audiomod.silence()
        self.status = "detenido"

    def play(self, target, start=None):
        """target: 'pantalla' (todo el escritorio) o parte del título de una ventana."""
        self.stop()
        t = (target or "pantalla").strip()
        low = t.lower()
        mm = __import__("re").match(r"(pantalla|monitor|escritorio)\s*(\d+)$", low)
        if low in ("todo", "todas", "pantallas", "desktop"):
            src, self.hwnd, self.rect, name = ["-i", "desktop"], None, desktop_rect(), "todos los monitores juntos"
        elif mm or low in ("pantalla", "escritorio"):
            mons = list_monitors()
            k = int(mm.group(2)) if mm else 1
            if k < 1 or k > len(mons):
                print(f"[!] solo hay {len(mons)} monitor(es)")
                k = 1
            x, y, w, h = mons[k - 1]
            self.monitor = k
            src = ["-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}", "-i", "desktop"]
            self.hwnd, self.rect, name = None, (x, y, w, h), f"la pantalla {k} ({w}x{h})"
        else:
            wins = [w for w in list_windows() if t.lower() in w[1].lower()]
            if not wins:
                print(f"[!] no encontré ninguna ventana con '{t}'. Escribe 'ventanas' para ver la lista.")
                self.status = "sin ventana"
                return
            self.hwnd, title = wins[0]
            self.rect = window_rect(self.hwnd)
            src, name = ["-i", f"title={title}"], f"la ventana '{title}'"
        self.url = t
        gen = self.gen
        threading.Thread(target=self._video, args=(src, gen), daemon=True).start()
        if not getattr(self, "_audio_on", False):
            self._audio_on = True
            threading.Thread(target=self._audio, daemon=True).start()
        self.status = "reproduciendo"
        print(f"[>] transmitiendo {name}")

    def _video(self, src, gen):
        W, H = self.W, self.H
        fl = ":flags=neighbor" if (W, H) == (320, 224) else ""   # retro: píxeles nítidos
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease{fl},"
              f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2")
        cmd = [self.tool("ffmpeg"), "-loglevel", "error", "-fflags", "nobuffer", "-f", "gdigrab",
               "-framerate", str(self.fps), "-draw_mouse", "1"] + src + \
              ["-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        try:
            self.proc = p = subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=NOWIN)
            size = W * H * 3
            n, t0 = 0, time.time()
            while gen == self.gen:
                buf = p.stdout.read(size)
                if not buf or len(buf) < size:
                    break
                img = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
                s = self.enc.encode(img)
                with self.lock:
                    self.frame_no += 1
                    self.frame, self.img = s, img
                n += 1
                if n % (self.fps * 10) == 0:
                    print(f"    {n} cuadros, {n / (time.time() - t0):.1f} fps")
                if self.hwnd:                     # la ventana se pudo mover
                    self.rect = window_rect(self.hwnd)
        except Exception as e:
            print("[!] captura:", e)
        if gen == self.gen:
            self.status = "detenido"
            print("[=] la captura se detuvo")

    def _audio(self):
        """Lo que suena en la PC (loopback de la bocina predeterminada), en vivo."""
        try:
            import soundcard as sc
            spk = sc.default_speaker()
            mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
        except Exception as e:
            print("[!] sin audio de la PC:", e)
            return
        an = audiomod.Analyzer()
        try:
            with mic.recorder(samplerate=audiomod.SR, channels=1, blocksize=audiomod.HOP) as rec:
                import collections
                outq = collections.deque()
                threading.Thread(target=self._audio_pacer, args=(outq,), daemon=True).start()
                pend = np.zeros(0, np.float32)
                while True:
                    data = np.asarray(rec.record(numframes=audiomod.HOP), np.float32).reshape(-1)
                    pend = np.concatenate([pend, data])
                    while len(pend) >= audiomod.HOP:
                        chunk, pend = pend[:audiomod.HOP], pend[audiomod.HOP:]
                        if self.status != "reproduciendo":
                            continue
                        outq.append(an.frame(chunk))
        except Exception as e:
            print("[!] audio de la PC:", e)

    def _audio_pacer(self, outq):
        """Manda el audio parejo, uno cada 50 ms, con un colchón de 3 (0.15 s): Windows lo entrega a tirones."""
        nxt = time.time()
        started = False
        while True:
            if not started:
                if len(outq) < 3:
                    time.sleep(0.01)
                    nxt = time.time()
                    continue
                started = True
            while len(outq) > 6:          # se juntó de más: tira lo viejo (sin brincos audibles)
                outq.popleft()
            now = time.time()
            if now < nxt:
                time.sleep(nxt - now)
            nxt += audiomod.HOP / audiomod.SR
            if outq:
                s = outq.popleft()
                with self.lock:
                    self.aframe_no += 1
                    self.aframe = s
            else:
                started = False           # se vació: vuelve a juntar colchón

    def get_audio(self, last):
        with self.lock:
            if self.aframe_no == last:
                return None
            return self.aframe_no, self.aframe

    def get_img(self, last):
        with self.lock:
            if self.frame_no == last:
                return None
            return self.frame_no, self.img

    def get(self, last):
        with self.lock:
            if self.frame_no == last:
                return None
            return self.frame_no, self.frame

    def set_res(self, k):
        """0 = normal 32x18 (256x144); 1 = retro 40x28 (320x224, como Genesis/SNES)."""
        from encoder import Encoder
        cols, rows = (40, 28) if k == 1 else (32, 18)
        if (cols * 8, rows * 8) == (self.W, self.H):
            return
        self.W, self.H = cols * 8, rows * 8
        self.max_tiles = cols * rows
        self.enc = Encoder(self.cb, cols, rows)
        with self.lock:
            self.img = np.zeros((self.H, self.W, 3), np.uint8)
            self.frame_no += 1
        print(f"[=] resolución {'retro' if k == 1 else 'normal'}: {self.W}x{self.H}")
        if self.status == "reproduciendo" and self.url:
            self.play(self.url)

    # ---- control desde el juego ----
    def mouse_uv(self, u, v):
        """u, v de 0 a 1 sobre la pantalla del juego (con las franjas negras del encuadre)."""
        x0, y0, w, h = self.rect
        W, H = self.W, self.H
        if w <= 0 or h <= 0:
            return
        sc = min(W / w, H / h)
        cw, ch = w * sc, h * sc
        ox, oy = (W - cw) / 2, (H - ch) / 2
        px = (u * W - ox) / sc
        py = (v * H - oy) / sc
        px = min(max(px, 0), w - 1)
        py = min(max(py, 0), h - 1)
        mouse_to(x0 + px, y0 + py)

    def on_input(self, tok):
        """Etiquetas que manda el addon: pcq_m_<u>_<v>, pcq_ql_N / pcq_qr_N, pcq_k_<tecla>_N, pcq_t_<hex>_N."""
        try:
            if tok.startswith("pcq_res_"):
                self.set_res(int(tok.split("_")[2]))
            elif tok.startswith("pcq_m_"):
                _, _, u, v = tok.split("_")[:4]
                self.mouse_uv(int(u) / 1000, int(v) / 1000)
            elif tok.startswith("pcq_ql_"):
                click(False)
            elif tok.startswith("pcq_qr_"):
                click(True)
            elif tok.startswith("pcq_k_"):
                tap(tok.split("_")[2])
            elif tok.startswith("pcq_g_"):
                _, _, xs, ys, bs = tok.split("_")[:5]
                if not hasattr(self, "pad"):
                    self.pad = Pad()
                self.pad.state((int(xs) - 10) / 9, (int(ys) - 10) / 9, int(bs))
            elif tok.startswith("pcq_p_"):
                if not hasattr(self, "pad"):
                    self.pad = Pad()
                self.pad.button(tok.split("_")[2])
            elif tok.startswith("pcq_t_"):
                type_text(bytes.fromhex(tok.split("_")[2]).decode("utf8", "replace"))
        except Exception as e:
            print("[!] control:", e)
