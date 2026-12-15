"""Editor side (Scripts/editor_remote_exec.py): open the curb showcase and play it with one robot at one station.

Arguments in unreal._uefn: {"map": ..., "robot": ..., "station": ...}.
"""
import unreal

args = getattr(unreal, "_uefn", {})
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
if ues.get_game_world() is not None:
    raise RuntimeError("PIE is already running: stop it first")
if ues.get_editor_world().get_name() != args["map"].rsplit("/", 1)[-1]:
    if not les.load_level(args["map"]):
        raise RuntimeError("could not open " + args["map"])
world = ues.get_editor_world()
unreal.SystemLibrary.execute_console_command(world, "ramms.Robot " + args["robot"])
unreal.SystemLibrary.execute_console_command(world, "ramms.Showcase.Station " + args["station"])
les.editor_request_begin_play()
print("UEFN play requested: %s, %s at %s" % (world.get_name(), args["robot"], args["station"]))
