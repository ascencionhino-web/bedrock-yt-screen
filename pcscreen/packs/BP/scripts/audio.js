// Audio en vivo por síntesis (como la 0.3.0): 15 bandas de 70 a ~1400 Hz, cada una con un tono puro (pc.sN) y un ruido (pc.nN) en loop.
// El puente manda 20 veces por segundo: volumen del tono, tono exacto y volumen del ruido por banda.
// Necesita Minecraft 26.60+ (SoundInstance.setVolume / setPitch, loopCount, isBroadcast).
import { world, system } from "@minecraft/server";
import { prop, say } from "./core.js";

const NB = 24, DB = 48, P_LO = 0.8, P_HI = 1.25;
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(128);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;
const VOL = new Float32Array(64), PIT = new Float32Array(64);
for (let q = 0; q < 64; q++) {
  VOL[q] = q === 0 ? 0 : Math.pow(10, (q / 63 * DB - DB) / 20);
  PIT[q] = P_LO * Math.pow(P_HI / P_LO, q / 63);
}

// bandas en uso: 15 = versión 2 (sin robot), 24 = versión 1 (más claro); se cambia en Ajustes de audio
let NUSE = 15, loadedBands = false;
function loadBands() {
  if (loadedBands) return;
  NUSE = 15; loadedBands = true;        // fijo: versión 2 (26 sonidos)
}
export function getBands() { loadBands(); return NUSE; }
export function setBands(n) {
  loadedBands = true;
  NUSE = Math.min(24, Math.max(15, Math.round(n)));
  world.setDynamicProperty("pc:bandas", NUSE);
  stopAll();             // se vuelven a crear con el nuevo número al llegar el siguiente audio
}
let inst = [];            // [tono0, ruido0, tono1, ruido1, ...]
let instA = [];           // 6 "shhh" de agudos (modo calibrado)
let agudosOn = false;
let last = new Int16Array(NB * 3).fill(-1);
let disabled = false, lastMsg = 0, warned = false;

function stopAll() {
  for (const s of inst.concat(instA)) { try { s?.setVolume(0); } catch { } try { s?.stop?.(); } catch { } }
  inst = [];
  instA = [];
  last.fill(-1);
}

// ---- modo notas (prueba): 91 notas fijas pc.mN + 6 ruidos de agudos pc.hN; mensaje de 97 caracteres ----
const NN = 103;                        // 91 notas + 12 ruidos
let instN = new Array(NN).fill(null);
let lastN = new Int16Array(NN).fill(-1);
function noteSound(i) { return i < 91 ? `pc.m${i}` : `pc.h${i - 91}`; }
function handleNotes(m) {
  if (inst.length) stopAll();           // al cambiar de modo se borran los del otro modo (si solo se callaban, seguían ocupando lugares)
  const loc = JSON.parse(prop("pc:aloc", "null") ?? "null");
  if (!loc) return;
  let dim = null;
  for (let i = 0; i < NN; i++) {
    const q = LUT[m.charCodeAt(i)];
    if (q === lastN[i]) continue;
    let s = instN[i];
    if (!s) {
      if (q === 0) { lastN[i] = 0; continue; }
      try {
        dim = dim ?? world.getDimension(loc.d);
        s = instN[i] = dim.playSound(noteSound(i), { x: loc.x, y: loc.y, z: loc.z },
          { volume: VOL[q], pitch: 1, loopCount: -1, isBroadcast: true });
        lastN[i] = q;
        continue;
      } catch { continue; }
    }
    try { s.setVolume(VOL[q]); lastN[i] = q; } catch { }
  }
}
function stopNotes() {
  for (const s of instN) { try { s?.setVolume(0); } catch { } try { s?.stop?.(); } catch { } }
  instN = new Array(NN).fill(null);
  lastN.fill(-1);
}

let muted = false;
const lastA = new Int16Array(6).fill(-1);
function muteAll() {
  try { vinylInst?.setVolume(0); } catch { }
  vinylVol = -1;
  for (const s of inst.concat(instA)) { try { s?.setVolume(0); } catch { } }
  for (const s of instN) { try { s?.setVolume(0); } catch { } }
  last.fill(-1);
  lastA.fill(-1);
  lastN.fill(-1);
  muted = true;
}

function start() {
  loadBands();
  const loc = JSON.parse(prop("pc:aloc", "null") ?? "null");
  if (!loc) return false;
  const dim = world.getDimension(loc.d);
  const pos = { x: loc.x, y: loc.y, z: loc.z };
  try {
    for (let i = 0; i < NUSE; i++) {
      for (const k of ["s", "n"]) {
        // graves solo como tono: 4 (normal) u 8 (calibrado, deja lugar a los 6 agudos)
        if (k === "n" && i < (agudosOn ? 8 : 4)) { inst.push(undefined); continue; }
        const s = dim.playSound(`pc.${k}${i}`, pos, { volume: 0.0001, pitch: 1, loopCount: -1, isBroadcast: true });
        if (!s || typeof s.setVolume !== "function") throw new Error("sin SoundInstance");
        inst.push(s);
      }
    }
    if (agudosOn) {
      for (let j = 0; j < 6; j++) {
        instA.push(dim.playSound(`pc.a${j}`, pos, { volume: 0.0001, pitch: 1, loopCount: -1, isBroadcast: true }));
      }
    }
    return true;
  } catch (e) {
    stopAll();
    disabled = true;
    if (!warned) { warned = true; say("§eAudio en el juego no disponible (necesita Minecraft 26.60 o más nuevo)."); }
    return false;
  }
}

// efecto vinilo (0 = apagado, 1-100 = volumen)
let vinylInst = null, vinylVol = -1;
function vinylLevel() { try { return Number(world.getDynamicProperty("pc:vinyl") ?? 0); } catch { return 0; } }
export function setVinyl(n) { try { world.setDynamicProperty("pc:vinyl", n); } catch { } vinylVol = -1; if (!n) stopVinyl(); }
function stopVinyl() { try { vinylInst?.setVolume(0); vinylInst?.stop?.(); } catch { } vinylInst = null; vinylVol = -1; }
function vinylTick() {
  const lv = vinylLevel();
  if (!lv) { if (vinylInst) stopVinyl(); return; }
  if (!vinylInst) {
    const loc = JSON.parse(prop("pc:aloc", "null") ?? "null");
    if (!loc) return;
    try {
      vinylInst = world.getDimension(loc.d).playSound("pc.vinilo", { x: loc.x, y: loc.y, z: loc.z },
        { volume: 0.0001, pitch: 1, loopCount: -1, isBroadcast: true });
    } catch { vinylInst = null; return; }
  }
  if (vinylVol !== lv) { try { vinylInst.setVolume(lv / 100); vinylVol = lv; } catch { } }
}

export function handleAudio(m) {
  if (disabled) return;
  vinylTick();
  if (m.length === NN) {                 // modo notas
    lastMsg = Date.now();
    muted = false;
    handleNotes(m);
    return;
  }
  if (instN.some(Boolean)) stopNotes();
  const ag = m.length >= NUSE * 3 + 6 && m.length !== NN && m.length >= 78;
  if (inst.length && ag !== agudosOn) stopAll();   // cambió calibrado/normal: se rehacen
  agudosOn = ag;
  if (!inst.length && !start()) return;
  if (m.length < NUSE * 3) return;
  lastMsg = Date.now();
  muted = false;
  for (let b = 0; b < NUSE; b++) {
    const o = b * 3;
    const qs = LUT[m.charCodeAt(o)], qp = LUT[m.charCodeAt(o + 1)], qn = LUT[m.charCodeAt(o + 2)];
    const sIns = inst[2 * b], nIns = inst[2 * b + 1];
    try {
      if (qs !== last[o]) { sIns.setVolume(VOL[qs]); last[o] = qs; }
      if (qp !== last[o + 1] && qs > 0) { sIns.setPitch(PIT[qp]); last[o + 1] = qp; }
      if (nIns && qn !== last[o + 2]) { nIns.setVolume(VOL[qn]); last[o + 2] = qn; }
    } catch { }
  }
  if (agudosOn) {
    for (let j = 0; j < 6; j++) {
      const q = LUT[m.charCodeAt(72 + j)];
      if (q !== lastA[j]) { try { instA[j]?.setVolume(VOL[q]); lastA[j] = q; } catch { } }
    }
  }
}

export function resetAudio() { stopAll(); stopNotes(); stopVinyl(); disabled = false; }

// si deja de llegar audio (se cortó el puente), silencio
system.runInterval(() => {
  // solo se callan: se reusan los mismos sonidos al volver el audio (si se borraban y se creaban
  // otros, los viejos podían quedarse ocupando lugares y tras varios minutos ya no sonaba nada)
  if ((inst.length || instN.some(Boolean)) && !muted && Date.now() - lastMsg > 1500) muteAll();
}, 20);

// el sonido en bucle solo le llega a quien ya estaba en el mundo cuando empezó:
// cuando alguien entra (o cambia de dimensión) se reinicia, así también lo escucha
function restartForNewPlayer() {
  system.runTimeout(() => { try { stopAll(); stopNotes(); stopVinyl(); } catch { } }, 60);
}
world.afterEvents.playerSpawn.subscribe((e) => { if (e.initialSpawn) restartForNewPlayer(); });
world.afterEvents.playerDimensionChange.subscribe(() => restartForNewPlayer());
