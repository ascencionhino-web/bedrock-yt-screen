# Pantalla de YouTube para Minecraft Bedrock (BDS)

Pantalla de 16x9 bloques que reproduce YouTube (videos y directos) en un servidor dedicado de Bedrock.
No usa bloques: cada mosaico de 8x8 px es una entidad que muestra un patrón de un atlas y mezcla 2 colores,
así que se ve como un video de 256x144, no como pixel art.

```
YouTube ──yt-dlp/ffmpeg──► yt-puente.exe (tu PC) ──HTTP──► addon en BDS ──► todos los jugadores (PC, cel, consola)
```

## Descargas
GitHub Actions compila todo en cada push (pestaña **Actions → build → Artifacts**) y en cada tag `v*` lo sube a **Releases**:
- `yt-puente-windows.zip`: el puente (`yt-puente.exe` + `ffmpeg.exe`, `ffplay.exe`, `yt-dlp.exe`, `deno.exe`).
- `pantalla-youtube-BDS.zip`: packs + `permissions.json` con las carpetas de BDS.
- `pantalla-youtube.mcaddon`: los mismos packs para importarlos en el juego.

## Instalación en BDS (Windows)
1. Descomprime `pantalla-youtube-BDS.zip` dentro de la carpeta del servidor.
   Renombra `worlds/PON_AQUI_EL_NOMBRE_DE_TU_MUNDO` al nombre de tu mundo (o copia los 2 json a su carpeta).
2. `config/default/permissions.json` habilita `@minecraft/server-net` (solo funciona en BDS).
3. El mundo necesita el experimento **Beta APIs** activado (server-net es beta). Lo más fácil: crea/abre el mundo en
   el juego con Beta APIs activado y cópialo a `worlds/`.
4. En `server.properties`: `texturepack-required=true` para que los jugadores bajen el resource pack.
5. Abre `yt-puente.exe` (en la misma PC que BDS) y luego el servidor.

## Uso (como operador)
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
Opciones del puente: `--fps 15`, `--puerto 8787`, `--sin-audio`.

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
