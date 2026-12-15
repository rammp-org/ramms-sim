"""Editor side: the sim HUD's theme asset, made from the code-built Sim look, and a diff against that look.

    UnrealEditor-Cmd Ramms.uproject -run=pythonscript -script="<this file>" -unattended -nullrhi
        RAMMS_THEME_ACTION=make  create /Game/UI/Themes/UI_RammsSimTheme (refuses to replace an existing asset)
        RAMMS_THEME_ACTION=diff  (default) list where the asset differs from the code-built Sim look

The code-built look is what the HUD shows with no theme asset: URammsUIStyle::CreateSimTheme over the plugin's
UI_DarkTheme (its fonts), as URammsControlHUDSubsystem derives it. "make" duplicates UI_DarkTheme and applies the
Sim look to it, which is the same thing, saved; "diff" says what an edited asset has moved away from it.
"""
import os
import warnings

import unreal

SOURCE = "/RammsUI/UI/UI_DarkTheme"
ASSET = "/Game/UI/Themes/UI_RammsSimTheme"


def code_built():
    """The Sim look over SOURCE's fonts, as the HUD builds it with no Sim theme asset (transient)."""
    style = unreal.new_object(unreal.RammsUIStyle)
    unreal.RammsThemeLibrary.copy_theme(unreal.load_asset(SOURCE), style)
    style.apply_sim_look()
    return style


def leaves(value, path):
    """(path, text) for every leaf of a property value, structs walked into."""
    if isinstance(value, unreal.StructBase):
        fields = [f for f in dir(value) if not f.startswith("_") and not callable(getattr(value, f, None))]
        walked = False
        for f in fields:
            try:
                sub = value.get_editor_property(f)
            except Exception:
                SKIPPED.add(path + "." + f)   # not an editor property (a method or a deprecated alias): said below
                continue
            walked = True
            yield from leaves(sub, path + "." + f)
        if walked:
            return
        yield path, value.export_text()
        return
    yield path, str(value)


SKIPPED = set()
# URammsUIStyle's properties (Python cannot list a class's properties): a new one must be added here, or the
# diff does not see it. Checked below against the asset: every one must read.
PROPERTIES = ["StyleName", "HudLook", "Colors", "Typography", "Spacing", "Border", "ScrollBar", "Slider", "CheckBox", "Hud",
              "ColorPicker", "Interaction", "FadeInCurve", "FadeOutCurve", "SlideCurve", "ScaleCurve",
              "ExpandCollapseCurve"]


def diff(a, b):
    out = []
    for p in PROPERTIES:
        la = dict(leaves(a.get_editor_property(p), p))
        lb = dict(leaves(b.get_editor_property(p), p))
        for k in sorted(set(la) | set(lb)):
            if la.get(k) != lb.get(k):
                out.append((k, lb.get(k), la.get(k)))
    return out


warnings.simplefilter("ignore", DeprecationWarning)
action = os.environ.get("RAMMS_THEME_ACTION", "diff")
if action == "make":
    if unreal.EditorAssetLibrary.does_asset_exist(ASSET):
        raise SystemExit("RAMMS theme: %s exists already; delete it first to make it again" % ASSET)
    asset = unreal.RammsThemeLibrary.duplicate_theme_as_asset(unreal.load_asset(SOURCE), ASSET[len("/Game/"):])
    if asset is None:
        raise SystemExit("RAMMS theme: could not create " + ASSET)
    asset.apply_sim_look()
    unreal.EditorAssetLibrary.save_loaded_asset(asset, only_if_is_dirty=False)
    unreal.log("RAMMS theme: made %s" % ASSET)
asset = unreal.load_asset(ASSET)
if asset is None:
    raise SystemExit("RAMMS theme: no asset " + ASSET)
for p in PROPERTIES:
    asset.get_editor_property(p)   # raises for a name that is not one: the list is out of date
changes = diff(asset, code_built())
if SKIPPED:
    unreal.log("RAMMS theme: not compared (not editor properties): %s" % ", ".join(sorted(SKIPPED)))
for path, was, now in changes:
    unreal.log("RAMMS theme: %s: %s -> %s" % (path, was, now))
unreal.log("RAMMS theme: %s differs from the code-built Sim look in %d values" % (ASSET, len(changes)))
