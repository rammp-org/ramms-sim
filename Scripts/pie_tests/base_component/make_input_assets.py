"""Author the Enhanced Input assets that drive the robots' control surfaces.

Creates (idempotently, overwriting mappings / bindings so this file stays the
source of truth):

  /Game/Input/Ramms/Actions/IA_Ramms_*     Input actions (Bool / Axis1D / 2D / 3D)
  /Game/Input/Ramms/IMC_RammsRobot         One mapping context: every key, once
  /Game/Input/Ramms/DA_RammsInput_<robot>  URammsControlInputMap per robot family:
                                           action -> control Id (wildcards ok)

Keys (see IMC below): W/S A/D drive (A/D strafe on a holonomic drive), Q/E turn a
holonomic drive; E/Q linkage height; Y/H T/B Z/X C/V four
motor groups; N / Home camera; I/K J/L U/O arm move, arrows + M/. arm rotate,
R resync; [ ] G gripper; Backspace / P / Slash sim reset / pause / step; 1-7
sim debug toggles; Tab drive mode; Enter curb assist on/off, End held stop
the crossing; F emergency stop, = held (1 s) reset it, Page Down cut power
(a simulated power loss), Page Up held (1 s) restore power. Mouse orbit / wheel zoom stay on
the camera component.

The robot's stops (its control surface's Safety group: safety.estop,
safety.reset, safety.power_loss, safety.power_restore) are in every robot
family's map. Setting one is a press; undoing one is a held key, so that
neither is done by a key brushed in passing. A stop set at the robot's own
controls (these keys, the gamepad, the HUD's buttons) is undone at any of
them, and only there (or by the console's developer override). Only a real
key or button counts: an action fed by ControlInput's InjectAction is asked
as a script, as a Blueprint's or Remote Control's call is.

Gamepad (Xbox names; PlayStation in brackets):

  left stick        drive: up/down forward/back; left/right turns on a
                    differential drive (and a curb crossing), strafes on a
                    holonomic one -- the drive stick's X follows the live
                    mode's pairing (RammsControlInputMode.STICK)
  right stick       the camera: looks around (first person) or orbits
                    (camera.orbit_yaw / camera.orbit_pitch) -- unless a
                    shoulder button is held, which makes it one of these:
  LB [L1] + right stick Y   motor group A (the RAMMP Gen1's drive-wheel elevators)
  LB [L1] + right stick X   motor group C (the RAMMP Gen1's caster arms)
  RB [R1] + right stick X   turns a holonomic drive (a 3-axis stick's twist);
                            nothing on a differential one
  RT / LT [R2/L2]   motor group B +/- (the RAMMP Gen1's drive-wheel translators)
  A [Cross]         curb assist on/off (with it on, drive at a curb to cross it)
  B [Circle] held   stop the curb crossing (held 0.5 s)
  X [Square] held   seat to rest (held 0.5 s)
  Y [Triangle]      next camera
  d-pad             seat: up/down, fore (right) / aft (left)
  View [Create]     next drive mode (the selector's CycleModeIds)
  Menu [Options]    pause the simulation
  right stick click camera reset
  left stick click  emergency stop (the one button left; reset it with the
                    keyboard's = held or the HUD: no button is free to hold)

The shoulder buttons are chords (Enhanced Input's ChordAction trigger on
IA_Ramms_PadLift / IA_Ramms_PadTwist, which nothing binds): held, they take the
right stick off the camera (a ChordBlocker on its mapping) and onto what they
name. Sticks get a radial (left, right on the camera) / axial (a right-stick
axis on its own) dead zone here, since Enhanced Input does not apply
DefaultInput.ini's AxisConfig dead zones. The drive
stick is one 3-D action (X lateral, Y forward, Z twist) so that a 3-axis
joystick or a space mouse can be mapped onto the same action later.
"""
import unreal

EAL = unreal.EditorAssetLibrary
AT = unreal.AssetToolsHelpers.get_asset_tools()
ROOT = "/Game/Input/Ramms"
ACTIONS = ROOT + "/Actions"
VT = unreal.InputActionValueType
Mode = unreal.RammsControlInputMode


def log(s):
    unreal.log("[make_input] " + s)


def ensure_dir(path):
    if not EAL.does_directory_exist(path):
        EAL.make_directory(path)


def key(name):
    k = unreal.Key()
    k.set_editor_property("key_name", name)
    return k


def action(name, value_type):
    path = ACTIONS + "/" + name
    if EAL.does_asset_exist(path):
        ia = EAL.load_asset(path)
    else:
        ia = AT.create_asset(name, ACTIONS, unreal.InputAction, unreal.InputAction_Factory())
        log("created %s" % path)
    ia.set_editor_property("value_type", value_type)
    EAL.save_loaded_asset(ia)
    return ia


def modifier(imc, cls, **props):
    m = unreal.new_object(cls, outer=imc)
    for k, v in props.items():
        m.set_editor_property(k, v)
    return m


def mapping(imc, ia, key_name, negate=False, swizzle=None, dead_zone=None, hold=None, chord=None, blocked_by=()):
    """dead_zone: (type, lower) -- applied first, on the key's own axes; hold:
    seconds the key must be held before the action triggers (once); chord: an
    action that must be triggering too (a held shoulder button); blocked_by:
    actions that, while triggering, keep this mapping from triggering."""
    m = unreal.EnhancedActionKeyMapping()
    m.set_editor_property("action", ia)
    m.set_editor_property("key", key(key_name))
    mods = []
    if dead_zone:
        kind, lower = dead_zone
        mods.append(modifier(imc, unreal.InputModifierDeadZone, type=kind, lower_threshold=lower,
                             upper_threshold=STICK_FULL))
    if negate:
        mods.append(modifier(imc, unreal.InputModifierNegate))
    if swizzle:
        mods.append(modifier(imc, unreal.InputModifierSwizzleAxis, order=swizzle))
    m.set_editor_property("modifiers", mods)
    triggers = []
    if hold:
        triggers.append(modifier(imc, unreal.InputTriggerHold, hold_time_threshold=hold, is_one_shot=True))
    if chord:
        triggers.append(modifier(imc, unreal.InputTriggerChordAction, chord_action=chord))
    for blocker in blocked_by:
        triggers.append(modifier(imc, unreal.InputTriggerChordBlocker, chord_action=blocker))
    if triggers:
        m.set_editor_property("triggers", triggers)
    return m


def set_mappings(imc, maps):
    """UE 5.7 moved a context's mappings into DefaultKeyMappings, and a
    context saved since reads only that: this file went on setting the
    deprecated Mappings array, which left IMC_RammsRobot with no mappings at
    all under 5.8 (every key dead). The old array is emptied so that nothing
    reads it as the context's."""
    try:
        data = imc.get_editor_property("default_key_mappings")
    except Exception:
        imc.set_editor_property("mappings", maps)
        return
    data.set_editor_property("mappings", maps)
    imc.set_editor_property("default_key_mappings", data)
    imc.set_editor_property("mappings", [])


def binding(ia, mode, cid, cid_y="", cid_z="", scale=1.0, rate=1.0):
    b = unreal.RammsControlInputBinding()
    b.set_editor_property("action", ia)
    b.set_editor_property("mode", mode)
    b.set_editor_property("control_id", cid)
    b.set_editor_property("control_id_y", cid_y)
    b.set_editor_property("control_id_z", cid_z)
    b.set_editor_property("scale", scale)
    b.set_editor_property("rate_per_second", rate)
    return b


def input_map(name, imc, bindings, priority=1):
    path = ROOT + "/" + name
    if EAL.does_asset_exist(path):
        da = EAL.load_asset(path)
    else:
        f = unreal.DataAssetFactory()
        f.set_editor_property("data_asset_class", unreal.RammsControlInputMap)
        da = AT.create_asset(name, ROOT, unreal.RammsControlInputMap, f)
        log("created %s" % path)
    da.set_editor_property("mapping_context", imc)
    da.set_editor_property("priority", priority)
    da.set_editor_property("bindings", bindings)
    EAL.save_loaded_asset(da)
    log("  %s: %d bindings" % (name, len(bindings)))
    return da


# Stick dead zones (of full deflection): below this a stick reads as centred,
# and at STICK_FULL it reads full, so a worn pad still reaches full speed.
STICK_DEAD = 0.15
STICK_FULL = 0.95
# A trigger rests at 0 and has no drift to speak of; this keeps a resting
# finger from creeping a motor.
TRIGGER_DEAD = 0.1
# How long the buttons that stop a curb crossing or move the seat to rest must
# be held (s): neither is to happen from a thumb brushing the pad.
HOLD_S = 0.5
# How long the keys that undo a stop (the emergency stop's reset, the power's
# restore) must be held (s): longer, as these let the robot move again.
UNDO_HOLD_S = 1.0

ensure_dir(ROOT)
ensure_dir(ACTIONS)

# ---------------------------------------------------------------- actions
IA = {
    "DriveStick": action("IA_Ramms_DriveStick", VT.AXIS3D),     # X lateral, Y forward, Z twist
    "DriveMode": action("IA_Ramms_DriveMode", VT.BOOLEAN),
    "CurbCross": action("IA_Ramms_CurbCross", VT.BOOLEAN),
    "CurbStop": action("IA_Ramms_CurbStop", VT.BOOLEAN),
    "SeatJog": action("IA_Ramms_SeatJog", VT.AXIS2D),           # X fore/aft, Y up/down
    "SeatReset": action("IA_Ramms_SeatReset", VT.BOOLEAN),
    "LinkageHeight": action("IA_Ramms_LinkageHeight", VT.AXIS1D),
    "MotorGroupA": action("IA_Ramms_MotorGroupA", VT.AXIS1D),
    "MotorGroupB": action("IA_Ramms_MotorGroupB", VT.AXIS1D),
    "MotorGroupC": action("IA_Ramms_MotorGroupC", VT.AXIS1D),
    "MotorGroupD": action("IA_Ramms_MotorGroupD", VT.AXIS1D),
    "CameraNext": action("IA_Ramms_CameraNext", VT.BOOLEAN),
    "CameraReset": action("IA_Ramms_CameraReset", VT.BOOLEAN),
    "CameraLook": action("IA_Ramms_CameraLook", VT.AXIS2D),     # X yaw, Y pitch
    # The gamepad's shoulder buttons as chords for the right stick; nothing binds them.
    "PadLift": action("IA_Ramms_PadLift", VT.BOOLEAN),
    "PadTwist": action("IA_Ramms_PadTwist", VT.BOOLEAN),
    "ArmMove": action("IA_Ramms_ArmMove", VT.AXIS3D),           # X fwd, Y strafe, Z up
    "ArmRotate": action("IA_Ramms_ArmRotate", VT.AXIS3D),       # X yaw, Y pitch, Z roll
    "ArmResync": action("IA_Ramms_ArmResync", VT.BOOLEAN),
    "GripperOpen": action("IA_Ramms_GripperOpen", VT.BOOLEAN),
    "GripperClose": action("IA_Ramms_GripperClose", VT.BOOLEAN),
    "GripperToggle": action("IA_Ramms_GripperToggle", VT.BOOLEAN),
    "SimReset": action("IA_Ramms_SimReset", VT.BOOLEAN),
    "SimPause": action("IA_Ramms_SimPause", VT.BOOLEAN),
    "SimStep": action("IA_Ramms_SimStep", VT.BOOLEAN),
    # The robot's stops.
    "EStop": action("IA_Ramms_EStop", VT.BOOLEAN),
    "EStopReset": action("IA_Ramms_EStopReset", VT.BOOLEAN),
    "PowerLoss": action("IA_Ramms_PowerLoss", VT.BOOLEAN),
    "PowerRestore": action("IA_Ramms_PowerRestore", VT.BOOLEAN),
}
for i in range(1, 8):
    IA["SimDebug%d" % i] = action("IA_Ramms_SimDebug%d" % i, VT.BOOLEAN)

# ------------------------------------------------------- mapping context
imc_path = ROOT + "/IMC_RammsRobot"
if EAL.does_asset_exist(imc_path):
    imc = EAL.load_asset(imc_path)
else:
    imc = AT.create_asset("IMC_RammsRobot", ROOT, unreal.InputMappingContext, unreal.InputMappingContext_Factory())
    log("created %s" % imc_path)
Sw = unreal.InputAxisSwizzle
DZ = unreal.DeadZoneType
maps = [
    # The keyboard drives the same stick as the gamepad: W/S forward, A/D its X
    # (a turn on a differential drive, a strafe on a holonomic one) and Q/E its
    # twist (the holonomic drive's turn; nothing on a differential one, which
    # turns with A/D). E/Q also stay on the linkage height, which only the
    # linkage pawn binds, and it has no drive the twist turns.
    mapping(imc, IA["DriveStick"], "W", swizzle=Sw.YXZ),
    mapping(imc, IA["DriveStick"], "S", negate=True, swizzle=Sw.YXZ),
    mapping(imc, IA["DriveStick"], "D"),
    mapping(imc, IA["DriveStick"], "A", negate=True),
    mapping(imc, IA["DriveStick"], "E", swizzle=Sw.ZYX),
    mapping(imc, IA["DriveStick"], "Q", negate=True, swizzle=Sw.ZYX),
    mapping(imc, IA["DriveStick"], "Gamepad_Left2D", dead_zone=(DZ.RADIAL, STICK_DEAD)),
    mapping(imc, IA["DriveStick"], "Gamepad_RightX", swizzle=Sw.ZYX, dead_zone=(DZ.AXIAL, STICK_DEAD), chord=IA["PadTwist"]),
    # The right stick is the camera's, unless a shoulder button makes it a lift's or the twist.
    mapping(imc, IA["PadLift"], "Gamepad_LeftShoulder"),
    mapping(imc, IA["PadTwist"], "Gamepad_RightShoulder"),
    mapping(imc, IA["CameraLook"], "Gamepad_Right2D", dead_zone=(DZ.RADIAL, STICK_DEAD), blocked_by=(IA["PadLift"], IA["PadTwist"])),
    mapping(imc, IA["DriveMode"], "Tab"),
    mapping(imc, IA["DriveMode"], "Gamepad_Special_Left"),
    mapping(imc, IA["CurbCross"], "Enter"),
    mapping(imc, IA["CurbCross"], "Gamepad_FaceButton_Bottom"),
    mapping(imc, IA["CurbStop"], "End", hold=HOLD_S),
    mapping(imc, IA["CurbStop"], "Gamepad_FaceButton_Right", hold=HOLD_S),
    mapping(imc, IA["SeatJog"], "Gamepad_DPad_Up", swizzle=Sw.YXZ),
    mapping(imc, IA["SeatJog"], "Gamepad_DPad_Down", negate=True, swizzle=Sw.YXZ),
    mapping(imc, IA["SeatJog"], "Gamepad_DPad_Right"),
    mapping(imc, IA["SeatJog"], "Gamepad_DPad_Left", negate=True),
    mapping(imc, IA["SeatReset"], "Gamepad_FaceButton_Left", hold=HOLD_S),
    mapping(imc, IA["LinkageHeight"], "E"),
    mapping(imc, IA["LinkageHeight"], "Q", negate=True),
    mapping(imc, IA["MotorGroupA"], "Y"),
    mapping(imc, IA["MotorGroupA"], "H", negate=True),
    mapping(imc, IA["MotorGroupA"], "Gamepad_RightY", dead_zone=(DZ.AXIAL, STICK_DEAD), chord=IA["PadLift"]),
    mapping(imc, IA["MotorGroupB"], "T"),
    mapping(imc, IA["MotorGroupB"], "B", negate=True),
    mapping(imc, IA["MotorGroupB"], "Gamepad_RightTriggerAxis", dead_zone=(DZ.AXIAL, TRIGGER_DEAD)),
    mapping(imc, IA["MotorGroupB"], "Gamepad_LeftTriggerAxis", negate=True, dead_zone=(DZ.AXIAL, TRIGGER_DEAD)),
    mapping(imc, IA["MotorGroupC"], "Z"),
    mapping(imc, IA["MotorGroupC"], "X", negate=True),
    mapping(imc, IA["MotorGroupC"], "Gamepad_RightX", dead_zone=(DZ.AXIAL, STICK_DEAD), chord=IA["PadLift"]),
    mapping(imc, IA["MotorGroupD"], "C"),
    mapping(imc, IA["MotorGroupD"], "V", negate=True),
    mapping(imc, IA["CameraNext"], "N"),
    mapping(imc, IA["CameraNext"], "Gamepad_FaceButton_Top"),
    mapping(imc, IA["CameraReset"], "Home"),
    mapping(imc, IA["CameraReset"], "Gamepad_RightThumbstick"),
    mapping(imc, IA["ArmMove"], "I"),
    mapping(imc, IA["ArmMove"], "K", negate=True),
    mapping(imc, IA["ArmMove"], "L", swizzle=Sw.YXZ),
    mapping(imc, IA["ArmMove"], "J", negate=True, swizzle=Sw.YXZ),
    mapping(imc, IA["ArmMove"], "U", swizzle=Sw.ZYX),
    mapping(imc, IA["ArmMove"], "O", negate=True, swizzle=Sw.ZYX),
    mapping(imc, IA["ArmRotate"], "Right"),
    mapping(imc, IA["ArmRotate"], "Left", negate=True),
    mapping(imc, IA["ArmRotate"], "Up", swizzle=Sw.YXZ),
    mapping(imc, IA["ArmRotate"], "Down", negate=True, swizzle=Sw.YXZ),
    mapping(imc, IA["ArmRotate"], "Period", swizzle=Sw.ZYX),
    mapping(imc, IA["ArmRotate"], "M", negate=True, swizzle=Sw.ZYX),
    mapping(imc, IA["ArmResync"], "R"),
    mapping(imc, IA["GripperOpen"], "LeftBracket"),
    mapping(imc, IA["GripperClose"], "RightBracket"),
    mapping(imc, IA["GripperToggle"], "G"),
    mapping(imc, IA["SimReset"], "BackSpace"),
    mapping(imc, IA["SimPause"], "P"),
    mapping(imc, IA["SimPause"], "Gamepad_Special_Right"),
    mapping(imc, IA["SimStep"], "Slash"),
    # The stops: set with a press, undone only with a key held.
    mapping(imc, IA["EStop"], "F"),
    mapping(imc, IA["EStop"], "Gamepad_LeftThumbstick"),
    mapping(imc, IA["EStopReset"], "Equals", hold=UNDO_HOLD_S),
    mapping(imc, IA["PowerLoss"], "PageDown"),
    mapping(imc, IA["PowerRestore"], "PageUp", hold=UNDO_HOLD_S),
]
for i, k in enumerate(["One", "Two", "Three", "Four", "Five", "Six", "Seven"], 1):
    maps.append(mapping(imc, IA["SimDebug%d" % i], k))
set_mappings(imc, maps)
EAL.save_loaded_asset(imc)
log("IMC_RammsRobot: %d key mappings" % len(maps))

# ------------------------------------------------------------ input maps
A, X, R, ST = Mode.AXIS, Mode.ACTION, Mode.INCREMENT_RATE, Mode.STICK
common = [
    # X turns, unless the live drive mode pairs forward with strafe; the twist
    # turns only where X does not.
    binding(IA["DriveStick"], ST, "drive.turn", cid_y="drive.forward", cid_z="drive.turn"),
    binding(IA["DriveMode"], X, "drive.mode"),
    binding(IA["CurbCross"], X, "curb.assist"),   # a button on the switch flips it
    binding(IA["CurbStop"], X, "curb.abort"),
    binding(IA["SeatJog"], A, "seat.jog_fore_aft", cid_y="seat.jog_up"),
    binding(IA["SeatReset"], X, "seat.reset"),
    binding(IA["CameraNext"], X, "camera.next"),
    binding(IA["CameraReset"], X, "camera.reset"),
    binding(IA["CameraLook"], A, "camera.orbit_yaw", cid_y="camera.orbit_pitch"),
    binding(IA["ArmMove"], A, "arm.forward", cid_y="arm.strafe", cid_z="arm.up"),
    binding(IA["ArmRotate"], A, "arm.yaw", cid_y="arm.pitch", cid_z="arm.roll"),
    binding(IA["ArmResync"], X, "arm.resync"),
    binding(IA["GripperOpen"], X, "gripper.open"),
    binding(IA["GripperClose"], X, "gripper.close"),
    binding(IA["GripperToggle"], X, "gripper.toggle"),
    # The robot's stops: every robot with a robot base publishes them (its surface's Safety group).
    binding(IA["EStop"], X, "safety.estop"),
    binding(IA["EStopReset"], X, "safety.reset"),
    binding(IA["PowerLoss"], X, "safety.power_loss"),
    binding(IA["PowerRestore"], X, "safety.power_restore"),
]
sim = [
    binding(IA["SimReset"], X, "sim.reset"),
    binding(IA["SimPause"], X, "sim.pause"),
    binding(IA["SimStep"], X, "sim.step"),
] + [binding(IA["SimDebug%d" % i], X, "sim.debug.%s" % n) for i, n in enumerate(
    ["contacts", "visuals", "collisions", "joints", "quick_convert_collisions", "shader_mode", "tendons"], 1)]

# lift_drive_linkage: E/Q both centre legs; Y/H front cranks, T/B rear cranks (rad/s)
input_map("DA_RammsInput_LiftDriveLinkage", imc, common + sim + [
    binding(IA["LinkageHeight"], R, "linkage.*.height", rate=6.0),
    binding(IA["MotorGroupA"], R, "motor.*_front_crank", rate=0.6),
    binding(IA["MotorGroupB"], R, "motor.*_rear_crank", rate=0.6),
])
# lift_drive_holonomic: Y/H front hips, T/B rear hips, Z/X front cranks, C/V rear cranks
input_map("DA_RammsInput_LiftDriveHolonomic", imc, common + sim + [
    binding(IA["MotorGroupA"], R, "motor.*_hip_front", rate=0.6),
    binding(IA["MotorGroupB"], R, "motor.*_hip_rear", rate=0.6),
    binding(IA["MotorGroupC"], R, "motor.front_*_crank", rate=0.6),
    binding(IA["MotorGroupD"], R, "motor.rear_*_crank", rate=0.6),
])
# A rider's chair: the drive, its modes, the curb crossing, the seat, the
# cameras and the simulation; no motor groups (its legs are the stances').
input_map("DA_RammsInput_Rider", imc, common + sim)
# RAMMP Gen1 chair (Chaos): Y/H drive elevators (deg/s), T/B translators (cm/s), Z/X caster arms
input_map("DA_RammsInput_RammpGen1", imc, common + [
    binding(IA["MotorGroupA"], R, "lift.motor_swing_arm_*", rate=30.0),
    binding(IA["MotorGroupB"], R, "lift.dw_main_plate_*", rate=10.0),
    binding(IA["MotorGroupC"], R, "lift.*_caster_swing_arm", rate=30.0),
])
# IA_Ramms_Drive (2-D: X always a turn) carried the keyboard's drive keys until
# they moved onto the drive stick, whose X follows the drive mode; nothing maps
# or binds it now, so an older checkout's asset is removed.
OLD_DRIVE = ACTIONS + "/IA_Ramms_Drive"
if EAL.does_asset_exist(OLD_DRIVE):
    log("removed %s: %s" % (OLD_DRIVE, EAL.delete_asset(OLD_DRIVE)))
log("done")
