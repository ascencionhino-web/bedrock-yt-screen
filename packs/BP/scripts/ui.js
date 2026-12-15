// Control remoto: un objeto que abre un menú para pegar el link y manejar la pantalla.
import { world, system, ItemStack } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";
import { SIZES } from "./core.js";
import { getBands, setBands, getSmooth, setSmooth } from "./audio.js";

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
    const v0 = f.formValues ?? [];
    const cal = v0[0] ? 1 : 0;
    world.setDynamicProperty("yt:cal", cal);
    const v = v0.slice(1);
    const s = v[5] ? AUD_DEF : { v: Number(v[0]), r: Number(v[1]), c: Number(v[2]), t: Number(v[3]), z: Number(v[4]) };
    world.setDynamicProperty("yt:aud", JSON.stringify(s));
    for (const t of player.getTags()) if (t.startsWith("ytq_")) player.removeTag(t);
    player.addTag(`ytq_set_v${s.v}_r${s.r}_c${s.c}_t${s.t}_z${s.z}`);
    player.sendMessage(`§b[YT]§r Audio: voz ${s.v}, ruido ${s.r}, cola ${s.c}, tono estable ${s.t}, zumbido ${s.z}`);
  }

  // Punto medio entre la versión 2 (0 = sin robot) y la versión 1 (100 = más claro)
  async function soundForm(player) {
    const g = (k, d) => Number(world.getDynamicProperty(k) ?? d);
    const f = await new ModalFormData()
      .title("Ajustes de audio")
      .toggle("Transición suave (menos robot/picado)", { defaultValue: getSmooth() })
      .toggle("Calibrado a YouTube (con agudos; ignora Graves/Voz; Shhh solo baja la estática, 120 = exacto)", { defaultValue: g("yt:cal", 1) === 1 })
      .toggle("Modo notas (prueba)  -  apagado = modo de antes", { defaultValue: g("yt:modo2", 0) === 1 })
      .slider("Notas a la vez (solo modo notas)", 8, 24, { valueStep: 1, defaultValue: g("yt:notas", 10) })
      .slider("Graves (bajo, bombo)", 0, 300, { valueStep: 25, defaultValue: g("yt:gra", 300) })
      .slider("Voz fina (0 a 50, de 1 en 1)", 0, 50, { valueStep: 1, defaultValue: Math.min(50, g("yt:voz", 25)) })
      .slider("Voz alta (50 = usar la fina; más = de 25 en 25)", 50, 400, { valueStep: 25, defaultValue: Math.max(50, g("yt:voz", 25)) })
      .slider("Shhh (textura de la voz y agudos)", 0, 300, { valueStep: 10, defaultValue: g("yt:shh", 120) })
      .toggle("Shhh en la voz (apagado = como cuando elegiste tus números)", { defaultValue: g("yt:shv", 0) === 1 })
      .show(player);
    if (f.canceled) return;
    const vs = f.formValues ?? [];
    setSmooth(!!vs[0]);
    const v0 = vs.slice(1);
    const cal = v0[0] ? 1 : 0;
    world.setDynamicProperty("yt:cal", cal);
    const v = v0.slice(1);
    const modo = v[0] ? 1 : 0, notas = Number(v[1]), gra = Number(v[2]), shh = Number(v[5]);
    const voz = Number(v[4]) > 50 ? Number(v[4]) : Number(v[3]);
    const shv = v[6] ? 1 : 0;
    world.setDynamicProperty("yt:shv", shv);
    world.setDynamicProperty("yt:modo2", modo); world.setDynamicProperty("yt:notas", notas);
    world.setDynamicProperty("yt:gra", gra); world.setDynamicProperty("yt:voz", voz); world.setDynamicProperty("yt:shh", shh);
    for (const t of player.getTags()) if (t.startsWith("ytq_")) player.removeTag(t);
    player.addTag(`ytq_set_y${cal}_m${modo}_n${notas}_g${gra}_v${voz}_r${shh}_w${shv}`);
    player.sendMessage(`§b[YT]§r Audio: ${modo ? "notas" : (cal ? "calibrado a YouTube" : "modo de antes")}, suave ${getSmooth() ? "sí" : "no"}, ${notas} notas, graves ${gra}, voz ${voz}, shhh ${shh}`);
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
      .button(`Velocidad: ${Number(world.getDynamicProperty("yt:fps") ?? 15)} fps (tocar para cambiar a ${Number(world.getDynamicProperty("yt:fps") ?? 15) === 15 ? 20 : 15})`)
      .show(player);
    if (r.canceled) return;
    if (r.selection === 0) await connectForm(player);
    else if (r.selection === 1) await linkForm(player);
    else if (r.selection === 2) run(player, "yt:info");
    else if (r.selection === 3) run(player, "yt:crt");
    else if (r.selection === 4) run(player, "yt:espejo");
    else if (r.selection === 5) run(player, "yt:invertir");
    else if (r.selection === 6) await soundForm(player);
    else if (r.selection === 7) {
      const nf = Number(world.getDynamicProperty("yt:fps") ?? 15) === 15 ? 20 : 15;
      world.setDynamicProperty("yt:fps", nf);
      for (const t of player.getTags()) if (t.startsWith("ytq_")) player.removeTag(t);
      player.addTag(`ytq_set_f${nf}`);
      player.sendMessage(`§b[YT]§r Velocidad: ${nf} fps${nf === 20 ? " (más fluido, puede trabarse en escenas rápidas)" : " (más estable)"}`);
    }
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
