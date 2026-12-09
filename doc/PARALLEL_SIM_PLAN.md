# Parallel Headless Simulation for Policy Training & Data Collection

**Status (2026-12-09): Phase 0 built; Phases 1 to 4 not started.** Linux packages (x86_64 and
LinuxArm64), a headless launcher and a container definition exist (2026-07-28 to 2026-12-07,
rammp-org/ramms-sim#23, rammp-org/ramms-sim#124, rammp-org/ramms-sim#125,
rammp-org/ramms-sim#169). No headless instance has yet been run and checked on
a Linux GPU node. Nothing exists yet for multi-instance orchestration, SLURM, data collection or
training-loop integration. A packaged MuJoCo scene with meshes does not compile, which blocks
Phase 1 (see [Blockers](#blockers)).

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
    │         -UseFixedTimeStep -FPS=30 -Deterministic -saveddir=<inst_i>
    │         URLab bridge on its own port block (or SHM, same host)
    └── Python worker (urlab_bridge client)
          reset(seed_i, randomization_i) → Direct-mode step loop
          → obs + camera/ToF/sonar frames
          → episode shards (pluggable writer) on shared FS   [offline]
          → or feeds a VectorEnv for the trainer             [online]
```

## Current capabilities

| Piece | State (2026-12-09) |
|---|---|
| Linux x86_64 packages | Cross-compiled from Windows: cooked, staged and pakked 2026-07-17. The game target was rebuilt and linked after ProtoSpec and MjShim were added (rammp-org/ramms-sim#124, 2026-11-03); no package since. Native Linux scripts: the editor builds on Ubuntu 22.04 (rammp-org/ramms-sim#41); `package_linux.sh` has not been run. |
| LinuxArm64 packages | `-Platform LinuxArm64` (rammp-org/ramms-sim#125, rammp-org/UnrealRoboticsLab#10). One package built 2026-11-03; never run on a device. Pixel Streaming is left out of it. RammpUI's LinuxArm64 packages, from the same toolchain, run on the Jetson; [ARM64 Linux](getting_started.md#cross-compile-for-linux-from-windows) lists what a UE 5.8 build needs there, which RAMMS's config lacks. |
| Headless launcher | `Scripts/run_headless.sh [MAP] [INSTANCE] [extra args]`: offscreen Vulkan, fixed time step (`RAMMS_FPS`, default 30), per-instance `-saveddir`, URLab port block. |
| Container | `containers/ramms.def`: Apptainer, Ubuntu 24.04, Vulkan loader, NVIDIA ICD manifest; run with `--nv`. No build or run recorded on `main` (see rammp-org/ramms-sim#32). |
| URLab bridge | msgpack/ZMQ step RPC, state PUB, camera PUBs, same-host SHM. Step modes: `Direct` (the client sends controls, the sim steps N and returns observations) and `Puppet` (the client owns the integrator, UE renders qpos). Per-instance ports are native (`-URLabInstanceIndex`, `-URLabPortBase`, `-URLabPortStride`, plus `URLAB_*` env twins). |
| Determinism | `Direct` stepping, and frame-locked live stepping (`urlab.LockedFrameSeconds`, rammp-org/UnrealRoboticsLab#11). See [Determinism](#determinism). |
| Sensors | ToF and sonar trace on the GPU against the TLAS. This needs a real RHI, HWRT and `r.RayTracing.AsyncBuild=0` (set in `Config/DefaultEngine.ini`); without them there is a CPU line-trace fallback. IMU. |
| Cameras | CameraCapture (OpenCV intrinsics, RealSense presets, class masks). URLab `MjCamera` streams RGB, depth and segmentation over ZMQ/SHM, or inline in `step_ok`. |
| Scenarios | A map per scenario. The robot is picked with `-RammsRobot=<id>` or `?Robot=` (`ARammsRobotGameMode`). Seeded procedural worlds come from RammsWorldGen; ramms-tools' `wg.batch` writes one manifest per seed ([World generation](world_generation.md)). |
| Clients | `urlab_bridge` (separate repo, URLab-Sim/urlab_bridge): typed client, single-env `gymnasium.Env`, policy runner. ramms-tools: Remote Control and RMSS, in the editor and in `-game` or packaged builds with `-RCWebControlEnable` ([Scripting and remote control](remote_and_scripting.md)). No RAMMS script uses the URLab bridge yet. |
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
- **Background work taken on wall-clock frames.** The curb planner (`RammsCurbPlanTask`, run on
  UE::Tasks) is taken on whichever frame finds it done. `Ramms.Curb.PlanInStep 1` holds the
  frame until the plan is done, so frame-locked runs repeat exactly. The curb runner sets both
  ([Frame-locked runs](../Scripts/curb_runner/README.md#frame-locked-runs---locked-frame-s)).
- **Chaos-based content** (RammsCrowd pedestrians, vehicle dynamics) runs headless but is not
  deterministic. Use it for data diversity, not for reproducible evaluation.

## Ports for headless and packaged runs

| Channel | Default | Per instance |
|---|---|---|
| URLab step RPC | TCP 5559 | `run_headless.sh`: slot = `RAMMS_PORT_BASE` (5559) + 20 × instance; step = slot |
| URLab state PUB | TCP 5555 | slot + 1 |
| URLab camera PUBs | step port + 2 and up | slot + 2 to slot + 9 |
| URLab legacy control / info subscriber | TCP 5556 / 5557 | slot + 10 / slot + 11 (`-URLabCtrlPort`, `-URLabInfoPort`: our fork only) |
| URLab SHM | `<Saved>/URLabShm/<session>/` | under each instance's `-saveddir` (isolation not yet checked) |
| Remote Control HTTP / WebSocket | TCP 30010 / 30020; off outside the editor unless `-RCWebControlEnable` | Settings `RemoteControlHttpServerPort` / `RemoteControlWebSocketServerPort`; `run_headless.sh` sets nothing, so two instances with Remote Control on collide |
| RMSS | TCP 30030, started on request | the start request takes a port (ramms-tools sensing) |
| RTPS | UDP, domain 46 (the RTPS port mapping 7400 + 250 × domain: 18900 and up); off by default, `-RammsRtps` turns it on | `-RammsRtpsDomain=N`; `run_headless.sh` sets nothing |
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

### Phase 1: one headless instance, checked end to end

**Not started.** Blocked on packaged MuJoCo meshes (see [Blockers](#blockers)).

- On a Linux RT-core node, in the container, boot a URLab map with `run_headless.sh` and check:
  - the bridge's `hello` handshake and 100 `Direct` steps;
  - camera bytes arrive;
  - ToF and sonar return GPU-path hits;
  - the state stream flows.
- Check SHM session isolation under per-instance `-saveddir`.
- Validate Vulkan inline ray query (`RHISupportsInlineRayTracing`) on the target driver, and
  `r.VirtualTextures=False` on Vulkan.
- Script it as the smoke test: a CI canary and the SLURM health probe.

### Phase 2: several instances per node

**Not started.**

- `ramms-launch` (a new `ramms_tools.cluster` module):
  - spawn N instances with derived port blocks, isolated saved directories and logs;
  - readiness through the `hello` probe;
  - detect and restart crashes; tear down.
- Per-instance ports for the channels `run_headless.sh` does not set yet (Remote Control, RTPS
  domain), when a run needs them.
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

- **Packaged MuJoCo scenes with meshes do not compile.** Seen 2026-12-06 in a packaged Win64
  Development build: RAMMP Gen1 on `Map_Curb_Flat_URL` logged `Error opening file
  '..._motor_body.stl'`, and the game mode gave up starting MuJoCo after 15 s. URLab compiles
  meshes from their source files, and a package does not stage those files.
  rammp-org/ramms-sim#56 proposes compiling a mesh from its imported `UStaticMesh` instead. This
  probably affects every URLab map with mesh geoms. Not checked on Linux.
- **Container fixes waiting in rammp-org/ramms-sim#32** (open since 2026-08-05; review
  2026-10-29: needs a rebase). They come from a run of the container:
  - `--writable-tmpfs`;
  - `libx11-6` and `libxext6` for the NVIDIA Vulkan ICD;
  - execute bits on the staged binaries;
  - `CLEAN=1` for stale cooks;
  - a writable default `SAVED_DIR`.

  Land them or fold them into Phase 1.
- **The default map has no bridge.** `run_headless.sh` defaults to `Map_GraspTest`. Its game mode
  (`BP_Gen3_GameMode`) and its level have no URLab manager, so no bridge starts and the `hello`
  handshake cannot work. Use `Map_GraspTestURL` (`BP_Gen3_Mujoco_GameMode`) or another `_URL`
  map, and change the default.
- **Shipping packages.** URLab depends on `DesktopPlatform` unconditionally (`URLab.Build.cs`).
  With the installed engine on Win64, a Shipping `Ramms` build fails: there is no Shipping
  precompiled manifest for that module (seen 2026-10-30). Packages are Development until URLab
  guards or drops the dependency. Not checked for Linux.

## Open questions

- Dataset format (researchers). The writer interface keeps the choice cheap.
- Cluster network topology: is workstation-to-node UDP direct, or does Pixel Streaming need
  coturn on a head node?
- Pixel Streaming signalling: one port per instance, or one process multiplexing streamer ids?
- Does any target need the LinuxArm64 RAMMS package (a simulator on a Jetson)? It builds, but
  has never been run on a device. RammpUI's packages show that UE 5.8 runs on the Jetson AGX Orin,
  with a newer Vulkan loader and `r.Vulkan.AllowDynamicRendering=0`
  ([ARM64 Linux](getting_started.md#cross-compile-for-linux-from-windows)).
- RTPS in multi-instance runs: robot software against N simulators needs one domain per
  instance.
- URLab upstream: the per-instance port switches have been upstream since v0.6.0-beta. Our fork
  still carries `-URLabCtrlPort`/`-URLabInfoPort` (branch `ramms/v0.6.0-beta`); whether it has
  been offered upstream is not recorded.
