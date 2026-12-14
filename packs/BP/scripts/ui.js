// Control remoto: un objeto que abre un menú para pegar el link y manejar la pantalla.
import { world, system, ItemStack } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";
import { SIZES } from "./core.js";
import { getBands, setBands } from "./audio.js";

const ITEM = "yt:control";

export function installUI(handle) {
  const run = (player, id, message = "") => handle({ id, message, sourceEntity: player });

  async function connectForm(player) {
    const last = String(player.getDynamicProperty("yt:ip") ?? "192.168.0.78:3000");
    const c = await new ModalFormData()
      .title("Conectar al puente")
      .textField("IP de tu PC y puerto", "192.168.0.78:3000", { defaultValue: last })
      .show(player);
    if (c.canceled) return;
    let ip = String(c.formValues?.[0] ?? "").trim();
    if (!ip) return;
    if (!ip.includes(":")) ip += ":3000";
    player.setDynamicProperty("yt:ip", ip);
    try { player.runCommand(`connect ${ip}`); } catch { }
    player.sendMessage(`§b[YT]§r Si no aparece "Confío", escribe en el chat:  §e/connect ${ip}`);
  }

  async function linkForm(player) {
    const m = await new ModalFormData()
      .title("Reproducir")
      .textField("Link de YouTube", "https://www.youtube.com/watch?v=...")
      .show(player);
    if (m.canceled) return;
    const url = String(m.formValues?.[0] ?? "").trim();
    if (url) run(player, "yt:play", url);
  }

  // Ajustes de audio en vivo (el puente los aplica al momento)
  const AUD_DEF = { v: 140, r: 50, c: 66, t: 6, z: 50 };
  async function audioForm(player) {
    let cur = AUD_DEF;
    try { cur = { ...AUD_DEF, ...JSON.parse(String(world.getDynamicProperty("yt:aud") ?? "{}")) }; } catch { }
    const f = await new ModalFormData()
      .title("Ajustes de audio")
      .slider("Voz (100 = normal, más = voces más fuertes)", 50, 300, { valueStep: 10, defaultValue: cur.v })
      .slider("Ruido de agudos (el 'shhh' de las s)", 0, 100, { valueStep: 5, defaultValue: cur.r })
      .slider("Cola (alto = suave y ligado, bajo = claro)", 40, 85, { valueStep: 1, defaultValue: cur.c })
      .slider("Tono estable (alto = tiembla menos)", 0, 15, { valueStep: 1, defaultValue: cur.t })
      .slider("Quitar zumbido de fondo", 0, 100, { valueStep: 5, defaultValue: cur.z })
      .toggle("Volver a los valores normales", { defaultValue: false })
      .show(player);
    if (f.canceled) return;
    const v = f.formValues ?? [];
    const s = v[5] ? AUD_DEF : { v: Number(v[0]), r: Number(v[1]), c: Number(v[2]), t: Number(v[3]), z: Number(v[4]) };
    world.setDynamicProperty("yt:aud", JSON.stringify(s));
    for (const t of player.getTags()) if (t.startsWith("ytq_")) player.removeTag(t);
    player.addTag(`ytq_set_v${s.v}_r${s.r}_c${s.c}_t${s.t}_z${s.z}`);
    player.sendMessage(`§b[YT]§r Audio: voz ${s.v}, ruido ${s.r}, cola ${s.c}, tono estable ${s.t}, zumbido ${s.z}`);
  }

  // Punto medio entre la versión 2 (0 = sin robot) y la versión 1 (100 = más claro)
  async function soundForm(player) {
    const cur = Math.round((getBands() - 15) / 9 * 100);
    const f = await new ModalFormData()
      .title("Ajustes de audio")
      .slider("0 = versión 2 (sin robot)   100 = versión 1 (más claro)", 0, 100, { valueStep: 10, defaultValue: Math.round(cur / 10) * 10 })
      .slider("Graves (bajo, bombo)", 0, 300, { valueStep: 25, defaultValue: Number(world.getDynamicProperty("yt:gra") ?? 100) })
      .slider("Voz (medios)", 0, 400, { valueStep: 25, defaultValue: Number(world.getDynamicProperty("yt:voz") ?? 100) })
      .slider("Agudos (solo si la primera barrita no está en 0)", 0, 300, { valueStep: 25, defaultValue: Number(world.getDynamicProperty("yt:agu") ?? 100) })
      .slider("Shhh (100 = normal, menos = menos shhh)", 0, 100, { valueStep: 10, defaultValue: Number(world.getDynamicProperty("yt:shh") ?? 100) })
      .show(player);
    if (f.canceled) return;
    const v = Number(f.formValues?.[0] ?? 0);
    const gra = Number(f.formValues?.[1] ?? 100);
    const voz = Number(f.formValues?.[2] ?? 100);
    const agu = Number(f.formValues?.[3] ?? 100);
    const shh = Number(f.formValues?.[4] ?? 100);
    world.setDynamicProperty("yt:gra", gra);
    world.setDynamicProperty("yt:agu", agu);
    world.setDynamicProperty("yt:shh", shh);
    if (15 + Math.round(v * 9 / 100) !== getBands()) setBands(15 + Math.round(v * 9 / 100));
    world.setDynamicProperty("yt:voz", voz);
    for (const t of player.getTags()) if (t.startsWith("ytq_")) player.removeTag(t);
    player.addTag(`ytq_set_g${gra}_v${voz}_a${agu}_r${shh}`);
    player.sendMessage(`§b[YT]§r Audio en ${v}  (${getBands()} bandas)  graves ${gra}, voz ${voz}, agudos ${agu}, shhh ${shh}`);
  }

  // Menú del botón ☰ de la pantalla
  async function screenMenu(player) {
    const r = await new ActionFormData()
      .title("Pantalla YouTube")
      .body("1) Abre yt-puente.exe en tu PC\n2) Conectar al puente (una vez)\n3) Reproducir link")
      .button("Conectar al puente")
      .button("▶ Reproducir link")
      .button("Info (fps)")
      .button("Efecto CRT (encender/apagar)")
      .button("Voltear cuadritos (espejo)")
      .button("Invertir imagen")
      .button("Ajustes de audio")
      .show(player);
    if (r.canceled) return;
    if (r.selection === 0) await connectForm(player);
    else if (r.selection === 1) await linkForm(player);
    else if (r.selection === 2) run(player, "yt:info");
    else if (r.selection === 3) run(player, "yt:crt");
    else if (r.selection === 4) run(player, "yt:espejo");
    else if (r.selection === 5) run(player, "yt:invertir");
    else if (r.selection === 6) await soundForm(player);
  }

  // Menú del objeto Control: solo poner y quitar la pantalla
  async function menu(player) {
    const r = await new ActionFormData()
      .title("Control YouTube")
      .body("Los controles del video están debajo de la pantalla.")
      .button("Crear pantalla aquí")
      .button("Quitar pantalla")
      .show(player);
    if (r.canceled) return;
    if (r.selection === 1) { run(player, "yt:quitar"); return; }
    world.setDynamicProperty("yt:size", 1);   // siempre mediana (la que mejor se ve)
    run(player, "yt:crear");
  }

  // Botones físicos de la pantalla
  let paused = false;
  world.afterEvents.entityHitEntity.subscribe((ev) => {
    const b = ev.hitEntity, p = ev.damagingEntity;
    if (b?.typeId !== "yt:boton" || p?.typeId !== "minecraft:player") return;
    const k = b.getProperty("yt:k");
    if (k === 0) run(p, "yt:atrasar");
    else if (k === 1) { run(p, paused ? "yt:seguir" : "yt:pausa"); paused = !paused; }
    else if (k === 2) run(p, "yt:adelantar");
    else if (k === 3) { run(p, "yt:stop"); paused = false; }
    else if (k === 4) system.run(() => screenMenu(p).catch(() => { }));
  });

  world.afterEvents.itemUse.subscribe((ev) => {
    if (ev.itemStack?.typeId !== ITEM) return;
    system.run(() => menu(ev.source).catch(() => { }));
  });

  // Dar el control una vez a cada jugador.
  world.afterEvents.playerSpawn.subscribe((ev) => {
    const p = ev.player;
    if (p.hasTag("yt_control_dado")) return;
    try {
      p.getComponent("minecraft:inventory")?.container?.addItem(new ItemStack(ITEM, 1));
      p.addTag("yt_control_dado");
    } catch { }
  });
}
