// Pantalla de YouTube en vivo para Bedrock (BDS).
// El puente (yt-puente.exe) decodifica el video y manda, por cada mosaico de 8x8,
// un patrón del atlas + 2 colores. Aquí solo se copian esos números a las entidades.
//
// Comandos (con permisos de operador):
//   /scriptevent yt:crear            crea la pantalla 10 bloques frente a ti (16x9 bloques)
//   /scriptevent yt:play <link>      reproduce un link de YouTube (o un archivo de la PC del puente)
//   /scriptevent yt:stop             detiene
//   /scriptevent yt:quitar           borra la pantalla
//   /scriptevent yt:espejo           voltea cada mosaico (si la imagen sale "rota" por cuadritos)
//   /scriptevent yt:invertir         invierte el orden de columnas (si sale al revés completa)
//   /scriptevent yt:puente <url>     cambia la dirección del puente (por defecto http://127.0.0.1:8787)
//   /scriptevent yt:info             estado
import { world, system } from "@minecraft/server";
import { http, HttpRequest, HttpRequestMethod } from "@minecraft/server-net";

const COLS = 32, ROWS = 18, N = COLS * ROWS;
const SIZE = 0.5;               // tamaño de cada mosaico en bloques
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(128).fill(0);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;

let tiles = new Array(N).fill(null);   // tiles[índice de mosaico del video] = entidad
let cache = new Int32Array(N * 3).fill(-1);
let lastFrame = -1;
let inflight = false;
let stats = { frames: 0, sets: 0, t0: Date.now() };

const prop = (k, d) => world.getDynamicProperty(k) ?? d;
const bridgeUrl = () => prop("yt:bridge", "http://127.0.0.1:8787");
const valid = (e) => !!e && (typeof e.isValid === "function" ? e.isValid() : e.isValid);
const say = (msg) => world.sendMessage(`§b[YT]§r ${msg}`);

// ---------- crear / encontrar la pantalla ----------
function* buildJob(player) {
  removeAll();
  const dim = player.dimension;
  const yaw = player.getRotation().y;            // 0=sur(+Z) 90=oeste(-X) 180=norte 270=este
  const dirs = [[0, 1], [-1, 0], [0, -1], [1, 0]];
  const [dx, dz] = dirs[Math.round((((yaw % 360) + 360) % 360) / 90) % 4];
  const [rx, rz] = [-dz, dx];                     // derecha del jugador
  const p = player.location;
  const cx = Math.floor(p.x) + 0.5 + dx * 10, cz = Math.floor(p.z) + 0.5 + dz * 10;
  const by = Math.floor(p.y) + 1;
  const W = COLS * SIZE;
  const rot = dx !== 0 ? 1 : 0;
  const inv = prop("yt:inv", false), mir = prop("yt:mir", 0);
  world.setDynamicProperty("yt:dim", dim.id);
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const off = (c + 0.5) * SIZE - W / 2;
      const loc = { x: cx + rx * off, y: by + (ROWS - 1 - r) * SIZE, z: cz + rz * off };
      const e = dim.spawnEntity("yt:tile", loc);
      e.setRotation({ x: 0, y: 0 });
      e.setProperty("yt:r", rot);
      e.setProperty("yt:m", mir);
      const idx = r * COLS + (inv ? COLS - 1 - c : c);
      e.setDynamicProperty("yt:i", idx);
      tiles[idx] = e;
    }
    yield;
  }
  cache.fill(-1);
  lastFrame = -1;
  say(`Pantalla creada (${COLS}x${ROWS} mosaicos, ${W}x${ROWS * SIZE} bloques).`);
}

function removeAll() {
  for (const dimId of ["overworld", "nether", "the_end"]) {
    try {
      for (const e of world.getDimension(dimId).getEntities({ type: "yt:tile" })) e.remove();
    } catch { }
  }
  tiles = new Array(N).fill(null);
}

function rescan() {
  let found = 0;
  for (const dimId of ["overworld", "nether", "the_end"]) {
    let list = [];
    try { list = world.getDimension(dimId).getEntities({ type: "yt:tile" }); } catch { }
    for (const e of list) {
      const i = e.getDynamicProperty("yt:i");
      if (typeof i === "number" && i >= 0 && i < N) { tiles[i] = e; found++; }
    }
  }
  if (found) cache.fill(-1);
  return found;
}

function hasScreen() {
  for (let i = 0; i < N; i += 97) if (valid(tiles[i])) return true;
  return false;
}

// ---------- reproducción ----------
function applyFrame(body, start) {
  for (let i = 0; i < N; i++) {
    const o = start + i * 8;
    if (o + 8 > body.length) break;
    const d = (k) => LUT[body.charCodeAt(o + k)];
    const p = (d(0) << 6) | d(1);
    const a = (d(2) << 12) | (d(3) << 6) | d(4);
    const b = (d(5) << 12) | (d(6) << 6) | d(7);
    const e = tiles[i];
    if (!valid(e)) continue;
    const c = i * 3;
    try {
      if (cache[c] !== p) { e.setProperty("yt:p", p); cache[c] = p; stats.sets++; }
      if (cache[c + 1] !== a) { e.setProperty("yt:a", a); cache[c + 1] = a; stats.sets++; }
      if (cache[c + 2] !== b) { e.setProperty("yt:b", b); cache[c + 2] = b; stats.sets++; }
    } catch { }
  }
  stats.frames++;
}

system.runInterval(() => {
  if (inflight || !hasScreen()) return;
  inflight = true;
  http.get(`${bridgeUrl()}/frame?last=${lastFrame}`)
    .then((res) => {
      if (res.status !== 200 || res.body === "0") return;
      const nl = res.body.indexOf("\n");
      if (nl < 0) return;
      lastFrame = parseInt(res.body.slice(0, nl));
      applyFrame(res.body, nl + 1);
    })
    .catch(() => { })
    .finally(() => { inflight = false; });
}, 1);

// si el servidor reinició, volver a encontrar la pantalla
system.runInterval(() => { if (!hasScreen()) rescan(); }, 100);

function bridgeCall(path, body) {
  const req = new HttpRequest(`${bridgeUrl()}${path}`);
  req.method = body !== undefined ? HttpRequestMethod.Post : HttpRequestMethod.Get;
  if (body !== undefined) req.body = body;
  req.timeout = 10;
  return http.request(req);
}

// ---------- comandos ----------
system.afterEvents.scriptEventReceive.subscribe((ev) => {
  const msg = (ev.message ?? "").trim();
  const src = ev.sourceEntity;
  switch (ev.id) {
    case "yt:crear":
      if (!src || src.typeId !== "minecraft:player") { say("Ejecútalo como jugador."); return; }
      system.runJob(buildJob(src));
      break;
    case "yt:quitar":
      removeAll(); say("Pantalla borrada."); break;
    case "yt:play":
      if (!msg) { say("Uso: /scriptevent yt:play <link>"); return; }
      lastFrame = -1;
      bridgeCall("/play", msg).then(() => say("Cargando video...")).catch(() => say("§cNo hay conexión con yt-puente."));
      break;
    case "yt:stop":
      bridgeCall("/stop").catch(() => { }); say("Detenido."); break;
    case "yt:espejo": {
      const m = prop("yt:mir", 0) ? 0 : 1;
      world.setDynamicProperty("yt:mir", m);
      for (const e of tiles) if (valid(e)) e.setProperty("yt:m", m);
      say(`Espejo por mosaico: ${m}`); break;
    }
    case "yt:invertir": {
      world.setDynamicProperty("yt:inv", !prop("yt:inv", false));
      const old = tiles.slice();
      for (let i = 0; i < N; i++) {
        const r = Math.floor(i / COLS), c = i % COLS, j = r * COLS + (COLS - 1 - c);
        tiles[j] = old[i];
        if (valid(old[i])) old[i].setDynamicProperty("yt:i", j);
      }
      cache.fill(-1); lastFrame = -1;
      say("Columnas invertidas."); break;
    }
    case "yt:puente":
      if (msg) world.setDynamicProperty("yt:bridge", msg);
      say(`Puente: ${bridgeUrl()}`); break;
    case "yt:info": {
      const s = (Date.now() - stats.t0) / 1000;
      bridgeCall("/status")
        .then((r) => say(`Puente: ${r.body} | ${(stats.frames / s).toFixed(1)} fps | ${(stats.sets / s).toFixed(0)} cambios/s`))
        .catch(() => say("§cNo hay conexión con yt-puente."))
        .finally(() => { stats = { frames: 0, sets: 0, t0: Date.now() }; });
      break;
    }
  }
});
