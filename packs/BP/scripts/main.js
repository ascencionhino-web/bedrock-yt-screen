// Mundo local / Realm: el puente se conecta con /connect y manda los frames como
//   /scriptevent yt:f <frame>;<inicio>:<datos>;<inicio>:<datos>...
// Comandos: /scriptevent yt:crear | yt:quitar | yt:espejo | yt:invertir | yt:info
// Video: /scriptevent yt:play <link>   ·   /scriptevent yt:stop   (el puente lo lee como etiqueta)
import { system, world } from "@minecraft/server";
import { applyTiles, applyTilesWide, commonCommand, hasScreen, say, stats, statsText } from "./core.js";
import { installUI } from "./ui.js";
import { handleAudio, resetAudio } from "./audio.js";
import { setOnScreenMoved } from "./core.js";
setOnScreenMoved(resetAudio);

let lastFrame = -1;
function handle(ev) {
  if (ev.id === "yt:a") { handleAudio(ev.message ?? ""); return; }
  if (ev.id === "yt:f") {
    if (!hasScreen()) return;
    let m = ev.message;
    const wide = m.charCodeAt(0) === 87;   // "W" = modo denso
    if (wide) m = m.slice(1);
    let pos = m.indexOf(";");
    if (pos < 0) return;
    const f = parseInt(m.slice(0, pos));
    if (f !== lastFrame) { lastFrame = f; stats.frames++; }
    while (pos >= 0 && pos < m.length) {
      const colon = m.indexOf(":", pos + 1);
      if (colon < 0) break;
      const first = parseInt(m.slice(pos + 1, colon));
      let next = m.indexOf(";", colon + 1);
      if (next < 0) next = m.length;
      if (wide) applyTilesWide(m, colon + 1, first, (next - colon - 1) >> 2);
      else applyTiles(m, colon + 1, first, (next - colon - 1) >> 3);
      pos = next;
    }
    return;
  }
  if (commonCommand(ev)) return;
  if (ev.id === "yt:info") say(statsText());
  else if (ev.id === "yt:play" || ev.id === "yt:stop" || ev.id === "yt:pausa" || ev.id === "yt:seguir" || ev.id === "yt:adelantar" || ev.id === "yt:atrasar") {
    // El puente lee esta etiqueta con /tag @a list (es el único canal de vuelta por /connect).
    const p = ev.sourceEntity?.typeId === "minecraft:player" ? ev.sourceEntity : world.getAllPlayers()[0];
    if (!p) return;
    for (const t of p.getTags()) if (t.startsWith("ytq_")) p.removeTag(t);
    if (ev.id === "yt:stop") { p.addTag("ytq_stop"); return; }
    if (ev.id === "yt:pausa") { p.addTag("ytq_pause"); return; }
    if (ev.id === "yt:seguir") { p.addTag("ytq_resume"); return; }
    if (ev.id === "yt:adelantar") { p.addTag("ytq_fwd"); return; }
    if (ev.id === "yt:atrasar") { p.addTag("ytq_back"); return; }
    const url = (ev.message ?? "").trim();
    if (!url) { say("Uso: /scriptevent yt:play <link>"); return; }
    let hex = "";
    for (let i = 0; i < url.length; i++) hex += (url.charCodeAt(i) & 0xff).toString(16).padStart(2, "0");
    p.addTag("ytq_" + hex);
    say("Pedido enviado al puente...");
  }
}
system.afterEvents.scriptEventReceive.subscribe(handle, { namespaces: ["yt"] });
installUI(handle);
