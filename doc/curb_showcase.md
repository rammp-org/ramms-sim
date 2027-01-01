# Curb showcase

<sub>[README](../README.md) · [Getting started](getting_started.md) · [Features](features.md) · [Controls and input](controls.md) · [Scripting and remote control](remote_and_scripting.md) · [World generation](world_generation.md)</sub>

`/Game/Maps/Showcase/Map_CurbShowcase` demos curb crossings and level assist. It has nine stations: curbs of three
heights, two angled approaches, a curb ramp, two sloped streets and a level-assist lane. Each station has a caption,
cameras that follow the robot, and a sign. The same map runs any robot. Drive it by hand, leave it running a tour on
its own, or record it from its cameras.

- [The stations](#the-stations)
- [Starting it](#starting-it)
- [Driving it by hand](#driving-it-by-hand)
- [Cameras](#cameras)
- [The unattended tour](#the-unattended-tour)
- [Recording a video](#recording-a-video)
- [How it is built](#how-it-is-built)

## The stations

Each station is one of the [curb test maps](../Scripts/curb_maps/README.md)' terrains (or a
[level-assist lane](../Scripts/level_maps/level_terrain.py)), moved to its place on one grass field. The robot
starts on the station's near road, facing the curb.

| # | Station | Id | What it shows |
|---|---|---|---|
| 1 | 6 in curb | `S0` | A standard 15 cm curb, straight on: up, across the sidewalk, down the far side |
| 2 | 4 in curb | `S4` | A low 10 cm curb |
| 3 | 8 in curb | `S8` | A tall 20 cm curb: a robot refuses a curb taller than it can climb, and says why |
| 4 | 15° approach | `A15` | The curb 15° off square to the path |
| 5 | 30° approach | `A30` | The curb 30° off square |
| 6 | Curb ramp | `CUT` | The step-free way: a 1:12 ramp up to the sidewalk and another down, in the normal drive mode |
| 7 | Gutters | `X6` | A curb at the foot of a 6° gutter, and the road beyond rising 6° away from it |
| 8 | Graded street | `G6` | A curb on a street climbing 6° along it |
| 9 | Level assist | `LEVEL` | The level maps' TRANSITIONS lane: 5° up, cross-falls of 4° each way, 5° down while falling sideways |

The map names no robot: the robot is chosen at start, as on the curb test maps. The robots differ, and the showcase
shows it:
- **RAMMP Gen1** climbs curbs up to 17 cm, square on (within 10°). It refuses the 8 in curb and the angled
  approaches, and its Curb tab says why: "the step ahead is 20.3 cm, more than 17", "26 deg off square (at most
  10)".
- **RAMMP Gen2** (the lift-drive, in the optional private plugin) is offered by the picker when that plugin is
  mounted.

## Starting it

Open `/Game/Maps/Showcase/Map_CurbShowcase` and press Play. The robot is chosen as on every robot map
([Robot pawns and game modes](robot_pawn.md)): `?Robot=` on the map URL, the `ramms.Robot` console variable, the
project's default, or the picker.

It starts at the first station unless:
- `?Station=<id>` is on the map URL, for example `Map_CurbShowcase?Station=S8`; or
- the `ramms.Showcase.Station` console variable names one. Switching stations sets it, so a robot switch (which
  starts the level again with `?Robot=` alone), or the next Play in the same editor, starts at the same station.

## Driving it by hand

The robot is driven as everywhere else ([Controls and input](controls.md)). For a curb, turn **curb assist** on
(Enter, pad A) and hold the stick forward: the robot starts the crossing as it reaches the curb, and pauses whenever
the stick is let go. A curb that it does not cross it [stops short of](controls.md#curb-assist). At the level-assist lane, turn **level assist** on (the HUD's Drive tab).

The showcase adds its own controls to the robot, in the HUD's **Showcase** tab:

| Control | What it does | Key |
|---|---|---|
| Previous station, Next station | start the level again at the previous or next station, with the same robot | 9, 0; also on the HUD's tray |
| Station, Go to the station chosen | choose any station, then go | |
| View | Robot, Auto, or one of the station's cameras | 8 steps through them |
| Caption | what the station shows: a prompt for 10 s after the robot arrives | |
| Along the station | how far the robot is along the station's path, cm | |

The station's name is also a status chip at the HUD's top left. There is no free gamepad button, so the showcase's
controls have no pad buttons; use the HUD with a mouse or touch. A simulated robot cannot be moved without starting
again, so going to a station always starts the level afresh there.

## Cameras

Each station has its own cameras:
- **Approach:** ahead and to one side, looking back at the robot coming;
- **Near curb** and **Far curb:** low and square to the path at each edge, where the wheels meet the curb;
- **Dolly:** a crane from behind the start that moves in and rises over 10 s;
- **Lane start**, **Lane middle** and **Lane end** at the level-assist lane, instead of the curb cameras.

Every station camera turns to keep the robot in frame.

**View** chooses what you see:
- **Robot:** the robot's own cameras; `camera.next` (N, pad Y) steps through them.
- **Auto:** cuts between the station's cameras as the robot moves along the station: the approach, then each curb.
  A shot is held at least 1.5 s.
- **A camera by name:** that camera, held. The dolly plays each time it is chosen.

## The unattended tour

`Scripts/curb_showcase/tour.py` drives the whole course with no one at the controls, round and round, for a booth or
a screen left running. It needs [ramms-tools](https://github.com/rammp-org/ramms-tools) and the map playing (in the
editor, `-game`, or a package started with `-RCWebControlEnable`):

```
python Scripts/curb_showcase/tour.py                       # every station, until Ctrl+C
python Scripts/curb_showcase/tour.py --once                # once round
python Scripts/curb_showcase/tour.py --stations S0,S8,CUT  # some, in this order
python Scripts/curb_showcase/tour.py --view Dolly          # another view than Auto
```

At each station it:
1. goes there (`showcase.station`, `showcase.go`) and waits for the robot at the start;
2. sets the view to Auto and turns curb assist on (and level assist at the lane);
3. leaves the caption up for `--read` seconds, then holds the stick forward at `--speed` (full by default: RAMMP
   Gen1 needs it up a 5° slope), so the assist takes each curb as the robot reaches it;
4. moves on once the robot is past the far edge. If the robot refuses a curb, the tour leaves its curb status on
   screen and moves on after `--stall` seconds without progress.

It works only through the robot's controls, as a person at the HUD would. A person's own input takes over while
they press. Ctrl+C lets go of the stick before the tour exits.

For a booth, run the map as a game rather than in the editor:

```
UnrealEditor Ramms.uproject /Game/Maps/Showcase/Map_CurbShowcase -game -RCWebControlEnable -windowed -ResX=1920 -ResY=1080
```

An editor in the background runs at a few frames a second, and the held stick then lapses between commands
(ramms-tools warns when it does); a game keeps its frame rate. In the editor, keep its window in front.

## Recording a video

Play the map, set **View** to Auto (or a camera), and record the viewport with a screen recorder. The tour gives a
whole round with no one at the controls; `--view` picks the camera it records from.

## How it is built

The map is built by a script from an empty level, never edited by hand. `Scripts/curb_showcase/` holds:
- **`showcase_course.py`:** the stations, their places and cameras;
- **`make_showcase_map.py`:** builds the map and its world-tiled materials over committed Megascans textures;
- **`make_showcase_input.py`:** writes the keys;
- **`tour.py`** and the tests.

The C++ is in `Source/Ramms/Showcase`:
- **`ARammsShowcaseGameMode`:** `ARammsRobotGameMode`, started at a station;
- **`ARammsShowcaseStation`** and **`ARammsShowcaseCamera`;**
- **`URammsShowcaseComponent`:** the `showcase.*` controls. It measures progress at the robot's base body (a
  component named `chassis` or `base_link`), because a simulated robot's actor stays where it was spawned while its
  bodies move.

The tests are `Ramms.Showcase.*` and `Scripts/curb_showcase/tests/`. The [README there](../Scripts/curb_showcase/README.md)
says how to rebuild the map.
