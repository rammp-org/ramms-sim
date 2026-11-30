"""Turn the two MuJoCo lift_drive bases into player-driveable pawns.

For each base a child Blueprint of the imported URLab articulation (which is an
APawn) gets: RobotBase (MuJoCo) + motor table, a differential drive on the centre
wheels, 5-bar controllers (linkage base only), a ControlSurface (the robot's
control surface), a SimControl (the MuJoCo scene's sim.* controls), a
ControlInput carrying the family's URammsControlInputMap, a follow camera
(spring arm + camera parented to the `base_link` body so it tracks the simulated
body) with a CameraControl, and AutoPossessPlayer = Player 0 so a placed
instance is driven by the player as soon as PIE starts. The polled
RammsKeyboardTeleopComponent these pawns used to carry is removed on sight:
keys arrive through Enhanced Input and the surface now.

Keys live in the input assets, not here — `make_input_assets.py` owns
IMC_RammsRobot and the DA_RammsInput_* maps (W/S drive, A/D turn -- strafe in
holonomic mode, Q/E turning there --, E/Q linkage
endpoint, Y/H T/B Z/X C/V motor groups, N camera / Home reset, P pause,
Backspace reset, 1-7 debug, F e-stop / = held reset, Page Down power loss /
Page Up held restore). Mouse orbit and wheel zoom stay on the camera
component.

Idempotent: re-running updates existing components / tables.
"""
import json
import os
import re
import unreal

PRIVATE = "/RammsPrivateAssets"  # optional plugin: lift-drive CAD-derived content
DATA_DIR = PRIVATE + "/Robots/Data"
SDS = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
SDL = unreal.SubobjectDataBlueprintFunctionLibrary
AT = unreal.AssetToolsHelpers.get_asset_tools()
EAL = unreal.EditorAssetLibrary
PROJECT = unreal.SystemLibrary.get_project_directory()


def log(s):
    unreal.log("[make_pawns] " + str(s))


def key(name):
    k = unreal.Key()
    k.set_editor_property("key_name", name)
    return k


def make_table(name, row_struct, rows):
    path = DATA_DIR + "/" + name
    dt = EAL.load_asset(path) if EAL.does_asset_exist(path) else None
    if not dt:
        factory = unreal.DataTableFactory()
        factory.set_editor_property("struct", row_struct)
        dt = AT.create_asset(name, DATA_DIR, unreal.DataTable, factory)
    if not unreal.DataTableFunctionLibrary.fill_data_table_from_json_string(dt, json.dumps(rows)):
        raise RuntimeError("fill failed for %s" % name)
    EAL.save_loaded_asset(dt)
    log("table %s rows=%s" % (name, [str(n) for n in unreal.DataTableFunctionLibrary.get_data_table_row_names(dt)]))
    return dt


def motor_row(name, kind, lo, hi, direction=1.0):
    return {"Name": name, "Id": name, "ChaosName": "None", "Type": kind,
            "ControlRange": {"X": float(lo), "Y": float(hi)}, "Direction": direction}


def motors_from_mjcf(xml_path):
    """One FRammsMotorSpec row per <motor>/<position>/<velocity> actuator."""
    rows = []
    xml = open(xml_path).read()
    axes = {m.group(1): m.group(2) for m in re.finditer(r'<joint name="([^"]+)"[^>]*?axis="([^"]+)"', xml)}
    for m in re.finditer(r'<(motor|position|velocity)\s+name="([^"]+)"\s+joint="([^"]+)"[^>]*?ctrlrange="([-\d.]+)\s+([-\d.]+)"', xml):
        kind, name, joint, lo, hi = m.groups()
        # Wheel hinges about -Y roll backwards for a positive ctrl: flip them.
        direction = -1.0 if (kind == "motor" and axes.get(joint, "").split() == ["0", "-1", "0"]) else 1.0
        rows.append(motor_row(name, kind.capitalize(), lo, hi, direction))
    return rows


# The 14 lift_drive_holonomic actuators (name, MJCF actuator kind, ctrlrange),
# transcribed from the URLab import's prepared MJCF. That file lives under
# Saved/ (ignored), so the rows are the source of truth here; when the MJCF is
# present it is parsed and compared, and any drift is reported.
HOLONOMIC_MOTORS = [
    motor_row("front_left_crank", "Position", -0.49880, 3.19897),
    motor_row("front_right_crank", "Position", -0.49880, 3.19897),
    motor_row("rear_left_crank", "Position", -0.49880, 3.19897),
    motor_row("rear_right_crank", "Position", -0.49880, 3.19897),
    motor_row("right_hip_rear", "Position", -0.10668, 1.73411),
    motor_row("right_hip_front", "Position", -0.07946, 1.66730),
    motor_row("left_hip_front", "Position", -0.10668, 1.73411),
    motor_row("left_hip_rear", "Position", -0.07946, 1.66730),
    motor_row("front_left_omni_wheel", "Motor", -30, 30),
    motor_row("front_right_omni_wheel", "Motor", -30, 30),
    motor_row("rear_left_omni_wheel", "Motor", -30, 30),
    motor_row("rear_right_omni_wheel", "Motor", -30, 30),
    # The centre (drive) wheel hinges are authored about -Y (the linkage base's
    # are +Y): a positive MuJoCo ctrl rolls them backwards, so Direction -1
    # makes "positive = rolls forward" hold, as the diff-drive assumes.
    motor_row("right_center_wheel", "Motor", -30, 30, direction=-1.0),
    motor_row("left_center_wheel", "Motor", -30, 30, direction=-1.0),
]
HOLONOMIC_MJCF = PROJECT + "Saved/URLab/ImportPrep/lift_drive_holonomic/lift_drive_holonomic_ue.xml"


def holonomic_motors():
    rows = HOLONOMIC_MOTORS
    if os.path.exists(HOLONOMIC_MJCF):
        parsed = motors_from_mjcf(HOLONOMIC_MJCF)
        if parsed != rows:
            log("WARNING: %s differs from the HOLONOMIC_MOTORS rows in this script; update the script:\n%s" % (HOLONOMIC_MJCF, parsed))
    return rows


def handles(bp):
    return SDS.k2_gather_subobject_data_for_blueprint(bp)


def find_component(bp, var_name=None, cls_name=None):
    for h in handles(bp):
        d = SDL.get_data(h)
        obj = SDL.get_object(d)
        if not obj:
            continue
        if var_name and str(SDL.get_variable_name(d)) != var_name:
            continue
        if cls_name and obj.get_class().get_name() != cls_name:
            continue
        return h, obj
    return None, None


def add_component(bp, cls, var_name, parent_var=None):
    h, obj = find_component(bp, var_name=var_name)
    if obj:
        return obj
    parent = handles(bp)[0]
    if parent_var:
        ph, _ = find_component(bp, var_name=parent_var)
        if ph is not None:
            parent = ph
    params = unreal.AddNewSubobjectParams(parent_handle=parent, new_class=cls, blueprint_context=bp)
    new_h, fail = SDS.add_new_subobject(params)
    obj = SDL.get_object(SDL.get_data(new_h))
    if not obj:
        raise RuntimeError("add_new_subobject(%s) failed: %s" % (var_name, fail))
    SDS.rename_subobject(new_h, unreal.Text(var_name))
    log("  added %s (%s) under %s" % (var_name, getattr(cls, "__name__", str(cls)), parent_var or "root"))
    return obj


def remove_component(bp, var_name):
    h, obj = find_component(bp, var_name=var_name)
    if obj:
        n = SDS.delete_subobject(handles(bp)[0], h, bp)
        log("  removed %s (%s)" % (var_name, n))


def setp(obj, **props):
    for k, v in props.items():
        obj.set_editor_property(k, v)


# Keys live in /Game/Input/Ramms (make_input_assets.py): one mapping context,
# one URammsControlInputMap per robot family, bound to control Ids.


def child_bp(parent_path, child_name):
    path = PRIVATE + "/Robots/" + child_name
    if EAL.does_asset_exist(path):
        return EAL.load_asset(path)
    parent = EAL.load_asset(parent_path)
    factory = unreal.BlueprintFactory()
    factory.set_editor_property("parent_class", parent.generated_class())
    bp = AT.create_asset(child_name, PRIVATE + "/Robots", unreal.Blueprint, factory)
    log("created %s (parent %s)" % (path, parent.generated_class().get_name()))
    return bp


def mjcf_mass(xml_path):
    """The robot's mass (kg): every <inertial>'s, as MuJoCo has them (these MJCFs give each body one)."""
    return sum(float(m.group(1)) for m in re.finditer(r'<inertial\b[^>]*?\bmass="([-\d.e]+)"', open(xml_path).read()))


def setup_pawn(bp, motor_table, drive_ids, input_map, linkage_rows=None, fivebar_table=None, vehicle_mass=None):
    log("=== %s" % bp.get_name())
    base = add_component(bp, unreal.RammsRobotBaseComponent, "RobotBase")
    setp(base, motor_table=motor_table, backend=unreal.RammsPhysicsBackend.MUJOCO)

    dd = add_component(bp, unreal.RammsDifferentialDriveController, "DifferentialDrive")
    setp(dd, left_motor_id=drive_ids[0], right_motor_id=drive_ids[1], wheel_radius=12.7, track_width=54.8,
         skeletal_mesh_component_name="None", control_mode=unreal.DriveControlMode.TORQUE_CONTROL,
         use_motor_separation_as_track_width=True)
    if vehicle_mass:
        # What the torque hold brakes and holds (its gains): the robot's mass, not the 100 kg default.
        setp(dd, vehicle_mass=vehicle_mass)
        log("  vehicle mass %.1f kg" % vehicle_mass)
    # The defaults are tuned for the Chaos chair; the MuJoCo <motor>s allow +-30 N*m
    # and four undriven wheels + position-servo legs add drag, so give it headroom.
    for side in ("left_motor_params", "right_motor_params"):
        mp = dd.get_editor_property(side)
        mp.set_editor_property("max_torque", 20.0)
        mp.set_editor_property("max_rpm", 150.0)
        dd.set_editor_property(side, mp)

    for row in (linkage_rows or []):
        c = add_component(bp, unreal.Ramms5BarLinkageController, row.split("_")[0].capitalize() + "CenterLinkage")
        setp(c, kinematic_table=fivebar_table, linkage_row=row)

    # Keys come through Enhanced Input now (IMC_RammsRobot + the robot's input
    # map -> ControlInput -> the control surface); drop the legacy polled teleop.
    remove_component(bp, "KeyboardTeleop")
    ctrl_in = add_component(bp, unreal.RammsControlInputComponent, "ControlInput")
    setp(ctrl_in, input_maps=[EAL.load_asset("/Game/Input/Ramms/" + input_map)], log_commands=True)

    # Follow camera on the simulated body (the actor root does not move; base_link does).
    arm = add_component(bp, unreal.SpringArmComponent, "FollowArm", parent_var="base_link")
    setp(arm, target_arm_length=320.0, socket_offset=unreal.Vector(0, 0, 60), relative_rotation=unreal.Rotator(roll=0.0, pitch=-18.0, yaw=0.0),
         do_collision_test=False, enable_camera_lag=True, camera_lag_speed=6.0,
         # The MuJoCo body's frame carries pitch/roll; follow its yaw only so the view stays level.
         use_pawn_control_rotation=False, inherit_pitch=False, inherit_roll=False, inherit_yaw=True)
    add_component(bp, unreal.CameraComponent, "FollowCamera", parent_var="FollowArm")

    # A second, top-down camera (world-aligned: inherits nothing) to switch to (N).
    top = add_component(bp, unreal.SpringArmComponent, "TopArm", parent_var="base_link")
    setp(top, target_arm_length=550.0, relative_rotation=unreal.Rotator(roll=0.0, pitch=-89.0, yaw=0.0),
         do_collision_test=False, enable_camera_lag=True, camera_lag_speed=6.0,
         use_pawn_control_rotation=False, inherit_pitch=False, inherit_roll=False, inherit_yaw=False)
    topcam = add_component(bp, unreal.CameraComponent, "TopCamera", parent_var="TopArm")
    setp(topcam, auto_activate=False)

    # N cycles cameras (FollowCamera, TopCamera);
    # right-mouse drag orbits the active camera's arm, wheel zooms, Home resets.
    # Control surface: every contributor's controls + unclaimed registry motors.
    add_component(bp, unreal.RammsRobotControlSurfaceComponent, "ControlSurface")
    # MuJoCo scene controls (sim.reset / sim.pause / debug toggles) on the surface.
    add_component(bp, unreal.RammsMjSimControlComponent, "SimControl")
    camctl = add_component(bp, unreal.RammsRobotCameraComponent, "CameraControl")
    # Cycle only the authored cameras: URLab's PossessCamera hangs off Bodies[0]
    # (the static worldbody here), so it never follows the robot.
    setp(camctl, orbit_sensitivity=0.25, zoom_sensitivity=1.0, zoom_step_fraction=0.08, zoom_interp_speed=10.0,
         min_arm_length=60.0, max_arm_length=1500.0,
         camera_names=["FollowCamera", "TopCamera"])

    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    cdo = unreal.get_default_object(bp.generated_class())
    cdo.set_editor_property("auto_possess_player", unreal.AutoReceiveInput.PLAYER0)
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    EAL.save_loaded_asset(bp)
    log("  auto_possess_player=%s; saved" % cdo.get_editor_property("auto_possess_player"))


# ------------------------------------------------------------- linkage base
dt_link = EAL.load_asset(DATA_DIR + "/DT_LiftDriveLinkage_Motors")
dt_5bar = EAL.load_asset(DATA_DIR + "/DT_LiftDriveLinkage_5Bar")
setup_pawn(child_bp(PRIVATE + "/Robots/URL/lift_drive_linkage", "BP_LiftDriveLinkage_Ramms"), dt_link,
           ("left_center_wheel", "right_center_wheel"), "DA_RammsInput_LiftDriveLinkage",
           linkage_rows=["left_center", "right_center"], fivebar_table=dt_5bar,
           vehicle_mass=mjcf_mass(PROJECT + "Plugins/RammsPrivateAssets/mujoco/lift_drive_linkage/lift_drive_linkage.xml"))

# ----------------------------------------------------------- holonomic base
dt_holo = make_table("DT_LiftDriveHolonomic_Motors", unreal.RammsMotorSpec.static_struct(), holonomic_motors())
setup_pawn(child_bp(PRIVATE + "/Robots/URL/lift_drive_holonomic", "BP_LiftDriveHolonomic_Ramms"), dt_holo,
           ("left_center_wheel", "right_center_wheel"), "DA_RammsInput_LiftDriveHolonomic",
           vehicle_mass=mjcf_mass(PROJECT + "Plugins/RammsPrivateAssets/mujoco/lift_drive_holonomic/lift_drive_holonomic.xml"))
log("done")
