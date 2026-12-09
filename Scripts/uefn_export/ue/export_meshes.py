"""Editor side: export every mesh a recording shows, as glTF, for the Blender build.

Arguments in unreal._uefn: {"recording": <recording.json>, "out": <folder>}. Writes <out>/<mesh name>.glb.

Meshes whose own materials are real (the seat, mounts and sensors) are exported with their materials baked to
glTF; the simulated robot's per-geom meshes take their colours at runtime, so those are exported bare and coloured
in Blender. The baked export needs a renderer: run it in a full editor, not a commandlet, with the GLTFExporter
plugin on (-EnablePlugins=GLTFExporter on the editor's command line leaves Ramms.uproject alone).
"""
import json
import os

import unreal

args = getattr(unreal, "_uefn", {})
rec = json.load(open(args["recording"], encoding="utf-8"))
out = args["out"]
os.makedirs(out, exist_ok=True)
# The base's own skeletal mesh is exported too: its materials give the base parts' colours, by material name.
BASE = "/RammsAssets/Robots/RAMMP/Base/SkeletalMeshes/rammp_gen1"
paths = sorted({c["mesh"].split(".")[0] for c in rec["components"] if c["mesh"] and not c["mesh"].startswith("/Engine/")}) + [BASE]
done = 0
for path in paths:
    asset = unreal.load_asset(path)
    if asset is None:
        unreal.log_warning("UEFN: no asset " + path)
        continue
    o = unreal.GLTFExportOptions()
    bake = not path.startswith("/Game/MuJoCoImports/")
    o.bake_material_inputs = unreal.GLTFMaterialBakeMode.USE_MESH_DATA if bake else unreal.GLTFMaterialBakeMode.DISABLED
    if bake:
        o.default_material_bake_size = unreal.GLTFMaterialBakeSize(256, 256, False)
    unreal.GLTFExporter.export_to_gltf(asset, os.path.join(out, asset.get_name() + ".glb"), o, set())
    done += 1
print("UEFN exported %d meshes to %s" % (done, out))
