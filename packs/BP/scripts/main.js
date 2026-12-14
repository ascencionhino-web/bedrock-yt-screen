// Mundo local / Realm: el puente se conecta con /connect y manda los frames como
//   /scriptevent yt:f <frame>;<inicio>:<datos>;<inicio>:<datos>...
// Comandos: /scriptevent yt:crear | yt:quitar | yt:espejo | yt:invertir | yt:info
// Video: en el chat  !yt <link>   o   !yt stop   (lo lee el puente)
import { system } from "@minecraft/server";
import { applyTiles, commonCommand, hasScreen, say, stats, statsText } from "./core.js";

let lastFrame = -1;
system.afterEvents.scriptEventReceive.subscribe((ev) => {
  if (ev.id === "yt:f") {
    if (!hasScreen()) return;
    const m = ev.message;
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
      applyTiles(m, colon + 1, first, (next - colon - 1) >> 3);
      pos = next;
    }
    return;
  }
  if (commonCommand(ev)) return;
  if (ev.id === "yt:info") say(statsText());
  else if (ev.id === "yt:play") say("En mundo local escribe en el chat:  !yt <link>  (con el puente conectado por /connect)");
}, { namespaces: ["yt"] });
