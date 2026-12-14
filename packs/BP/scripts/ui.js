// Control remoto: un objeto que abre un menú para pegar el link y manejar la pantalla.
import { world, system, ItemStack } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";
import { SIZES } from "./core.js";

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
      .show(player);
    if (r.canceled) return;
    if (r.selection === 0) await connectForm(player);
    else if (r.selection === 1) await linkForm(player);
    else if (r.selection === 2) run(player, "yt:info");
    else if (r.selection === 3) run(player, "yt:crt");
    else if (r.selection === 4) run(player, "yt:espejo");
    else if (r.selection === 5) run(player, "yt:invertir");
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
    const cur = Number(world.getDynamicProperty("yt:size") ?? 2);
    const t = await new ActionFormData()
      .title("Tamaño de la pantalla")
      .body("Se crea frente a ti, mirando hacia donde miras.")
      .button(SIZES[0].name + (cur === 0 ? "  ✔" : ""))
      .button(SIZES[1].name + (cur === 1 ? "  ✔" : ""))
      .button(SIZES[2].name + (cur === 2 ? "  ✔" : ""))
      .button(SIZES[3].name + (cur === 3 ? "  ✔" : ""))
      .show(player);
    if (t.canceled) return;
    world.setDynamicProperty("yt:size", t.selection);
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
