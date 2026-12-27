"""A robot as it stands in Unreal, for robot_host: every property of its components and their data tables, in robot.json.

Runs in the editor, with the robot's level playing: export_robot.py does all of it. By hand, before the robot has moved:

    python Scripts/editor_remote_exec.py --file mujoco/robot_host/record_robot.py

It goes to Saved/RobotHost/<the robot's name>/robot.json, beside which its model belongs (Scripts/headless/export_scene.py <that folder>).
A private robot's record has its geometry, masses and settings: keep it out of this repository.
"""

import json
import os

import unreal


def plain(v):
    """A property's value as JSON can hold it. A struct stays as the text Unreal exports."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, unreal.EnumBase):
        return {"enum": type(v).__name__, "name": v.name}
    if isinstance(v, (unreal.Name, unreal.Text)):
        return str(v)
    if isinstance(v, unreal.StructBase):
        return {"struct": type(v).__name__, "text": v.export_text()}
    if isinstance(v, (unreal.Array, unreal.FixedArray, unreal.Set)):
        return [plain(x) for x in v]
    if isinstance(v, unreal.Map):
        return {"map": [[plain(k), plain(x)] for k, x in v.items()]}
    if isinstance(v, unreal.DataTable):
        return {"table": v.get_path_name()}
    if isinstance(v, unreal.Object):
        return {"object": v.get_name(), "class": v.get_class().get_name(), "path": v.get_path_name()}
    return {"other": type(v).__name__}


def rows(table):
    """A data table's rows, as Unreal's own JSON export has them."""
    found = unreal.DataTableFunctionLibrary.export_data_table_to_json_string(table)
    text = found if isinstance(found, str) else next(x for x in found if isinstance(x, str))
    return json.loads(text)


def record(pawn, tables):
    out = {"name": pawn.get_name(), "class": pawn.get_class().get_path_name(), "components": []}
    for c in pawn.get_components_by_class(unreal.ActorComponent):
        if isinstance(c, unreal.SceneComponent):
            continue
        props = {}
        for name in sorted({n for t in type(c).__mro__ for n in t.__dict__}):
            if name.startswith("_") or callable(getattr(type(c), name, None)):
                continue
            try:
                v = c.get_editor_property(name)
            except Exception:                     # a method, or one that cannot be read
                continue
            props[name] = plain(v)
            if isinstance(v, unreal.DataTable) and v.get_path_name() not in tables:
                tables[v.get_path_name()] = rows(v)
        out["components"].append({"name": c.get_name(), "class": c.get_class().get_name(), "tick_interval": c.get_component_tick_interval(), "props": props})
    return out


def main():
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()
    if world is None:
        raise RuntimeError("nothing is playing: start PIE first")
    robots = [p for p in unreal.GameplayStatics.get_all_actors_of_class(world, unreal.Pawn) if p.get_component_by_class(unreal.RammsRobotBaseComponent)]
    if not robots:
        raise RuntimeError("no robot in %s (a pawn with a RammsRobotBaseComponent)" % world.get_name())
    saved = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir())
    to, unreal._ramms_record_to = getattr(unreal, "_ramms_record_to", None), None        # export_robot.py's, instead of Saved/RobotHost
    for pawn in robots:
        tables = {}
        out = {"pawns": [record(pawn, tables)], "tables": tables}
        folder = os.path.join(to or os.path.join(saved, "RobotHost"), pawn.get_name())
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "robot.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
        print("[record_robot] %s: %d components, %d tables" % (os.path.join(folder, "robot.json"), len(out["pawns"][0]["components"]), len(tables)))


main()
