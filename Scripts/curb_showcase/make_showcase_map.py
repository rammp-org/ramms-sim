"""Build the curb showcase map, /Game/Maps/Showcase/Map_CurbShowcase, from showcase_course.py.

    UnrealEditor-Cmd Ramms.uproject -run=pythonscript -script="Scripts/curb_showcase/make_showcase_map.py"

(or inside a running editor through Scripts/editor_remote_exec.py --file). Run make_showcase_input.py first: the game
mode loads the showcase's keys from it.

The map names no robot. It is built from an empty level, as the curb test maps are (Scripts/curb_maps/make_curb_maps.py):
  - WorldSettings' GameMode Override: the C++ ARammsShowcaseGameMode (ARammsRobotGameMode, started at a station);
  - an AMjManager with no scene option set: each robot's own MJCF <option> is adopted as it attaches;
  - the grass ground and every station's pads: engine cubes, static in MuJoCo (MjQuickConvert);
  - for each station an ARammsShowcaseStation at the robot's start, its ARammsShowcaseCameras, and a title sign (no
    collision, off the path, so neither a robot's step detection nor MuJoCo sees it);
  - a PlayerStart at the first station, the lights and the sky.
Its materials (/Game/Maps/Showcase/Materials) are made first: one surface material that tiles its textures in world
space, so a stretched cube is not a stretched texture, and an instance per surface over committed Megascans textures.

Checked before it is kept: line traces from above find each station's surfaces where showcase_course says they are,
and the saved map references no content of the optional private plugin.
"""

import importlib
import os
import sys
import time

import unreal

HERE = os.path.join(unreal.Paths.project_dir(), "Scripts", "curb_showcase")
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import showcase_course as sc  # noqa: E402

importlib.reload(sc.ct)
importlib.reload(sc.lt)
importlib.reload(sc)

MATERIALS = "/Game/Maps/Showcase/Materials"
SURFACE = MATERIALS + "/M_ShowcaseSurface"
MEGASCANS = "/Game/Fab/Megascans/Surfaces"
# role: (instance, Megascans surface folder, texture id, metres a tile spans, tint)
SURFACES = {
    sc.ROAD: ("MI_Showcase_Road", "Road_Asphalt_rh0ribp0", "rh0ribp0", 3.0, (0.85, 0.85, 0.85)),
    sc.WALK: ("MI_Showcase_Walk", "Concrete_Slab_vmcxajwfw", "vmcxajwfw", 1.5, (1.0, 1.0, 1.0)),
    sc.LANE: ("MI_Showcase_Lane", "Smooth_Concrete_ugkjbgplw", "ugkjbgplw", 2.0, (1.0, 1.0, 1.0)),
    sc.GRASS: ("MI_Showcase_Grass", "Lawn_Grass_tkynejer", "tkynejer", 4.0, (0.9, 1.0, 0.9)),
}
SIGN_BOARD = (0.80, 0.84, 0.90)  # pale: daylight washes out a dark board
SIGN_TEXT = (20, 34, 70)  # dark blue
SIGN_POST = (0.35, 0.35, 0.35)
TRACE_TOLERANCE_CM = 0.2
PRIVATE_ROOT = "/" + "Ramms" + "PrivateAssets"  # assembled so the literal is not in this file

les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
EAL = unreal.EditorAssetLibrary
AT = unreal.AssetToolsHelpers.get_asset_tools()
MEL = unreal.MaterialEditingLibrary

if ues.get_game_world() is not None:
    les.editor_request_end_play()
    raise RuntimeError("PIE was running -- stopped it; run this again")


def log(s):
    unreal.log("[showcase_map] " + s)


def vec(t):
    return unreal.Vector(float(t[0]), float(t[1]), float(t[2]))


def load(path):
    o = unreal.load_object(None, "%s.%s" % (path, path.rsplit("/", 1)[-1]))
    if o is None:
        raise RuntimeError("could not load %s" % path)
    return o


def add_component(actor, cls, name):
    h = sds.k2_gather_subobject_data_for_instance(actor)[0]
    new_h, fail = sds.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=h, new_class=cls))
    o = unreal.SubobjectDataBlueprintFunctionLibrary.get_associated_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(new_h))
    if not o:
        raise RuntimeError("could not add %s to %s: %s" % (name, actor.get_actor_label(), fail))
    sds.rename_subobject(new_h, unreal.Text(name))
    return o


# --- materials -----------------------------------------------------------------------------------------------------------

def sampler_type(texture):
    c = texture.get_editor_property("compression_settings")
    if c == unreal.TextureCompressionSettings.TC_NORMALMAP:
        return unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL
    if c == unreal.TextureCompressionSettings.TC_MASKS:
        return unreal.MaterialSamplerType.SAMPLERTYPE_MASKS
    return unreal.MaterialSamplerType.SAMPLERTYPE_COLOR if texture.get_editor_property("srgb") else unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR


def textures(folder, tid):
    base = "%s/%s/Medium/%s_tier_2/Textures" % (MEGASCANS, folder, tid)
    out = {}
    for kind in ("B", "N", "ORM"):
        path = "%s/T_%s_2K_%s" % (base, tid, kind)
        if not EAL.does_asset_exist(path):
            # Not every surface keeps its textures under Medium/<id>_tier_2/Textures: find it by name.
            hits = [a for a in EAL.list_assets("%s/%s" % (MEGASCANS, folder), recursive=True) if a.split(".")[0].endswith("/T_%s_2K_%s" % (tid, kind))]
            if not hits:
                raise RuntimeError("no texture T_%s_2K_%s under %s/%s" % (tid, kind, MEGASCANS, folder))
            path = hits[0].split(".")[0]
        out[kind] = load(path)
    return out


def mask(m, channels, x, y):
    node = MEL.create_material_expression(m, unreal.MaterialExpressionComponentMask, x, y)
    for c in "rgba":
        node.set_editor_property(c, c in channels)
    return node


def surface_material(defaults):
    """M_ShowcaseSurface: base colour, normal and ORM textures tiled in world space, TileCm a tile, the colour tinted.

    A face that looks up (or down) samples at world (x, y); a side samples at (x + y, z), so a curb's face and a pad's
    edge are tiled too rather than one texel stretched down them. The two blend over a narrow band of the normal's
    z, which only a steep ramp's top would reach."""
    if EAL.does_asset_exist(SURFACE):
        EAL.delete_asset(SURFACE)
    m = AT.create_asset(SURFACE.rsplit("/", 1)[-1], MATERIALS, unreal.Material, unreal.MaterialFactoryNew())
    wp = MEL.create_material_expression(m, unreal.MaterialExpressionWorldPosition, -2000, 0)
    top = mask(m, "rg", -1800, -100)
    MEL.connect_material_expressions(wp, "", top, "")
    px, py, pz = mask(m, "r", -1800, 60), mask(m, "g", -1800, 160), mask(m, "b", -1800, 260)
    for node in (px, py, pz):
        MEL.connect_material_expressions(wp, "", node, "")
    along = MEL.create_material_expression(m, unreal.MaterialExpressionAdd, -1600, 100)
    MEL.connect_material_expressions(px, "", along, "A")
    MEL.connect_material_expressions(py, "", along, "B")
    side = MEL.create_material_expression(m, unreal.MaterialExpressionAppendVector, -1450, 160)
    MEL.connect_material_expressions(along, "", side, "A")
    MEL.connect_material_expressions(pz, "", side, "B")
    normal = MEL.create_material_expression(m, unreal.MaterialExpressionVertexNormalWS, -1800, 420)
    nz = mask(m, "b", -1650, 420)
    MEL.connect_material_expressions(normal, "", nz, "")
    up = MEL.create_material_expression(m, unreal.MaterialExpressionAbs, -1500, 420)
    MEL.connect_material_expressions(nz, "", up, "")
    band = MEL.create_material_expression(m, unreal.MaterialExpressionSubtract, -1350, 420)
    band.set_editor_property("const_b", 0.6)
    MEL.connect_material_expressions(up, "", band, "A")
    steep = MEL.create_material_expression(m, unreal.MaterialExpressionMultiply, -1200, 420)
    steep.set_editor_property("const_b", 10.0)
    MEL.connect_material_expressions(band, "", steep, "A")
    alpha = MEL.create_material_expression(m, unreal.MaterialExpressionSaturate, -1050, 420)
    MEL.connect_material_expressions(steep, "", alpha, "")
    world_uv = MEL.create_material_expression(m, unreal.MaterialExpressionLinearInterpolate, -1250, 60)
    MEL.connect_material_expressions(side, "", world_uv, "A")
    MEL.connect_material_expressions(top, "", world_uv, "B")
    MEL.connect_material_expressions(alpha, "", world_uv, "Alpha")
    tile = MEL.create_material_expression(m, unreal.MaterialExpressionScalarParameter, -1250, 260)
    tile.set_editor_property("parameter_name", "TileCm")
    tile.set_editor_property("default_value", 200.0)
    uv = MEL.create_material_expression(m, unreal.MaterialExpressionDivide, -1000, 60)
    MEL.connect_material_expressions(world_uv, "", uv, "A")
    MEL.connect_material_expressions(tile, "", uv, "B")
    samples = {}
    for i, (kind, name) in enumerate((("B", "BaseColorTex"), ("N", "NormalTex"), ("ORM", "OrmTex"))):
        t = MEL.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -700, -250 + 300 * i)
        t.set_editor_property("parameter_name", name)
        t.set_editor_property("texture", defaults[kind])
        t.set_editor_property("sampler_type", sampler_type(defaults[kind]))
        MEL.connect_material_expressions(uv, "", t, "UVs")
        samples[kind] = t
    tint = MEL.create_material_expression(m, unreal.MaterialExpressionVectorParameter, -700, -450)
    tint.set_editor_property("parameter_name", "Tint")
    tint.set_editor_property("default_value", unreal.LinearColor(1.0, 1.0, 1.0, 1.0))
    colour = MEL.create_material_expression(m, unreal.MaterialExpressionMultiply, -300, -300)
    MEL.connect_material_expressions(samples["B"], "RGB", colour, "A")
    MEL.connect_material_expressions(tint, "", colour, "B")
    MEL.connect_material_property(colour, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(samples["N"], "RGB", unreal.MaterialProperty.MP_NORMAL)
    MEL.connect_material_property(samples["ORM"], "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    MEL.connect_material_property(samples["ORM"], "G", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(m)
    EAL.save_loaded_asset(m)
    return m


def instance(name, parent):
    path = "%s/%s" % (MATERIALS, name)
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    mi = AT.create_asset(name, MATERIALS, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    MEL.set_material_instance_parent(mi, parent)
    return mi


def make_materials():
    if not EAL.does_directory_exist(MATERIALS):
        EAL.make_directory(MATERIALS)
    road = SURFACES[sc.ROAD]
    parent = surface_material(textures(road[1], road[2]))
    out = {}
    for role, (name, folder, tid, tile_m, tint) in SURFACES.items():
        mi = instance(name, parent)
        tex = textures(folder, tid)
        MEL.set_material_instance_texture_parameter_value(mi, "BaseColorTex", tex["B"])
        MEL.set_material_instance_texture_parameter_value(mi, "NormalTex", tex["N"])
        MEL.set_material_instance_texture_parameter_value(mi, "OrmTex", tex["ORM"])
        MEL.set_material_instance_scalar_parameter_value(mi, "TileCm", tile_m * 100.0)
        MEL.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(tint[0], tint[1], tint[2], 1.0))
        EAL.save_loaded_asset(mi)
        out[role] = mi
    shape = load("/Engine/BasicShapes/BasicShapeMaterial")
    for role, name, colour in (("sign", "MI_Showcase_Sign", SIGN_BOARD), ("post", "MI_Showcase_Post", SIGN_POST)):
        mi = instance(name, shape)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(colour[0], colour[1], colour[2], 1.0))
        EAL.save_loaded_asset(mi)
        out[role] = mi
    log("materials: %s" % ", ".join(sorted(out)))
    return out


# --- the level ---------------------------------------------------------------------------------------------------------

CUBE = load("/Engine/BasicShapes/Cube")
CYLINDER = load("/Engine/BasicShapes/Cylinder")


def box(label, centre, size, material, x_axis=None, z_axis=None):
    """A static, quick-converted box: the engine cube (100 cm, pivot centred) scaled to `size` cm."""
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, vec(centre))
    a.set_actor_label(label)
    a.static_mesh_component.set_static_mesh(CUBE)
    a.static_mesh_component.set_material(0, material)
    # Movable although static in MuJoCo: URLab writes a transform to every converted body each step.
    a.static_mesh_component.set_mobility(unreal.ComponentMobility.MOVABLE)
    if x_axis is not None:
        a.set_actor_rotation(unreal.MathLibrary.make_rot_from_xz(vec(x_axis), vec(z_axis)), False)
    a.set_actor_scale3d(unreal.Vector(size[0] / 100.0, size[1] / 100.0, size[2] / 100.0))
    qc = add_component(a, unreal.MjQuickConvertComponent, "MjQuickConvert")
    qc.set_editor_property("static", True)
    if (a.get_actor_location() - vec(centre)).length() > 0.01:
        raise RuntimeError("%s landed at %s, not %s" % (label, a.get_actor_location(), centre))
    a.set_folder_path("Course/Pads")
    return a


def scenery(label, mesh, centre, size, material, rotation, folder):
    """A mesh for looks only: no collision, not in MuJoCo."""
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, vec(centre), rotation)
    a.set_actor_label(label)
    smc = a.static_mesh_component
    smc.set_static_mesh(mesh)
    smc.set_material(0, material)
    smc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    smc.set_collision_profile_name("NoCollision")
    a.set_actor_scale3d(unreal.Vector(size[0] / 100.0, size[1] / 100.0, size[2] / 100.0))
    a.set_folder_path(folder)
    return a


def level_basics(world, mats):
    ws = world.get_world_settings()
    gm = unreal.load_class(None, sc.GAME_MODE)
    if gm is None:
        raise RuntimeError("no %s: build RammsEditor with the showcase first" % sc.GAME_MODE)
    ws.set_editor_property("default_game_mode", gm)
    if ws.get_editor_property("default_game_mode") != gm:
        raise RuntimeError("the game mode override did not take")
    manager = eas.spawn_actor_from_class(unreal.AMjManager, unreal.Vector(-400.0, -400.0, sc.FLOOR_TOP_Z))
    manager.set_actor_label("MjManager")
    option = manager.get_editor_property("scene_option")
    set_by_map = [f for f in ("timestep", "impratio", "cone") if option.get_editor_property(f) is not None]
    if set_by_map:
        raise RuntimeError("a new AMjManager came with %s set: the robots' own options would not be adopted" % set_by_map)
    centre, size = sc.ground()
    box("Ground", centre, size, mats[sc.GRASS]).set_folder_path("Course")
    sun = eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 0), unreal.Rotator(-110.0, -38.0, -20.0))
    sun.set_actor_label("DirectionalLight")
    sun.light_component.set_editor_property("atmosphere_sun_light", True)
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 0))
    sky.set_actor_label("SkyLight")
    sky.light_component.set_editor_property("real_time_capture", True)
    for cls, label in ((unreal.SkyAtmosphere, "SkyAtmosphere"), (unreal.ExponentialHeightFog, "ExponentialHeightFog"),
                       (unreal.VolumetricCloud, "VolumetricCloud")):
        eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0)).set_actor_label(label)
    for a in (manager, sun, sky):
        a.set_folder_path("Lighting" if a is not manager else "Simulation")


def rot_xz(x_axis, z_axis):
    return unreal.MathLibrary.make_rot_from_xz(vec(x_axis), vec(z_axis))


def look_at(frm, to):
    return unreal.MathLibrary.find_look_at_rotation(vec(frm), vec(to))


def station_actors(s, mats, station_cls, camera_cls):
    folder = "Course/%d_%s" % (s.order, s.id)
    for label, centre, x_axis, z_axis, size, material in s.boxes():
        box(label, centre, size, mats[material], x_axis, z_axis).set_folder_path(folder + "/Pads")
    cams = []
    for c in s.cameras():
        cam = eas.spawn_actor_from_class(camera_cls, vec(c["location"]), look_at(c["location"], c["look_at"]))
        cam.set_actor_label("%s_Camera_%s" % (s.id, c["label"].replace(" ", "")))
        cam.set_editor_property("label", unreal.Text(c["label"]))
        cam.set_editor_property("active_from", float(c["active_from"]))
        cam.set_editor_property("active_to", float(c["active_to"]))
        cam.set_editor_property("dolly_offset", vec(c["dolly_offset"]))
        cam.set_editor_property("dolly_seconds", float(c["dolly_seconds"]))
        cam.set_folder_path(folder + "/Cameras")
        cams.append(cam)
    loc, x_axis, z_axis = s.start()
    st = eas.spawn_actor_from_class(station_cls, vec(loc), rot_xz(x_axis, z_axis))
    st.set_actor_label("Station_%d_%s" % (s.order, s.id))
    st.set_editor_property("station_id", s.id)
    st.set_editor_property("order", s.order)
    st.set_editor_property("title", unreal.Text(s.title))
    st.set_editor_property("caption", unreal.Text(s.caption))
    st.set_editor_property("cameras", cams)
    st.set_folder_path(folder)
    # The title sign: a post, a board and its words, facing back down the path; looks only.
    (sx, sy, sz), yaw, text = s.sign()
    rot = unreal.Rotator(0.0, 0.0, yaw)  # roll, pitch, yaw
    scenery("%s_SignPost" % s.id, CYLINDER, (sx, sy, sz + 110.0), (12.0, 12.0, 220.0), mats["post"], rot, folder + "/Sign")
    scenery("%s_SignBoard" % s.id, CUBE, (sx, sy, sz + 230.0), (6.0, 260.0, 70.0), mats["sign"], rot, folder + "/Sign")
    words = eas.spawn_actor_from_class(unreal.TextRenderActor, unreal.Vector(sx, sy, sz + 230.0), rot)
    words.set_actor_label("%s_SignText" % s.id)
    tr = words.text_render
    tr.set_editor_property("text", unreal.Text(text))
    tr.set_editor_property("world_size", 34.0)
    tr.set_editor_property("horizontal_alignment", unreal.HorizTextAligment.EHTA_CENTER)
    tr.set_editor_property("vertical_alignment", unreal.VerticalTextAligment.EVRTA_TEXT_CENTER)
    tr.set_editor_property("text_render_color", unreal.Color(r=SIGN_TEXT[0], g=SIGN_TEXT[1], b=SIGN_TEXT[2], a=255))
    tr.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    # In front of the board (its +X faces back down the path).
    fwd = unreal.MathLibrary.get_forward_vector(rot)
    words.set_actor_location(unreal.Vector(sx, sy, sz + 230.0) + fwd * 4.0, False, False)
    words.set_folder_path(folder + "/Sign")
    return st


def surface_by_trace(world, x, y):
    start = unreal.Vector(x, y, sc.FLOOR_TOP_Z + 1500.0)
    end = unreal.Vector(x, y, sc.FLOOR_TOP_Z - 100.0)
    hit = unreal.SystemLibrary.line_trace_single(world, start, end, unreal.TraceTypeQuery.ECC_VISIBILITY,
                                                 False, [], unreal.DrawDebugTrace.NONE, True)
    if hit is None:
        return None
    hit = hit[0] if isinstance(hit, tuple) else hit
    return hit.to_tuple()[4].z


def check_public(path):
    """No private-plugin content in the saved map: neither in its dependencies nor anywhere in its bytes."""
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    options = unreal.AssetRegistryDependencyOptions()
    options.set_editor_property("include_hard_package_references", True)
    options.set_editor_property("include_soft_package_references", True)
    deps = registry.get_dependencies(path, options) or []
    private = sorted(str(d) for d in deps if str(d).startswith(PRIVATE_ROOT))
    if private:
        raise RuntimeError("%s references private content: %s" % (path, ", ".join(private)))
    filename = unreal.Paths.convert_relative_path_to_full(
        os.path.join(unreal.Paths.project_content_dir(), path[len("/Game/"):] + ".umap"))
    with open(filename, "rb") as f:
        data = f.read()
    if PRIVATE_ROOT.encode() in data or PRIVATE_ROOT.encode("utf-16-le") in data:
        raise RuntimeError("%s holds the private plugin's path" % filename)
    return len(deps)


def build():
    bad = sc.overlaps()
    if bad:
        raise RuntimeError("stations too close: %s" % bad)
    mats = make_materials()
    station_cls = unreal.load_class(None, "/Script/Ramms.RammsShowcaseStation")
    camera_cls = unreal.load_class(None, "/Script/Ramms.RammsShowcaseCamera")
    if station_cls is None or camera_cls is None:
        raise RuntimeError("no showcase station / camera classes: build RammsEditor with the showcase first")

    scratch = "/Temp/ShowcaseMapAuthoring_%d" % int(time.time() * 1000)
    les.new_level(scratch)
    unreal.SystemLibrary.collect_garbage()
    world = ues.get_editor_world()
    if world.get_path_name() != "%s.%s" % (scratch, scratch.rsplit("/", 1)[-1]):
        raise RuntimeError("new_level did not open %s: the editor is on %s" % (scratch, world.get_path_name()))
    level_basics(world, mats)
    for s in sc.STATIONS:
        station_actors(s, mats, station_cls, camera_cls)
    loc, x_axis, z_axis = sc.STATIONS[0].start()
    start = eas.spawn_actor_from_class(unreal.PlayerStart, vec(loc), rot_xz(x_axis, z_axis))
    start.set_actor_label("PlayerStart")

    problems, traces = [], 0
    for s in sc.STATIONS:
        for label, x, y, want in s.probes():
            got = surface_by_trace(world, x, y)
            traces += 1
            if got is None or abs(got - want) > TRACE_TOLERANCE_CM:
                problems.append("%s %s (%.0f, %.0f): traced %s, expected %.2f" % (s.id, label, x, y, got, want))
    if problems:
        raise RuntimeError("the map's surfaces are not the course's: %s" % "; ".join(problems))

    if EAL.does_asset_exist(sc.MAP):
        unreal.SystemLibrary.collect_garbage()
    if not unreal.EditorLoadingAndSavingUtils.save_map(world, sc.MAP):
        raise RuntimeError("could not save %s" % sc.MAP)
    deps = check_public(sc.MAP)
    log("%s: %d stations, %d traces within %.1f cm, %d dependencies, none private"
        % (sc.MAP, len(sc.STATIONS), traces, TRACE_TOLERANCE_CM, deps))
    les.new_level("/Temp/ShowcaseMapDone_%d" % int(time.time() * 1000))
    unreal.SystemLibrary.collect_garbage()


build()
