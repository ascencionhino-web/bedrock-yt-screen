"""Empaqueta: .mcaddon para mundo local/Realm y un zip listo para BDS (con server-net)."""
import os, zipfile, json, copy
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
os.makedirs(OUT, exist_ok=True)
BP, RP = os.path.join(ROOT, "packs", "BP"), os.path.join(ROOT, "packs", "RP")

# UUIDs fijos del BP para BDS (distintos del BP local)
BDS_UUIDS = ["7c1e0a52-3f4b-4d8e-9a61-0b2f5c7d9e13", "a4d6b8c0-1e2f-4a3b-8c5d-6e7f8091a2b3",
             "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"]

def walk(src):
    for base, _, files in os.walk(src):
        for f in files:
            p = os.path.join(base, f)
            yield p, os.path.relpath(p, src).replace("\\", "/")

for d in (BP, RP):
    for p, _ in walk(d):
        if p.endswith(".json"):
            json.load(open(p, encoding="utf-8"))   # valida JSON

def add_pack(z, src, prefix, manifest=None):
    for p, rel in walk(src):
        if manifest is not None and rel == "manifest.json":
            z.writestr(f"{prefix}/manifest.json", json.dumps(manifest, indent=2))
        else:
            z.write(p, f"{prefix}/{rel}")

bpm = json.load(open(os.path.join(BP, "manifest.json")))
rpm = json.load(open(os.path.join(RP, "manifest.json")))
bds = copy.deepcopy(bpm)
bds["header"]["name"] = "Pantalla YouTube BDS (BP)"
bds["header"]["description"] = "Pantalla de YouTube para servidor dedicado (BDS)."
bds["header"]["uuid"] = BDS_UUIDS[0]
bds["header"]["min_engine_version"] = [1, 26, 40]
bds["modules"][0]["uuid"] = BDS_UUIDS[1]
bds["modules"][1]["uuid"] = BDS_UUIDS[2]
bds["modules"][1]["entry"] = "scripts/main_bds.js"
bds["dependencies"] = [bpm["dependencies"][0],
    {"module_name": "@minecraft/server", "version": "2.9.0"},
    {"module_name": "@minecraft/server-ui", "version": "2.0.0"},
    {"module_name": "@minecraft/server-net", "version": "1.0.0-beta"},
    {"module_name": "@minecraft/server-admin", "version": "1.0.0-beta"}]

VER = "v" + ".".join(str(x) for x in json.load(open(os.path.join(ROOT, "packs", "BP", "manifest.json")))["header"]["version"])
open(os.path.join(OUT, "VERSION.txt"), "w").write(VER)
open(os.path.join(ROOT, "bridge", "_version.py"), "w").write(f"VERSION = {VER!r}\n")   # el exe muestra su versión
with zipfile.ZipFile(os.path.join(OUT, f"pantalla-youtube-{VER}.mcaddon"), "w", zipfile.ZIP_DEFLATED) as z:
    add_pack(z, BP, "pantalla_youtube_bp")
    add_pack(z, RP, "pantalla_youtube_rp")

with zipfile.ZipFile(os.path.join(OUT, f"pantalla-youtube-BDS-{VER}.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    add_pack(z, BP, "behavior_packs/pantalla_youtube_bds_bp", bds)
    add_pack(z, RP, "resource_packs/pantalla_youtube_rp")
    z.write(os.path.join(ROOT, "bds", "permissions.json"), "config/default/permissions.json")
    w = "worlds/PON_AQUI_EL_NOMBRE_DE_TU_MUNDO/"
    z.writestr(w + "world_behavior_packs.json",
               json.dumps([{"pack_id": bds["header"]["uuid"], "version": bds["header"]["version"]}], indent=2))
    z.writestr(w + "world_resource_packs.json",
               json.dumps([{"pack_id": rpm["header"]["uuid"], "version": rpm["header"]["version"]}], indent=2))
print("out/ listo")
