// Audio en vivo por síntesis: 16 bandas, cada una con un tono puro (yt.sN) y un ruido (yt.nN) en loop.
// El puente manda 20 veces por segundo: volumen del tono, tono exacto y volumen del ruido por banda.
// Necesita Minecraft 26.60+ (SoundInstance.setVolume / setPitch, loopCount, isBroadcast).
import { world, system } from "@minecraft/server";
import { prop, say } from "./core.js";

const NB = 16, DB = 48, P_LO = 0.8, P_HI = 1.25;
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(128);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;
const VOL = new Float32Array(64), PIT = new Float32Array(64);
for (let q = 0; q < 64; q++) {
  VOL[q] = q === 0 ? 0 : Math.pow(10, (q / 63 * DB - DB) / 20);
  PIT[q] = P_LO * Math.pow(P_HI / P_LO, q / 63);
}

// tipo por banda (igual que el puente): graves solo tono, agudos solo ruido (Minecraft suena ~32 sonidos a la vez)
const KIND = ["s", "s", "s", "s", "sn", "sn", "sn", "sn", "sn", "sn", "sn", "sn", "n", "n", "n", "n"];
// se crean primero las bandas de la voz, por si el juego corta los últimos
const ORDER = [7, 8, 9, 6, 10, 5, 11, 4, 12, 13, 3, 2, 14, 1, 15, 0];
let inst = [];            // inst[2*b] = tono, inst[2*b+1] = ruido (o undefined)
let count = 0;
let last = new Int16Array(NB * 3).fill(-1);
let disabled = false, lastMsg = 0, warned = false;

function stopAll() {
  for (const s of inst) { try { s?.stop?.(); } catch { } }
  inst = [];
  count = 0;
  last.fill(-1);
}

function start() {
  const loc = JSON.parse(prop("yt:aloc", "null") ?? "null");
  if (!loc) return false;
  const dim = world.getDimension(loc.d);
  const pos = { x: loc.x, y: loc.y, z: loc.z };
  try {
    inst = new Array(NB * 2);
    for (const i of ORDER) {
      for (const k of KIND[i]) {
        const s = dim.playSound(`yt.${k}${i}`, pos, { volume: 0.0001, pitch: 1, loopCount: -1, isBroadcast: true });
        if (!s || typeof s.setVolume !== "function") throw new Error("sin SoundInstance");
        inst[2 * i + (k === "n" ? 1 : 0)] = s;
        count++;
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

export function handleAudio(m) {
  if (disabled) return;
  if (!count && !start()) return;
  lastMsg = Date.now();
  for (let b = 0; b < NB; b++) {
    const o = b * 3;
    const qs = LUT[m.charCodeAt(o)], qp = LUT[m.charCodeAt(o + 1)], qn = LUT[m.charCodeAt(o + 2)];
    const sIns = inst[2 * b], nIns = inst[2 * b + 1];
    try {
      if (sIns && qs !== last[o]) { sIns.setVolume(VOL[qs]); last[o] = qs; }
      if (sIns && qp !== last[o + 1] && qs > 0) { sIns.setPitch(PIT[qp]); last[o + 1] = qp; }
      if (nIns && qn !== last[o + 2]) { nIns.setVolume(VOL[qn]); last[o + 2] = qn; }
    } catch { }
  }
}

export function resetAudio() { stopAll(); disabled = false; }

// si deja de llegar audio (se cortó el puente), silencio
system.runInterval(() => {
  if (count && Date.now() - lastMsg > 1500) stopAll();
}, 20);
