// BDS: el addon le pide los frames al puente por HTTP (@minecraft/server-net, solo BDS).
// Comandos: /scriptevent yt:crear | yt:play <link> | yt:stop | yt:quitar | yt:espejo | yt:invertir | yt:puente <url> | yt:info
import { world, system } from "@minecraft/server";
import { http, HttpRequest, HttpRequestMethod } from "@minecraft/server-net";
import { applyTiles, commonCommand, hasScreen, prop, say, setOnReset, stats, statsText, N } from "./core.js";
import { installUI } from "./ui.js";

let lastFrame = -1, inflight = false;
setOnReset(() => { lastFrame = -1; });
const bridgeUrl = () => prop("yt:bridge", "http://127.0.0.1:8787");

system.runInterval(() => {
  if (inflight || !hasScreen()) return;
  inflight = true;
  http.get(`${bridgeUrl()}/frame?last=${lastFrame}`)
    .then((res) => {
      if (res.status !== 200 || res.body === "0") return;
      const nl = res.body.indexOf("\n");
      if (nl < 0) return;
      lastFrame = parseInt(res.body.slice(0, nl));
      applyTiles(res.body, nl + 1, 0, N);
      stats.frames++;
    })
    .catch(() => { })
    .finally(() => { inflight = false; });
}, 1);

function bridgeCall(path, body) {
  const req = new HttpRequest(`${bridgeUrl()}${path}`);
  req.method = body !== undefined ? HttpRequestMethod.Post : HttpRequestMethod.Get;
  if (body !== undefined) req.body = body;
  req.timeout = 10;
  return http.request(req);
}

function handle(ev) {
  if (commonCommand(ev)) return;
  const msg = (ev.message ?? "").trim();
  switch (ev.id) {
    case "yt:play":
      if (!msg) { say("Uso: /scriptevent yt:play <link>"); return; }
      lastFrame = -1;
      bridgeCall("/play", msg).then(() => say("Cargando video...")).catch(() => say("§cNo hay conexión con yt-puente."));
      break;
    case "yt:adelantar":
      bridgeCall("/seek?d=10").catch(() => { }); say("+10 s"); break;
    case "yt:atrasar":
      bridgeCall("/seek?d=-10").catch(() => { }); say("-10 s"); break;
    case "yt:pausa":
      bridgeCall("/pause").catch(() => { }); say("En pausa."); break;
    case "yt:seguir":
      bridgeCall("/resume").catch(() => { }); say("Continúa."); break;
    case "yt:stop":
      bridgeCall("/stop").catch(() => { }); say("Detenido."); break;
    case "yt:puente":
      if (msg) world.setDynamicProperty("yt:bridge", msg);
      say(`Puente: ${bridgeUrl()}`); break;
    case "yt:info":
      bridgeCall("/status")
        .then((r) => say(`Puente: ${r.body} | ${statsText()}`))
        .catch(() => say("§cNo hay conexión con yt-puente."));
      break;
  }
}
system.afterEvents.scriptEventReceive.subscribe(handle, { namespaces: ["yt"] });
installUI(handle);
