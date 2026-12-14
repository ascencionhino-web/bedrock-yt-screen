// Control remoto: un objeto que abre un menú para pegar el link y manejar la pantalla.
import { world, system, ItemStack } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";

const ITEM = "yt:control";

export function installUI(handle) {
  const run = (player, id, message = "") => handle({ id, message, sourceEntity: player });

  async function menu(player) {
    const f = new ActionFormData()
      .title("Pantalla YouTube")
      .body("1) Abre yt-puente.exe en tu PC\n2) /connect IP_DE_TU_PC:3000 (una vez)\n3) Pega el link aquí")
      .button("▶ Reproducir link")
      .button("■ Parar")
      .button("Crear pantalla aquí")
      .button("Quitar pantalla")
      .button("Voltear cuadritos (espejo)")
      .button("Invertir imagen")
      .button("Info (fps)");
    const r = await f.show(player);
    if (r.canceled) return;
    switch (r.selection) {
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
