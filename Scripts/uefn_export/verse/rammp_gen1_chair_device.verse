# RAMMP Gen1 power chair for UEFN: a player sits in it and drives it; at a 15 cm curb it climbs (or descends) with
# the motion recorded from the RAMMS simulation of the real robot (rammp_gen1_curb_data.verse).
#
# A kinematic vehicle: Verse moves the props, there is no physics. Seven props from the kit (the body and six
# wheels) plus a chair_device for the rider all move together each frame. A draft: see Scripts/uefn_export/README.md.
#
# Units and axes are Unreal's: cm, X forward, Y right, Z up, yaw positive to the right.

using { /Fortnite.com/Devices }
using { /Verse.org/Simulation }
using { /UnrealEngine.com/Temporary/SpatialMath }   # deprecated in 45.00: move to /Verse.org/SpatialMath then
using { /UnrealEngine.com/Temporary/Diagnostics }

ToMsg<localizes>(Text:string):message = "{Text}"

# A curb the chair can cross: put an invisible prop at the bottom of the curb face, on the road, with its +X
# pointing up onto the sidewalk. The face must be straight across Width and CurbHeight (15.2 cm) tall.
curb_marker := class<concrete>:
    @editable Marker:creative_prop = creative_prop{}
    @editable Width:float = 400.0

rammp_gen1_chair_device := class(creative_device):

    # The kit: Kit_Game_Body and Kit_Game_<wheel> imported as static meshes, each placed as a prop.
    # Place them anywhere; OnBegin puts the wheels on the body.
    @editable Body:creative_prop = creative_prop{}
    @editable DriveWheelL:creative_prop = creative_prop{}
    @editable DriveWheelR:creative_prop = creative_prop{}
    @editable FrontOmniL:creative_prop = creative_prop{}
    @editable FrontOmniR:creative_prop = creative_prop{}
    @editable RearOmniL:creative_prop = creative_prop{}
    @editable RearOmniR:creative_prop = creative_prop{}

    # The rider's seat (Chair Model: Invisible) and where it sits on the body.
    @editable Seat:chair_device = chair_device{}
    @editable SeatOffset:vector3 = vector3{X := -25.0, Y := 0.0, Z := 54.0}   # the cushion; tune to the chair device's pivot

    # Driving: four Input Trigger devices (Forward, Back, Left, Right), held to drive.
    @editable ForwardInput:input_trigger_device = input_trigger_device{}
    @editable BackInput:input_trigger_device = input_trigger_device{}
    @editable LeftInput:input_trigger_device = input_trigger_device{}
    @editable RightInput:input_trigger_device = input_trigger_device{}

    @editable Curbs:[]curb_marker = array{}
    @editable Messages:hud_message_device = hud_message_device{}

    @editable MaxSpeed:float = 120.0        # cm/s, forward
    @editable MaxReverse:float = 50.0       # cm/s
    @editable MaxTurnRate:float = 60.0      # deg/s
    @editable MaxCurbAngle:float = 10.0     # deg off square: the real Gen1's limit

    var Driver:?agent = false
    var Throttle:float = 0.0
    var Steer:float = 0.0
    var Forward:float = 0.0
    var Back:float = 0.0
    var Left:float = 0.0
    var Right:float = 0.0

    var Pos:vector3 = vector3{}
    var Yaw:float = 0.0
    var SpinL:float = 0.0   # wheel angles, degrees
    var SpinR:float = 0.0
    var SpinFront:float = 0.0
    var SpinRear:float = 0.0
    var Crossing:logic = false
    var LastWarning:float = -100.0

    OnBegin<override>()<suspends>:void =
        Start := Body.GetTransform()
        set Pos = Start.Translation
        if (StartYaw := Start.Rotation.GetYawPitchRollDegrees()[0]):
            set Yaw = StartYaw
        Seat.SeatedEvent.Subscribe(OnSeated)
        Seat.ExitedEvent.Subscribe(OnExited)
        ForwardInput.PressedEvent.Subscribe(OnForwardPressed)
        ForwardInput.ReleasedEvent.Subscribe(OnForwardReleased)
        BackInput.PressedEvent.Subscribe(OnBackPressed)
        BackInput.ReleasedEvent.Subscribe(OnBackReleased)
        LeftInput.PressedEvent.Subscribe(OnLeftPressed)
        LeftInput.ReleasedEvent.Subscribe(OnLeftReleased)
        RightInput.PressedEvent.Subscribe(OnRightPressed)
        RightInput.ReleasedEvent.Subscribe(OnRightReleased)
        PlaceAll(Pos, YawRotation(Yaw))
        var Last:float = GetSimulationElapsedTime()
        loop:
            Sleep(0.0)
            Now := GetSimulationElapsedTime()
            Dt := Clamp(Now - Last, 0.0, 0.1)
            set Last = Now
            if (not Crossing?):
                Drive(Dt)
                if (Up := FindCurb()?):
                    PlayCrossing(Up)

    # ---- input (any seated player drives; one rider at a time)
    OnSeated(Agent:agent):void = set Driver = option{Agent}
    OnExited(Agent:agent):void =
        set Driver = false
        set Forward = 0.0; set Back = 0.0; set Left = 0.0; set Right = 0.0
    OnForwardPressed(Agent:agent):void = set Forward = 1.0
    OnForwardReleased(Info:tuple(agent, float)):void = set Forward = 0.0
    OnBackPressed(Agent:agent):void = set Back = 1.0
    OnBackReleased(Info:tuple(agent, float)):void = set Back = 0.0
    OnLeftPressed(Agent:agent):void = set Left = 1.0
    OnLeftReleased(Info:tuple(agent, float)):void = set Left = 0.0
    OnRightPressed(Agent:agent):void = set Right = 1.0
    OnRightReleased(Info:tuple(agent, float)):void = set Right = 0.0

    # ---- driving: differential drive on level ground
    Drive(Dt:float):void =
        if (Driver?):
            set Throttle = Forward - Back
            set Steer = Right - Left
        else:
            set Throttle = 0.0
            set Steer = 0.0
        Speed := if (Throttle >= 0.0) then Throttle * MaxSpeed else Throttle * MaxReverse
        TurnDeg := Steer * MaxTurnRate * Dt
        set Yaw = NormalizeDeg(Yaw + TurnDeg)
        YawRad := Yaw * PiFloat / 180.0
        Step := Speed * Dt
        set Pos = Pos + vector3{X := Cos(YawRad) * Step, Y := Sin(YawRad) * Step, Z := 0.0}
        # wheels roll: the drive wheels differ in a turn (track 60.7 cm); the omnis just roll with the chair
        TurnArc := TurnDeg * PiFloat / 180.0 * 30.35
        set SpinL = WrapDeg(SpinL + (Step + TurnArc) / DriveWheelLRadius * 180.0 / PiFloat)
        set SpinR = WrapDeg(SpinR + (Step - TurnArc) / DriveWheelRRadius * 180.0 / PiFloat)
        set SpinFront = WrapDeg(SpinFront + Step / FrontOmniLRadius * 180.0 / PiFloat)
        set SpinRear = WrapDeg(SpinRear + Step / RearOmniLRadius * 180.0 / PiFloat)
        PlaceAll(Pos, YawRotation(Yaw))

    PlaceAll(At:vector3, Rot:rotation):void =
        if (Body.TeleportTo[At, Rot]) {}
        PlaceWheel(DriveWheelL, At, Rot, DriveWheelLPivot, SpinL)
        PlaceWheel(DriveWheelR, At, Rot, DriveWheelRPivot, SpinR)
        PlaceWheel(FrontOmniL, At, Rot, FrontOmniLPivot, SpinFront)
        PlaceWheel(FrontOmniR, At, Rot, FrontOmniRPivot, SpinFront)
        PlaceWheel(RearOmniL, At, Rot, RearOmniLPivot, SpinRear)
        PlaceWheel(RearOmniR, At, Rot, RearOmniRPivot, SpinRear)
        if (Seat.TeleportTo[At + Rot.RotateVector(SeatOffset), Rot]) {}

    # Rolling forward turns the front of a wheel down: a negative pitch.
    PlaceWheel(Wheel:creative_prop, At:vector3, Rot:rotation, Pivot:vector3, SpinDeg:float):void =
        Local := MakeRotationFromYawPitchRollDegrees(0.0, -SpinDeg, 0.0)
        if (Wheel.TeleportTo[At + Rot.RotateVector(Pivot), Local.RotateBy(Rot)]) {}

    # ---- curbs
    # option{true} (climb) or option{false} (descend) when the chair is where a crossing starts, square on and
    # driving toward the curb, after snapping the chair onto the crossing's exact start pose; else false.
    # (Not <decides>: a failure would roll back the warning it shows.)
    FindCurb():?logic =
        var Found:?logic = false
        if (Throttle <= 0.0):
            return false
        for (Curb : Curbs):
            MT := Curb.Marker.GetTransform()
            Rel := MT.Rotation.UnrotateVector(Pos - MT.Translation)
            if (not Found?, MarkerYaw := MT.Rotation.GetYawPitchRollDegrees()[0], Abs(Rel.Y) < Curb.Width / 2.0):
                # climbing: on the road, facing up the curb, at the climb's start distance
                if (Rel.Z < 5.0, Rel.X > -CurbUpFaceDistance - 20.0, Rel.X < -CurbUpFaceDistance + 5.0):
                    Off := NormalizeDeg(Yaw - MarkerYaw)
                    if (Abs(Off) <= MaxCurbAngle):
                        set Pos = MT.Translation + MT.Rotation.RotateVector(vector3{X := -CurbUpFaceDistance, Y := Rel.Y, Z := 0.0})
                        set Yaw = MarkerYaw
                        set Found = option{true}
                    else:
                        WarnOffSquare(Off)
                # descending: on the sidewalk, facing down the curb
                if (not Found?, Rel.Z > CurbHeight - 5.0, Rel.X < CurbDownFaceDistance + 20.0, Rel.X > CurbDownFaceDistance - 5.0):
                    Off := NormalizeDeg(Yaw - MarkerYaw - 180.0)
                    if (Abs(Off) <= MaxCurbAngle):
                        set Pos = MT.Translation + MT.Rotation.RotateVector(vector3{X := CurbDownFaceDistance, Y := Rel.Y, Z := CurbHeight})
                        set Yaw = NormalizeDeg(MarkerYaw + 180.0)
                        set Found = option{false}
                    else:
                        WarnOffSquare(Off)
        Found

    # As the real controller does, it says why it will not cross: "26 deg off square (at most 10)".
    WarnOffSquare(Off:float):void =
        Now := GetSimulationElapsedTime()
        if (Now - LastWarning > 3.0, D := Driver?, Deg := Round[Abs(Off)], Max := Round[MaxCurbAngle]):
            set LastWarning = Now
            Messages.Show(D, ToMsg("Not crossing: {Deg} deg off square (at most {Max}). Square up to the curb."))

    PlayCrossing(Up:logic)<suspends>:void =
        set Crossing = true
        Keys := if (Up?) then CurbUpKeys else CurbDownKeys
        Count := if (Up?) then CurbUpKeyCount else CurbDownKeyCount
        StartPos := Pos
        StartRot := YawRotation(Yaw)
        var PrevT:float = 0.0
        for (I := 1..Count - 1):
            if (K := Key[Keys, I]):
                Dt := K.T - PrevT
                set PrevT = K.T
                BodyPos := StartPos + StartRot.RotateVector(K.BodyLoc)
                BodyRot := K.BodyRot.RotateBy(StartRot)
                spawn{ Body.MoveTo(BodyPos, BodyRot, Dt) }
                spawn{ Seat.MoveTo(BodyPos + BodyRot.RotateVector(SeatOffset), BodyRot, Dt) }
                spawn{ MoveWheel(DriveWheelL, BodyPos, BodyRot, K.Wheels, 0, Dt) }
                spawn{ MoveWheel(DriveWheelR, BodyPos, BodyRot, K.Wheels, 1, Dt) }
                spawn{ MoveWheel(FrontOmniL, BodyPos, BodyRot, K.Wheels, 2, Dt) }
                spawn{ MoveWheel(FrontOmniR, BodyPos, BodyRot, K.Wheels, 3, Dt) }
                spawn{ MoveWheel(RearOmniL, BodyPos, BodyRot, K.Wheels, 4, Dt) }
                spawn{ MoveWheel(RearOmniR, BodyPos, BodyRot, K.Wheels, 5, Dt) }
                Sleep(Dt)
                # the clip ends on the far level: carry on driving from where it left the chair
                if (I = Count - 1):
                    set Pos = vector3{X := BodyPos.X, Y := BodyPos.Y, Z := StartPos.Z + (if (Up?) then CurbHeight else -CurbHeight)}
                    if (EndYaw := BodyRot.GetYawPitchRollDegrees()[0]):
                        set Yaw = EndYaw
        PlaceAll(Pos, YawRotation(Yaw))
        set Crossing = false

    MoveWheel(Wheel:creative_prop, BodyPos:vector3, BodyRot:rotation, Wheels:[]wheel_key, Index:int, Dt:float)<suspends>:void =
        if (W := Wheels[Index]):
            Wheel.MoveTo(BodyPos + BodyRot.RotateVector(W.Loc), W.Rot.RotateBy(BodyRot), Dt)

wheel_key := struct:
    Loc:vector3
    Rot:rotation

curb_key := struct:
    T:float
    BodyLoc:vector3
    BodyRot:rotation
    Wheels:[]wheel_key

# Key I of a flattened clip (rammp_gen1_curb_data.verse: CurbKeyStride floats per key).
Key(Keys:[]float, I:int)<decides><transacts>:curb_key =
    B := I * CurbKeyStride
    T := Keys[B]
    X := Keys[B + 1]; Y := Keys[B + 2]; Z := Keys[B + 3]
    Yaw := Keys[B + 4]; Pitch := Keys[B + 5]; Roll := Keys[B + 6]
    Wheels := for (W := 0..5, O := B + 7 + W * 6, WX := Keys[O], WY := Keys[O + 1], WZ := Keys[O + 2],
                   WYaw := Keys[O + 3], WPitch := Keys[O + 4], WRoll := Keys[O + 5]):
        wheel_key{Loc := vector3{X := WX, Y := WY, Z := WZ}, Rot := MakeRotationFromYawPitchRollDegrees(WYaw, WPitch, WRoll)}
    Wheels.Length = 6
    curb_key{T := T, BodyLoc := vector3{X := X, Y := Y, Z := Z}, BodyRot := MakeRotationFromYawPitchRollDegrees(Yaw, Pitch, Roll), Wheels := Wheels}

YawRotation(YawDeg:float)<transacts>:rotation = MakeRotationFromYawPitchRollDegrees(YawDeg, 0.0, 0.0)

NormalizeDeg(A:float)<transacts>:float =
    var R:float = A
    loop:
        if (R > 180.0):
            set R -= 360.0
        else if (R < -180.0):
            set R += 360.0
        else:
            break
    R

WrapDeg(A:float)<transacts>:float = NormalizeDeg(A)
