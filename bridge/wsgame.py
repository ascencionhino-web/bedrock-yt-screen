"""Modo mundo local / Realm: el juego se conecta con  /connect 127.0.0.1:3000
y el puente le manda cada frame como comandos  /scriptevent yt:f ...

WebSocket mínimo con la librería estándar (sin dependencias).
Requisitos en el juego: trucos activados, Ajustes > General > WebSockets activado
y "Require Encrypted WebSockets" desactivado.
"""
import asyncio
import base64
import hashlib
import json
import struct
import time
import uuid

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MSG = 2000          # /scriptevent admite 2048 caracteres
MAX_INFLIGHT = 80       # el juego admite 100 comandos esperando respuesta
KEYFRAME_EVERY = 45     # cada tantos frames se manda la imagen completa (resincroniza)
CMD_VERSION = 42        # versión de sintaxis de comandos actual


class WsConn:
    def __init__(self, reader, writer):
        self.r, self.w = reader, writer

    async def handshake(self):
        req = await self.r.readuntil(b"\r\n\r\n")
        key = None
        for line in req.decode(errors="ignore").split("\r\n"):
            if line.lower().startswith("sec-websocket-key:"):
                key = line.split(":", 1)[1].strip()
        if not key:
            raise ConnectionError("no es WebSocket")
        acc = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.w.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      "Connection: Upgrade\r\nSec-WebSocket-Accept: " + acc + "\r\n\r\n").encode())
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
                raise ConnectionError("cerrado")
            if op == 0x9:
                self._frame(0xA, payload)
                continue
            if op in (0x1, 0x2, 0x0):
                data += payload
                if b0 & 0x80:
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
        self._frame(0x1, text.encode())
        await self.w.drain()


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


def pack(frame_no, segs):
    """Mete los tramos en mensajes de /scriptevent:  frame;inicio:datos;inicio:datos"""
    msgs, cur = [], f"{frame_no}"
    for start, data in segs:
        while data:
            room = MAX_MSG - len(cur) - len(f";{start}:")
            take = (room // 8) * 8
            if take <= 0:
                msgs.append(cur)
                cur = f"{frame_no}"
                continue
            cur += f";{start}:{data[:take]}"
            start += take // 8
            data = data[take:]
    if cur != f"{frame_no}":
        msgs.append(cur)
    return msgs


class GameLink:
    def __init__(self, player, port):
        self.player, self.port = player, port
        self.clients = 0

    def _cmd(self, line):
        rid = str(uuid.uuid4())
        return rid, json.dumps({
            "header": {"version": 1, "requestId": rid, "messagePurpose": "commandRequest",
                       "messageType": "commandRequest"},
            "body": {"version": CMD_VERSION, "commandLine": line, "origin": {"type": "player"}}})

    async def _handle(self, reader, writer):
        ws = WsConn(reader, writer)
        try:
            await ws.handshake()
        except Exception:
            writer.close()
            return
        self.clients += 1
        print("[+] Minecraft conectado por /connect")
        inflight = {}

        async def say(text):
            raw = json.dumps({"rawtext": [{"text": "§b[YT]§r " + text}]}, ensure_ascii=False)
            rid, m = self._cmd(f"tellraw @a {raw}")
            inflight[rid] = time.time()
            await ws.send(m)

        await ws.send(json.dumps({
            "header": {"version": 1, "requestId": str(uuid.uuid4()), "messagePurpose": "subscribe",
                       "messageType": "commandRequest"},
            "body": {"eventName": "PlayerMessage"}}))
        await say("Puente conectado. Escribe en el chat:  !yt <link>   o   !yt stop")

        async def reader_task():
            while True:
                msg = json.loads(await ws.recv())
                h = msg.get("header", {})
                if h.get("messagePurpose") == "commandResponse":
                    inflight.pop(h.get("requestId"), None)
                    st = msg.get("body", {}).get("statusCode", 0)
                    if st and st < 0:
                        print("[!] comando falló:", msg.get("body", {}).get("statusMessage"))
                elif h.get("eventName") == "PlayerMessage":
                    text = (msg.get("body", {}).get("message") or "").strip()
                    if text.startswith("!yt"):
                        arg = text[3:].strip()
                        if arg in ("stop", "parar"):
                            self.player.stop()
                            await say("Detenido.")
                        elif arg:
                            self.player.play(arg)
                            await say("Cargando video...")

        async def sender_task():
            last, prev, sent = -1, None, 0
            while True:
                now = time.time()
                for k, t in list(inflight.items()):
                    if now - t > 5:
                        inflight.pop(k, None)
                r = self.player.get(last)
                if r is None or len(inflight) > MAX_INFLIGHT - 5:
                    await asyncio.sleep(0.005)
                    continue
                last, cur = r
                full = sent % KEYFRAME_EVERY == 0
                msgs = pack(last, segments(prev, cur, full))
                if len(inflight) + len(msgs) > MAX_INFLIGHT:
                    continue                      # saltar este frame; prev sigue siendo lo que tiene el juego
                for m in msgs:
                    rid, c = self._cmd("scriptevent yt:f " + m)
                    inflight[rid] = time.time()
                    await ws.send(c)
                prev, sent = cur, sent + 1

        tasks = [asyncio.create_task(reader_task()), asyncio.create_task(sender_task())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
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
