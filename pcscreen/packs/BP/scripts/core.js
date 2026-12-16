// Parte común: crear la pantalla y copiar los mosaicos a las entidades.
import { world, system, BlockPermutation } from "@minecraft/server";

// resolución: normal 32x18 (256x144) o retro 40x28 (320x224, igual que Genesis/SNES)
export const RES = [{ cols: 32, rows: 18, name: "normal (256x144)" }, { cols: 40, rows: 28, name: "retro (320x224)" }];
const N_MAX = 40 * 28;
export let COLS = 32, ROWS = 18, N = COLS * ROWS;
export function loadRes() {
  let k = 0;
  try { k = Number(world.getDynamicProperty("pc:res") ?? 0) === 1 ? 1 : 0; } catch { }
  COLS = RES[k].cols; ROWS = RES[k].rows; N = COLS * ROWS;
  return k;
}
// tamaños: [bloques por mosaico, distancia al jugador]  (pantalla = 32x18 mosaicos)
export const SIZES = [
  { name: "Pequeña (2x1 bloques, como un cuadro)", tile: 1 / 16, dist: 3, factor: 0.125 },
  { name: "Mediana (8x4.5 bloques)", tile: 0.25, dist: 6, factor: 0.5 },
  { name: "Grande (16x9 bloques)", tile: 0.5, dist: 10, factor: 1 },
  { name: "Gigante (32x18 bloques)", tile: 1, dist: 18, factor: 2 },
];
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(128).fill(0);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;

let tiles = new Array(N_MAX).fill(null);   // tiles[índice de mosaico del video] = entidad
const cache = new Int32Array(N_MAX * 3).fill(-1);
function resetCache() {
  cache.fill(-1);
  for (let i = 0; i < N; i++) if (!dirty[i]) { dirty[i] = 1; queue.push(i); }
}
export const stats = { frames: 0, sets: 0, t0: Date.now() };

export const prop = (k, d) => world.getDynamicProperty(k) ?? d;
const valid = (e) => !!e && (typeof e.isValid === "function" ? e.isValid() : e.isValid);
export const say = (msg) => world.sendMessage(`§b[PC]§r ${msg}`);
let onReset = () => { };
let onScreenMoved = () => { };
export function setOnScreenMoved(fn) { onScreenMoved = fn; }
export function setOnReset(fn) { onReset = fn; }

function* buildJob(player) {
  removeAll();
  loadRes();
  const dim = player.dimension;
  const yaw = player.getRotation().y;            // 0=sur(+Z) 90=oeste(-X) 180=norte 270=este
  const dirs = [[0, 1], [-1, 0], [0, -1], [1, 0]];
  const [dx, dz] = dirs[Math.round((((yaw % 360) + 360) % 360) / 90) % 4];
  const [rx, rz] = [-dz, dx];                     // derecha del jugador
  const sz = 1;   // tamaño fijo: mediana
  const SIZE = SIZES[sz].tile, D = SIZES[sz].dist;
  const p = player.location;
  const cx = Math.floor(p.x) + 0.5 + dx * D, cz = Math.floor(p.z) + 0.5 + dz * D;
  const by = Math.floor(p.y) + (sz === 0 ? 1.2 : 1);
  const W = COLS * SIZE;
  const rot = dx !== 0 ? 1 : 0;
  const inv = prop("pc:inv", false), mir = prop("pc:mir", 0);
  world.setDynamicProperty("pc:aloc", JSON.stringify({ d: dim.id, x: cx, y: by + ROWS * SIZE / 2, z: cz }));
  // geometría para el modo control (mouse con la mirada)
  world.setDynamicProperty("pc:geo", JSON.stringify({ cx, cz, by, W, Hh: ROWS * SIZE, dx, dz, rx, rz, inv: !!inv }));
  onScreenMoved();
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const off = (c + 0.5) * SIZE - W / 2;
      const loc = { x: cx + rx * off, y: by + (ROWS - 1 - r) * SIZE, z: cz + rz * off };
      const e = dim.spawnEntity("pc:tile", loc);
      e.setRotation({ x: 0, y: 0 });
      e.setProperty("pc:r", rot);
      e.setProperty("pc:m", mir);
      e.setProperty("pc:c", prop("pc:crt", 1));
      e.setProperty("pc:s", sz);
      const idx = r * COLS + (inv ? COLS - 1 - c : c);
      e.setDynamicProperty("pc:i", idx);
      tiles[idx] = e;
    }
    yield;
  }
  // Botones debajo de la pantalla, como en los mods de Java: ⏪ ⏯ ⏩ ■ ☰ (se golpean / tocan)
  for (let k = 0; k < 5; k++) {
    const bs = sz === 0 ? 0.3 : 0.75;
    const off = (k - 2) * bs;
    const e = dim.spawnEntity("pc:boton", { x: cx + rx * off, y: by - bs, z: cz + rz * off });
    e.setRotation({ x: 0, y: 0 });
    e.setProperty("pc:r", rot);
    e.setProperty("pc:k", k);
    e.setProperty("pc:s", sz === 0 ? 0 : 2);
  }
  {
    const xs = [cx - Math.abs(rx) * W / 2, cx + Math.abs(rx) * W / 2], zs = [cz - Math.abs(rz) * W / 2, cz + Math.abs(rz) * W / 2];
    const box = { d: dim.id, x0: Math.floor(xs[0]), x1: Math.floor(xs[1] - 0.001), y0: Math.floor(by), y1: Math.floor(by + ROWS * SIZE - 0.001),
                  z0: Math.floor(zs[0]), z1: Math.floor(zs[1] - 0.001) };
    world.setDynamicProperty("pc:luz", JSON.stringify(box));
    system.runJob(lightJob(dim, box, true));
  }
  resetCache();
  onReset();
  say(`Pantalla creada (${W}x${ROWS * SIZE} bloques).`);
}

// Bloques de luz invisibles donde está la pantalla: así brilla igual de día y de noche
function isLight(b) { return b && (b.typeId === "minecraft:light_block_15" || b.typeId === "minecraft:light_block"); }
function setLight(b) {
  try { b.setType("minecraft:light_block_15"); return; } catch { }
  try { b.setPermutation(BlockPermutation.resolve("minecraft:light_block", { block_light_level: 15 })); } catch { }
}
function* lightJob(dim, box, on) {
  let n = 0;
  for (let x = box.x0; x <= box.x1; x++)
    for (let y = box.y0; y <= box.y1; y++)
      for (let z = box.z0; z <= box.z1; z++) {
        try {
          const b = dim.getBlock({ x, y, z });
          if (!b) continue;
          if (on && b.typeId === "minecraft:air") setLight(b);
          else if (!on && isLight(b)) b.setType("minecraft:air");
        } catch { }
        if (++n % 200 === 0) yield;
      }
}
function removeLights() {
  try {
    const box = JSON.parse(world.getDynamicProperty("pc:luz") ?? "null");
    if (box) { system.runJob(lightJob(world.getDimension(box.d), box, false)); world.setDynamicProperty("pc:luz", undefined); }
  } catch { }
}

function removeAll() {
  removeLights();
  for (const dimId of ["overworld", "nether", "the_end"]) {
    try { for (const e of world.getDimension(dimId).getEntities({ type: "pc:tile" })) e.remove(); } catch { }
    try { for (const e of world.getDimension(dimId).getEntities({ type: "pc:boton" })) e.remove(); } catch { }
  }
  tiles = new Array(N_MAX).fill(null);
}

function rescan() {
  loadRes();
  let found = 0;
  for (const dimId of ["overworld", "nether", "the_end"]) {
    let list = [];
    try { list = world.getDimension(dimId).getEntities({ type: "pc:tile" }); } catch { }
    for (const e of list) {
      const i = e.getDynamicProperty("pc:i");
      if (typeof i === "number" && i >= 0 && i < N) { tiles[i] = e; found++; }
    }
  }
  if (found) { resetCache(); onReset(); }
  return found;
}

export function hasScreen() {
  for (let i = 0; i < N; i += 97) if (valid(tiles[i])) return true;
  return false;
}

// Los mosaicos que llegan se guardan como "objetivo" y se aplican poco a poco:
// como mucho BUDGET cambios de propiedad por tick, para no trabar el mundo (sobre todo en cel).
const BUDGET = 700;
const target = new Int32Array(N_MAX * 3).fill(0);
const dirty = new Uint8Array(N_MAX);
const queue = [];
let qhead = 0;

export function applyTiles(body, start, first, count) {
  for (let k = 0; k < count; k++) {
    const i = first + k;
    const o = start + k * 8;
    if (i >= N || o + 8 > body.length) break;
    const d = (j) => LUT[body.charCodeAt(o + j)];
    const c = i * 3;
    target[c] = (d(0) << 6) | d(1);
    target[c + 1] = (d(2) << 12) | (d(3) << 6) | d(4);
    target[c + 2] = (d(5) << 12) | (d(6) << 6) | d(7);
    if (!dirty[i]) { dirty[i] = 1; queue.push(i); }
  }
}

// Modo denso: 4 caracteres Unicode (12 bits c/u desde U+4E00) por mosaico
export function applyTilesWide(body, start, first, count) {
  for (let k = 0; k < count; k++) {
    const i = first + k;
    const o = start + k * 4;
    if (i >= N || o + 4 > body.length) break;
    const c0 = body.charCodeAt(o) - 0x4E00, c1 = body.charCodeAt(o + 1) - 0x4E00;
    const c2 = body.charCodeAt(o + 2) - 0x4E00, c3 = body.charCodeAt(o + 3) - 0x4E00;
    const c = i * 3;
    target[c] = c0 >> 2;
    target[c + 1] = ((c0 & 3) << 16) | (c1 << 4) | (c2 >> 8);
    target[c + 2] = ((c2 & 255) << 10) | (c3 >> 2);
    if (!dirty[i]) { dirty[i] = 1; queue.push(i); }
  }
}

system.runInterval(() => {
  let used = 0;
  while (qhead < queue.length && used < BUDGET) {
    const i = queue[qhead++];
    dirty[i] = 0;
    const e = tiles[i];
    if (!valid(e)) continue;
    const c = i * 3;
    try {
      for (let j = 0; j < 3; j++) {
        if (cache[c + j] !== target[c + j]) {
          e.setProperty(j === 0 ? "pc:p" : j === 1 ? "pc:a" : "pc:b", target[c + j]);
          cache[c + j] = target[c + j];
          used++; stats.sets++;
        }
      }
    } catch { cache[c] = cache[c + 1] = cache[c + 2] = -1; }
  }
  if (qhead >= queue.length) { queue.length = 0; qhead = 0; }
  else if (qhead > 4096) { queue.splice(0, qhead); qhead = 0; }
}, 1);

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
    case "pc:crear":
      if (!src || src.typeId !== "minecraft:player") { say("Ejecútalo como jugador."); return true; }
      system.runJob(buildJob(src));
      return true;
    case "pc:quitar":
      removeAll(); say("Pantalla borrada."); return true;
    case "pc:crt": {
      const v = prop("pc:crt", 1) ? 0 : 1;
      world.setDynamicProperty("pc:crt", v);
      for (const e of tiles) if (valid(e)) e.setProperty("pc:c", v);
      say(`Efecto CRT: ${v ? "encendido" : "apagado"}`); return true;
    }
    case "pc:espejo": {
      const m = prop("pc:mir", 0) ? 0 : 1;
      world.setDynamicProperty("pc:mir", m);
      for (const e of tiles) if (valid(e)) e.setProperty("pc:m", m);
      say(`Espejo por mosaico: ${m}`); return true;
    }
    case "pc:invertir": {
      world.setDynamicProperty("pc:inv", !prop("pc:inv", false));
      const old = tiles.slice();
      for (let i = 0; i < N; i++) {
        const r = Math.floor(i / COLS), c = i % COLS, j = r * COLS + (COLS - 1 - c);
        tiles[j] = old[i];
        if (valid(old[i])) old[i].setDynamicProperty("pc:i", j);
      }
      resetCache(); onReset();
      say("Columnas invertidas."); return true;
    }
  }
  return false;
}
