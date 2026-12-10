"""Editor side: import the built FBX files into a scratch folder, print their sizes and the clips' end poses, then
delete the folder. Nothing is saved.

Arguments in unreal._uefn: {"out": <folder with the FBX files>}.
"""
import unreal

args = getattr(unreal, "_uefn", {})
OUT = args["out"]
DEST = "/Game/__UEFNCheck"
tools = unreal.AssetToolsHelpers.get_asset_tools()


def imp(name, skeleton=None, anim=False, static=False):
    t = unreal.AssetImportTask()
    t.filename = OUT + "/" + name
    t.destination_path = DEST
    t.automated = True
    t.save = False
    t.replace_existing = True
    o = unreal.FbxImportUI()
    o.import_materials = True
    o.import_textures = False
    if static:
        o.import_as_skeletal = False
        o.mesh_type_to_import = unreal.FBXImportType.FBXIT_STATIC_MESH
    else:
        o.import_as_skeletal = True
        o.mesh_type_to_import = unreal.FBXImportType.FBXIT_ANIMATION if anim else unreal.FBXImportType.FBXIT_SKELETAL_MESH
        o.import_animations = anim
        o.import_mesh = not anim
        if skeleton:
            o.skeleton = skeleton
    t.options = o
    tools.import_asset_tasks([t])
    return [unreal.load_asset(p) for p in t.imported_object_paths]


def size(b):
    return "origin (%.1f, %.1f, %.1f) cm, half-extent (%.1f, %.1f, %.1f) cm" % (
        b.origin.x, b.origin.y, b.origin.z, b.box_extent.x, b.box_extent.y, b.box_extent.z)


try:
    sk = [a for a in imp("SK_Game_RAMMP_Gen1.fbx") if isinstance(a, unreal.SkeletalMesh)][0]
    print("UEFN SK_Game: %s, %d materials" % (size(sk.get_bounds()), len(sk.materials)))
    for clip in ("CurbUp", "CurbDown"):
        for a in imp("A_RAMMP_Gen1_%s.fbx" % clip, sk.skeleton, anim=True):
            if not isinstance(a, unreal.AnimSequence):
                continue
            n = unreal.AnimationLibrary.get_num_frames(a)
            p0 = unreal.AnimationLibrary.get_bone_pose_for_frame(a, "chassis", 0, False).translation
            p1 = unreal.AnimationLibrary.get_bone_pose_for_frame(a, "chassis", n - 1, False).translation
            print("UEFN %s: %.1f s, chassis moves (%.1f, %.1f, %.1f) cm" % (clip, a.get_play_length(), p1.x - p0.x, p1.y - p0.y, p1.z - p0.z))
    for part in ("Body", "drive_wheel_l", "front_omni_l", "rear_omni_l"):
        st = [a for a in imp("Kit_Game_%s.fbx" % part, static=True) if isinstance(a, unreal.StaticMesh)][0]
        print("UEFN Kit_Game_%s: %s" % (part, size(st.get_bounds())))
finally:
    unreal.EditorAssetLibrary.delete_directory(DEST)
