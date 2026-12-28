# Parallel Headless Simulation for Policy Training & Data Collection

**Status (2026-12-24): several packaged instances run headless side by side, on Windows and on a
Jetson; the orchestration, SLURM, data collection and training-loop work (Phases 2 to 4) is not
started.** [Several headless instances](parallel_headless.md) walks through setting them up. Three instances of a RAMMP Gen1 map at once were checked through URLab's bridge: a client
takes each robot, its controls arrive, and a seeded episode repeats bit for bit. Still open for
Phase 1: an x86_64 Linux node with RT cores, and the container image.

## Goal

Run RAMMS at scale on SLURM GPU clusters for robotics policy training, evaluation and dataset
collection. The instances run headless but still render: cameras, ToF and sonar need a real RHI.
Two modes share one launch and isolation infrastructure: online RL with the sim in the loop
(no storage), and offline episode collection (repeatable).

Mass-parallel *training* belongs in MJX/mjlab where possible. RAMMS provides sensor-rich
rollouts, data for vision policies, and evaluation.

## Decisions of record

- **GPU nodes:** RT-core GPUs (for example RTX 6000 Pro). The plan of record is the ToF/sonar
  GPU inline ray tracing path and Lumen HWRT. The CPU line-trace fallback is a degraded mode with
  different trace semantics, not a target.
- **No Epic container registry.** The cluster image (`containers/ramms.def`) bundles our own
  packaged build. Packages are cross-compiled on Windows with the Launcher engine, or built on
  Linux with Epic's Linux engine download. Neither route needs an engine source build.
- **Dataset format: deferred, pluggable.** The collector writes through a writer interface.
  LeRobot, RLDS and zarr are candidates, pending what the research team uses.
- **Training path: the URLab bridge** (lockstep `Direct` stepping plus sensors). Remote Control
  and RMSS (ramms-tools) are for interactive development and scripting.

## Architecture

N independent UE processes, one environment each, orchestrated from Python. URLab's bridge serves
one client per instance.

```
SLURM job array
└── task[i] on a GPU node
    ├── Apptainer (containers/ramms.def): packaged Linux build
    │     Scripts/run_headless.sh <Map> <i>
    │       → Ramms.sh <Map> -RenderOffscreen -Unattended -NoSound
    │         -UseFixedTimeStep -FPS=30 -Deterministic -userdir=<inst_i>
    │         URLab bridge on its own port block (or SHM, same host)
    └── Python worker (urlab_bridge client)
          reset(seed_i, randomization_i) → Direct-mode step loop
          → obs + camera/ToF/sonar frames
          → episode shards (pluggable writer) on shared FS   [offline]
          → or feeds a VectorEnv for the trainer             [online]
```

## Current capabilities

| Piece | State (2026-12-24) |
|---|---|
| Linux x86_64 packages | Cross-compiled from Windows: cooked, staged and pakked 2026-07-17. The game target was rebuilt and linked after ProtoSpec and MjShim were added (rammp-org/ramms-sim#124, 2026-11-03); no package since. Native Linux scripts: the editor builds on Ubuntu 22.04 (rammp-org/ramms-sim#41); `package_linux.sh` has not been run. |
| LinuxArm64 packages | `-Platform LinuxArm64` (rammp-org/ramms-sim#125, rammp-org/UnrealRoboticsLab#10). A Development package runs headless on a Jetson AGX Orin (2026-12-24), with Shader Model 5 and a newer Vulkan loader than Ubuntu 22.04's ([ARM64 Linux](getting_started.md#cross-compile-for-linux-from-windows)). Pixel Streaming is left out of it. |
| Win64 packages | `Scripts/package_windows.ps1` (`-Config`, `-Maps`, `-Clean`, `-SkipCook`). Development and Shipping packages of `Map_GraspTestURL` and `Map_RammpGen1Curb_URL` built 2026-12-24; the first clean cook took 25 minutes, and a Shipping package after it one more (`-SkipCook`). |
| Headless launchers | `Scripts/run_headless.sh [MAP] [INSTANCE] [extra args]` and its Windows twin `Scripts/run_headless.ps1 [-Map] [-Instance]`: offscreen rendering, fixed time step (`RAMMS_FPS`, default 30), the URLab port block, and a folder of its own per instance (`-userdir`, so logs, config and URLab shared memory are apart). The default map is `Map_GraspTestURL`. `RAMMS_REMOTE_CONTROL=1` and `RAMMS_RTPS=1` turn those on with per-instance ports and domains ([Ports](#ports-for-headless-and-packaged-runs)). |
| Smoke client, example client | `Scripts/headless/urlab_smoke.py --instances N`, or `--instance I` for one: waits for the handshake and model, takes the robot, steps in `Direct` mode, and checks that its controls arrive, that an episode repeats, that (`--cameras`) every camera renders, and that the state stream publishes. Exit 0 when every check passes. `example_client.py` drives RAMMP Gen1 in N instances at once, and both use the small `urlab_client.py` beside them, as does `export_scene.py`, which saves an instance's scene as one MuJoCo model. Needs pyzmq, msgpack, numpy (and mujoco to load the model, checked only when it is URLab's version, 3.11.1, which pip does not have). |
| Container | `containers/ramms.def`: Apptainer, Ubuntu 24.04, Vulkan loader, NVIDIA ICD manifest, and the fixes from a run of it (rammp-org/ramms-sim#32): `--writable-tmpfs`, `libx11-6` and `libxext6`, execute bits. Run with `--nv --writable-tmpfs`. Not yet built from these files. |
| URLab bridge | msgpack/ZMQ step RPC, state PUB, camera PUBs, same-host SHM. Step modes: `Direct` (the client sends controls, the sim steps N and returns observations) and `Puppet` (the client owns the integrator, UE renders qpos). Per-instance ports are native (`-URLabInstanceIndex`, `-URLabPortBase`, `-URLabPortStride`, plus `URLAB_*` env twins). |
| Determinism | `Direct` stepping, and frame-locked live stepping (`urlab.LockedFrameSeconds`, rammp-org/UnrealRoboticsLab#11). See [Determinism](#determinism). |
| Sensors | ToF and sonar trace on the GPU against the TLAS. This needs a real RHI, HWRT and `r.RayTracing.AsyncBuild=0` (set in `Config/DefaultEngine.ini`); without them there is a CPU line-trace fallback. IMU. |
| Cameras | CameraCapture (OpenCV intrinsics, RealSense presets, class masks). URLab `MjCamera` streams RGB, depth and segmentation over ZMQ/SHM, or inline in `step_ok`. |
| Scenarios | A map per scenario. The robot is picked with `-RammsRobot=<id>` or `?Robot=` (`ARammsRobotGameMode`). Seeded procedural worlds come from RammsWorldGen; ramms-tools' `wg.batch` writes one manifest per seed ([World generation](world_generation.md)). |
| Clients | `urlab_bridge` (separate repo, URLab-Sim/urlab_bridge): typed client, single-env `gymnasium.Env`, policy runner. ramms-tools: Remote Control and RMSS, in the editor and in `-game` or packaged builds with `-RCWebControlEnable` ([Scripting and remote control](remote_and_scripting.md)). `Scripts/headless/urlab_client.py`: a small one for the bridge, without dependencies on either. |
| Robot software | RTPS with the real robots' topics, off by default, domain 46 ([Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps)). |
| Live viewing | Pixel Streaming 2 ([Pixel Streaming](PIXEL_STREAMING.md)): checked on Win64 (2026-08-05) and in a Mac `-game` run with VP8 (2026-08-19); built into the Linux packages, never run there. The `Scripts/ps_probe` health check counts the video packets received. |

How to build and package: [Package the project](getting_started.md#package-the-project) and
[Cross-compile for Linux from Windows](getting_started.md#cross-compile-for-linux-from-windows) in
Getting started, and [Packages and headless runs](setup/linux.md#packages-and-headless-runs) for
native Linux.

## Determinism

- **`Direct` stepping (the training path).** The client owns the clock: it sends controls, URLab
  steps N physics steps and returns the observation. `include_cameras=sync` gives blocking,
  fresh camera frames. `-UseFixedTimeStep -FPS=N` (set by `run_headless.sh`) keeps rendered
  frames at a fixed phase to the physics steps. The bridge's `reset` accepts a `seed` and records
  it (`AAMjManager::Seed`), but reseeds nothing. The client seeds and resolves every placement
  and parameter before the episode starts
  ([MuJoCo simulation: scene generation and episodes](mujoco_sim_roadmap.md#scene-generation-and-episodes)).
- **Frame-locked live stepping, for in-engine controllers without a stepping client.**
  `urlab.LockedFrameSeconds` takes one value, S:
  - **S > 0:** MuJoCo steps exactly `round(S / timestep)` steps per game frame, between the
    frame's actor ticks. Every tick reads the state at the end of a whole batch, whatever the
    frame rate, and the simulation runs at S times the frame rate.
  - **S < 0:** matched. Each batch is the real time its frame took, at most 1/20 s.
  - **S = 0 (the default):** MuJoCo runs on its own, paced to the wall clock.

  This came in with rammp-org/UnrealRoboticsLab#11 and rammp-org/ramms-sim#148 (2026-11-23). It
  makes RAMMP Gen1's curb crossings measure the same at 16, 30 and 50 fps.
- **Background work taken on wall-clock frames.** The curb planner (rammp-mobility's `PlanTask`, run
  on UE::Tasks) is taken on whichever frame finds it done. `Ramms.Curb.PlanInStep 1` holds the
  frame until the plan is done, so frame-locked runs repeat exactly. The curb runner sets both
  ([Frame-locked runs](../Scripts/curb_runner/README.md#frame-locked-runs---locked-frame-s)).
- **Chaos-based content** (RammsCrowd pedestrians, vehicle dynamics) runs headless but is not
  deterministic. Use it for data diversity, not for reproducible evaluation.
- **Taking the robot, for a client.** RAMMS's own controllers run on the instance's frames, not on
  physics steps, so a client that only steps and watches gets episodes that need not repeat (29 of 36
  did). A client that takes the robot gets the same episode bit for bit: 36 of 36 on
  `Map_RammpGen1Curb_URL`, across three packaged instances stepped at once, two launches and two
  kinds of reset (Win64, 2026-12-24). To take it, per articulation:
  1. `claim_control`, then `set_control_source` with `source: "zmq"`. While a client has the robot,
     RAMMS's drives, brakes and torque limits are out of the model, and its start-up leaves the robot
     alone. Its emergency stop still holds: pressed while a client drove RAMMP Gen1 at 0.7 m/s, it
     stood within 0.4 s and stayed, whatever the client sent, until the reset. `set_control_source` with `"ui"` and `release_control`
     hand it back.
  2. Send the controls with every `step`, the first after a `reset` included: a step without them
     runs on the last ones sent. `control_mode: "raw"` gives the client every actuator; without it
     URLab's arm controller goes on driving the arm.
  3. Name the starting pose in `reset` (`keyframe_name`: the articulation's name, `_`, then `home` on
     RAMMP Gen1). A plain `reset` is MuJoCo's default pose, every joint at zero: RAMMP Gen1 starts
     20 cm above the floor and falls.

  `Scripts/headless/urlab_smoke.py` does all three. Until 2026-12-24 a robot that was still starting
  up took its controls back from a client that had claimed it, and a parking brake closed under the
  client's wheels.

## Ports for headless and packaged runs

| Channel | Default | Per instance |
|---|---|---|
| URLab step RPC | TCP 5559 | `run_headless.sh`: slot = `RAMMS_PORT_BASE` (5559) + 20 × instance; step = slot |
| URLab state PUB | TCP 5555 | slot + 1. Publishes while the simulation runs by itself (`Live`); in `Direct` mode it is silent, and the replies have the state |
| URLab camera PUBs | step port + 2 and up | slot + 2 to slot + 9 |
| URLab legacy control / info subscriber | TCP 5556 / 5557 | slot + 10 / slot + 11 (`-URLabCtrlPort`, `-URLabInfoPort`: our fork only) |
| URLab SHM | `<Saved>/URLabShm/instance_<i>_p<port>_<pid>/` | under each instance's own Saved folder; named per instance and process even when Saved is shared (checked 2026-12-24) |
| Saved folder (logs, config) | `<package>/Ramms/Saved` | `-userdir=<folder>`: `<folder>/Saved`. UE 5.8 has no `-saveddir`; the launchers used it until 2026-12-24, and every instance shared the package's Saved folder |
| Remote Control HTTP / WebSocket | TCP 30010 / 30020; off outside the editor unless `-RCWebControlEnable` | `RAMMS_REMOTE_CONTROL=1`: 30010 + 100 × instance, WebSocket + 10 (so none takes RMSS's 30030). Remote Control reads its ports once, at startup; the launchers write them into the instance's `Saved/Config/<platform>/RemoteControl.ini`, which a Shipping build reads too (it ignores `-ini:`), and pass `-ini:` as well. Checked with three instances on Windows, Development and Shipping; a LinuxArm64 package has no Remote Control |
| RMSS | TCP 30030, started on request | the start request takes a port (ramms-tools sensing) |
| RTPS | UDP, domain 46 (the RTPS port mapping 7400 + 250 × domain: 18900 and up); off by default, `-RammsRtps` turns it on | `RAMMS_RTPS=1`: domain `RAMMS_RTPS_DOMAIN_BASE` (46) + instance (`-RammsRtps -RammsRtpsDomain=N`). Checked with three instances (Win64, 2026-12-24): motor boards driven in domain 47 moved instance 1 alone |
| Pixel Streaming | The sim connects out to the signalling server (`ws://<host>:8888`); browsers use 8080 | Off unless `-PixelStreamingConnectionURL`; one signalling server per instance or a shared one is an [open question](#open-questions) |

## Phases

### Phase 0: Linux build and packaging

**Built.**

| Item | Where | PR |
|---|---|---|
| Native Linux build and package scripts | `Scripts/build_linux.sh`, `Scripts/package_linux.sh`, `Scripts/setup_urlab.sh` | `setup_urlab.sh`: rammp-org/ramms-sim#17 (2026-07-12); the build and package scripts: rammp-org/ramms-sim#23 (2026-07-28); fixes: rammp-org/ramms-sim#41 (2026-09-17) |
| Headless launcher, container | `Scripts/run_headless.sh`, `containers/ramms.def` | rammp-org/ramms-sim#23 |
| URLab per-instance ports (native) | URLab v0.6.0-beta; `run_headless.sh` passes index, base and stride | rammp-org/ramms-sim#36 (2026-09-11) |
| Windows to Linux cross-compile | `Scripts/build_all_linux_cross.ps1`, `Scripts/build_linux_cross.ps1` | rammp-org/ramms-sim#23, rammp-org/ramms-sim#124 (2026-11-03) |
| LinuxArm64 | `-Platform LinuxArm64` | rammp-org/ramms-sim#125, rammp-org/UnrealRoboticsLab#10 (2026-11-03) |
| RTPS in packages | `Scripts/build_rtps_native.ps1` / `.sh` | rammp-org/ramms-sim#169 (2026-12-07) |
| Win64 packaging, Windows launcher, smoke client, per-instance folders and ports, the container fixes | `Scripts/package_windows.ps1`, `Scripts/run_headless.ps1`, `Scripts/headless/`, `Scripts/run_headless.sh`, `containers/ramms.def` | rammp-org/ramms-sim#185 (2026-12-24) |
| A bridge client keeps the robot it takes | RammsMujocoSupport ([Determinism](#determinism)) | rammp-org/ramms-mujoco-support#31 (2026-12-24) |
| Packaged meshes, Shipping | RAMMS stages `mujoco/` with the package; URLab falls back to an imported mesh's cooked collision when the file is missing, and links in Shipping without `DesktopPlatform`; RammsCrowd's processors compile in Shipping | rammp-org/UnrealRoboticsLab#16, rammp-org/ramms-crowd#16 (2026-12-24) |

### Phase 1: one headless instance, checked end to end

**Done on Windows, and on a Jetson AGX Orin except for GPU ray tracing** (2026-12-24, with
`Scripts/headless/urlab_smoke.py` on `Map_RammpGen1Curb_URL`):

| Check | Win64 (RTX 5090), Development and Shipping | LinuxArm64 (Jetson AGX Orin), Development |
|---|---|---|
| `hello`, `Direct` steps, the client's controls, the same episode again | pass, three instances at once | pass, three instances at once |
| Physics steps a second, each of three stepped at once, no cameras | 1300 to 2300 | 700 to 1100 |
| A camera frame rendered for the step (640 x 480, one instance) | about 30 ms | about 130 ms |
| ToF and sonar on the GPU | not checked in a package | no: UE reports ray tracing "not supported by current RHI" there and the sensors fall back to CPU traces |
| A folder and shared memory of its own per instance | yes | yes |

RammpUI was running on the Jetson at the same time. Right after a launch the bridge already steps
while the first frames are still compiling their shaders: with three instances started cold on the PC,
the first camera frame came 13 to 25 s after the launch. A client that waits for it gets it
(rammp-org/UnrealRoboticsLab#16; before, its camera had gone to sleep by then and the wait ran out).
Three differences to know about on the Jetson:

- **No Remote Control.** The engine's plugin builds its web server (`WebRemoteControl`) for Win64, Mac
  and x86_64 Linux only.
- **Other lighting.** The same camera and pose come out differently lit than on Windows (Shader
  Model 5, no ray tracing), so do not mix images of the two in one data set.
- **No GPU ToF or sonar**, as above.

On both, RAMMP Gen1's one bridge camera (`arm_wrist`) mostly sees the inside of its own housing.

Left:

- An x86_64 Linux node with RT cores, in the container: the checks above, and that ToF and sonar
  return GPU-path hits (`RHISupportsInlineRayTracing`), with `r.VirtualTextures=False` on Vulkan.
- The smoke test as a CI canary and the SLURM health probe.

### Phase 2: several instances per node

**The instances run side by side; the orchestration is not started.** Three packaged instances of
`Map_RammpGen1Curb_URL` at once on one PC (Win64, RTX 5090, 2026-12-24), Development and Shipping:
each with its own ports, logs, config and shared memory, and the same episode bit for bit. Each took
about 2.5 GB of RAM, the three together (and the desktop) 16 GB of GPU memory, and each answered its
first handshake 4 to 6 s after launch. Up to eight ran at once, 9900 physics steps a second together:
[How many fit](parallel_headless.md#how-many-fit).

Left:

- `ramms-launch` (a new `ramms_tools.cluster` module):
  - spawn N instances with derived port blocks, isolated saved directories and logs;
  - readiness through the `hello` probe;
  - detect and restart crashes; tear down.
- Every instance renders its main view flat out, also when its client asks for no camera, which takes
  processor and GPU time from the physics. A frame rate cap, or no main view, has not been tried.
- GPU sharing through NVIDIA MPS. Benchmark environments per GPU against camera resolution
  (readback and VRAM bound). Prefer SHM for same-host workers.

### Phase 3: SLURM deployment and data collection

**Not started.**

- `slurm/collect_array.sbatch` and `slurm/eval.sbatch`:
  - job arrays, ports from `SLURM_PROCID`, `CUDA_VISIBLE_DEVICES` binding;
  - logs and shards on the shared file system;
  - requeue-safe, with idempotent shards.
- A `ramms-cluster` CLI to submit, monitor and cancel sweeps from a YAML manifest (seeds,
  domain-randomization configs, scenario suites).
- An episode driver with domain randomization. The loop: a seed, then regenerate (RammsWorldGen
  `RegenerateWithSeed`), then randomize (catalog variants, poses, masses, friction, lighting),
  then step, then observe.
- `ramms-collect` drives episodes and writes shards through the pluggable writer. An episode
  comes from a scripted policy, a replayed URLab recording, or a trained policy through
  `urlab_policy`. Episode metadata carries the camera intrinsics and extrinsics and the sensor
  calibration.
- Replay multiplication: re-render URLab qpos/qvel recordings under randomized appearance,
  lighting and crowds, to multiply visual data from a few demonstrations.

### Phase 4: training-loop integration

**Not started.**

- Online: `URLabVectorEnv`, a gymnasium `VectorEnv` over N remote instances (async step).
- Offline: collect, train elsewhere (mjlab, MJX or your own stack). Then `ramms-eval` runs
  checkpoints against scenario suites and reports metrics.

### Live viewing of cluster instances

**Not started.** Needs Phase 1. Any instance could then be watched in a browser with Pixel Streaming 2 ([Pixel Streaming](PIXEL_STREAMING.md)),
without touching the job, to spot-check collection and evaluation rollouts. Pixel Streaming 2
accepts `-RenderOffscreen`; this has not been run with RAMMS on Linux. Launch throughput runs
without a connection URL, and attach streaming only to debug launches.

- **Launcher.** `run_headless.sh` gets an optional `RAMMS_PS_URL` that appends
  `-PixelStreamingConnectionURL=<url>`. Until then, pass the flag as an extra argument:
  `Scripts/run_headless.sh Map_GraspTestURL 0 -PixelStreamingConnectionURL=ws://<host>:8888`.
- **Signalling.** A signalling container in `containers/`, one per node, or a central signalling
  host per cluster.
- **Network.** WebRTC media flows node to browser over UDP. Whether workstation-to-node UDP is
  direct decides whether a TURN relay (coturn) is needed. Keep it to the VPN or LAN, never
  exposed publicly.
- **Portal.** A small page (ramms-tools cluster module) lists the live instances, from the
  launcher or SLURM state, with links to their viewers. Epic's matchmaker exists if it outgrows a
  static page.
- **Health.** `Scripts/ps_probe` exits 0 when video flows, 2 when connected without video, 1 when
  no streamer registered.
- **Security.** Leave `-AllowPixelStreamingCommands` off. Pages for watching pipelines are
  view-only.
- **Gate.** Watch a live collection rollout from a workstation browser.

## Blockers

None known for headless runs on Windows. The four listed here until 2026-12-24 are done:

- **Packaged MuJoCo scenes with meshes** (rammp-org/ramms-sim#56) compile. `DefaultGame.ini` stages
  the models' own files (`mujoco/`, 20 MB) as loose files with the package, so it compiles the same
  model as the editor. Where a file is missing, URLab falls back to the imported mesh's cooked
  collision and warns: close, but not exact (RAMMP Gen1's omni-wheel rollers, meshes then, were off by
  up to 1.6 mm).
  Checked in a package with the files hidden, three instances at once.
- **Shipping packages** build and run. URLab leaves `DesktopPlatform` out of Shipping, RammsCrowd's
  headers include what they use, and the launchers pick the map: a Shipping build ignores the map on
  the command line and opens the project's default one, so it goes into the instance's `Engine.ini`.
- **The container fixes** of rammp-org/ramms-sim#32 are in `containers/ramms.def` and
  `Scripts/run_headless.sh`. The image has not been built from them yet.
- **The default map** of the launchers is `Map_GraspTestURL`, which has a bridge.

Found on the way, and fixed: a Linux package with the city assets did not stage, because UE takes
their `Materials/Windows` folder for a platform's (`[Staging] AllowedDirectories` in
`DefaultGame.ini`).

## Open questions

- Dataset format (researchers). The writer interface keeps the choice cheap.
- Cluster network topology: is workstation-to-node UDP direct, or does Pixel Streaming need
  coturn on a head node?
- Pixel Streaming signalling: one port per instance, or one process multiplexing streamer ids?
- What is the LinuxArm64 RAMMS package for? It runs headless on a Jetson, several at once, but without
  ray tracing.
- URLab upstream: the per-instance port switches have been upstream since v0.6.0-beta. Our fork
  still carries `-URLabCtrlPort`/`-URLabInfoPort` (branch `ramms/v0.6.0-beta`); whether it has
  been offered upstream is not recorded.
