"""Empaqueta los packs: .mcaddon (para el cliente) y un zip listo para BDS."""
import os, zipfile, json, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
os.makedirs(OUT, exist_ok=True)

def add_dir(z, src, prefix):
    for base, _, files in os.walk(src):
        for f in files:
            p = os.path.join(base, f)
            z.write(p, os.path.join(prefix, os.path.relpath(p, src)))

bp, rp = os.path.join(ROOT, "packs", "BP"), os.path.join(ROOT, "packs", "RP")
for d in (bp, rp):
    for base, _, files in os.walk(d):
        for f in files:
            if f.endswith(".json"):
                json.load(open(os.path.join(base, f), encoding="utf-8"))   # valida JSON

with zipfile.ZipFile(os.path.join(OUT, "pantalla-youtube.mcaddon"), "w", zipfile.ZIP_DEFLATED) as z:
    add_dir(z, bp, "pantalla_youtube_bp")
    add_dir(z, rp, "pantalla_youtube_rp")

bpm = json.load(open(os.path.join(bp, "manifest.json")))["header"]
rpm = json.load(open(os.path.join(rp, "manifest.json")))["header"]
with zipfile.ZipFile(os.path.join(OUT, "pantalla-youtube-BDS.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    add_dir(z, bp, "behavior_packs/pantalla_youtube_bp")
    add_dir(z, rp, "resource_packs/pantalla_youtube_rp")
    z.write(os.path.join(ROOT, "bds", "permissions.json"), "config/default/permissions.json")
    z.writestr("worlds/PON_AQUI_EL_NOMBRE_DE_TU_MUNDO/world_behavior_packs.json",
               json.dumps([{"pack_id": bpm["uuid"], "version": bpm["version"]}], indent=2))
    z.writestr("worlds/PON_AQUI_EL_NOMBRE_DE_TU_MUNDO/world_resource_packs.json",
               json.dumps([{"pack_id": rpm["uuid"], "version": rpm["version"]}], indent=2))
print("out/ listo")
