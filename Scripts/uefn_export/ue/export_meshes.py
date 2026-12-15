"""Editor side: export every mesh a recording shows, as glTF, for the Blender build.

Arguments in unreal._uefn: {"recording": <recording.json>, "out": <folder>}. Writes <out>/<key>.glb, the key from
mesh_keys().

Meshes whose own materials are real (the seat, mounts and sensors) are exported with their materials baked to
glTF; the simulated robot's per-geom meshes take their colours at runtime, so those are exported bare and coloured
in Blender. The baked export needs a renderer: run it in a full editor, not a commandlet, with the GLTFExporter
plugin on (-EnablePlugins=GLTFExporter on the editor's command line leaves Ramms.uproject alone).
"""
import json
import os

import unreal


def mesh_keys(meshes):
    """A file name for each mesh asset path: its asset name, or, where two assets share a name (URLab shortens long
    ones), its geom folder (<geom>__<material>). The same in ue/export_meshes.py and blender/assemble.py."""
    paths = sorted({m.split(".")[0] for m in meshes if m and not m.startswith("/Engine/")})
    names = [p.split("/")[-1] for p in paths]
    return {p: (p.split("/")[-3] if names.count(n) > 1 else n) for p, n in zip(paths, names)}


args = getattr(unreal, "_uefn", {})
rec = json.load(open(args["recording"], encoding="utf-8"))
out = args["out"]
os.makedirs(out, exist_ok=True)
# The base's own skeletal mesh is exported too: its materials give the base parts' colours, by material name.
BASE = "/RammsAssets/Robots/RAMMP/Base/SkeletalMeshes/rammp_gen1"
keys = mesh_keys([c["mesh"] for c in rec["components"]])
keys[BASE] = BASE.split("/")[-1]
done = 0
for path, key in sorted(keys.items()):
    asset = unreal.load_asset(path)
    if asset is None:
        unreal.log_warning("UEFN: no asset " + path)
        continue
    o = unreal.GLTFExportOptions()
    bake = not path.startswith("/Game/MuJoCoImports/")
    o.bake_material_inputs = unreal.GLTFMaterialBakeMode.USE_MESH_DATA if bake else unreal.GLTFMaterialBakeMode.DISABLED
    if bake:
        o.default_material_bake_size = unreal.GLTFMaterialBakeSize(256, 256, False)
    unreal.GLTFExporter.export_to_gltf(asset, os.path.join(out, key + ".glb"), o, set())
    done += 1
print("UEFN exported %d meshes to %s" % (done, out))
