// Audio en vivo por síntesis: 28 bandas de 90 a 6000 Hz (22 tonos + 6 ruidos), cada una con un tono puro (yt.sN) y un ruido (yt.nN) en loop.
// El puente manda 20 veces por segundo: volumen del tono, tono exacto y volumen del ruido por banda.
// Necesita Minecraft 26.60+ (SoundInstance.setVolume / setPitch, loopCount, isBroadcast).
import { world, system } from "@minecraft/server";
import { prop, say } from "./core.js";

const NB = 28, DB = 48, P_LO = 0.8, P_HI = 1.25;
const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const LUT = new Int16Array(128);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;
const VOL = new Float32Array(64), PIT = new Float32Array(64);
for (let q = 0; q < 64; q++) {
  VOL[q] = q === 0 ? 0 : Math.pow(10, (q / 63 * DB - DB) / 20);
  PIT[q] = P_LO * Math.pow(P_HI / P_LO, q / 63);
}

// 22 tonos (graves y voz) + 6 ruidos (agudos): Minecraft suena ~32 sonidos a la vez
const KIND = Array.from({ length: NB }, (_, i) => (i < 22 ? "s" : "n"));
let inst = [];            // [tono0, ruido0, tono1, ruido1, ...]
let last = new Int16Array(NB * 3).fill(-1);
let disabled = false, lastMsg = 0, warned = false;

function stopAll() {
  for (const s of inst) { try { s.setVolume(0); } catch { } try { s.stop?.(); } catch { } }
  inst = [];
  last.fill(-1);
}

function start() {
  const loc = JSON.parse(prop("yt:aloc", "null") ?? "null");
  if (!loc) return false;
  const dim = world.getDimension(loc.d);
  const pos = { x: loc.x, y: loc.y, z: loc.z };
  try {
    for (let i = 0; i < NB; i++) {
      for (const k of [KIND[i]]) {
        const s = dim.playSound(`yt.${k}${i}`, pos, { volume: 0.0001, pitch: 1, loopCount: -1, isBroadcast: true });
        if (!s || typeof s.setVolume !== "function") throw new Error("sin SoundInstance");
        inst.push(s);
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
  if (!inst.length && !start()) return;
  lastMsg = Date.now();
  if (m.length < NB * 3) return;
  for (let b = 0; b < NB; b++) {
    const o = b * 3;
    const qs = LUT[m.charCodeAt(o)], qp = LUT[m.charCodeAt(o + 1)], qn = LUT[m.charCodeAt(o + 2)];
    const ins = inst[b];
    if (!ins) continue;
    try {
      if (KIND[b] === "s") {
        if (qs !== last[o]) { ins.setVolume(VOL[qs]); last[o] = qs; }
        if (qp !== last[o + 1] && qs > 0) { ins.setPitch(PIT[qp]); last[o + 1] = qp; }
      } else if (qn !== last[o + 2]) { ins.setVolume(VOL[qn]); last[o + 2] = qn; }
    } catch { }
  }
}

export function resetAudio() { stopAll(); disabled = false; }

// si deja de llegar audio (se cortó el puente), silencio
system.runInterval(() => {
  if (inst.length && Date.now() - lastMsg > 1500) stopAll();
}, 20);
