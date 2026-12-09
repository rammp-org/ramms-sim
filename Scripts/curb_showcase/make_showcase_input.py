"""Write the curb showcase's keys: /Game/Input/Showcase/DA_RammsInput_Showcase and the actions and mapping context it
names.

    UnrealEditor-Cmd Ramms.uproject -run=pythonscript -script="Scripts/curb_showcase/make_showcase_input.py"

ARammsShowcaseGameMode gives the robot it starts a second URammsControlInputComponent with this map, beside the
robot's own, so no robot's input assets change:

    9   showcase.prev    the previous station
    0   showcase.next    the next station
    8   showcase.camera  the next view: Robot, Auto, then each of the station's cameras

These keys are free in IMC_RammsRobot (PageUp / PageDown are the power loss and its restore). The gamepad has no free
button, so the showcase has none on it: its HUD tab and the tray's Previous / Next buttons work with a pad's pointer,
a mouse or touch.
"""

import unreal

EAL = unreal.EditorAssetLibrary
AT = unreal.AssetToolsHelpers.get_asset_tools()
ROOT = "/Game/Input/Showcase"
ACTIONS = ROOT + "/Actions"
KEYS = (
    ("IA_Showcase_PrevStation", "Nine", "showcase.prev"),
    ("IA_Showcase_NextStation", "Zero", "showcase.next"),
    ("IA_Showcase_View", "Eight", "showcase.camera"),
)


def log(s):
    unreal.log("[showcase_input] " + s)


def ensure_dir(path):
    if not EAL.does_directory_exist(path):
        EAL.make_directory(path)


def key(name):
    k = unreal.Key()
    k.set_editor_property("key_name", name)
    return k


def action(name):
    path = ACTIONS + "/" + name
    ia = EAL.load_asset(path) if EAL.does_asset_exist(path) else AT.create_asset(name, ACTIONS, unreal.InputAction, unreal.InputAction_Factory())
    ia.set_editor_property("value_type", unreal.InputActionValueType.BOOLEAN)
    EAL.save_loaded_asset(ia)
    return ia


def set_mappings(imc, maps):
    # UE 5.7 moved a context's mappings into DefaultKeyMappings (see Scripts/pie_tests/base_component/make_input_assets.py).
    data = imc.get_editor_property("default_key_mappings")
    data.set_editor_property("mappings", maps)
    imc.set_editor_property("default_key_mappings", data)
    imc.set_editor_property("mappings", [])


def main():
    ensure_dir(ROOT)
    ensure_dir(ACTIONS)
    path = ROOT + "/IMC_RammsShowcase"
    imc = EAL.load_asset(path) if EAL.does_asset_exist(path) else AT.create_asset("IMC_RammsShowcase", ROOT, unreal.InputMappingContext, unreal.InputMappingContext_Factory())
    maps, bindings = [], []
    for name, key_name, control in KEYS:
        ia = action(name)
        m = unreal.EnhancedActionKeyMapping()
        m.set_editor_property("action", ia)
        m.set_editor_property("key", key(key_name))
        maps.append(m)
        b = unreal.RammsControlInputBinding()
        b.set_editor_property("action", ia)
        b.set_editor_property("mode", unreal.RammsControlInputMode.ACTION)
        b.set_editor_property("control_id", control)
        bindings.append(b)
    set_mappings(imc, maps)
    EAL.save_loaded_asset(imc)

    path = ROOT + "/DA_RammsInput_Showcase"
    if EAL.does_asset_exist(path):
        da = EAL.load_asset(path)
    else:
        f = unreal.DataAssetFactory()
        f.set_editor_property("data_asset_class", unreal.RammsControlInputMap)
        da = AT.create_asset("DA_RammsInput_Showcase", ROOT, unreal.RammsControlInputMap, f)
    da.set_editor_property("mapping_context", imc)
    da.set_editor_property("priority", 1)
    da.set_editor_property("bindings", bindings)
    EAL.save_loaded_asset(da)
    log("%s: %s" % (path, ", ".join("%s -> %s" % (k, c) for _, k, c in KEYS)))


main()
