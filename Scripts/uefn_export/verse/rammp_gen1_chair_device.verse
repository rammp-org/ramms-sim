# RAMMP Gen1 power chair for UEFN: a player sits in it and drives it; at a 15 cm curb it climbs (or descends) with
# the motion recorded from the RAMMS simulation of the real robot (rammp_gen1_curb_data.verse).
#
# A kinematic vehicle: Verse moves the parts, there is no physics. The parts are Scene Graph entities (a placed
# static mesh is not a creative_prop at runtime, so it cannot be teleported): each carries its mesh and one of the
# marker components below, by which the device finds it. A chair_device carries the rider. A draft: see
# Scripts/uefn_export/README.md.
#
# Units and axes are Unreal's: cm, X forward, Y right, Z up, yaw positive to the right.

using { /Fortnite.com/Devices }
using { /Fortnite.com/Characters }
using { /Verse.org/Simulation }
using { /Verse.org/SceneGraph }
using { /Verse.org/SceneGraph/KeyframedMovement }
using { /UnrealEngine.com/Temporary/SpatialMath }   # deprecated in 45.00: move to /Verse.org/SpatialMath then
using { /UnrealEngine.com/Temporary/Diagnostics }

ToMsg<localizes>(Text:string):message = "{Text}"

# Add one of these to each part's entity (Scene Graph), next to its mesh component.
rammp_gen1_body := class<final_super>(component){}
rammp_gen1_drive_wheel_l := class<final_super>(component){}
rammp_gen1_drive_wheel_r := class<final_super>(component){}
rammp_gen1_front_omni_l := class<final_super>(component){}
rammp_gen1_front_omni_r := class<final_super>(component){}
rammp_gen1_rear_omni_l := class<final_super>(component){}
rammp_gen1_rear_omni_r := class<final_super>(component){}
# A curb the chair can cross: an entity at the bottom of the curb face, on the road, with its +X pointing up onto the
# sidewalk. The face must be straight across CurbWidth and CurbHeight (15.2 cm) tall.
rammp_curb_marker := class<final_super>(component){}

rammp_gen1_chair_device := class(creative_device):

    # The rider's seat (Chair Model: Invisible) and where it sits on the body.
    @editable Seat:chair_device = chair_device{}
    @editable SeatOffset:vector3 = vector3{X := -25.0, Y := 0.0, Z := 10.0}   # where the chair device goes so the rider sits on the cushion (54 cm up)

    # Driving: four Input Trigger devices (Forward, Back, Left, Right), held to drive.
    @editable ForwardInput:input_trigger_device = input_trigger_device{}
    @editable BackInput:input_trigger_device = input_trigger_device{}
    @editable LeftInput:input_trigger_device = input_trigger_device{}
    @editable RightInput:input_trigger_device = input_trigger_device{}

    @editable Messages:hud_message_device = hud_message_device{}

    # The camera while seated: an Orbit camera device (Add to Players on Start off), aimed with the mouse; with
    # LookToSteer the chair follows where it looks.
    @editable ChaseCamera:gameplay_camera_orbit_device = gameplay_camera_orbit_device{}

    @editable MaxSpeed:float = 120.0        # cm/s, forward
    @editable MaxReverse:float = 50.0       # cm/s
    @editable MaxTurnRate:float = 60.0      # deg/s
    @editable MaxCurbAngle:float = 10.0     # deg off square: the real Gen1's limit
    @editable CurbWidth:float = 400.0       # cm across each curb marker
    @editable LookToSteer:logic = true     # while driving, steer toward the rider's view (A/D still turn in place)
    @editable DriveStep:float = 0.1        # s per driving step (each played as one smooth move)
    @editable MaxStep:float = 6.0          # cm of step or drop the chair drives over without a curb marker

    var Body:?entity = false
    var DriveWheelL:?entity = false
    var DriveWheelR:?entity = false
    var FrontOmniL:?entity = false
    var FrontOmniR:?entity = false
    var RearOmniL:?entity = false
    var RearOmniR:?entity = false
    var Curbs:[]entity = array{}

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
    var LastReport:float = -100.0
    var ProbeHits:int = 0
    var StepSpinL:float = 0.0   # each wheel's turn over the last step, degrees (not wrapped)
    var StepSpinR:float = 0.0
    var StepSpinFront:float = 0.0
    var StepSpinRear:float = 0.0

    OnBegin<override>()<suspends>:void =
        if (Sim := GetSimulationEntity[]):
            set Body = FindPart(Sim, rammp_gen1_body)
            set DriveWheelL = FindPart(Sim, rammp_gen1_drive_wheel_l)
            set DriveWheelR = FindPart(Sim, rammp_gen1_drive_wheel_r)
            set FrontOmniL = FindPart(Sim, rammp_gen1_front_omni_l)
            set FrontOmniR = FindPart(Sim, rammp_gen1_front_omni_r)
            set RearOmniL = FindPart(Sim, rammp_gen1_rear_omni_l)
            set RearOmniR = FindPart(Sim, rammp_gen1_rear_omni_r)
            set Curbs = for (M : Sim.FindDescendantEntitiesWithComponent(rammp_curb_marker)) do M
        if (B := Body?):
            Start := FromTransform(B.GetGlobalTransform())
            set Pos = Start.Translation
            if (StartYaw := Start.Rotation.GetYawPitchRollDegrees()[0]):
                set Yaw = StartYaw
        else:
            Print("rammp_gen1_chair_device: no entity with a rammp_gen1_body component")
        Print("rammp_gen1_chair_device: {Curbs.Length} curb markers")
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
        var LastTime:float = GetSimulationElapsedTime()
        loop:
            # driving runs in short steps, each played as a smooth move (keyframed on the body, MoveTo on the
            # devices) that clients interpolate, rather than a teleport every frame
            Sleep(DriveStep)
            Now := GetSimulationElapsedTime()
            Dt := Clamp(Now - LastTime, 0.0, 3.0 * DriveStep)
            set LastTime = Now
            if (not Crossing?):
                FromPos := Pos
                FromYaw := Yaw
                Drive(Dt)
                Found := FindCurb()   # not in the if: it shows a message, which cannot be rolled back
                if (Up := Found?):
                    # no move toward the step's pose: the crossing starts from the curb's start pose
                    PauseMoves()
                    PlayCrossing(Up)
                    set LastTime = GetSimulationElapsedTime()   # the crossing's time is not a driving step's
                else:
                    MoveAll(FromPos, FromYaw, Dt)

    FindPart(Sim:entity, Kind:castable_subtype(component)):?entity =
        for (E : Sim.FindDescendantEntitiesWithComponent(Kind)):
            return option{E}
        false

    # ---- input: the seated rider's only (the input devices fire for every player)
    OnSeated(Agent:agent):void =
        set Driver = option{Agent}
        ChaseCamera.AddTo(Agent)
        Print("rammp_gen1_chair_device: seated")
    OnExited(Agent:agent):void =
        set Driver = false
        ChaseCamera.RemoveFrom(Agent)
        set Forward = 0.0; set Back = 0.0; set Left = 0.0; set Right = 0.0
    IsDriver(Agent:agent)<decides><transacts>:void =
        D := Driver?
        D = Agent
    OnForwardPressed(Agent:agent):void = if (IsDriver[Agent]) { set Forward = 1.0 }
    OnForwardReleased(Info:tuple(agent, float)):void = if (IsDriver[Info(0)]) { set Forward = 0.0 }
    OnBackPressed(Agent:agent):void = if (IsDriver[Agent]) { set Back = 1.0 }
    OnBackReleased(Info:tuple(agent, float)):void = if (IsDriver[Info(0)]) { set Back = 0.0 }
    OnLeftPressed(Agent:agent):void = if (IsDriver[Agent]) { set Left = 1.0 }
    OnLeftReleased(Info:tuple(agent, float)):void = if (IsDriver[Info(0)]) { set Left = 0.0 }
    OnRightPressed(Agent:agent):void = if (IsDriver[Agent]) { set Right = 1.0 }
    OnRightReleased(Info:tuple(agent, float)):void = if (IsDriver[Info(0)]) { set Right = 0.0 }

    # ---- driving: differential drive, following the ground; it stops at walls, steps and edges itself. Plans the
    # step (Pos, Yaw and the wheels' turns); MoveAll plays it.
    Drive(Dt:float):void =
        if (Driver?):
            set Throttle = Forward - Back
            set Steer = Right - Left
        else:
            set Throttle = 0.0
            set Steer = 0.0
        Speed := if (Throttle >= 0.0) then Throttle * MaxSpeed else Throttle * MaxReverse
        var TurnDeg:float = Steer * MaxTurnRate * Dt
        # look to steer: while driving, the chair turns toward where the rider looks, at its turn rate
        if (LookToSteer?, Throttle <> 0.0, D := Driver?, C := D.GetFortCharacter[], ViewYaw := C.GetViewRotation().GetYawPitchRollDegrees()[0]):
            Limit := MaxTurnRate * Dt
            set TurnDeg = Clamp(NormalizeDeg(ViewYaw - Yaw), -Limit, Limit)
        var Step:float = Speed * Dt
        # the turn, unless it swings the chair into something or over an edge
        if (TurnDeg <> 0.0):
            TurnRot := YawRotation(NormalizeDeg(Yaw + TurnDeg))
            Swept := Blocked(Pos, TurnRot, vector3{X := 0.0, Y := 0.0, Z := -0.5}, true)
            Ground := GroundUnder(Pos, TurnRot)
            if (Swept?):
                set TurnDeg = 0.0
            else if (not Ground?):
                set TurnDeg = 0.0
        set Yaw = NormalizeDeg(Yaw + TurnDeg)
        Rot := YawRotation(Yaw)
        YawRad := Yaw * PiFloat / 180.0
        # the step, unless it runs into something, up or down a step, or off an edge
        if (Step <> 0.0):
            Move := vector3{X := Cos(YawRad) * Step, Y := Sin(YawRad) * Step, Z := 0.0}
            Swept := Blocked(Pos, Rot, Move, false)
            Ground := GroundUnder(Pos + Move, Rot)
            if (Swept?):
                set Step = 0.0
            else if (Z := Ground?):
                set Pos = vector3{X := Pos.X + Move.X, Y := Pos.Y + Move.Y, Z := Z}
            else:
                set Step = 0.0
        # wheels roll: the drive wheels differ in a turn (track 60.7 cm); the omnis just roll with the chair
        TurnArc := TurnDeg * PiFloat / 180.0 * 30.35
        set StepSpinL = (Step + TurnArc) / DriveWheelLRadius * 180.0 / PiFloat
        set StepSpinR = (Step - TurnArc) / DriveWheelRRadius * 180.0 / PiFloat
        set StepSpinFront = Step / FrontOmniLRadius * 180.0 / PiFloat
        set StepSpinRear = Step / RearOmniLRadius * 180.0 / PiFloat
        set SpinL = NormalizeDeg(SpinL + StepSpinL)
        set SpinR = NormalizeDeg(SpinR + StepSpinR)
        set SpinFront = NormalizeDeg(SpinFront + StepSpinFront)
        set SpinRear = NormalizeDeg(SpinRear + StepSpinRear)

    # Moves the chair from (FromPos, FromYaw) to (Pos, Yaw) over Dt: the body by a keyframe (the wheels are its
    # children and follow), the seat and the chase camera by MoveTo, and each wheel's spin by its own keyframe.
    MoveAll(FromPos:vector3, FromYaw:float, Dt:float):void =
        Rot := YawRotation(Yaw)
        if (B := Body?, K := B.GetComponent[keyframed_movement_component]):
            # from where the body is now (a move may still be under way) to where the chair should be one step
            # later; a little longer than the step, so the next move takes over before this one ends
            Now := FromTransform(B.GetGlobalTransform())
            NowYaw := if (Y := Now.Rotation.GetYawPitchRollDegrees()[0]) then Y else FromYaw
            Ahead := 1.5
            Target := Pos + (Pos - FromPos) * (Ahead - 1.0)
            TargetYaw := Yaw + NormalizeDeg(Yaw - FromYaw) * (Ahead - 1.0)
            Delta := transform{Translation := Target - Now.Translation, Rotation := YawRotation(NormalizeDeg(TargetYaw - NowYaw)), Scale := vector3{X := 0.0, Y := 0.0, Z := 0.0}}
            K.SetKeyframes(array{keyframed_movement_delta{Transform := FromTransform(Delta), Duration := Dt * Ahead, Easing := linear_easing_function{}}}, oneshot_keyframed_movement_playback_mode{})
            K.Play()
            SpinWheel(DriveWheelL, DriveWheelLPivot, SpinL, StepSpinL, Dt * Ahead, Ahead)
            SpinWheel(DriveWheelR, DriveWheelRPivot, SpinR, StepSpinR, Dt * Ahead, Ahead)
            SpinWheel(FrontOmniL, FrontOmniLPivot, SpinFront, StepSpinFront, Dt * Ahead, Ahead)
            SpinWheel(FrontOmniR, FrontOmniRPivot, SpinFront, StepSpinFront, Dt * Ahead, Ahead)
            SpinWheel(RearOmniL, RearOmniLPivot, SpinRear, StepSpinRear, Dt * Ahead, Ahead)
            SpinWheel(RearOmniR, RearOmniRPivot, SpinRear, StepSpinRear, Dt * Ahead, Ahead)
            spawn{ Seat.MoveTo(Pos + Rot.RotateVector(SeatOffset), Rot, Dt) }
            if (Driver?):
                spawn{ ChaseCamera.MoveTo(Pos, Rot, Dt) }
        else:
            PlaceAll(Pos, Rot)

    # A wheel's spin over the step (StepDeg, not wrapped: a fast step may turn it more than half a turn): keyframed
    # when it has a keyframed_movement_component (smooth), else set to SpinDeg.
    SpinWheel(Wheel:?entity, Pivot:vector3, SpinDeg:float, StepDeg:float, Duration:float, Ahead:float):void =
        if (E := Wheel?):
            if (K := E.GetComponent[keyframed_movement_component]):
                Turn := StepDeg * Ahead
                Delta := transform{Translation := vector3{X := 0.0, Y := 0.0, Z := 0.0}, Rotation := MakeRotationFromYawPitchRollDegrees(0.0, -Turn, 0.0), Scale := vector3{X := 0.0, Y := 0.0, Z := 0.0}}
                K.SetKeyframes(array{keyframed_movement_delta{Transform := FromTransform(Delta), Duration := Duration, Easing := linear_easing_function{}}}, oneshot_keyframed_movement_playback_mode{})
                K.Play()
            else:
                E.SetLocalTransform(FromTransform(transform{Translation := Pivot, Rotation := MakeRotationFromYawPitchRollDegrees(0.0, -SpinDeg, 0.0), Scale := vector3{X := 1.0, Y := 1.0, Z := 1.0}}))

    # The ground height under the chair at a pose: where its drive wheels stand. Only Scene Graph geometry can be
    # probed from Verse, so with no such ground under any probe the chair keeps its height (it is on ordinary
    # geometry it cannot see). It fails (false) when some probes find ground and others do not (an edge), or ground
    # more than MaxStep above or below the chair's (a step it cannot take; a curb is crossed only at a curb marker).
    GroundUnder(At:vector3, Rot:rotation):?float =
        var Sum:float = 0.0
        var Wheels:int = 0
        var Found:int = 0
        var Missing:int = 0
        for (Index -> Probe : GroundProbes):
            Hit := GroundZ(At + Rot.RotateVector(Probe))
            if (G := Hit?):
                if (Abs(G - Pos.Z) > MaxStep):
                    Report("ground probe {Index}: a step of {G - Pos.Z} cm")
                    return false
                set Found += 1
                if (Probe.X = -5.0):
                    set Sum += G
                    set Wheels += 1
            else:
                set Missing += 1
        if (Found = 0):
            return option{Pos.Z}
        if (Missing > 0):
            Report("ground probes: an edge ({Missing} of {Found + Missing} over nothing)")
            return false
        if (Wheels = 2) then option{Sum / 2.0} else option{Pos.Z}

    # The highest surface a small sphere swept down from 30 cm above a point touches, within MaxStep + 30 cm below
    # it, else false. (Walls in reach count too: the step test in GroundUnder refuses those.)
    GroundZ(P:vector3):?float =
        var Best:?float = false
        set ProbeHits = 0
        if (B := Body?):
            Start := FromTransform(transform{Translation := P + vector3{X := 0.0, Y := 0.0, Z := 30.0}, Rotation := IdentityRotation(), Scale := vector3{X := 1.0, Y := 1.0, Z := 1.0}})
            Ball := collision_sphere{Radius := FromVector3(vector3{X := 3.0, Y := 0.0, Z := 0.0}).Forward}
            for (Hit : B.FindSweepHits(FromVector3(vector3{X := 0.0, Y := 0.0, Z := -(MaxStep + 60.0)}), Start, Ball)):
                set ProbeHits += 1
                C := FromVector3(Hit.ContactPosition)
                if (Old := Best?, Old >= C.Z) {} else:
                    set Best = option{C.Z}
        Best

    # A debug line at most once a second.
    Report(Text:string):void =
        Now := GetSimulationElapsedTime()
        if (Now - LastReport > 1.0):
            set LastReport = Now
            Print("rammp_gen1_chair_device: {Text}")

    # Whether the chair's box (wheels to seat back, 8 cm above the ground to its top) runs into something wall-like
    # moving from From by Move: a hit along the way, or something already touching the box's outline (not the rider,
    # who is inside it) that the move pushes into, or any such thing for a turn (Turning).
    Blocked(From:vector3, Rot:rotation, Move:vector3, Turning:logic):?logic =
        if (B := Body?):
            Center := From + Rot.RotateVector(vector3{X := -27.5, Y := 0.0, Z := 63.0})
            Start := FromTransform(transform{Translation := Center, Rotation := Rot, Scale := vector3{X := 1.0, Y := 1.0, Z := 1.0}})
            # half extents, through the converter (Unreal's Y right is Verse's Left, so -Y keeps them positive)
            Box := collision_box{Extents := FromVector3(vector3{X := 61.0, Y := -37.0, Z := 55.0})}
            for (Hit : B.FindSweepHits(FromVector3(Move), Start, Box)):
                N := FromVector3(Hit.ContactNormal)
                Len := Sqrt(N.X * N.X + N.Y * N.Y + N.Z * N.Z)
                if (Len > 0.0, Abs(N.Z) < 0.7 * Len):
                    if (Hit.SourceHitDistance > 0.0):
                        return option{true}
                    L := Rot.UnrotateVector(FromVector3(Hit.ContactPosition) - Center)
                    if (Abs(L.X) > 56.0 or Abs(L.Y) > 32.0):
                        if (Turning?):
                            return option{true}
                        if (N.X * Move.X + N.Y * Move.Y < 0.0):
                            return option{true}
        false

    # Holds the body and the wheels where their keyframed moves have got to (Stop would reset them).
    PauseMoves():void =
        Parts := array{Body, DriveWheelL, DriveWheelR, FrontOmniL, FrontOmniR, RearOmniL, RearOmniR}
        for (Part : Parts, E := Part?, K := E.GetComponent[keyframed_movement_component]):
            K.Pause()

    PlaceAll(At:vector3, Rot:rotation):void =
        Place(Body, At, Rot)
        PlaceWheel(DriveWheelL, At, Rot, DriveWheelLPivot, SpinL)
        PlaceWheel(DriveWheelR, At, Rot, DriveWheelRPivot, SpinR)
        PlaceWheel(FrontOmniL, At, Rot, FrontOmniLPivot, SpinFront)
        PlaceWheel(FrontOmniR, At, Rot, FrontOmniRPivot, SpinFront)
        PlaceWheel(RearOmniL, At, Rot, RearOmniLPivot, SpinRear)
        PlaceWheel(RearOmniR, At, Rot, RearOmniRPivot, SpinRear)
        if (Seat.TeleportTo[At + Rot.RotateVector(SeatOffset), Rot]) {}
        if (Driver?, ChaseCamera.TeleportTo[At, YawRotation(Yaw)]) {}

    Place(Part:?entity, At:vector3, Rot:rotation):void =
        if (E := Part?):
            E.SetGlobalTransform(FromTransform(transform{Translation := At, Rotation := Rot, Scale := vector3{X := 1.0, Y := 1.0, Z := 1.0}}))

    # Rolling forward turns the front of a wheel down: a negative pitch.
    PlaceWheel(Wheel:?entity, At:vector3, Rot:rotation, Pivot:vector3, SpinDeg:float):void =
        Local := MakeRotationFromYawPitchRollDegrees(0.0, -SpinDeg, 0.0)
        Place(Wheel, At + Rot.RotateVector(Pivot), Local.RotateBy(Rot))

    # ---- curbs
    # option{true} (climb) or option{false} (descend) when the chair is where a crossing starts, square on and
    # driving toward the curb, after snapping the chair onto the crossing's exact start pose; else false. Facing the
    # curb but more than MaxCurbAngle off square, it says why not; driving away from it, nothing.
    # (Not <decides>: a failure would roll back the warning it shows.)
    FindCurb():?logic =
        var Found:?logic = false
        if (Throttle <= 0.0):
            return false
        for (Marker : Curbs):
            MT := FromTransform(Marker.GetGlobalTransform())
            Rel := MT.Rotation.UnrotateVector(Pos - MT.Translation)
            if (not Found?, MarkerYaw := MT.Rotation.GetYawPitchRollDegrees()[0], Abs(Rel.Y) < CurbWidth / 2.0):
                # climbing: on the road, facing up the curb, at the climb's start distance
                if (Rel.Z > -5.0, Rel.Z < 5.0, Rel.X > -CurbUpFaceDistance - 20.0, Rel.X < -CurbUpFaceDistance + 5.0, Off := NormalizeDeg(Yaw - MarkerYaw), Abs(Off) < 90.0):
                    if (Abs(Off) <= MaxCurbAngle):
                        set Pos = MT.Translation + MT.Rotation.RotateVector(vector3{X := -CurbUpFaceDistance, Y := Rel.Y, Z := 0.0})
                        set Yaw = MarkerYaw
                        set Found = option{true}
                    else:
                        WarnOffSquare(Off)
                # descending: on the sidewalk, facing down the curb
                if (not Found?, Rel.Z > CurbHeight - 5.0, Rel.Z < CurbHeight + 5.0, Rel.X < CurbDownFaceDistance + 20.0, Rel.X > CurbDownFaceDistance - 5.0, Off := NormalizeDeg(Yaw - MarkerYaw - 180.0), Abs(Off) < 90.0):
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
        if (Now - LastWarning > 3.0, D := Driver?, Deg := Round[Abs(Off)], Limit := Round[MaxCurbAngle]):
            set LastWarning = Now
            Messages.Show(D, ToMsg("Not crossing: {Deg} deg off square (at most {Limit}). Square up to the curb."))

    # Plays a recorded crossing from the chair's current pose, interpolating between its keys every frame.
    PlayCrossing(Up:logic)<suspends>:void =
        set Crossing = true
        Keys := if (Up?) then CurbUpKeys else CurbDownKeys
        Count := if (Up?) then CurbUpKeyCount else CurbDownKeyCount
        StartPos := Pos
        StartRot := YawRotation(Yaw)
        var I:int = 0
        var T:float = 0.0
        var LastTime:float = GetSimulationElapsedTime()
        loop:
            Sleep(0.0)
            Now := GetSimulationElapsedTime()
            set T += Clamp(Now - LastTime, 0.0, 0.1)
            set LastTime = Now
            # the key interval holding T
            loop:
                if (I < Count - 2, Next := Key[Keys, I + 1], Next.T <= T):
                    set I += 1
                else:
                    break
            if (K0 := Key[Keys, I], K1 := Key[Keys, Min(I + 1, Count - 1)]):
                A := if (K1.T > K0.T) then Clamp((T - K0.T) / (K1.T - K0.T), 0.0, 1.0) else 1.0
                BodyPos := StartPos + StartRot.RotateVector(Lerp(K0.BodyLoc, K1.BodyLoc, A))
                BodyRot := Blend(K0.BodyRot, K1.BodyRot, A).RotateBy(StartRot)
                Place(Body, BodyPos, BodyRot)
                if (Seat.TeleportTo[BodyPos + BodyRot.RotateVector(SeatOffset), BodyRot]) {}
                PlaceKeyedWheel(DriveWheelL, BodyPos, BodyRot, K0, K1, 0, A)
                PlaceKeyedWheel(DriveWheelR, BodyPos, BodyRot, K0, K1, 1, A)
                PlaceKeyedWheel(FrontOmniL, BodyPos, BodyRot, K0, K1, 2, A)
                PlaceKeyedWheel(FrontOmniR, BodyPos, BodyRot, K0, K1, 3, A)
                PlaceKeyedWheel(RearOmniL, BodyPos, BodyRot, K0, K1, 4, A)
                PlaceKeyedWheel(RearOmniR, BodyPos, BodyRot, K0, K1, 5, A)
                if (I >= Count - 2, A >= 1.0):
                    # the clip ends on the far level: carry on driving from where it left the chair
                    set Pos = vector3{X := BodyPos.X, Y := BodyPos.Y, Z := StartPos.Z + (if (Up?) then CurbHeight else -CurbHeight)}
                    if (EndYaw := BodyRot.GetYawPitchRollDegrees()[0]):
                        set Yaw = EndYaw
                    break
            else:
                break
        PlaceAll(Pos, YawRotation(Yaw))
        set Crossing = false

    PlaceKeyedWheel(Wheel:?entity, BodyPos:vector3, BodyRot:rotation, K0:curb_key, K1:curb_key, Index:int, A:float):void =
        if (W0 := K0.Wheels[Index], W1 := K1.Wheels[Index]):
            Place(Wheel, BodyPos + BodyRot.RotateVector(Lerp(W0.Loc, W1.Loc, A)), Blend(W0.Rot, W1.Rot, A).RotateBy(BodyRot))

# Where the chair looks for ground (cm, chair frame): ahead of the front omni wheels, behind the rear ones, and under
# the drive wheels, whose two heights set the chair's.
GroundProbes:[]vector3 = array{vector3{X := 33.0, Y := -20.0, Z := 0.0}, vector3{X := 33.0, Y := 20.0, Z := 0.0}, vector3{X := -88.0, Y := -20.0, Z := 0.0}, vector3{X := -88.0, Y := 20.0, Z := 0.0}, vector3{X := -5.0, Y := -30.0, Z := 0.0}, vector3{X := -5.0, Y := 30.0, Z := 0.0}}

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
    Wheels := for (W := 0..5, O := B + 7 + W * 6, WX := Keys[O], WY := Keys[O + 1], WZ := Keys[O + 2], WYaw := Keys[O + 3], WPitch := Keys[O + 4], WRoll := Keys[O + 5]):
        wheel_key{Loc := vector3{X := WX, Y := WY, Z := WZ}, Rot := MakeRotationFromYawPitchRollDegrees(WYaw, WPitch, WRoll)}
    Wheels.Length = 6
    curb_key{T := T, BodyLoc := vector3{X := X, Y := Y, Z := Z}, BodyRot := MakeRotationFromYawPitchRollDegrees(Yaw, Pitch, Roll), Wheels := Wheels}

# The rotation A of the way from R0 to R1 (the shorter way round).
Blend(R0:rotation, R1:rotation, A:float)<transacts>:rotation =
    if (R := Slerp[R0, R1, A]) then R else R1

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
