// Modo control: manejar la PC desde Minecraft.
//  - Mouse: hacia donde miras en la pantalla es donde va el mouse de la PC.
//  - Clic izquierdo: usar (tocar) con el Control en la mano.  Clic derecho: agachado + usar.
//  - Teclado y teclas rápidas: desde el menú ☰ de la pantalla.
// Todo viaja al exe como etiquetas del jugador (pcq_...), que el exe lee varias veces por segundo.
import * as mc from "@minecraft/server";
const { world, system } = mc;

const active = new Set();          // ids de jugadores en modo control (mouse)
const game = new Set();            // ids de jugadores en modo juego (control de Xbox virtual)
const lastPad = new Map();
const anchor = new Map();          // dónde se queda parado en modo juego
let seq = 0;
const last = new Map();            // id -> "u_v"

function geo() {
  try { return JSON.parse(String(world.getDynamicProperty("pc:geo") ?? "null")); } catch { return null; }
}
function setTag(p, prefix, tag) {
  for (const t of p.getTags()) if (t.startsWith(prefix)) p.removeTag(t);
  p.addTag(tag);
}
export function sendKey(p, name) { p.addTag(`pcq_k_${name}_${(seq++ % 1000)}`); }
export function sendText(p, text) {
  let hex = "";
  for (const ch of String(text).slice(0, 80)) {
    const b = unescape(encodeURIComponent(ch));     // UTF-8
    for (let i = 0; i < b.length; i++) hex += b.charCodeAt(i).toString(16).padStart(2, "0");
  }
  if (hex) p.addTag(`pcq_t_${hex}_${(seq++ % 1000)}`);
}
// pone al jugador enfrente de la pantalla, centrado y a la distancia justa para verla completa
export function placeInFront(p) {
  const g = geo();
  if (!g) return;
  const dist = g.W * 1.15 + 1;                   // mediana (8 bloques de ancho) -> ~10 bloques
  const eye = 1.62;
  const pos = { x: g.cx - g.dx * dist, y: g.by + g.Hh / 2 - eye, z: g.cz - g.dz * dist };
  const yaw = g.dz === 1 ? 0 : g.dx === -1 ? 90 : g.dz === -1 ? 180 : 270;
  try { p.teleport(pos, { rotation: { x: 0, y: yaw } }); } catch { }
}
export function isControl(p) { return active.has(p.id) || game.has(p.id); }
export function toggleControl(p) {
  const on = !active.has(p.id);
  if (on) { active.add(p.id); game.delete(p.id); placeInFront(p); } else active.delete(p.id);
  try { p.inputPermissions.setPermissionCategory(mc.InputPermissionCategory.Movement, !on); } catch { }   // no caminar mientras controlas
  p.sendMessage(on
    ? "§b[PC]§r Modo control §aENCENDIDO§r: mira la pantalla para mover el mouse. Con el Control en la mano: tocar = clic, agachado + tocar = clic derecho. Para salir: menú ☰ → Modo control."
    : "§b[PC]§r Modo control §cAPAGADO§r.");
}

// dónde cae la mirada del jugador en la pantalla: u,v de 0 a 1 (0,0 = arriba a la izquierda)
function gaze(p, g) {
  const e = p.getHeadLocation(), d = p.getViewDirection();
  const nd = d.x * g.dx + d.z * g.dz;
  if (nd <= 0.02) return null;
  const t = ((g.cx - e.x) * g.dx + (g.cz - e.z) * g.dz) / nd;
  if (t <= 0) return null;
  const hx = e.x + d.x * t, hy = e.y + d.y * t, hz = e.z + d.z * t;
  let u = ((hx - g.cx) * g.rx + (hz - g.cz) * g.rz + g.W / 2) / g.W;
  const v = (g.by + g.Hh - hy) / g.Hh;
  if (g.inv) u = 1 - u;
  return { u: Math.min(1, Math.max(0, u)), v: Math.min(1, Math.max(0, v)) };
}

system.runInterval(() => {
  if (!active.size) return;
  const g = geo();
  if (!g) return;
  for (const p of world.getAllPlayers()) {
    if (!active.has(p.id)) continue;
    const q = gaze(p, g);
    if (!q) continue;
    const s = `${Math.round(q.u * 1000)}_${Math.round(q.v * 1000)}`;
    if (last.get(p.id) === s) continue;
    last.set(p.id, s);
    setTag(p, "pcq_m_", `pcq_m_${s}`);
  }
}, 2);

world.afterEvents.itemUse.subscribe((ev) => {
  const p = ev.source;
  if (ev.itemStack?.typeId === "pc:control" && game.has(p.id)) { padButton(p, "x"); return; }
  if (ev.itemStack?.typeId !== "pc:control" || !active.has(p.id)) return;
  p.addTag(`pcq_q${p.isSneaking ? "r" : "l"}_${(seq++ % 1000)}`);
});

world.afterEvents.playerLeave.subscribe((ev) => { active.delete(ev.playerId); last.delete(ev.playerId); });

// ---------------- modo juego: los controles de Minecraft como control de Xbox ----------------
// joystick de caminar -> palanca izquierda + cruceta, saltar -> A, agacharse -> B,
// tocar con el Control -> X, y Start / Select / Y desde el menú.
export function isGame(p) { return game.has(p.id); }
export function toggleGame(p) {
  const on = !game.has(p.id);
  if (on) {
    game.add(p.id); active.delete(p.id); placeInFront(p);
    system.runTimeout(() => { try { const l = p.location; anchor.set(p.id, { x: l.x, y: l.y, z: l.z }); } catch { } }, 2);
  } else { game.delete(p.id); anchor.delete(p.id); }
  if (!on) {
    try { p.removeEffect("slowness"); p.removeEffect("jump_boost"); } catch { }
    setTag(p, "pcq_g_", "pcq_g_10_10_0");          // suelta todo
  }
  p.sendMessage(on
    ? "§b[PC]§r Modo juego §aENCENDIDO§r: caminar = palanca/cruceta, saltar = A, agacharse = B, tocar con el Control = X. Start/Select/Y en el menú ☰. En tu emulador elige el control de Xbox."
    : "§b[PC]§r Modo juego §cAPAGADO§r.");
}
export function padButton(p, name) { p.addTag(`pcq_p_${name}_${(seq++ % 1000)}`); }

system.runInterval(() => {
  if (!game.size) return;
  for (const p of world.getAllPlayers()) {
    if (!game.has(p.id)) continue;
    // que el personaje no se mueva, SIN efecto de lentitud (la lentitud hace zoom a la cámara):
    // si se movió, se regresa a su lugar; el salto se anula con jump_boost (no cambia la vista)
    try { p.addEffect("jump_boost", 40, { amplifier: 250, showParticles: false }); } catch { }
    const an = anchor.get(p.id), l = p.location;
    if (an && (Math.abs(l.x - an.x) > 0.05 || Math.abs(l.z - an.z) > 0.05 || Math.abs(l.y - an.y) > 0.3)) {
      try { p.teleport(an, { keepVelocity: false }); } catch { }
    }
    let x = 0, y = 0, j = 0, s = 0;
    try {
      const ii = p.inputInfo;
      const mv = ii.getMovementVector();
      x = Math.round(-mv.x * 9); y = Math.round(mv.y * 9);       // x de Minecraft: + = izquierda
      j = ii.getButtonState(mc.InputButton.Jump) === mc.ButtonState.Pressed ? 1 : 0;
      s = ii.getButtonState(mc.InputButton.Sneak) === mc.ButtonState.Pressed ? 2 : 0;
    } catch { continue; }
    const st = `${x + 10}_${y + 10}_${j | s}`;
    if (lastPad.get(p.id) === st) continue;
    lastPad.set(p.id, st);
    setTag(p, "pcq_g_", `pcq_g_${st}`);
  }
}, 1);

// cada 5 s le recuerda al exe qué resolución tiene la pantalla (por si el exe se reinició)
system.runInterval(() => {
  let k = 0;
  try { k = Number(world.getDynamicProperty("pc:res") ?? 0) === 1 ? 1 : 0; } catch { return; }
  const p = world.getAllPlayers()[0];
  if (!p) return;
  if (!p.getTags().some((t) => t.startsWith("pcq_res_"))) p.addTag(`pcq_res_${k}`);
}, 100);
