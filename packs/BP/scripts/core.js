// Parte común: crear la pantalla y copiar los mosaicos a las entidades.
import { world, system } from "@minecraft/server";

export const COLS = 32, ROWS = 18, N = COLS * ROWS;
const SIZE = 0.5;               // tamaño de cada mosaico en bloques
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(128).fill(0);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;

let tiles = new Array(N).fill(null);   // tiles[índice de mosaico del video] = entidad
const cache = new Int32Array(N * 3).fill(-1);
export const stats = { frames: 0, sets: 0, t0: Date.now() };

export const prop = (k, d) => world.getDynamicProperty(k) ?? d;
const valid = (e) => !!e && (typeof e.isValid === "function" ? e.isValid() : e.isValid);
export const say = (msg) => world.sendMessage(`§b[YT]§r ${msg}`);
let onReset = () => { };
export function setOnReset(fn) { onReset = fn; }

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
  onReset();
  say(`Pantalla creada (${W}x${ROWS * SIZE} bloques).`);
}

function removeAll() {
  for (const dimId of ["overworld", "nether", "the_end"]) {
    try { for (const e of world.getDimension(dimId).getEntities({ type: "yt:tile" })) e.remove(); } catch { }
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
  if (found) { cache.fill(-1); onReset(); }
  return found;
}

export function hasScreen() {
  for (let i = 0; i < N; i += 97) if (valid(tiles[i])) return true;
  return false;
}

// Copia "count" mosaicos desde body[start...] (8 caracteres c/u) empezando en el mosaico "first".
export function applyTiles(body, start, first, count) {
  for (let k = 0; k < count; k++) {
    const i = first + k;
    const o = start + k * 8;
    if (i >= N || o + 8 > body.length) break;
    const d = (j) => LUT[body.charCodeAt(o + j)];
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
}

export function statsText() {
  const s = (Date.now() - stats.t0) / 1000;
  const t = `${(stats.frames / s).toFixed(1)} fps | ${(stats.sets / s).toFixed(0)} cambios/s`;
  stats.frames = 0; stats.sets = 0; stats.t0 = Date.now();
  return t;
}

system.runInterval(() => { if (!hasScreen()) rescan(); }, 100);

// Comandos comunes. Devuelve true si lo manejó.
export function commonCommand(ev) {
  const src = ev.sourceEntity;
  switch (ev.id) {
    case "yt:crear":
      if (!src || src.typeId !== "minecraft:player") { say("Ejecútalo como jugador."); return true; }
      system.runJob(buildJob(src));
      return true;
    case "yt:quitar":
      removeAll(); say("Pantalla borrada."); return true;
    case "yt:espejo": {
      const m = prop("yt:mir", 0) ? 0 : 1;
      world.setDynamicProperty("yt:mir", m);
      for (const e of tiles) if (valid(e)) e.setProperty("yt:m", m);
      say(`Espejo por mosaico: ${m}`); return true;
    }
    case "yt:invertir": {
      world.setDynamicProperty("yt:inv", !prop("yt:inv", false));
      const old = tiles.slice();
      for (let i = 0; i < N; i++) {
        const r = Math.floor(i / COLS), c = i % COLS, j = r * COLS + (COLS - 1 - c);
        tiles[j] = old[i];
        if (valid(old[i])) old[i].setDynamicProperty("yt:i", j);
      }
      cache.fill(-1); onReset();
      say("Columnas invertidas."); return true;
    }
  }
  return false;
}
