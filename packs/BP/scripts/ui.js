// Control remoto: un objeto que abre un menú para pegar el link y manejar la pantalla.
import { world, system, ItemStack } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";

const ITEM = "yt:control";

export function installUI(handle) {
  const run = (player, id, message = "") => handle({ id, message, sourceEntity: player });

  async function menu(player) {
    const f = new ActionFormData()
      .title("Pantalla YouTube")
      .body("1) Abre yt-puente.exe en tu PC\n2) Conectar al puente (una vez)\n3) Reproducir link")
      .button("Conectar al puente")
      .button("▶ Reproducir link")
      .button("■ Parar")
      .button("Crear pantalla aquí")
      .button("Quitar pantalla")
      .button("Voltear cuadritos (espejo)")
      .button("Invertir imagen")
      .button("Info (fps)");
    const r = await f.show(player);
    if (r.canceled) return;
    switch (r.selection - 1) {
      case -1: {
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
        try {
          player.runCommand(`connect ${ip}`);
          player.sendMessage(`§b[YT]§r Conectando a ${ip}... toca "Confío" si aparece.`);
        } catch {
          player.sendMessage(`§b[YT]§r El juego no deja que el addon conecte solo. Escribe en el chat:  §e/connect ${ip}`);
        }
        break;
      }
      case 0: {
        const m = await new ModalFormData()
          .title("Reproducir")
          .textField("Link de YouTube", "https://www.youtube.com/watch?v=...")
          .show(player);
        if (m.canceled) return;
        const url = String(m.formValues?.[0] ?? "").trim();
        if (url) run(player, "yt:play", url);
        break;
      }
      case 1: run(player, "yt:stop"); break;
      case 2: run(player, "yt:crear"); break;
      case 3: run(player, "yt:quitar"); break;
      case 4: run(player, "yt:espejo"); break;
      case 5: run(player, "yt:invertir"); break;
      case 6: run(player, "yt:info"); break;
    }
  }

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
