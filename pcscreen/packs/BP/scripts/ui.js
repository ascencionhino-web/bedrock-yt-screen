// Control remoto: un objeto que abre un menú para pegar el link y manejar la pantalla.
import { world, system, ItemStack } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";
import { SIZES, RES } from "./core.js";
import { getBands, setBands, setVinyl } from "./audio.js";
import { isControl, toggleControl, sendKey, sendText, isGame, toggleGame, padButton, placeInFront } from "./control.js";

const ITEM = "pc:control";

export function installUI(handle) {
  const run = (player, id, message = "") => handle({ id, message, sourceEntity: player });

  async function connectForm(player) {
    const last = String(player.getDynamicProperty("pc:ip") ?? "192.168.0.78:3000");
    const c = await new ModalFormData()
      .title("Conectar al puente")
      .textField("IP de tu PC y puerto", "192.168.0.78:3000", { defaultValue: last })
      .show(player);
    if (c.canceled) return;
    let ip = String(c.formValues?.[0] ?? "").trim();
    if (!ip) return;
    if (!ip.includes(":")) ip += ":3000";
    player.setDynamicProperty("pc:ip", ip);
    try { player.runCommand(`connect ${ip}`); } catch { }
    player.sendMessage(`§b[PC]§r Si no aparece "Confío", escribe en el chat:  §e/connect ${ip}`);
  }

  async function linkForm(player) {
    const m = await new ModalFormData()
      .title("Transmitir")
      .textField("pantalla 1, pantalla 2, todo (las dos), o parte del nombre de una ventana", "pantalla 1")
      .show(player);
    if (m.canceled) return;
    const url = String(m.formValues?.[0] ?? "").trim();
    if (url) run(player, "pc:play", url);
  }

  // Ajustes de audio en vivo (el puente los aplica al momento)
  const AUD_DEF = { v: 140, r: 50, c: 66, t: 6, z: 50 };
  async function audioForm(player) {
    let cur = AUD_DEF;
    try { cur = { ...AUD_DEF, ...JSON.parse(String(world.getDynamicProperty("pc:aud") ?? "{}")) }; } catch { }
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
    world.setDynamicProperty("pc:cal", cal);
    const v = v0.slice(1);
    const s = v[5] ? AUD_DEF : { v: Number(v[0]), r: Number(v[1]), c: Number(v[2]), t: Number(v[3]), z: Number(v[4]) };
    world.setDynamicProperty("pc:aud", JSON.stringify(s));
    for (const t of player.getTags()) if (t.startsWith("pcq_")) player.removeTag(t);
    player.addTag(`pcq_set_v${s.v}_r${s.r}_c${s.c}_t${s.t}_z${s.z}`);
    player.sendMessage(`§b[PC]§r Audio: voz ${s.v}, ruido ${s.r}, cola ${s.c}, tono estable ${s.t}, zumbido ${s.z}`);
  }

  // Punto medio entre la versión 2 (0 = sin robot) y la versión 1 (100 = más claro)
  async function soundForm(player) {
    const g = (k, d) => Number(world.getDynamicProperty(k) ?? d);
    const f = await new ModalFormData()
      .title("Ajustes de audio")
      .toggle("Calibrado a YouTube (con agudos; ignora Graves/Voz; Shhh solo baja la estática, 120 = exacto)", { defaultValue: g("pc:cal", 1) === 1 })
      .toggle("Modo notas (prueba)  -  apagado = modo de antes", { defaultValue: g("pc:modo2", 0) === 1 })
      .slider("Notas a la vez (solo modo notas)", 8, 24, { valueStep: 1, defaultValue: g("pc:notas", 10) })
      .slider("Graves (bajo, bombo)", 0, 300, { valueStep: 25, defaultValue: g("pc:gra", 300) })
      .slider("Voz fina (0 a 50, de 1 en 1)", 0, 50, { valueStep: 1, defaultValue: Math.min(50, g("pc:voz", 25)) })
      .slider("Voz alta (50 = usar la fina; más = de 25 en 25)", 50, 400, { valueStep: 25, defaultValue: Math.max(50, g("pc:voz", 25)) })
      .slider("Shhh (textura de la voz y agudos)", 0, 300, { valueStep: 10, defaultValue: g("pc:shh", 120) })
      .toggle("Shhh en la voz (apagado = como cuando elegiste tus números)", { defaultValue: g("pc:shv", 0) === 1 })
      .slider("Efecto vinilo (0 = apagado; disimula lo robótico)", 0, 100, { valueStep: 5, defaultValue: g("pc:vinyl", 0) })
      .show(player);
    if (f.canceled) return;
    const v0 = f.formValues ?? [];
    const cal = v0[0] ? 1 : 0;
    world.setDynamicProperty("pc:cal", cal);
    const v = v0.slice(1);
    const modo = v[0] ? 1 : 0, notas = Number(v[1]), gra = Number(v[2]), shh = Number(v[5]);
    const voz = Number(v[4]) > 50 ? Number(v[4]) : Number(v[3]);
    const shv = v[6] ? 1 : 0;
    setVinyl(Number(v[7] ?? 0));
    world.setDynamicProperty("pc:shv", shv);
    world.setDynamicProperty("pc:modo2", modo); world.setDynamicProperty("pc:notas", notas);
    world.setDynamicProperty("pc:gra", gra); world.setDynamicProperty("pc:voz", voz); world.setDynamicProperty("pc:shh", shh);
    for (const t of player.getTags()) if (t.startsWith("pcq_")) player.removeTag(t);
    player.addTag(`pcq_set_y${cal}_m${modo}_n${notas}_g${gra}_v${voz}_r${shh}_w${shv}`);
    player.sendMessage(`§b[PC]§r Audio: ${modo ? "notas" : (cal ? "calibrado a YouTube" : "modo de antes")}, ${notas} notas, graves ${gra}, voz ${voz}, shhh ${shh}, vinilo ${Number(v[7] ?? 0)}`);
  }

  // Menú del botón ☰ de la pantalla
  async function screenMenu(player) {
    const r = await new ActionFormData()
      .title("Pantalla PC")
      .body("1) Abre pc-pantalla.exe en tu PC\n2) Conectar al puente (una vez)\n3) Transmitir pantalla")
      .button("Conectar al puente")
      .button("▶ Transmitir (pantalla o ventana)")
      .button("Info (fps)")
      .button("Efecto CRT (encender/apagar)")
      .button("Voltear cuadritos (espejo)")
      .button("Invertir imagen")
      .button("Ajustes de audio")
      .button(isControl(player) ? "Modo control: APAGAR" : "Modo control: ENCENDER (mouse)")
      .button(`Monitor: ${["", "solo pantalla 1", "solo pantalla 2", "las dos (extendida)"][Number(world.getDynamicProperty("pc:mon") ?? 1)]}  (tocar para cambiar)`)
      .button("⌨ Escribir texto")
      .button("Teclas: Enter, Borrar, Esc, Tab...")
      .button(isGame(player) ? "Modo juego: APAGAR" : "🎮 Modo juego: ENCENDER (control de Xbox)")
      .button("🎮 Start / Select / Y")
      .button("Acomodarme frente a la pantalla")
      .button(`Resolución: ${RES[Number(world.getDynamicProperty("pc:res") ?? 0) === 1 ? 1 : 0].name}  (tocar para cambiar)`)
      .show(player);
    if (r.canceled) return;
    if (r.selection === 0) await connectForm(player);
    else if (r.selection === 1) await linkForm(player);
    else if (r.selection === 2) run(player, "pc:info");
    else if (r.selection === 3) run(player, "pc:crt");
    else if (r.selection === 4) run(player, "pc:espejo");
    else if (r.selection === 5) run(player, "pc:invertir");
    else if (r.selection === 6) await soundForm(player);
    else if (r.selection === 7) toggleControl(player);
    else if (r.selection === 8) {
      const nm = (Number(world.getDynamicProperty("pc:mon") ?? 1) % 3) + 1;   // 1 -> 2 -> las dos -> 1
      world.setDynamicProperty("pc:mon", nm);
      run(player, "pc:play", nm === 3 ? "todo" : `pantalla ${nm}`);
    }
    else if (r.selection === 9) await textForm(player);
    else if (r.selection === 10) await keysForm(player);
    else if (r.selection === 11) toggleGame(player);
    else if (r.selection === 12) await padForm(player);
    else if (r.selection === 13) placeInFront(player);
    else if (r.selection === 14) {
      const nr = Number(world.getDynamicProperty("pc:res") ?? 0) === 1 ? 0 : 1;
      world.setDynamicProperty("pc:res", nr);
      player.addTag(`pcq_res_${nr}`);                 // avisa al exe
      player.sendMessage(`§b[PC]§r Resolución: ${RES[nr].name}. Rehaciendo la pantalla frente a ti...`);
      run(player, "pc:crear");
    }
  }

  async function textForm(player) {
    const f = await new ModalFormData()
      .title("Escribir en la PC")
      .textField("Texto (se teclea en la PC)", "hola")
      .toggle("Presionar Enter al final", { defaultValue: false })
      .show(player);
    if (f.canceled) return;
    const t = String(f.formValues?.[0] ?? "");
    if (t) sendText(player, t);
    if (f.formValues?.[1]) sendKey(player, "enter");
  }
  const KEYS = [["enter", "Enter"], ["back", "Borrar ⌫"], ["esc", "Esc"], ["tab", "Tab"], ["alttab", "Alt+Tab"],
                ["win", "Inicio (Windows)"], ["space", "Espacio"], ["up", "↑"], ["down", "↓"], ["left", "←"], ["right", "→"],
                ["f11", "F11 (pantalla completa)"]];
  async function keysForm(player) {
    let f = new ActionFormData().title("Teclas");
    for (const [, label] of KEYS) f = f.button(label);
    const r = await f.show(player);
    if (r.canceled) return;
    sendKey(player, KEYS[r.selection][0]);
    system.run(() => keysForm(player).catch(() => { }));   // se queda abierto para seguir tecleando
  }

  async function padForm(player) {
    const r = await new ActionFormData().title("Botones del control")
      .button("Start").button("Select (Back)").button("Y").button("LB").button("RB").show(player);
    if (r.canceled) return;
    padButton(player, ["start", "back", "y", "lb", "rb"][r.selection]);
    system.run(() => padForm(player).catch(() => { }));
  }

  // Menú del objeto Control: solo poner y quitar la pantalla
  async function menu(player) {
    const r = await new ActionFormData()
      .title("Control PC")
      .body("Los controles del video están debajo de la pantalla.")
      .button("Crear pantalla aquí")
      .button("Quitar pantalla")
      .show(player);
    if (r.canceled) return;
    if (r.selection === 1) { run(player, "pc:quitar"); return; }
    world.setDynamicProperty("pc:size", 1);   // siempre mediana (la que mejor se ve)
    run(player, "pc:crear");
  }

  // Botones físicos de la pantalla
  let paused = false;
  world.afterEvents.entityHitEntity.subscribe((ev) => {
    const b = ev.hitEntity, p = ev.damagingEntity;
    if (b?.typeId !== "pc:boton" || p?.typeId !== "minecraft:player") return;
    const k = b.getProperty("pc:k");
    if (k === 0) run(p, "pc:atrasar");
    else if (k === 1) { run(p, paused ? "pc:seguir" : "pc:pausa"); paused = !paused; }
    else if (k === 2) run(p, "pc:adelantar");
    else if (k === 3) { run(p, "pc:stop"); paused = false; }
    else if (k === 4) system.run(() => screenMenu(p).catch(() => { }));
  });

  world.afterEvents.itemUse.subscribe((ev) => {
    if (ev.itemStack?.typeId !== ITEM) return;
    if (isControl(ev.source)) return;            // en modo control el Control hace clic
    system.run(() => menu(ev.source).catch(() => { }));
  });

  // Dar el control una vez a cada jugador.
  world.afterEvents.playerSpawn.subscribe((ev) => {
    const p = ev.player;
    if (p.hasTag("pc_control_dado")) return;
    try {
      p.getComponent("minecraft:inventory")?.container?.addItem(new ItemStack(ITEM, 1));
      p.addTag("pc_control_dado");
    } catch { }
  });
}
