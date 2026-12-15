"""Empaqueta Pantalla PC: .mcaddon para mundo local/Realm."""
import os, zipfile, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
os.makedirs(OUT, exist_ok=True)
BP, RP = os.path.join(ROOT, "packs", "BP"), os.path.join(ROOT, "packs", "RP")

def walk(src):
    for base, _, files in os.walk(src):
        for f in files:
            p = os.path.join(base, f)
            yield p, os.path.relpath(p, src).replace("\\", "/")

for d in (BP, RP):
    for p, _ in walk(d):
        if p.endswith(".json"):
            json.load(open(p, encoding="utf-8"))   # valida JSON

def add_pack(z, src, prefix):
    for p, rel in walk(src):
        if rel == "scripts/main_bds.js":
            continue
        z.write(p, f"{prefix}/{rel}")

VER = "v" + ".".join(str(x) for x in json.load(open(os.path.join(BP, "manifest.json")))["header"]["version"])
open(os.path.join(OUT, "VERSION.txt"), "w").write(VER)
open(os.path.join(ROOT, "bridge", "_version.py"), "w").write(f"VERSION = {VER!r}\n")
with zipfile.ZipFile(os.path.join(OUT, f"pantalla-pc-{VER}.mcaddon"), "w", zipfile.ZIP_DEFLATED) as z:
    add_pack(z, BP, "pantalla_pc_bp")
    add_pack(z, RP, "pantalla_pc_rp")
print("out/ listo", VER)
