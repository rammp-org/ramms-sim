# Robot control outside Unreal, over RTPS

**Status (2026-12-27): Milestone 1 (driving RAMMP Gen1 in RAMMS with the controller outside Unreal) works end to end on Windows: rammp-drive's `drive_node` drives the MuJoCo Gen1 over RTPS through its motor boards (`Scripts/rammp_gen1_mujoco/run_rammp_gen1_boards.sh`). Left of it: a gamepad run on Windows and Linux. Of Milestones 2 and 3, the levelling law and the curb planner and executor are a library of their own, [rammp-mobility](https://github.com/rammp-org/rammp-mobility), and RammsCore uses it. The rest of Milestones 2 to 6 is planned.**

The goal is to run the RAMMP chairs' driving, self-levelling and curb traversal as portable C++ that runs the same way:
- on the robots (the MIB's ESP32, or the Jetson);
- on a PC against RAMMS, over the same RTPS topics the robots use.

The code builds on the cross-platform parts of [espp](https://github.com/esp-cpp/espp), and adds to espp where that helps. Where a law has moved to a library, RAMMS builds the library's sources and keeps no version of its own.

## Architecture today

What runs, and what talks to what, in Milestone 1's loop. `drive_node` (rammp-drive) plays the MIB's drive; RAMMS
plays the drive boards; the topics are rammp-rtps's, on domain 46 (the robots use 0).

```mermaid
flowchart LR
  subgraph input["Stick input"]
    gp["PC gamepad<br/>XInput, WinMM, evdev"]
    hmi["HMI joystick, or hmi_stub<br/>XYTwist + DriveCommand"]
  end
  subgraph node["drive_node: rammp-drive on espp, outside Unreal"]
    map["Stick to Demand"]
    sess["DriveSession<br/>enable, input timeout,<br/>both boards ready"]
    base["BaseDrive<br/>espp TrajectoryPlanner<br/>+ DiffDriveKinematics"]
    cmdr["DriveCommander<br/>accel limit, torque cap,<br/>coast at rest, roll guard"]
    mon["MotorMonitor"]
  end
  subgraph rtps["RTPS, domain 46"]
    cmd["rammp/mib/motor_command/drive_*<br/>MotorCommand, 20 Hz"]
    st["rammp/drive_*/motor_state<br/>MotorState, 20 Hz"]
    odom["rt/base/odom, rt/tf, rt/base/imu<br/>50 Hz"]
  end
  subgraph ramms["RAMMS: RAMMP Gen1 on MuJoCo"]
    cb["MotorCommand binding"]
    boards["URammsMotorBoardsDriveMode<br/>2 x BoardEmulator (pace_racer_sim)"]
    sel["URammsDriveModeSelector<br/>differential, curb, motor_boards"]
    servo["URammsRobotBaseComponent<br/>velocity servo, MuJoCo drive_l / drive_r"]
    sb["MotorState binding"]
    tel["Base telemetry bindings"]
  end
  gp --> map
  hmi --> map
  hmi --> sess
  map --> base --> cmdr --> cmd --> cb --> boards --> servo
  boards -- "arming selects motor_boards" --> sel
  servo --> sb --> st --> mon --> sess
  tel --> odom
```

The same code runs in more than one place: rammp-drive's components in `drive_node` (and, as ESP-IDF components, for
the MIB); `pace_racer_sim` in rammp-drive's `fake_boards` and tests and in RAMMS (the `ThirdParty/rammp-drive`
submodule); espp's RTPS stack in `drive_node`, the RammsRtps plugin and the MIB
firmware. On the robot the MIB firmware drives the real boards on the same topics; `drive_node`'s wheel speeds match
the MIB's `DifferentialDrive` to 2e-6 rad/s.

## Decisions (2026-12-19, the first one changed on 2026-12-27)

1. **One repository for driving, one for levelling and curbs.** (Until 2026-12-27: one each. A crossing levels the seat, both share their math, their tests' robots and the platforms' descriptions, and they are changed together; within the repository they stay components of their own.) Each repository is a set of components that build both as ESP-IDF components and as plain CMake for Linux, Windows and macOS, with host tests and a host app:

   | Repository | What it is | Starts from |
   | --- | --- | --- |
   | `rammp-drive` | Driving from a stick or a setpoint. Stick shaping, drive profiles, who may drive (control tokens), shared control, the base's kinematics, and the PACE RACER motor commands. | The MIB's `DriveController`, `DifferentialDrive` and `Arbiter`; RAMMS' drive stick and `RammsDriveHandOver` |
   | `rammp-mobility`: `rammp_level` | Self-levelling: the level law and loop, allocation to the legs, the arbiter. **There since 2026-12-27.** To come: attitude, and a plant per platform. | RammsCore `Private/Level/` |
   | `rammp-mobility`: `rammp_curb` | Curb traversal. Terrain fit and measurement, the planner, the executor, the speed law, the seat and the stick during a crossing. **There since 2026-12-27.** Its planners are behind one interface since 2026-12-28 (`CurbPlanner`): the per-wheel search, and a simple one to compare it with; one more is a class with a name. Every plan, the search's too since 2026-12-29, is checked and driven once in the model before a robot gets it. To come: the modes of a controller round them, the earlier gait axle by axle, and Gen1's rolling sequence. | RammsCore `Private/Curb/` |
   | `rammp-mobility`: `rammp_stability`, `rammp_monitor` | What a crossing is checked with, each on its own since 2026-12-28, for whatever drives a robot over a curb: how far it is from tipping, planned and measured; and what stops it on the way (the ground not as detected, the base off its attitude, the margin, a leg, a wheel's rim, readings lost, a chassis that runs away). `rammp_terrain` has the types they share with the planner. | `rammp_curb` |

   Both use the platforms' descriptions (geometry, legs, limits). Where those descriptions live is open; see [Open questions](#open-questions).

2. **Extract and share.** The laws in RammsCore move into `rammp-mobility`. RammsCore then builds a copy of its sources (`Scripts/sync_rammp_mobility.py` there), so the sim and the robots run the same code. The order of the work:
   1. Port a module to the library, in espp's types (below), with `double` and `float` both possible where it is to run on a microcontroller. (The levelling law has both. The curb planner and executor compute in `double` only: they are for a computer.)
   2. Hold it to RammsCore's own version. The levelling law was run beside the one it came from, on 2.4 million random steps, and gave the same answers to the last bit; its dry runs and tests moved with it. The curb planner and executor were held to theirs by every number their 230 tests compute, by 180 random crossings and by crossings of the whole robot in MuJoCo: the same to the last bit. [`Scripts/curb_bench`](../Scripts/curb_bench/README.md) compares two versions on thousands of crossings, and [`mujoco/robot_host`](../mujoco/robot_host/README.md) runs a robot's whole set of controllers on its MuJoCo model the same way.
   3. Switch RammsCore to the library. The Unreal-only parts stay in RammsCore as adapters: the plants that read the physics engine, the curb scope and the stability probe that query the world.

   Left in RammsCore of the control itself: the modes and motor loops of its components (`URammsCurbNegotiationController`, `URammsLevelAssistComponent`, the bases), the earlier per-axle gait, and Gen1's rolling sequence. While they are there, `mujoco/robot_host` runs them on a stand-in for Unreal.

3. **Sim in the loop first.** Each capability is brought up against RAMMS over RTPS before it runs on a robot, on a sim-only domain (46). See [Milestones](#milestones).

4. **espp grows where the robots need it:**
   - the hardware-free components that aren't in its PC build yet (`adrc`, `control_loop`, `plant`, `motor_controller`, `telemetry`, `canopen`);
   - 3D math (`Vector3d`, `Quaternion`): what the laws need in place of `FVector` and `FQuat`, and what IMU attitude needs;
   - reading a USB gamepad or joystick on a PC (Linux, Windows, macOS) into `espp::Joystick`;
   - generic drive kinematics and wheel odometry (differential first, then holonomic).

## The RTPS contract

[rammp-rtps](https://github.com/rammp-org/rammp-rtps) is the one source of topics and types. RAMMS (through RammsRtps), the MIB firmware and the new libraries all use it.

| What | Topics | In rammp-rtps | RAMMS today |
| --- | --- | --- | --- |
| Base telemetry | `rt/base/odom`, `rt/tf`, `rt/base/imu` | yes | publishes |
| Joint states, battery | `rt/base/joint_states`, `rt/base/battery_state` | yes | no |
| PACE RACER motors, per axis: `drive_left`, `drive_right`, `front_caster_left`, `front_caster_right` | `rammp/mib/motor_command/<axis>`, `rammp/<axis>/motor_state`, `rammp/mib/motor_tuning/<axis>` | yes | the drive axes' command and state (Milestone 1: `URammsMotorBoardsDriveMode`); not the casters, not tuning |
| The stick and drive requests | `XYTwist`, `DriveCommand`, `SeatCommand` | yes | no (rammp-drive's `drive_node --input hmi` takes `XYTwist` and `DriveCommand`) |
| Who drives, and the Jetson's setpoint | `rt/base/control_status`, `TwistSetpoint`, `/base/acquire_control` and the other control services | yes | no |
| The MIB's state | `MibStatus`, `SeatState` | yes | no |
| E-stop | `rammp/estop` | yes | no |
| Leg and lift actuators (Gen1's MCP266-driven legs, Gen2's lift-drive) | none yet | **no: Milestone 2 adds them** | no |
| Terrain ahead, for curbs | none yet | **no: Milestone 3** | no |

Two roles for RAMMS on the network:
- **Below the MIB** (milestones 1 to 3): RAMMS plays the motor boards and sensors. The new libraries, or the MIB firmware built for the host, play the MIB.
- **As the whole base** (Milestone 4): RAMMS also plays the MIB (drive requests, setpoints, control tokens, `MibStatus`, the e-stop). Jetson software (the orchestrator, capability engines) can then run against the sim unchanged.

## Milestones

1. **Drive Gen1 in RAMMS from a joystick, with the controller outside Unreal.**
   - **RAMMS:** the possessed robot takes `MotorCommand` on each PACE RACER axis and publishes `MotorState` at 20 Hz. A board model behind each axis follows the real board's behaviour (`docs/RACER-MOTOR-API.md`): arming, velocity, position and hold modes, limits, the 200 ms watchdog that ends in a safe stop and a hold, and latched faults cleared by `clear_fault_req_id`.
   - **espp:** the four extensions above.
   - **`rammp-drive`:** stick shaping and drive profiles, differential kinematics to wheel speeds, and the motor commands. Its host app reads a USB gamepad, or the HMI's `XYTwist`.
   - **Done when** the host app drives Gen1 around a RAMMS map from a gamepad on Windows and on Linux, and the watchdog stops the chair when the app quits.
   - **Where it stands (2026-12-23):**
     - RAMMS: `URammsMotorBoardsDriveMode` (`Source/Ramms/RammsMotorBoards.h`) on the Gen1 MuJoCo pawn, with
       rammp-drive's board emulator (the `ThirdParty/rammp-drive` submodule, header-only) and the drive axes' command
       and state endpoints in the base RTPS profile. Arming a board selects the `motor_boards` drive mode. Checked by
       `run_rammp_gen1_boards.sh`: forward 1.7 m, a left turn in place, `drive_node` killed mid-drive leaves the
       wheels held under `FAULT(WATCHDOG)`, and neither another drive mode's use of the wheels nor a simulation reset
       sends the chair back to where a board last held. Its torque ceiling is the motor's own: the MuJoCo Gen1 needs about 50 N*m
       to break into a turn in place, the real hub20 profile allows 34.
     - [rammp-drive](https://github.com/rammp-org/rammp-drive): `rammp_drive` (the MIB's drive logic on espp; wheel speeds match the
       MIB's `DifferentialDrive` to 2e-6 rad/s), `rammp_drive_rtps`, `pace_racer_sim`, and `drive_node`, `fake_boards`
       and `hmi_stub`; 42 test cases, built and passing with g++, clang and MSVC.
     - espp: the four extensions are in [v1.6.0](https://github.com/esp-cpp/espp/releases/tag/v1.6.0)
       (esp-cpp/espp#1012 to #1015), the 3D math with Python bindings; rammp-drive builds against that release.
       `HostGamepad`'s Windows backend compiles with MSVC, and its Linux backend has run against simulated evdev
       devices; no gamepad was connected to try either.
     - Left: a gamepad run (`drive_node --input gamepad`) on Windows and on Linux; a macOS gamepad backend.
2. **Self-levelling.**
   - **rammp-rtps:** actuator command and state topics for the legs and lifts.
   - **RAMMS:** takes the actuator commands and reports the actuators' state.
   - **`rammp-mobility`:** the ported law, loop and allocation (done: `rammp_level`; it builds for ESP32-S3 and ESP32-P4 too, in `float`), and plants for Gen1 and Gen2.
   - **RammsCore:** uses it in place of its own law (done). `Private/Level/` keeps the plants and the attitude sources.
3. **Curb traversal.**
   - **Terrain input:** a curb measurement or terrain topic, from the sim now and from perception (nvblox) on the robot.
   - **`rammp-mobility`:** the ported planner, executor and speed law (done: `rammp_curb`).
   - **RammsCore:** uses it in place of its own (done). `Private/Curb/` keeps what is drawn, what is recorded, and the way between Unreal's types and the library's.
4. **RAMMS as the whole base:** the MIB's topics and services from RAMMS, so Jetson software runs against the sim.
5. **On the robots:**
   - the libraries in the MIB firmware (ESP-IDF components);
   - the host apps on the Jetson;
   - then Gen2.
6. **Time and sim control:** sim time on RTPS, pause and step, for repeatable runs.

## Open questions

- **Where do levelling and curb traversal run on the robot?** The loops could run on the MIB, next to the actuators. The curb planner could run on the Jetson, which has the terrain map, or on the MIB as well. The libraries are portable, so this decides deployment only.
- **Where do the platform descriptions live?** Options:
  - a third repository (`rammp-platforms`) that the two use;
  - a component of `rammp-mobility`;
  - in rammp-rtps next to the axis table.
- **Gen1's legs.** The MIB drives them itself (MCP266, position control). Milestone 2 has to decide whether the leg contract is per actuator (like the PACE RACER axes) or one message for all the legs.
