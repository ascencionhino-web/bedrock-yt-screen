"""yt-puente: lee YouTube (videos o directos) y se lo sirve al addon de Bedrock por HTTP.

Uso:  yt-puente.exe [--fps 8] [--audio-pc] [--retraso-audio 0.2] [--max-mosaicos 576] [--ws-puerto 3000]
Mundo local/Realm: /connect 127.0.0.1:3000 y luego "!yt <link>" en el chat.
BDS: /scriptevent yt:play <link>.  También puedes pegar el link en esta consola.

Archivos que deben estar junto al exe: ffmpeg.exe, yt-dlp.exe, deno.exe (y ffplay.exe para el audio).
"""
import argparse
import re
import os
import shutil
import subprocess
import sys
import threading
try:
    from _version import VERSION
except Exception:
    VERSION = ""
import queue
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

import numpy as np

from encoder import Encoder
import audio as audiomod
from wsgame import GameLink

W, H = 256, 144
# pruebas para encontrar qué tumba el mundo: (mosaicos, letras por comando, frames)
PRUEBAS = {"p1": (1, 240, 1), "p2": (30, 240, 1), "p3": (60, 240, 1),
           "p4": (250, 2000, 1), "p5": (60, 240, 30),
           "p6": (120, 500, 1), "p7": (240, 1000, 1),          # ¿hasta qué largo aguanta?
           "vel": (28, 240, 100),
           "p8": (60, 240, 1, True),                            # modo denso: 60 mosaicos en 240 letras chinas
           "veld": (58, 240, 100, True),                        # velocidad en modo denso
           "vel95": (28, 240, 100, False, 95)}                  # velocidad con más comandos en camino                               # cuántos comandos por segundo aguanta


def base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_file(name):
    for d in (getattr(sys, "_MEIPASS", None), base_dir()):
        if d and os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    raise FileNotFoundError(name)


def tool(name):
    exe = name + (".exe" if os.name == "nt" else "")
    local = os.path.join(base_dir(), exe)
    if os.path.exists(local):
        return local
    found = shutil.which(name)
    if not found:
        print(f"[!] No encuentro {exe}. Ponlo junto a yt-puente.exe")
    return found


NOWIN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class Player:
    def __init__(self, enc, fps, audio):
        self.enc, self.fps, self.audio = enc, fps, audio
        self.lock = threading.Lock()
        self.frame_no = 0
        self.frame = enc.encode(np.zeros((H, W, 3), np.uint8))
        self.img = np.zeros((H, W, 3), np.uint8)
        self.aframe_no, self.aframe = 0, audiomod.silence()
        self.audio_delay = 0.2
        self.paused, self.paused_total, self.t_start = False, 0.0, time.time()
        self.procs = []
        self.gen = 0
        self.status = "detenido"

    def pause(self):
        if getattr(self, "paused", False) or self.status != "reproduciendo":
            return False
        self.paused, self.pause_t = True, time.time()
        self._signal("suspend")
        self.status = "pausado"
        return True

    def resume(self):
        if not getattr(self, "paused", False):
            return False
        self._signal("resume")
        self.paused_total += time.time() - self.pause_t
        self.paused = False
        self.status = "reproduciendo"
        return True

    def _signal(self, what):
        try:
            import psutil
        except ImportError:
            return
        for p in self.procs:
            try:
                getattr(psutil.Process(p.pid), what)()
            except Exception:
                pass

    def stop(self):
        if getattr(self, "paused", False):
            self._signal("resume")
            self.paused = False
        self.gen += 1
        for p in self.procs:
            try:
                p.kill()
            except Exception:
                pass
        self.procs = []
        with self.lock:                          # silencio al momento (no se queda el audio anterior)
            self.aframe_no += 1
            self.aframe = audiomod.silence()
        self.status = "detenido"

    def play(self, url, start=None):
        mm = re.search(r"https?://\S+", url)          # quita basura antes del link (/, espacios, comillas)
        if mm:
            url = mm.group(0).strip('"\'')
        if start is None:                      # respeta ?t=194s / &t=3m14s del link
            m = re.search(r"[?&#]t=(?:(\d+)h)?(?:(\d+)m)?(\d+)s?\b", url)
            start = (int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3))) if m else 0.0
        self.stop()
        self.url, self.start = url, float(start)
        if not start:
            try:
                self.prefetch(url)
            except Exception:
                pass
        self.n = 0
        gen = self.gen
        threading.Thread(target=self._run, args=(url, gen, float(start)), daemon=True).start()

    def position(self):
        return getattr(self, "start", 0.0) + getattr(self, "n", 0) / self.fps

    def seek(self, delta):
        if not getattr(self, "url", None) or self.status not in ("reproduciendo", "pausado"):
            return False
        self.play(self.url, max(0.0, self.position() + delta))
        return True

    def _resolve(self, url):
        c = getattr(self, "_cache", {}).get(url)
        if c and time.time() - c[0] < 3 * 3600:      # los links de YouTube duran ~6 h
            return c[1]
        r = self._resolve_now(url)
        self._cache = getattr(self, "_cache", {})
        self._cache[url] = (time.time(), r)
        return r

    def prefetch(self, url):
        if not os.path.exists(url):
            threading.Thread(target=lambda: self._resolve(url), daemon=True).start()

    def _resolve_now(self, url):
        ytdlp = tool("yt-dlp")
        fmt = "best[height<=480][vcodec!=none][acodec!=none]/bv*[height<=480]+ba/best"
        out = subprocess.run([ytdlp, "-f", fmt, "-g", "--no-playlist", "--no-warnings", url],
                             capture_output=True, text=True, creationflags=NOWIN, timeout=90)
        lines = [l.strip() for l in out.stdout.splitlines() if l.strip()]
        if not lines:
            raise RuntimeError(out.stderr.strip()[-400:] or "yt-dlp no devolvió nada")
        video = lines[0]
        audio = lines[1] if len(lines) > 1 else lines[0]
        return video, audio

    def _run(self, url, gen, start=0.0):
        try:
            self.status = "buscando video..."
            print(f"[>] {url}")
            vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                  f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={self.fps}")
            ffmpeg_out = ["-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
            if os.path.exists(url) or start > 0:
                # archivo local, o salto a otro minuto: ffmpeg/ffplay leen directo y saltan con -ss
                video, audio = (url, url) if os.path.exists(url) else self._resolve(url)
                ss = ["-ss", f"{start:.2f}"] if start > 0 else []
                vp = subprocess.Popen([tool("ffmpeg"), "-loglevel", "error"] + ss + ["-i", video] + ffmpeg_out,
                                      stdout=subprocess.PIPE, creationflags=NOWIN)
                self.procs.append(vp)
                audio_cmd = [tool("ffplay"), "-nodisp", "-autoexit", "-loglevel", "quiet", "-vn"] + ss + ["-i", audio]
                audio_in = None
            else:
                # yt-dlp descarga el video y se lo pasa a ffmpeg (aguanta mejor los cortes de YouTube)
                ytdlp = tool("yt-dlp")
                base = [ytdlp, "--no-playlist", "--no-warnings", "-q", "--no-part", "-o", "-"]
                yv = subprocess.Popen(base + ["-f", "bv*[height<=480]/best[height<=480]/best", url],
                                      stdout=subprocess.PIPE, creationflags=NOWIN)
                self.procs.append(yv)
                vp = subprocess.Popen([tool("ffmpeg"), "-loglevel", "error", "-i", "pipe:0"] + ffmpeg_out,
                                      stdin=yv.stdout, stdout=subprocess.PIPE, creationflags=NOWIN)
                yv.stdout.close()
                self.procs.append(vp)
                audio_cmd = [tool("ffplay"), "-nodisp", "-autoexit", "-loglevel", "quiet", "-vn", "-i", "pipe:0"]
                audio_in = base + ["-f", "ba/best", url]
            if gen != self.gen:
                return
            # audio para el juego: PCM mono 16 kHz -> análisis por bandas (audio.py)
            if audio_in:
                ya2 = subprocess.Popen(audio_in, stdout=subprocess.PIPE, creationflags=NOWIN)
                self.procs.append(ya2)
                fa = subprocess.Popen([tool("ffmpeg"), "-loglevel", "error", "-i", "pipe:0", "-vn", "-ac", "1",
                                       "-ar", str(audiomod.SR), "-f", "f32le", "-"],
                                      stdin=ya2.stdout, stdout=subprocess.PIPE, creationflags=NOWIN)
                ya2.stdout.close()
            else:
                fa = subprocess.Popen([tool("ffmpeg"), "-loglevel", "error"] + ss + ["-i", audio, "-vn", "-ac", "1",
                                       "-ar", str(audiomod.SR), "-f", "f32le", "-"],
                                      stdout=subprocess.PIPE, creationflags=NOWIN)
            self.procs.append(fa)
            # audio en la PC (opcional, --audio-pc)
            ffplay = tool("ffplay") if self.audio else None
            if ffplay:
                if audio_in:
                    ya = subprocess.Popen(audio_in, stdout=subprocess.PIPE, creationflags=NOWIN)
                    self.procs.append(ya)
                    ap = subprocess.Popen(audio_cmd, stdin=ya.stdout, creationflags=NOWIN)
                    ya.stdout.close()
                else:
                    ap = subprocess.Popen(audio_cmd, creationflags=NOWIN)
                self.procs.append(ap)
            self.paused, self.paused_total = False, 0.0
            self.t_start = time.time()
            self.v_started = threading.Event()
            threading.Thread(target=self._audio_loop, args=(fa, gen), daemon=True).start()
            self.status = "reproduciendo"
            size = W * H * 3
            n = 0
            t0 = self.t_start
            vq, vdone = queue.Queue(self.fps * 20), threading.Event()
            threading.Thread(target=self._pump, args=(vp.stdout, size, vq, gen, vdone), daemon=True).start()
            # colchón: espera ~3 s de video guardado antes de arrancar (o a que termine si es corto)
            tw = time.time()
            while gen == self.gen and vq.qsize() < self.fps * 3 and not vdone.is_set() and time.time() - tw < 15:
                time.sleep(0.05)
            while gen == self.gen:
                # el ritmo lo lleva el puente (así la pausa no hace que luego se adelante)
                while gen == self.gen and (self.paused or time.time() < t0 + self.paused_total + n / self.fps):
                    time.sleep(0.005)
                buf = self._get(vq, vdone, gen)
                if not buf:
                    break
                if n == 0:                       # el video arranca cuando de verdad llega el primer cuadro
                    self.t_start = t0 = time.time()
                    self.paused_total = 0.0
                    self.v_started.set()
                img = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
                s = self.enc.encode(img)
                with self.lock:
                    self.frame_no += 1
                    self.frame = s
                    self.img = img
                n += 1
                self.n = n
                if n % (self.fps * 10) == 0:
                    print(f"    {n} frames, {n / (time.time() - t0):.1f} fps")
            if gen == self.gen:
                self.status = "terminado"
                print("[=] terminó")
        except Exception as e:
            self.status = f"error: {e}"
            print(f"[!] {e}")

    def _pump(self, pipe, size, q, gen, done):
        """Lee la descarga por adelantado a una cola (colchón contra las pausas de YouTube)."""
        try:
            while gen == self.gen:
                b = pipe.read(size)
                if not b or len(b) < size:
                    break
                while gen == self.gen:
                    try:
                        q.put(b, timeout=0.2)
                        break
                    except queue.Full:
                        pass
        except Exception:
            pass
        done.set()
        try:
            q.put_nowait(None)
        except queue.Full:
            pass

    def _get(self, q, done, gen):
        while gen == self.gen:
            try:
                return q.get(timeout=0.2)
            except queue.Empty:
                if done.is_set() and q.empty():
                    return None
        return None

    def _audio_loop(self, fa, gen):
        an = audiomod.Analyzer()
        size = audiomod.HOP * 4
        m = 0
        aq, adone = queue.Queue(20 * 20), threading.Event()
        threading.Thread(target=self._pump, args=(fa.stdout, size, aq, gen, adone), daemon=True).start()
        try:
            while gen == self.gen and not self.v_started.wait(0.1):
                pass                             # espera a que el video arranque (mismo reloj)
            while gen == self.gen:
                while gen == self.gen and (self.paused or
                                           time.time() < self.t_start + self.paused_total + m / 20 + self.audio_delay):
                    time.sleep(0.003)
                buf = self._get(aq, adone, gen)
                if not buf:
                    break
                s = an.frame(np.frombuffer(buf, np.float32))
                with self.lock:
                    self.aframe_no += 1
                    self.aframe = s
                m += 1
        except Exception as e:
            print("[!] audio:", e)
        with self.lock:
            self.aframe_no += 1
            self.aframe = audiomod.silence()

    def get_audio(self, last):
        with self.lock:
            if self.paused or self.aframe_no == last:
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


def make_handler(player):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, code=200):
            b = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/frame":
                last = int(q.get("last", ["-1"])[0])
                r = player.get(last)
                self._send("0" if r is None else f"{r[0]}\n{r[1]}")
            elif u.path == "/play":
                player.play(unquote(q.get("url", [""])[0]))
                self._send("ok")
            elif u.path == "/seek":
                player.seek(float(q.get("d", ["0"])[0]))
                self._send("ok")
            elif u.path == "/pause":
                player.pause()
                self._send("ok")
            elif u.path == "/resume":
                player.resume()
                self._send("ok")
            elif u.path == "/stop":
                player.stop()
                self._send("ok")
            elif u.path == "/status":
                self._send(player.status)
            else:
                self._send("yt-puente", 404)

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(n).decode(errors="ignore").strip()
            if u.path == "/play" and body:
                player.play(body)
                self._send("ok")
            else:
                self._send("?", 400)
    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", type=int, default=8787)
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--max-mosaicos", type=int, default=576,
                    help="mundo local: máximo de mosaicos que cambian por frame (baja si el juego se traba)")
    ap.add_argument("--audio-pc", action="store_true", help="también sonar el audio en esta PC")
    ap.add_argument("--modo-audio", choices=["notas", "tonos"], default="tonos",
                    help="tonos = el de antes, calibrado a YouTube (por defecto); notas = prueba con notas fijas")
    ap.add_argument("--retraso-audio", type=float, default=0.2, help="segundos que se atrasa el audio para ir con la imagen")
    ap.add_argument("--host", default="127.0.0.1", help="HTTP para BDS")
    ap.add_argument("--ws-puerto", type=int, default=3000, help="/connect para mundo local o Realm")
    ap.add_argument("--denso", action="store_true", help="manda el doble de datos por comando (probar con p8 antes)")
    ap.add_argument("--en-camino", type=int, default=90, help="comandos esperando respuesta (máx ~95)")
    ap.add_argument("--cifrado", action="store_true", help="usar WebSockets cifrados (si activas 'Requerir WebSockets cifrados')")
    a = ap.parse_args()

    os.environ["PATH"] = base_dir() + os.pathsep + os.environ.get("PATH", "")   # deno para yt-dlp
    enc = Encoder(np.load(data_file("codebook.npy")))
    player = Player(enc, a.fps, a.audio_pc)
    audiomod.MODE = a.modo_audio
    player.aframe = audiomod.silence()
    player.audio_delay = a.retraso_audio
    srv = ThreadingHTTPServer((a.host, a.puerto), make_handler(player))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    link = GameLink(player, a.ws_puerto, a.max_mosaicos, a.cifrado, a.denso)
    link.max_inflight = a.en_camino
    threading.Thread(target=link.run, daemon=True).start()
    print(f"yt-puente {VERSION} listo ({a.fps} fps)")
    print(f"  Mundo local / Realm: en el chat del juego escribe  /connect 127.0.0.1:{a.ws_puerto}")
    print(f"     (desde otro dispositivo usa la IP de esta PC en vez de 127.0.0.1)")
    print(f"  BDS: http://{a.host}:{a.puerto}")
    print("Pega un link de YouTube y Enter.  'pausa' / 'seguir' / '+' / '-' / 'stop', 'salir' para cerrar.")
    print("Pruebas (con el juego conectado y SIN video): p8, veld, vel95  (y p1..p7, vel)")
    try:
        while True:
            line = input("> ").strip()
            if not re.search(r"https?://", line):
                line = line.lower()              # SALIR, Pausa, etc. también valen
            if not line:
                continue
            if line in ("salir", "exit", "q"):
                break
            if line == "stop":
                player.stop()
            elif line in ("pausa", "p"):
                print("[=] pausado" if player.pause() else "[!] no hay video reproduciéndose")
            elif line in ("+", "adelantar"):
                print("[=] +10 s" if player.seek(10) else "[!] no hay video")
            elif line in ("-", "atrasar"):
                print("[=] -10 s" if player.seek(-10) else "[!] no hay video")
            elif line in ("seguir", "c"):
                print("[=] continúa" if player.resume() else "[!] no está en pausa")
            elif line == "sinvideo":
                player.no_video = not getattr(player, "no_video", False)
                print("[=] video", "APAGADO: solo se manda el audio (prueba)" if player.no_video else "prendido otra vez")
            elif line.startswith("cola"):
                try:
                    v = float(line.split()[1])
                    audiomod.RELEASE = max(0.0, min(95.0, v)) / 100
                    print(f"[=] cola al {v:.0f}  (más alto = más suave y ligado; más bajo = más claro y separado)")
                except Exception:
                    print(f"[=] cola en {audiomod.RELEASE * 100:.0f}.  Uso: cola 66   (de 40 a 80, se nota al momento)")
            elif line.startswith("ruido"):
                try:
                    v = float(line.split()[1])
                    audiomod.NOISE_GAIN = max(0.0, min(100.0, v)) / 100
                    print(f"[=] ruido al {v:.0f}%  (más alto = más voz pero más 'shhh'; más bajo = más limpio)")
                except Exception:
                    print(f"[=] ruido al {audiomod.NOISE_GAIN * 100:.0f}%.  Uso: ruido 50   (0 a 100, se nota al momento)")
            elif line in PRUEBAS:
                gl = link
                if not getattr(gl, "send_test", None) or not gl.clients:
                    print("[!] primero conecta el juego con /connect")
                else:
                    import asyncio
                    asyncio.run_coroutine_threadsafe(gl.send_test(*PRUEBAS[line]), gl.loop)
            elif re.search(r"https?://|youtu", line):
                player.play(line)
            else:
                print("[?] no entendí. Pega un link de YouTube o escribe: pausa, seguir, +, -, stop, sinvideo, salir")
    except EOFError:            # sin consola: seguir sirviendo
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    except KeyboardInterrupt:
        pass
    player.stop()


if __name__ == "__main__":
    main()
