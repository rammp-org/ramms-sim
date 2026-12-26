# Curb bench

Tries a curb planner on thousands of crossings at once, one per processor core, and says where it holds, where it refuses and where it fails. No Unreal, no GPU.

| Planner | What runs | Crossings a minute (24 cores) |
|---|---|---|
| `gen2` | RammsCore's per-wheel planner and its executor on a kinematic robot, the same source files as in Unreal ([`Plugins/RammsCore/Tools/CurbBench`](https://github.com/rammp-org/ramms-core/tree/main/Tools/CurbBench)) | 6,000 |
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

# Better settings, looked for, then tried on crossings the search has not seen
python Scripts/curb_bench/curb_bench.py tune --planner gen1 --settings CRAWL,LEAD_UP,LEAD_DOWN --out Saved/CurbBench/tune
```

- **`gen2`** needs CMake and a C++ compiler, and builds what it runs from `Plugins/RammsCore` the first time and whenever that changes. `--robot` is a planner input that RAMMS writes: set `Ramms.Curb.PlanDumpPath <file>.planin` and ask for a crossing. It has the robot's geometry and masses, so keep a private robot's out of this repository. Without it the robot is a made-up one.
- **`gen1`** needs `mujoco` and `numpy`.
- **`simulated`** needs those, CMake and a C++ compiler, and the robot's folder: `--scene Saved/RobotHost/<robot>`, made once from the editor ([all of it, step by step](../../mujoco/robot_host/README.md#set-up)). Two processes a core are a fifth faster than one, and `--jobs` is that by itself. Each takes about 150 MB.

## The crossings

Each is drawn at random from ranges, the planner's own unless told otherwise. Crossing 17 of a seed is the same crossing in every run, whatever the planner or its settings, so two runs can be compared one by one.

| Condition | |
|---|---|
| `step` | The curb's height (cm). `--dirs up`, `down` or `both` |
| `approach` | How far off square the edge is (deg) |
| `near_rise`, `near_side`, `far_rise`, `far_side` | The surfaces' slopes (deg; not `gen1`) |
| `entry` | The speed it comes in at (cm/s; `gen2` only) |
| `load`, `ahead`, `side` | The rider: his mass by the standard one, and where he sits (cm). **The planner is not told** |
| `grip` | The friction by the standard one (not `gen2`) |
| `edge_err`, `step_err` | How far off the edge (not `gen2`) and the far surface are from what the planner is told (cm). `step_err` 1: the far surface is 1 cm higher than it was told |

`--range step=10:18 --range approach=-20:20` sets ranges, `--only` leaves out the planner's others, and `--grid step=9 --grid approach=7` goes through them evenly.

**A condition there is not** (a gutter, a rounded edge, a wet stripe): a line in `KEYS` in `scenarios.py`, which every planner then has, and what it does in the planner's own module. For `simulated` that is `world()`, which changes MuJoCo's model of the scene: anything the model can hold.

## A change, tried

```bash
curb_bench.py run --planner simulated --scene $ROBOT --n 2000 --out Saved/CurbBench/before
# change a setting: --set, no build. Or change C++ in Plugins/RammsCore: the next run builds it
curb_bench.py run --planner simulated --scene $ROBOT --n 2000 --out Saved/CurbBench/after --set T.LegSpeed=40
curb_bench.py compare Saved/CurbBench/before Saved/CurbBench/after --gate
```

A setting is a field of the curb controller's tuning (`T.LegSpeed`), any property of any of the robot's components (`HolonomicDrive.StopDeceleration`; `simulated` only) or a console variable (`Ramms.Curb.LiftWalk`). One that does not exist, or takes no such value, ends the run at once.

## Watching one in Unreal

```bash
curb_bench.py show Saved/CurbBench/now 1234 --unreal                 # as it goes; --speed 0.25 slower
```

`simulated` only. The crossing is simulated here, and an editor playing the flat curb map with the same robot draws it as it goes: Unreal is sent where the joints are, sixty times a second. The sidewalk is drawn as high as the crossing's, and a curb off square is the robot coming at it askew; slopes are not drawn. The same crossing is the same every time, so any of a run can be watched afterwards, and nothing has to be recorded.

## What comes out

`report.html` has a map of the run over any two conditions, and its worst crossings. `rows.jsonl` has a row per crossing:

- **crossed**, with its time, least stability margin, least clearance and tilt. In `simulated` the margin is measured in the physics, and may be less than 0 for a moment: the robot rocks, and stands again. How long it did is `rocked` (s).
- **refused**: the planner said no before it moved. That is safe, and says how far it reaches.
- **failed**: it took the crossing on and did not come through. The row says why.

Of what it took on, the bench gives the share that failed and the rate it is under with 95 % confidence. No failure in 4,000 means under 1 in 1,300. **That holds for crossings like the ones drawn, in this model of the world, and for nothing else.** What a bench of one kind does not show, the next one has to: a slip or a weak motor needs MuJoCo (`gen1`, `simulated`) or Unreal, and a real curb needs a robot.

- **`hunt`** draws at random first, then near the crossings that came closest to failing, closing in. How many it fails there says nothing of how often it would.
- **`tune`** (the cross-entropy method) tries many settings at once on the same crossings, half of them high curbs. A search finds what is bold as well as what is good, so what it found is then compared with what was there on `--n` crossings it has not seen. Look at that, not at the search.
- **`compare --gate`** ends with an error when a crossing has newly failed, to stop a change on.

## A planner of your own

A module beside `gen1.py` with `NAME`, `RANGES` (the crossings it is for), `IGNORES` (conditions it has no use for), `SETTINGS` (what `tune` may change, and between what), `add_arguments(parser)`, `about(args)`, `show(scenario, settings, args)` and:

```python
def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    # yield dict(scenario, verdict="crossed", why="", seconds=.., margin=.., clearance=.., tilt=..)
```

Then add its name to `PLANNERS` in `curb_bench.py`. A planner derived from Gen2's needs none of this: change `Plugins/RammsCore`, run again, and compare.

## Tests

```bash
python -m unittest discover -s Scripts/curb_bench/tests
```
