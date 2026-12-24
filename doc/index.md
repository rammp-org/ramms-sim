# RAMMS-Sim

RAMMS-Sim (Robotic Assistive Mobility and Manipulation Simulation) is a physics-based Unreal Engine 5.8 simulator for wheelchair-mounted robots. It simulates the RAMMP Gen1 powered wheelchair base with its lift and articulated casters, a Kinova Gen3 arm with a Robotiq 2F-85 gripper, and the sidewalks, curb ramps, parks, homes, offices and stores they have to work in. It runs on Windows, Linux and macOS.

<p align="center">
  <img src="images/readme/hero.webp" width="100%" alt="RAMMP Gen1, with its rider and Kinova arm, climbing a 15 cm curb by itself on a generated downtown street">
</p>

Robot software can run against it unchanged: the simulator publishes over RTPS with the real robots' topic names and types. It can also be driven from Python, from the command line over Unreal's Remote Control API, from a web browser over Pixel Streaming, and from AI assistants over MCP.

## Guides

- [Setup by platform](setup/index.md): step-by-step setup on [Windows](setup/windows.md), [macOS](setup/macos.md) and [Linux](setup/linux.md), from installing the engine (and, on Linux, its Fab plugin) to the project open with its Fab content.
- [Getting started](getting_started.md): prerequisites for each platform, installation, building and packaging, settings, the automation tests and troubleshooting.
- [Features](features.md): what each part of the simulator does, with the components to look for.
- [Controls and input](controls.md): what each robot offers, keys and gamepad, the HUD, drive modes, curb and level assist, the stops, cameras and every control id.
- [Curb showcase](curb_showcase.md): a map of nine stations for demoing curb crossings and level assist, by hand, as an unattended tour, or from its cameras.
- [Robot pawns and game modes](robot_pawn.md): the robot pawns, the game modes and their maps, and choosing a robot at start.
- [Scripting and remote control](remote_and_scripting.md): Python in the editor, the ramms-tools command-line tools, robot software over RTPS, Pixel Streaming and the MCP server.
- [World generation](world_generation.md): presets, seeds, the ground-truth manifest and the example levels.
- [Pixel Streaming](PIXEL_STREAMING.md): viewing and driving the simulator from a browser.
- [Several headless instances](parallel_headless.md): a walkthrough for running N packaged instances side by side without windows, each stepped by its own client, for training and data collection.

## Plans and design records

- [Open work](open_work.md): the work planned or left open, in one list, with where each item's detail is. The plans with most still to do are [MuJoCo simulation](mujoco_sim_roadmap.md) and [Parallel simulation](PARALLEL_SIM_PLAN.md).
- [Batched training](batched_training_plan.md): thousands of chairs and arms on one GPU with MuJoCo Warp, first for arm manipulation and curb climbing.
- [Robot control over RTPS](robot_control_plan.md): the chairs' driving, self-levelling and curb traversal as portable C++ on espp, brought up against RAMMS over RTPS before the robots (Milestone 1, driving Gen1 through its motor boards, works).
- The design records describe built work: how and why it was designed, what landed, and what was left open (the Chaos backend still has phases to go):
  - [Robot base component](base_component_controls.md)
  - [UI panels and input](ui_input_refactor_plan.md)
  - [Holonomic drive and position pad](holonomic_drive_and_position_pad.md)
  - [Chaos physics backend](chaos_physics_backend_plan.md)
  - [Camera segmentation](camera_segmentation_plan.md)
  - [World generation MuJoCo export](worldgen_mujoco_export.md)
  - [Dojo articulated furniture](dojo_asset_pipeline.md)

## Source

RAMMS-Sim is [rammp-org/ramms-sim](https://github.com/rammp-org/ramms-sim) on GitHub, where its [README](../README.md) has the quick start. Most of the simulator lives in plugins, each in its own repository: the README's [plugin table](../README.md#plugins) lists them.

[RammpUI](https://github.com/rammp-org/rammp-ui), the operator's touchscreen on the real chair, shares several of those plugins. Its guides are on the RAMMP docs site too.
