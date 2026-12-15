// Modo control: manejar la PC desde Minecraft.
//  - Mouse: hacia donde miras en la pantalla es donde va el mouse de la PC.
//  - Clic izquierdo: usar (tocar) con el Control en la mano.  Clic derecho: agachado + usar.
//  - Teclado y teclas rápidas: desde el menú ☰ de la pantalla.
// Todo viaja al exe como etiquetas del jugador (pcq_...), que el exe lee varias veces por segundo.
import * as mc from "@minecraft/server";
const { world, system } = mc;

const active = new Set();          // ids de jugadores en modo control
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
export function isControl(p) { return active.has(p.id); }
export function toggleControl(p) {
  const on = !active.has(p.id);
  if (on) active.add(p.id); else active.delete(p.id);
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
  if (ev.itemStack?.typeId !== "pc:control" || !active.has(p.id)) return;
  p.addTag(`pcq_q${p.isSneaking ? "r" : "l"}_${(seq++ % 1000)}`);
});

world.afterEvents.playerLeave.subscribe((ev) => { active.delete(ev.playerId); last.delete(ev.playerId); });
