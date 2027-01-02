# Curb bench

Tries a curb planner on thousands of crossings at once, one per processor core, and says where it holds, where it refuses and where it fails. No Unreal, no GPU.

| Planner | What runs | Crossings a minute (24 cores) |
|---|---|---|
| `gen2` | RammsCore's curb planners (the per-wheel search, or [another](#another-planner-of-crossings)) and their executor ([rammp-mobility](https://github.com/rammp-org/rammp-mobility)'s) on a kinematic robot, the same source files as in Unreal ([`Plugins/RammsCore/Tools/CurbBench`](https://github.com/rammp-org/ramms-core/tree/main/Tools/CurbBench)) | 6,000 |
| `gen1` | RAMMP Gen1's rolling sequence on the full robot in MuJoCo ([`mujoco/rammp_gen1/curb_sequence.py`](../../mujoco/rammp_gen1/README.md)), the reference of the Unreal controller | 600 |
| `simulated` | A robot's own controllers, all of them, on its full model in MuJoCo ([`mujoco/robot_host`](../../mujoco/robot_host/README.md)): it finds the curb with its own traces, plans, and crosses with real motors, contact and slip | 570 |

Go from fast to true: `gen2` for a first look at a change, `simulated` for what inertia, motors and grip do to it, then the [curb runner](../curb_runner/README.md), which runs a few crossings in the editor. The bench finds which ones are worth running there.

## Use

```bash
# Many crossings, and a report to open in a browser
python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 4000 --out Saved/CurbBench/now

# The same crossings with a change, and what it did to them
python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 4000 --out Saved/CurbBench/new --set T.MinStabilityMargin=5
python Scripts/curb_bench/curb_bench.py compare Saved/CurbBench/now Saved/CurbBench/new

# The crossings it fails, looked for; and one of them in full
python Scripts/curb_bench/curb_bench.py hunt --planner gen1 --out Saved/CurbBench/hunt
python Scripts/curb_bench/curb_bench.py show Saved/CurbBench/hunt 1234

# A hundred crossings of a run at once, in Unreal
python Scripts/curb_bench/curb_bench.py replay Saved/CurbBench/now --n 100 --unreal

# Better settings, looked for, then tried on crossings the search has not seen
python Scripts/curb_bench/curb_bench.py tune --planner gen1 --settings CRAWL,LEAD_UP,LEAD_DOWN --out Saved/CurbBench/tune
```

- **`gen2`** needs CMake and a C++ compiler, and builds what it runs from `Plugins/RammsCore` the first time and whenever that changes. `--robot` is a planner input that RAMMS writes: set `Ramms.Curb.PlanDumpPath <file>.planin` and ask for a crossing. It has the robot's geometry and masses, so keep a private robot's out of this repository. Without it the robot is a made-up one.
- **`gen1`** needs `mujoco` and `numpy`.
- **`simulated`** needs those, CMake and a C++ compiler, and the robot's folder: `--scene Saved/RobotHost/<robot>`, made once from Unreal with one command, `python mujoco/robot_host/export_robot.py <robot>` ([all of it, step by step](../../mujoco/robot_host/README.md#set-up)). Two processes a core are a fifth faster than one, and `--jobs` is that by itself. Each takes about 150 MB. The controllers tick 16 times a second, as in the curb runner; `--fps 60` is nearer a level that runs free, takes twice as long, and is worth a last look: some crossings that only just hold do so at one rate and not at the other.

A run's rows are written as they come, so one that is stopped, or a computer that is, leaves what there was, marked as a part. A setting or a robot that is wrong ends a run at its first crossings.

## The crossings

Each is drawn at random from ranges, the planner's own unless told otherwise. Crossing 17 of a seed is the same crossing in every run of the same ranges, whatever the settings, so two runs can be compared one by one. Each condition is drawn by itself: another one more, or another range for one, leaves the others as they were. (Two planners have ranges of their own: give both the same `--range`s, with `--only`, to try them on the same crossings.)

| Condition | |
|---|---|
| `step` | The curb's height as it is (cm). `--dirs up`, `down` or `both` |
| `approach` | How far off square the edge is (deg) |
| `near_rise`, `near_side`, `far_rise`, `far_side` | The surfaces' slopes (deg; not `gen1`) |
| `entry` | The speed it comes in at (cm/s; `gen2` only) |
| `load`, `ahead`, `side` | The rider: his mass by the standard one, and where he sits (cm). **The planner is not told** (`gen1`'s knows: it reads the robot's weight and center of mass from the model) |
| `grip` | The friction by the standard one (not `gen2`) |
| `edge_err`, `step_err` | How far off the edge (not `gen2`) and the far surface are from what the planner is told (cm). `step_err` 1: the far surface is 1 cm higher than it was told |
| `steer` | The rider's stick to the side (-1 all the way left, 1 right; `simulated` only) from when the crossing can be steered out of: every wheel down on the far side, or up and clear on its way there. Not varied unless asked (`--range steer=-1:1`); its row then has how far it turned (`steered`, deg) and for how long it could (`open`, s) |
| `pause`, `pause_for` | How long into the crossing (s) the rider lets go of the stick, and for how long (s; 2), before he goes on (`simulated` only; 0, unless asked for: never. `--range pause=1:9 --range pause_for=0.3:3`: a short one finds what a long one does not). The row then has for how long the controller had it paused (`paused`, s; 0: the crossing was over by then or was finished where the robot stood, or it was too short for the controller to take notice) |
| `back`, `again` | How long into the crossing (s) the rider lets go of the stick, a second later to pull it back until the robot is back where it came from; and how long after it began to go back he pushes the stick forward again (`simulated` only; 0, unless asked for: never. `--range back=1.5:7`). The row then has when it began to go back (`sent_back`, s; none: there was no way back from there, which `no_way_back` says why, or it was all but over, and he pushed the stick forward again) and whether it ended where it came from (`returned`: back all the way, or called off, the stick pulled back before a wheel had begun to cross): it has crossed if it stands on the side where it was then to end |
| `ride`, `stick`, `think` | How far off (cm) the robot is when its rider, curb assist on, sets off towards the curb: the crossing then begins by itself, on the move (`simulated` only; 0, unless asked for: it is asked to cross where it stands. `--range ride=260:420`); how far forward he holds the stick (1; below 0, back, the robot with its back to the curb: `--range stick=-1:-0.4`. No curb is crossed that way: it stops short, or has failed); and how long the plan for it takes that is asked for ahead of time (s; 0). One that stops short of the curb has refused it, and its row has how far short (`short`, cm, from its foremost wheel's center); one that is driven into its face, or over, has failed: with `--set CurbNegotiation.Assist.StopAtRefused=0` (Gen1: `CurbController`), what curb assist would otherwise have stopped it for. What is measured is of the crossing, but for what it ran into on the way there |
| `hitch`, `hitch_at` | One frame on the way that takes so long (s; 0: there is none), the physics and what the motors were last told going on meanwhile, and how long into the crossing (s; 3) that is (`simulated` only. `--range hitch=0.1:0.4 --range hitch_at=1:8`) |
| `stance` | The stance it starts in, by name (`gen1` only: `--range stance=reference`) |

`steer`, `pause`, `back` and `again` are what the rider does with the stick ([`rider.py`](rider.py)). The curb runner's `--rider` has him do the same in the editor.

The ground is level unless asked otherwise, and outdoors it hardly is: `--range near_rise=-2:3 --range far_rise=-3:2 --range near_side=-1.5:1.5 --range far_side=-1.5:1.5`. With `--set LevelAssist.bEnabledAtStart=1` the robot levels itself up to the curb and past it.

`--range step=10:18 --range approach=-20:20` sets ranges, `--only` leaves out the planner's others, and `--grid step=9 --grid approach=7` goes through them evenly.

**A condition there is not** (a gutter, a rounded edge, a wet stripe): a line in `KEYS` in `scenarios.py`, which every planner then has, and what it does in the planner's own module. For `simulated` that is `world()`, which changes MuJoCo's model of the scene: anything the model can hold. Runs from before it stay comparable.

## A change, tried

```bash
python Scripts/curb_bench/curb_bench.py run --planner simulated --scene Saved/RobotHost/<robot> --n 2000 --out Saved/CurbBench/before
# change a setting: --set, no build. Or change C++ in Plugins/RammsCore: the next run builds it
python Scripts/curb_bench/curb_bench.py run --planner simulated --scene Saved/RobotHost/<robot> --n 2000 --out Saved/CurbBench/after --set T.LegSpeed=40
python Scripts/curb_bench/curb_bench.py compare Saved/CurbBench/before Saved/CurbBench/after --gate
```

A setting is a field of the curb controller's tuning (`T.LegSpeed`), any property of any of the robot's components (`HolonomicDrive.StopDeceleration`; `simulated` only), a console variable (`Ramms.Curb.LiftWalk`) or [`planner`](#another-planner-of-crossings). One that does not exist, or takes no such value, ends the run at once.

## Another planner of crossings

What plans a crossing is one of the library's planners, behind one interface ([`CurbPlanner`](https://github.com/rammp-org/rammp-mobility#another-planner)), and a setting says which. So two are compared like any two settings, on the same crossings:

```bash
python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 4000 --out Saved/CurbBench/search
python Scripts/curb_bench/curb_bench.py run --planner gen2 --robot gen2.planin --n 4000 --out Saved/CurbBench/steady --set planner=steady
python Scripts/curb_bench/curb_bench.py compare Saved/CurbBench/search Saved/CurbBench/steady
```

`per-wheel` is the search that a crossing is planned with unless told otherwise; `steady` plans at one speed and one height, level, in a fraction of the time, and refuses what needs more. (`--planner` is another thing: which of the bench's robots and controllers runs.) `simulated` takes the setting too, and in Unreal it is the curb controller's `Planner`.

To add one, write a `CurbPlanner` in rammp-mobility as [`steady_planner.cpp`](https://github.com/rammp-org/rammp-mobility/blob/main/components/rammp_curb/src/steady_planner.cpp) is one, named in `CurbPlanner::first()`, and give its name here. (For a first try, commit it in a clone of the library and run `python Scripts/sync_rammp_mobility.py --local <clone>` in RammsCore: the next run builds it.) Before a robot gets its plans, the library looks at each (`check_plan`) and drives it once in the model (`rehearse_plan`); the runs show the rest.

## Watching them in Unreal

```bash
python Scripts/curb_bench/curb_bench.py show Saved/CurbBench/now 1234 --unreal             # one, as it goes; --speed 0.25 slower
python Scripts/curb_bench/curb_bench.py replay Saved/CurbBench/now --n 100 --unreal        # a hundred, side by side
python Scripts/curb_bench/curb_bench.py replay Saved/CurbBench/now --which failed --unreal # those that failed, or --worst, --ids 12,99,1234
```

Both need an editor that is playing a level with the same robot.

**One** (`show`). The crossing is simulated here, and an editor playing the flat curb map with the same robot draws it as it goes: Unreal is sent where the joints are, sixty times a second. The sidewalk is drawn as high as the crossing's, and a curb off square is the robot coming at it askew; slopes are not drawn. The same crossing is the same every time, so any of a run can be watched afterwards, and nothing has to be recorded.

**Many** (`replay`). The crossings are done again, a core each, and their robots' motion goes into one file, `crossings.rrpl` (2 MB a crossing). Unreal then draws them all at once, each on its own piece of street, as instances of the level robot's own meshes: green where it crossed, amber where it did roughly, red where it failed. `ramms.RobotReplay <file>` in the console does the same with a file from another computer, and `ramms.RobotReplay.Speed`, `.Time` and `.Stop` are its controls. Nothing is simulated in Unreal, and slopes are drawn. In the editor 36 of a robot of 168 bodies run at 45 frames a second, a hundred at 38 and 300 at 27. About a thousand are the most that Unreal reads of a file. Anything else that has many robots in MuJoCo can write such a file ([`recording.py`](../../mujoco/robot_host/recording.py)).

## What comes out

`report.html` has a map of the run over any two conditions, and its worst crossings. `rows.jsonl` has a row per crossing:

- **crossed**, with its time, least stability margin, least clearance and tilt, and in `simulated` how far its heading turned on the way (`turn`) and what its rider felt (`peak`, `shake`). There all of it is measured in the physics, over the ground as it is; what the robot made of it itself is in `told_margin` and `told_clearance`. The margin is of the center of mass within the wheels that bear, or bore a twentieth of a second ago, or are less than half a centimeter over the ground: those bear as soon as it leans on them. It may be less than 0 for a moment: the robot rocks, and stands again.
- **crossed roughly** (`rough` says how): it came through, but its center of mass was outside its wheels for over 0.1 s, its heading turned by more than 2 deg, its rider was pushed at over 4 m/s², its base leaned over 3 deg more than the ground, a wheel ran into the curb's face (`face`, N) or one that it carried touched the ground. It counts as crossed in the share that failed, is told of by itself, and `compare` stops on any that newly is, among those it refused before either. It stops as well where the margin, the clearance, the tilt, the turn or what the rider felt is worse on average by more than chance has it.
- **refused**: the planner said no before it moved. That is safe, and says how far it reaches.
- **failed**: it took the crossing on and did not come through. The row says why.

Of what it took on, the bench gives the share that failed and the rate it is under with 95 % confidence. No failure in 4,000 means under 1 in 1,300. **That holds for crossings like the ones drawn, in this model of the world, and for nothing else.** What a bench of one kind does not show, the next one has to: a slip or a weak motor needs MuJoCo (`gen1`, `simulated`) or Unreal, and a real curb needs a robot.

- **`hunt`** draws at random first, then near the crossings that came closest to failing, closing in. How many it fails there says nothing of how often it would.
- **`tune`** (the cross-entropy method) tries many settings at once on the same crossings, half of them high curbs. One fall costs as much as a hundred refusals, so that it does not find what is only bolder. What it found is then compared with what was there on `--n` crossings it has not seen, and where it fails more of those, it says not to use it.
- **`compare --gate`** ends with an error when anything is worse, to stop a change on: a crossing newly failed, refused (`--allow-refusals`: not that) or an error, more of them crossed roughly, crossings that are missing, errors at all, another `--planner`, another robot or another model of it (by what is in its files). Another `robot.json` it only tells of ("its record"): two exports of one robot differ in what it did just then, and that a setting is another, `planner` too, may be the change to try.

**A failure here, in the editor.** An error in what the robot sees (`edge_err`, `step_err`) is not something the editor's own curb maps have. To see such a crossing there, `show --unreal` or `replay` it.

## A robot and controller of your own

A module beside `gen1.py` with `NAME`, `RANGES` (the crossings it is for), `IGNORES` (conditions it has no use for), `SETTINGS` (what `tune` may change, and between what), `add_arguments(parser)`, `about(args)`, `show(scenario, settings, args)` and:

```python
def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    # yield dict(scenario, verdict="crossed", why="", seconds=.., margin=.., clearance=.., tilt=..)
```

`show` returns the crossing's row and what to print of it. `OWN` names what of its arguments a run is of (its robot).

Then add its name to `PLANNERS` in `curb_bench.py`. A planner for Gen2's executor, or one derived from Gen2's, needs none of this: see [another planner of crossings](#another-planner-of-crossings).

## Tests

```bash
python -m unittest discover -s Scripts/curb_bench/tests
```
