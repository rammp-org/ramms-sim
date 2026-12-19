"""Give the RAMMP Gen1 MuJoCo pawn its motor boards without rebuilding it: the MotorBoards component that
make_rammp_gen1_pawn.py now adds, on the pawn as it is.

    python Scripts/editor_remote_exec.py --file Scripts/rammp_gen1_mujoco/add_motor_boards.py
"""
import os
import sys

import unreal

sys.path.insert(0, os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "Scripts"))
from rammp_seat_pawn import add_component  # noqa: E402

EAL = unreal.EditorAssetLibrary
PAWN = "/Game/Robots/RammpGen1/BP_RammpGen1PoweredFront_Ramms"
bp = EAL.load_asset(PAWN)
if not bp:
    raise RuntimeError("missing " + PAWN)
add_component(bp, unreal.RammsMotorBoardsDriveMode, "MotorBoards")
unreal.BlueprintEditorLibrary.compile_blueprint(bp)
if not EAL.save_loaded_asset(bp, False):
    raise RuntimeError("could not save " + PAWN)
print("[rammp_gen1] motor boards on %s" % PAWN)
