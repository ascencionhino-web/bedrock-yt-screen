"""Modo mundo local / Realm: el juego se conecta con  /connect 127.0.0.1:3000
y el puente le manda cada frame como comandos  /scriptevent pc:f ...

WebSocket mínimo con la librería estándar (sin dependencias).
Requisitos en el juego: trucos activados, Ajustes > General > WebSockets activado
y "Require Encrypted WebSockets" desactivado.
"""
import asyncio
import base64
import hashlib
import json
import os
import struct
import time
import re
import traceback
import uuid

import numpy as np

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
WSENCRYPT = "com.microsoft.minecraft.wsencrypt"

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
    try:
        from cryptography.hazmat.decrepit.ciphers.modes import CFB8
    except ImportError:
        from cryptography.hazmat.primitives.ciphers.modes import CFB8
except ImportError:          # sin cifrado: hay que desactivar "Require Encrypted WebSockets"
    ec = None
MAX_MSG = 240           # largo de cada /scriptevent (antes 2000; mensajes largos podrían tumbar el mundo)
MAX_INFLIGHT = 60       # el juego admite 100 comandos esperando respuesta
ERR_MIN = 6.0          # solo se manda un mosaico si en pantalla se ve distinto (error medio > esto)
REFRESH = 24            # mosaicos que se reenvían siempre por frame (corrige si se recreó la pantalla)
CMD_VERSION = 42        # versión de sintaxis de comandos actual


class WsConn:
    """WebSocket mínimo + el cifrado de Minecraft (ECDH P-384 + AES-256-CFB8)."""

    def __init__(self, reader, writer, use_crypto=False):
        self.r, self.w = reader, writer
        self.enc = self.dec = None
        self.use_crypto = use_crypto
        self.offered = False

    async def handshake(self):
        req = await self.r.readuntil(b"\r\n\r\n")
        key, protos = None, ""
        for line in req.decode(errors="ignore").split("\r\n"):
            k, _, v = line.partition(":")
            if k.strip().lower() == "sec-websocket-key":
                key = v.strip()
            elif k.strip().lower() == "sec-websocket-protocol":
                protos = v
        if not key:
            raise ConnectionError("no es WebSocket")
        acc = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.offered = WSENCRYPT in protos
        extra = f"Sec-WebSocket-Protocol: {WSENCRYPT}\r\n" if (self.offered and self.use_crypto) else ""
        self.w.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      "Connection: Upgrade\r\nSec-WebSocket-Accept: " + acc + "\r\n" + extra + "\r\n").encode())
        await self.w.drain()

    async def recv(self):
        data = b""
        while True:
            b0, b1 = await self.r.readexactly(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", await self.r.readexactly(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", await self.r.readexactly(8))[0]
            mask = await self.r.readexactly(4) if b1 & 0x80 else None
            payload = await self.r.readexactly(n)
            if mask:
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            if op == 0x8:
                code = struct.unpack(">H", payload[:2])[0] if len(payload) >= 2 else 0
                le = struct.unpack("<H", payload[:2])[0] if len(payload) >= 2 else 0
                raise ConnectionError(f"el juego cerró (código {code}/{le}) {payload[2:].decode(errors='ignore')}")
            if op == 0x9:
                self._frame(0xA, payload)
                continue
            if op in (0x1, 0x2, 0x0):
                data += payload
                if b0 & 0x80:
                    if self.dec:
                        data = self.dec.update(data)
                    return data.decode(errors="ignore")

    def _frame(self, op, payload):
        n = len(payload)
        if n < 126:
            hdr = struct.pack(">BB", 0x80 | op, n)
        elif n < 65536:
            hdr = struct.pack(">BBH", 0x80 | op, 126, n)
        else:
            hdr = struct.pack(">BBQ", 0x80 | op, 127, n)
        self.w.write(hdr + payload)

    async def send(self, text):
        if self.enc:
            self._frame(0x2, self.enc.update(text.encode()))
        else:
            self._frame(0x1, text.encode())
        await self.w.drain()

    async def enable_encryption(self, cmd_builder):
        """Manda /enableencryption y activa el cifrado con la llave del juego."""
        if ec is None or not self.use_crypto:
            return False
        priv = ec.generate_private_key(ec.SECP384R1())
        pub = priv.public_key().public_bytes(serialization.Encoding.DER,
                                             serialization.PublicFormat.SubjectPublicKeyInfo)
        salt = os.urandom(16)
        rid, msg = cmd_builder(f'enableencryption "{base64.b64encode(pub).decode()}" "{base64.b64encode(salt).decode()}"')
        await self.send(msg)
        while True:
            m = json.loads(await asyncio.wait_for(self.recv(), 10))
            if m.get("header", {}).get("requestId") == rid:
                break
        client_key = m.get("body", {}).get("publicKey")
        if not client_key:
            print("[i] el juego no pidió cifrado:", m.get("body"))
            return False
        cpub = serialization.load_der_public_key(base64.b64decode(client_key))
        secret = priv.exchange(ec.ECDH(), cpub)
        key = hashlib.sha256(salt + secret).digest()
        iv = key[:16]
        self.enc = Cipher(algorithms.AES(key), CFB8(iv)).encryptor()
        self.dec = Cipher(algorithms.AES(key), CFB8(iv)).decryptor()
        return True


def segments(prev, cur, full):
    """Tramos de mosaicos que cambiaron: [(inicio, datos), ...]."""
    n = len(cur) // 8
    changed = [full or prev is None or cur[i * 8:i * 8 + 8] != prev[i * 8:i * 8 + 8] for i in range(n)]
    out, i = [], 0
    while i < n:
        if not changed[i]:
            i += 1
            continue
        j = i
        while j < n and (changed[j] or (j + 1 < n and changed[j + 1])):   # une huecos de 1
            j += 1
        out.append((i, cur[i * 8:j * 8]))
        i = j
    return out


def pack(frame_no, segs, MAX_MSG=None, W=8):
    """Mete los tramos en mensajes de /scriptevent:  frame;inicio:datos;inicio:datos  (W letras por mosaico)"""
    MAX_MSG = MAX_MSG or globals()["MAX_MSG"]
    head = f"W{frame_no}" if W == 4 else f"{frame_no}"
    msgs, cur = [], head
    for start, data in segs:
        while data:
            room = MAX_MSG - len(cur) - len(f";{start}:")
            take = (room // W) * W
            if take <= 0:
                msgs.append(cur)
                cur = head
                continue
            cur += f";{start}:{data[:take]}"
            start += take // W
            data = data[take:]
    if cur != head:
        msgs.append(cur)
    return msgs


class GameLink:
    def __init__(self, player, port, max_tiles=576, use_crypto=False, dense=False):
        self.player, self.port, self.max_tiles = player, port, max_tiles
        self.dense = dense
        self.max_inflight = MAX_INFLIGHT
        self.use_crypto = use_crypto
        self.clients = 0

    def _cmd(self, line):
        rid = str(uuid.uuid4())
        return rid, json.dumps({
            "header": {"version": 1, "requestId": rid, "messagePurpose": "commandRequest",
                       "messageType": "commandRequest"},
            "body": {"version": CMD_VERSION, "commandLine": line, "origin": {"type": "player"}}})

    async def _handle(self, reader, writer):
        ws = WsConn(reader, writer, self.use_crypto)
        try:
            await ws.handshake()
        except Exception:
            writer.close()
            return
        self.clients += 1
        print(f"[+] Minecraft conectado por /connect (ofrece cifrado: {ws.offered})")
        inflight = {}
        # No mandar nada hasta que el juego hable o pasen unos segundos (da tiempo a tocar "Confío").
        print("    esperando 8 s antes de mandar comandos...")
        first = None
        try:
            first = await asyncio.wait_for(ws.recv(), 8)
            print("    el juego mandó:", first[:200])
        except asyncio.TimeoutError:
            pass
        except Exception as e:
            print("[!] se cerró mientras esperaba:", e)
            writer.close()
            self.clients -= 1
            return
        try:
            if await ws.enable_encryption(self._cmd):
                print("[+] cifrado activado")
        except Exception as e:
            print("[!] no se pudo activar el cifrado:", type(e).__name__, e)

        async def say(text):
            raw = json.dumps({"rawtext": [{"text": "§b[PC]§r " + text}]}, ensure_ascii=False)
            rid, m = self._cmd(f"tellraw @a {raw}")
            inflight[rid] = time.time()
            await ws.send(m)

        # --- Diagnóstico: un mensaje a la vez, para ver cuál no le gusta al juego ---
        def cmd_v(line, ver):
            rid = str(uuid.uuid4())
            return json.dumps({
                "header": {"version": 1, "requestId": rid, "messagePurpose": "commandRequest",
                           "messageType": "commandRequest"},
                "body": {"version": ver, "commandLine": line, "origin": {"type": "player"}}})

        async def step(name, payload):
            print(f"    paso {name}...")
            await ws.send(payload)
            t_end = time.time() + 2.5
            while True:
                left = t_end - time.time()
                if left <= 0:
                    return
                try:
                    raw = await asyncio.wait_for(ws.recv(), left)
                    print(f"      respuesta: {raw[:250]}")
                except asyncio.TimeoutError:
                    return

        steps = [
            ("A say v1", cmd_v("say YT prueba A", 1)),
            ("B say v42", cmd_v("say YT prueba B", CMD_VERSION)),
            ("C scriptevent", cmd_v("scriptevent pc:ping hola", CMD_VERSION)),
            ("D tellraw", self._cmd('tellraw @a {"rawtext":[{"text":"[PC] prueba D"}]}')[1]),
        ]
        for name, payload in steps:
            try:
                await step(name, payload)
            except Exception as e:
                print(f"[!] SE CERRÓ DESPUÉS DEL PASO {name}: {e}")
                writer.close()
                self.clients -= 1
                return
        print("    todos los pasos OK")
        await say("Puente conectado. Usa  /scriptevent pc:play <link>   o   /scriptevent pc:stop")
        streaming = [False]      # no se manda nada hasta que el jugador lo pida (prueba la conexión sola)

        cmd_tiles = {}           # requestId -> mosaicos de ese comando (para reenviarlos si falla)
        shared = {}

        def mark_lost(rid):
            t = cmd_tiles.pop(rid, None)
            if t is not None and "disp" in shared:
                shared["disp"][t] = 1e6          # fuerza a reenviarlos

        async def reader_task():
            while True:
                raw = await ws.recv()
                try:
                    msg = json.loads(raw)
                except Exception:
                    print("    (no JSON):", raw[:200])
                    continue
                h = msg.get("header", {})
                if h.get("messagePurpose") not in ("commandResponse", "event"):
                    print("    juego:", raw[:300])
                if h.get("messagePurpose") == "commandResponse":
                    inflight.pop(h.get("requestId"), None)
                    if pending_cmd.pop(h.get("requestId"), None) == "taglist":
                        await handle_tags(msg.get("body", {}).get("statusMessage", "") or "")
                        continue
                    st = msg.get("body", {}).get("statusCode", 0)
                    if st and st < 0:
                        mark_lost(h.get("requestId"))
                    else:
                        cmd_tiles.pop(h.get("requestId"), None)
                    if st and st < 0 and "etiqueta" not in str(msg.get("body", {}).get("statusMessage", "")).lower() \
                            and "tag" not in str(msg.get("body", {}).get("statusMessage", "")).lower():
                        print("[!] comando falló:", msg.get("body", {}).get("statusMessage"))
                elif h.get("eventName") == "PlayerMessage":
                    text = (msg.get("body", {}).get("message") or "").strip()
                    if text.startswith("!yt"):
                        arg = text[3:].strip()
                        if arg in ("stop", "parar"):
                            streaming[0] = False
                            self.player.stop()
                            await say("Detenido.")
                        elif arg in ("on", "ver"):
                            streaming[0] = True
                            await say("Mandando video a la pantalla.")
                        elif arg in ("off", "pausa"):
                            streaming[0] = False
                            await say("Pantalla en pausa (el video sigue en la PC).")
                        elif arg:
                            streaming[0] = True
                            self.player.play(arg)
                            await say("Cargando video...")

        async def sender_task():
            enc = self.player.enc
            n = enc.rows * enc.cols
            disp = np.zeros((n, 64, 3), np.float32)      # lo que el juego tiene en pantalla (empieza negro)
            shared["disp"] = disp
            last, rr, alast, asil = -1, 0, -1, True
            a_t = asil_t = 0.0
            while True:
                if self.player.enc is not enc:          # cambió la resolución
                    enc = self.player.enc
                    n = enc.rows * enc.cols
                    disp = np.zeros((n, 64, 3), np.float32)
                    shared["disp"] = disp
                    last, rr = -1, 0
                # audio primero (poco dato, 20 veces por segundo)
                ra = self.player.get_audio(alast) if len(inflight) < self.max_inflight - 5 else None
                if ra:
                    alast, adata = ra
                    rid, c = self._cmd("scriptevent pc:a " + adata)
                    inflight[rid] = time.time()
                    await ws.send(c)
                    asil = False
                    a_t = time.time()
                elif (self.player.paused or time.time() - a_t > 0.4) and time.time() - asil_t > 0.5 \
                        and len(inflight) < self.max_inflight - 5:
                    # sin audio nuevo (pausa, cambiando de video, detenido): silencio cada 0.5 s
                    # así los sonidos del juego se callan seguro y no queda el audio anterior de fondo
                    from audio import silence
                    rid, c = self._cmd("scriptevent pc:a " + silence())
                    inflight[rid] = time.time()
                    await ws.send(c)
                    asil, asil_t = True, time.time()
                now = time.time()
                for k, t in list(inflight.items()):
                    if now - t > 5:
                        inflight.pop(k, None)
                        mark_lost(k)
                ok = len(inflight) < self.max_inflight - 25 and not getattr(self.player, "no_video", False)   # deja lugar al audio
                r = self.player.get_img(last) if ok else None
                if r is None:
                    await asyncio.sleep(0.005)
                    continue
                last, img = r
                X = enc.tiles(img.astype(np.float32))
                err = np.abs(disp - X).mean((1, 2))
                cand = np.where(err > ERR_MIN)[0]
                cand = cand[np.argsort(-err[cand])][:getattr(self.player, 'max_tiles', self.max_tiles)]
                extra = (np.arange(REFRESH) + rr) % n
                rr = (rr + REFRESH) % n
                idx = np.unique(np.concatenate([cand, extra]))
                p, a, b = enc.encode_arrays(img)
                W = 4 if self.dense else 8
                strs = (enc.wide_strings if self.dense else enc.tile_strings)(p[idx], a[idx], b[idx])
                disp[idx] = enc.recon_tiles(p[idx], a[idx], b[idx])
                segs, i = [], 0
                while i < len(idx):                     # tramos de índices consecutivos
                    j = i
                    while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
                        j += 1
                    segs.append((int(idx[i]), "".join(strs[i:j + 1])))
                    i = j + 1
                for m in pack(last, segs, None, W):
                    rid, c = self._cmd("scriptevent pc:f " + m)
                    inflight[rid] = time.time()
                    tl = []
                    for seg in m.split(";")[1:]:  # noqa
                        st0, dat = seg.split(":", 1)
                        tl.extend(range(int(st0), int(st0) + len(dat) // W))
                    cmd_tiles[rid] = np.array(tl, int)
                    await ws.send(c)

        pending_cmd = {}

        async def poll_task():
            # El juego no deja suscribirse al chat por /connect, así que el addon deja el pedido
            # como etiqueta del jugador (pcq_<hex>) y aquí la leemos con /tag @a list.
            while True:
                await asyncio.sleep(0.12)                # rápido: el mouse y las teclas viajan por aquí
                rid, c = self._cmd("tag @a list")
                pending_cmd[rid] = "taglist"
                inflight[rid] = time.time()
                await ws.send(c)

        async def handle_tags(text):
            toks = re.findall(r"pcq_(?:res_\d|g_\d+_\d+_\d+|p_[a-z]+_\d+|m_\d+_\d+|q[lr]_\d+|k_[a-z0-9]+_\d+|t_[0-9a-f]+_\d+|stop|pause|resume|fwd|back|set_[a-z0-9_]+|[0-9a-f]+)", text)
            seen = set()
            for tok in toks:
                if tok in seen:
                    continue
                seen.add(tok)
                if re.match(r"pcq_(res_|g_|p_|m_|q[lr]_|k_|t_)", tok):
                    rid, c = self._cmd(f"tag @a remove {tok}")
                    inflight[rid] = time.time()
                    await ws.send(c)
                    if hasattr(self.player, "on_input"):
                        self.player.on_input(tok)
                    continue
                rid, c = self._cmd(f"tag @a remove {tok}")
                inflight[rid] = time.time()
                await ws.send(c)
                val = tok[4:]
                if val == "stop":
                    self.player.stop()
                    await say("Detenido.")
                    continue
                if val == "pause":
                    await say("En pausa." if self.player.pause() else "No hay video reproduciéndose.")
                    continue
                if val in ("fwd", "back"):
                    d = 10 if val == "fwd" else -10
                    await say(f"{'+' if d > 0 else ''}{d} s" if self.player.seek(d) else "No hay video.")
                    continue
                if val.startswith("set_"):
                    # ajustes de audio desde el menú del juego: set_r50_c66_t6_z50
                    import audio as am
                    for part in val[4:].split("_"):
                        try:
                            k, n = part[0], int(part[1:])
                        except Exception:
                            continue
                        if k == "r": am.NOISE_GAIN = n / 100
                        elif k == "c": am.RELEASE = n / 100
                        elif k == "t": am.PITCH_HOLD = n / 100
                        elif k == "z": am.TONAL_POW = n / 100
                        elif k == "v": am.VOICE_GAIN = n / 100
                        elif k == "g": am.BASS_GAIN = n / 100
                        elif k == "m": am.MODE = "notas" if n else "tonos"
                        elif k == "w": am.NOISE_VOICE = bool(n)
                        elif k == "n": am.NOTES_MAX = max(4, min(24, n))
                        elif k == "a": am.TREBLE_GAIN = n / 100
                        elif k == "y": am.CALIBRADO = bool(n)
                    print(f"[=] audio: graves {getattr(am,'BASS_GAIN',1)*100:.0f}  voz {getattr(am,'VOICE_GAIN',1)*100:.0f}  agudos {getattr(am,'TREBLE_GAIN',1)*100:.0f}  shhh {getattr(am,'NOISE_GAIN',1)*100:.0f}  modo {am.MODE} ({am.NOTES_MAX} notas)  calibrado {'sí' if am.CALIBRADO else 'no'}")
                    continue
                if val == "resume":
                    await say("Continúa." if self.player.resume() else "No está en pausa.")
                    continue
                try:
                    url = bytes.fromhex(val).decode()
                except Exception:
                    continue
                print("[>] pedido desde el juego:", url)
                self.player.play(url)
                await say("Cargando video...")

        self.handle_tags, self.pending_cmd = handle_tags, pending_cmd
        self.loop = asyncio.get_running_loop()

        async def send_test(n, maxmsg, frames, wide=False, inflight_max=None):
            lim = inflight_max or MAX_INFLIGHT
            enc = self.player.enc
            t_start = time.time()
            sent = 0
            for f in range(frames):
                p = np.random.randint(0, 1024, n)
                a = np.random.randint(0, 262144, n)
                b = np.random.randint(0, 262144, n)
                data = "".join(enc.wide_strings(p, a, b)) if wide else enc._digits(p, a, b)
                msgs = pack(900000 + f, [(0, data)], maxmsg, 4 if wide else 8)
                print(f"    prueba: frame {f + 1}/{frames}, {n} mosaicos, {len(msgs)} comandos de hasta {maxmsg} letras")
                for m in msgs:
                    while len(inflight) >= lim:
                        await asyncio.sleep(0.002)
                    rid, c = self._cmd("scriptevent pc:f " + m)
                    inflight[rid] = time.time()
                    await ws.send(c)
                    sent += 1
                await asyncio.sleep(0.1 if frames < 50 else 0)
            while inflight and time.time() - t_start < 60:
                await asyncio.sleep(0.01)
            dt = time.time() - t_start
            print(f"    prueba terminada: {sent} comandos en {dt:.1f} s = {sent / dt:.1f} comandos/s, "
                  f"{sent * maxmsg / dt / 1000:.1f} K letras/s")
        self.send_test = send_test
        tasks = [asyncio.create_task(reader_task()), asyncio.create_task(sender_task()),
                 asyncio.create_task(poll_task())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
            for t in done:
                e = t.exception()
                if e and not isinstance(e, (ConnectionError, asyncio.IncompleteReadError)):
                    traceback.print_exception(e)
                elif e:
                    print("[i]", type(e).__name__, e)
        finally:
            for t in tasks:
                t.cancel()
            writer.close()
            self.clients -= 1
            print("[-] Minecraft desconectado")

    async def _main(self, host):
        srv = await asyncio.start_server(self._handle, host, self.port)
        async with srv:
            await srv.serve_forever()

    def run(self, host="0.0.0.0"):
        asyncio.run(self._main(host))
