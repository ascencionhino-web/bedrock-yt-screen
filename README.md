# Pantalla de YouTube para Minecraft Bedrock

Pantalla de 16x9 bloques que reproduce YouTube (videos y directos) en Bedrock.
No usa bloques: cada mosaico de 8x8 px es una entidad que muestra un patrón de un atlas y mezcla 2 colores,
así que se ve como un video de 256x144, no como pixel art.

Dos modos, mismo puente (`yt-puente.exe`) y mismo resource pack:

| Modo | Cómo llegan los frames | Necesita |
|---|---|---|
| **Mundo local / Realm** | el juego se conecta al puente con `/connect` y recibe `/scriptevent yt:f ...` | trucos, WebSockets activado, "Require Encrypted WebSockets" desactivado |
| **BDS** | el addon pide los frames por HTTP (`@minecraft/server-net`) | servidor dedicado + Beta APIs |

## Mundo local / Realm (con amigos)

Al entrar recibes un **Control YouTube**: úsalo y sale un menú para pegar el link, parar, crear o quitar la pantalla.

1. Importa `pantalla-youtube.mcaddon` y actívalo en el mundo (BP + RP). Trucos activados.
2. En Ajustes → General → **WebSockets**: activa WebSockets y **desactiva "Require Encrypted WebSockets"**.
   El dueño del mundo también debe tener "Websockets Enabled".
3. Abre `yt-puente.exe` en tu PC (Windows te pedirá permiso de firewall: acéptalo).
4. En el juego: `/scriptevent yt:crear` (la pantalla sale 10 bloques frente a ti).
5. `/connect 127.0.0.1:3000` (desde el cel u otra consola en tu WiFi: `/connect IP_DE_TU_PC:3000`).
6. `/scriptevent yt:play <link de YouTube>`   ·   `/scriptevent yt:stop`  (o pega el link en la consola del puente)
Los amigos que estén en el mundo ven la pantalla sin instalar nada (el pack se descarga al entrar).
El audio suena en la PC del puente.

## Descargas
GitHub Actions compila todo en cada push (pestaña **Actions → build → Artifacts**) y en cada tag `v*` lo sube a **Releases**:
- `yt-puente-windows.zip`: el puente (`yt-puente.exe` + `ffmpeg.exe`, `ffplay.exe`, `yt-dlp.exe`, `deno.exe`).
- `pantalla-youtube-BDS.zip`: packs + `permissions.json` con las carpetas de BDS.
- `pantalla-youtube.mcaddon`: los mismos packs para importarlos en el juego.

## BDS (servidor dedicado, Windows)
1. Descomprime `pantalla-youtube-BDS.zip` dentro de la carpeta del servidor.
   Renombra `worlds/PON_AQUI_EL_NOMBRE_DE_TU_MUNDO` al nombre de tu mundo (o copia los 2 json a su carpeta).
2. `config/default/permissions.json` habilita `@minecraft/server-net` (solo funciona en BDS).
3. El mundo necesita el experimento **Beta APIs** activado (server-net es beta). Lo más fácil: crea/abre el mundo en
   el juego con Beta APIs activado y cópialo a `worlds/`.
4. En `server.properties`: `texturepack-required=true` para que los jugadores bajen el resource pack.
5. Abre `yt-puente.exe` (en la misma PC que BDS) y luego el servidor.

### Uso en BDS (como operador)
| Comando | Qué hace |
|---|---|
| `/scriptevent yt:crear` | crea la pantalla 10 bloques frente a ti |
| `/scriptevent yt:play <link>` | reproduce un video o directo de YouTube |
| `/scriptevent yt:stop` | detiene |
| `/scriptevent yt:info` | fps reales y cambios por segundo |
| `/scriptevent yt:espejo` | si cada cuadrito se ve volteado |
| `/scriptevent yt:invertir` | si la imagen completa sale al revés |
| `/scriptevent yt:quitar` | borra la pantalla |
| `/scriptevent yt:puente <url>` | si el puente está en otra PC (`http://IP:8787`, abre el puente con `--host 0.0.0.0`) |

También puedes pegar el link directo en la consola de `yt-puente.exe`.
Opciones del puente: `--fps 10`, `--max-mosaicos 60` (súbelo si va fluido, bájalo si el mundo se traba), `--sin-audio`, `--ws-puerto 3000`, `--puerto 8787`.

## Límites
- El audio suena en la PC del puente (ffplay), no dentro del juego: Bedrock solo reproduce sonidos que vienen en el pack.
- Solo BDS (no mundo local ni Realms): `@minecraft/server-net` no existe ahí.
- Si YouTube cambia algo, actualiza yt-dlp: `yt-dlp.exe -U`.

## Cómo funciona
- `tools/train_codebook.py` entrena 1024 patrones de 8x8 (k-means) → `yt_atlas.png` (alfa = patrón) + `codebook.npy`.
- `bridge/encoder.py` por mosaico elige el patrón más parecido y calcula 2 colores (RGB555) por mínimos cuadrados:
  `color = A·(1−alfa) + B·alfa`. 8 caracteres por mosaico, 4.6 KB por frame.
- En el juego, cada entidad `yt:tile` tiene 2 capas: base blanca teñida con A, y encima el atlas
  (uv_anim elige el patrón) teñido con B y con transparencia. Las propiedades de entidad sincronizan los números.
