# Curb runner

Runs a robot's curb crossings on the public curb maps (`Content/Maps/Curb`, see `Scripts/curb_maps/README.md`). Every robot is measured by the same code, so robots can be compared. Each crossing is recorded in its robot's history.

```
python -I Scripts/curb_runner/run_curb.py --list
python -I Scripts/curb_runner/run_curb.py --robot rammp_gen1                      # its standard maps, up and down
python -I Scripts/curb_runner/run_curb.py --robot rammp_gen1 --scenarios S0 --dirs up --repeat 5 --no-history
```

The runner needs an editor of this project running. It reaches the editor through `Scripts/editor_remote_exec.py`. If the editor was started on another remote-execution port, set `RAMMS_EDITOR_REMOTE_PORT` to that port. Results go to `--out` (by default `Saved/CurbHistory/runs/<time>-<robot>`):
- `results.json`, one row per crossing;
- `summary.md`;
- each crossing's `<scenario>_<dir>.trace.json`;
- the code state the run ran on.

The run is then recorded in the robot's history, unless you pass `--no-history`. See `Docs/curb-performance/README.md` and `history.py`.

## A crossing

Each crossing is one PIE session. Its timing runs inside the editor's own tick, from `runner_op.py`'s session, so a remote call never delays it.

1. **The start.**
   - **A climb** starts on the near road, at the map's PlayerStart moved the robot's `start_offset_cm` ahead along its heading.
   - **A descent** starts on the sidewalk, at `curb_terrain`'s top start, facing the far curb.
   - The PlayerStart is moved only in the editor's copy of the level, never saved, and put back afterwards.
   - The robot is chosen through `ramms.Robot`, and the runner checks that PIE started it.
   - The frame rate is capped at the robot's standard (16 fps for RAMMP Gen1). Each robot keeps its own physics step, which is recorded.
2. **Setup.** At 1 s of simulated time, the robot is put in its standard setup by its adapter's `prepare`.
3. **The ask.** Once the robot is at rest, the crossing is asked for on the frame nearest 5 s. At rest means the chassis stays within 0.25 cm and 0.1° for 0.5 s, and no powered wheel turns faster than 0.5 rad/s. If it is not at rest, the runner waits at most 5 s more, then asks anyway and flags the crossing as unsteady.
4. **The stick.** The rider's stick is held forward on every frame the crossing is under way. It is let go on the first frame after the crossing ends, so the drive mode the robot hands back to never drives on.
5. **The trace.** One sample is taken every frame, from 1 s before the ask until 2 s after the end, or 0.5 s after a refusal (`measures.py` documents the format). Every physics step's IMU sample of the rider's body is kept too.

A session gives up when PIE has not started the robot its adapter knows within 5 s of simulated time, or when PIE started another robot. A crossing is aborted 90 s of simulated time after the robot appeared, or after 900 s of wall time.

Every time is the physics' own clock (the adapter's `sim_time`, `settings.clock`), so a frame the physics did not advance is not a sample.

## Starts other than the standard one

A rider does not ask for a crossing at rest: with curb assist on they hold the stick forward and the robot takes the curb as it reaches it, from wherever their stick has drifted it to. These options run that, to find what the standard start does not. None of their runs is standard: the history row's `start` is `assist`, or its stance, offset or yaw is not the standard one.

- `--start assist`: at the ask, `curb.assist` goes On and the stick is held forward from then on, in the robot's drive mode. The assist starts the crossing on the move, and the stick is let go once that crossing ends. If no crossing has begun 30 s after the ask (`ASSIST_WAIT_S`), the run ends `NOT_STARTED`, with the status of the assist's last look.
- `--stance spawn`: the robot's lifts are left as it spawned rather than put in its profile's stance. The rest of the setup (the style) is still applied.
- `--start-offset-cm CM`: a climb's start this far ahead of the PlayerStart, instead of the profile's.
- `--start-yaw-deg DEG`: a climb's start turned this far off square to the curb, positive to the left.

```
python -I Scripts/curb_runner/run_curb.py --robot rammp_gen1 --scenarios S4 --dirs up --start assist --stance spawn --start-yaw-deg 4 --no-history
```

This is the curb showcase tour's crossing (`Scripts/curb_showcase`), 4 deg off square. RAMMP Gen1 held at a 4 in curb's face there until RammsCore set its front omni wheels down sooner (2026-12-09).

## A rider who does more than hold the stick (`--rider`)

By default the stick is held forward until the crossing is over. `--rider` has the rider let go of it, pull it back or hold it to the side on the way. He is the curb bench's rider (`Scripts/curb_bench/rider.py`), so a crossing that went wrong there can be ridden the same way in the editor. (Only as it ends he differs: here he lets go of the stick at once.) Times are in seconds from the ask, or with `--start assist` from when the crossing began.

- `pause=4.5,pause_for=0.7`: he lets go for so long, then goes on. `pause_for` is 2 where it is left out.
- `back=4`: he lets go, pulls the stick back a second later, and holds it back until the robot is where it came from. With `again=2` he pushes it forward again 2 s after it began to go back.
- `steer=-0.7`: he holds the stick to the side (-1 all the way left, 1 right) from when the crossing can be steered out of.

```
python -I Scripts/curb_runner/run_curb.py --robot rammp_gen1 --scenarios S0,A30 --rider pause=4.5,pause_for=0.7 --no-history
```

A row then has `ridden`: how long the controller had it paused, when it began to go back and whether it ended there, from when the stick steered it, how far it turned, and how far past the edge its wheels are at the end. Every sample of the trace has the stick (`rider`: forward, to the side, on its way back, can be steered). What he asked for has to have happened, or the crossing fails (`scoring.py`): a pause that was one, a crossing sent back that ends with every wheel short of the edge, one steered that turned that way. A crossing that was over by then, or finished where it stood, is not held to it. None of these runs is standard: the history row's `start` is `ridden`. A controller that cannot go back or be steered, as RAMMP Gen1's, fails those.

## Frame-locked runs (`--locked-frame-s`)

By default MuJoCo runs on its own, paced to the wall clock, and a controller reads whatever state it last published. How much physics happens between two of a controller's ticks then depends on the frame rate, and so do the figures. `--locked-frame-s S` sets URLab's `urlab.LockedFrameSeconds` for the session. MuJoCo then steps exactly `round(S / timestep)` steps per frame, between the frame's actor ticks, so every tick reads the state at the end of one whole batch and the figures no longer depend on the frame rate. The simulation then runs at `S` times the frame rate. `S` becomes the controllers' rate: 0.0625 is the same as RAMMP Gen1's standard 16 fps.

A negative `S` is matched: each batch is the real time its frame took, cap reached or not (at most 1/20 s; a step's remainder is carried). It keeps real time but brings the frame rate back into the figures. In the editor, the Sim group's Frame lock control (Off / Matched / 1/16 s) sets the same variable, and its "Frame lock is" line says exactly what is set. A fixed period set elsewhere shows as the fixed choice, and picking that choice keeps it.

With a fixed lock the runner also sets `Ramms.Curb.PlanInStep 1` for the session (recorded as `settings.plan_in_step`; without one it sets it to 0). RammsCore's curb planner works in the background, and the crossing starts on whichever frame finds the plan done, which turns on the machine's load: the same crossing then differs by a frame from run to run. With the variable set, a plan is waited for where it is asked, the frame held meanwhile (the physics waits with it), so a locked crossing of one build repeats exactly up to Done, run to run and editor to editor. A robot whose controller does not use that planner ignores it.

Two things can still differ. After Done (the hand-back, the `post_s` tail) the curb controller's own hold and the differential drive mode's loops run on the physics' clock, as the crossing does; a drive mode whose loops follow the world's clock instead can still differ in its last digits between runs and with the frame rate. And a plan search that is stopped on its work budget can end a few evaluations apart from run to run, which on a rare crossing changes the plan kept. A run that repeats exactly is still one sample: a crossing near a limit can fall the other way for a start a centimetre off. Judge a change on several starts, not on one repeated.

A locked run is recorded with `settings.locked_frame_s` and is never `standard`: it is a series of its own. URLab turns the lock off and sets its variable back to 0 if a batch stops making progress; a run whose lock did not hold to the end is an error, never recorded.

## The shared measures (`measures.py`, `shared.version` 2)

All figures are taken from the trace, against the map's terrain (`curb_terrain`).

Version 2 differs from version 1 in two figures:
- a wheel's "down" time is interpolated where its hub crosses the edge line too. Version 1 took the later sample's time there, up to a frame late, for a wheel that rolls onto the far surface;
- a stop is counted on the size of the forward speed. Version 1 counted any backward motion, however fast, as stopped.

A wheel that is set down past the edge, and a crossing that never rolled back, read the same in both. `run_curb.py --rescore DIR` makes a run folder's rows again, from its traces, with the measures as they are now.

**Events:**
- **`t_edge`**: the robot's leading wheel reaches the edge line. That is its hub plus its radius in its rolling plane, along the edge normal, interpolated between samples.
- **`t0 = max(t_edge, t_begin)`**: the crossing's start. `t_begin` is when the controller began to carry out the crossing, after any planning, so planning and a stall at rest are never counted as crossing time.
- **`t_last_down`**: the last counted wheel comes down for good on the surface the crossing ends on.
  - "Down" means its lowest point is within 1 cm of that surface, less the gap the wheel had at rest before the ask, with its hub past the edge.
  - The time is interpolated between samples: where the gap closes to 1 cm, or where the hub crosses the edge line for a wheel that is already that close (one that rolls onto the surface).
  - Dips out of "down" shorter than 0.1 s (roller ripple, a bounce) are bridged.
  - A wheel held up at the ask, more than 2 cm over the start surface, is not counted. RAMMP Gen1's raised front omni wheels are an example.
  - Every counted wheel must be down past the edge by 1 s after the end: a wheel still settling as the controller reports Done counts when it gets there, so `t_last_down` can come after `t_done`. If one is not, the crossing did not get across and has no crossing times.
- **`t_done`**: the controller reports Done.
- **`t_rest`**: from `t_last_down` on, the chassis stays within 0.25 cm and 0.1° for 0.5 s.

**Times:** `edge_to_last_down_s` (the headline), `edge_to_done_s`, `edge_to_rest_s`. `ask_to_edge_s` and `planning_after_edge_s` are reported on their own and are never part of a crossing time.

**Other figures:**
- the least forward speed (signed, over exact 0.3 s windows), stops, and the time stopped. Stopped means slower than 2 cm/s in either direction, and a stop lasts at least 0.2 s. A roll-back faster than that is not a stop: it shows as a negative least speed;
- the seat's and the chassis's most inclination and fastest tilt (over 0.3 s);
- the seat's inclination at `t0` and its largest turn from that attitude up to Done (`seat_excursion_to_done_deg`): what the crossing itself did to the rider. The absolute figures also hold whatever attitude the seat started with, a sloped start's for one;
- the seat against the chassis under it at the ask (`ask_seat_off_chassis_deg`): a seat that starts well off its base is a start to look at before its crossing is read;
- the attitude at Done, and its change from the ask less what the surfaces' slopes explain;
- drift across the starting heading, and the change of heading;
- how far past the edge each wheel came down, in radii;
- the rider's acceleration (`rider`): every physics step's IMU sample of the rider's body, rotated to the world, gravity taken off, two first-order low-passes of 50 ms, then the peak and RMS of its fore/aft, vertical and total parts. The IMU's clock is the physics' own: a trace timed by the physics' clock (`settings.clock` `physics`) uses it as it is (`clock_offset_s` 0), and a world-clock trace is lined up with it by the median difference.

A row whose robot has a rider body but no `rider` figures says why in `rider_why`: the IMU read failed (with the bridge's error, for example a rider body the physics does not know), the IMU lost samples, or it gave none. The runner prints it as the crossing ends. It is in `results.json` only, not in the history's record.

A robot's controller also reports its own figures (`controller`). These are kept beside the shared ones, never in their place. They are not compared across robots.

## Scoring (`scoring.py`)

Each robot's profile gives an expectation per map and direction:
- **`pass`**: every check passes.
  - Shared checks:
    - it ended Done and got across;
    - the step its controller found is the map's, within 1.5 cm;
    - its final pitch and roll changed no more than 1.5° beyond what the surfaces explain;
    - every wheel came down at least 0.3 radii past the edge;
    - it stayed upright.
  - The robot's own checks are added (RAMMP Gen1: every lift back where it was).
- **`refuse:<words>`**: the controller refuses the crossing, giving a reason that matches.
- **`explore`**: run and recorded, but not scored.

Tilt and speed are reported, not scored.

## Your robot

A robot is two files:
- **A profile** (`robots/<name>.py`, see `robots/__init__.py`): its robot id, wheels (names and radii), rider body, start offset, standard setup, maps, expectations, standard settings and history file.
- **An editor-side adapter** (`robots/<name>_editor.py`, see `robots/rammp_gen1_editor.py`). It reads the robot's chassis, seat and wheel hubs, and asks for, aborts and follows a crossing through the robot's own controller.

The runner finds profiles here, in any checked-out plugin's `Scripts/curb_runner_robots/`, and in the folders listed in `$RAMMS_CURB_ROBOTS`. The profile's `robot_id` is what `ramms.Robot` is set to: a robot definition's id, or a pawn class path for a robot with no definition (`/Game/MyRobot/BP_MyRobot.BP_MyRobot_C`).

## Level-assist courses (`run_level.py`)

The same runner drives a robot over the level-assist course maps (`Content/Maps/Level`, see `Scripts/level_maps/README.md`) with the level assist on and off. It measures whether the rider stays level, or at the tilt they prefer, on slopes, cross slopes and combined ground, and what happens at each transition.

```
python -I Scripts/curb_runner/run_level.py --list
python -I Scripts/curb_runner/run_level.py --robot rammp_gen1 --courses TRANSITIONS --dirs fwd
python -I Scripts/curb_runner/run_level.py --robot rammp_gen1 --courses RAMP5,CROSS6 --pref "0,0" --pref "3,-2" --variants drive,toggle
python -I Scripts/curb_runner/run_level.py --rescore DIR          # its rows again from its traces
python -I Scripts/curb_runner/level_report.py DIR                 # its report again
```

Results go to `--out` (by default `Saved/CurbHistory/level-runs/<time>-<robot>`):
- `level_results.json`, one row per run, and `level_summary.md`;
- each run's `<case>.trace.json`;
- `level_report.html`: one page with a figure per case and the tables. Each figure is also saved alone under `figures/`.

**A case** is a course, a direction (`fwd` or `rev`), a start, a variant, a preference, a stick value and the hold on or off. It is run once with the assist off and once with it on, so the two cover the same ground. The preference (`--pref "pitch,roll"`) is set in both, and the assist-off run is scored against it too.

**A run** is one PIE session, timed by the physics' clock (`course.py`):
1. The robot's standard setup at 1 s.
2. The steady gate from 3 s. Once the robot is at rest the run's zero is taken (the seat against the chassis), and the events timed before the start fire: the preference, and the assist for an on run.
3. "Go" 6 s later. The stick is held from here in whatever drive mode is active.
4. The end: the robot's reference point passes the end line, 120 cm before the lane's end. A run that leaves the lane ends there and says so.
5. 4 s at rest, then the trace is written.

**Variants** (`--variants`):
- `drive`: straight through.
- `toggle`: the assist switched on halfway along the first slope and off halfway along the last.
- `pref_step`: the preference stepped on the way and back.
- `stop_go`: a 3 s stop halfway along every slope.
- `mode`: a stop, a switch to the robot's other drive mode and back, then on.
- `parked`: no driving. The assist is on for 30 s where the robot stands, then off. Use it with a start on a slope: `--courses PARK --starts pad_grade,pad_cross --variants parked`. Its figures: how far the reference point moved in all (every switch on the way included), how far it crept while held, when the rider was settled, and when the commands went quiet (they are given 3 s after the rider is settled before a change counts as hunting).

**The hold.** A small heading and cross-track loop sets `drive.turn` so that both runs of a case cover the same ground. It hides nothing: the turn it held, the heading error and the cross-track error are in every sample, and the figures report the steering effort. `--hold off` runs without it and shows the yaw and the drift the robot has by itself. `--hold both` runs each case both ways. The gains and the sign of `drive.turn` are the robot profile's (`level` `hold`). Run `FLAT` with `--starts yaw5` first: the heading error must shrink, and it must not come back the other way.

Two things a real drive needed that a toy does not (`course.steer`):
- `deadzone`: the drive's own stick dead zone. A differential drive that takes nothing under 0.05 of stick and rescales the rest never sees the hold's small turns, and the robot weaves inside that band for the whole run. The hold carries its turn over the dead zone, so `drive.turn` in a trace is never between 0 and the dead zone, and the steering effort (`steer_abs_mean`) reads at least the dead zone.
- `k_rate`: damping on the heading's own rate, smoothed over 0.25 s. A heading that answers the stick late (wheel speed loops against the robot's yaw inertia) weaves slowly without it. Keep it small: a large one rings, the stick swinging to its limit about once a second. Check a new robot's gains on a cross slope with the assist on as well as on the flat: the heading can answer the stick several times more strongly there.

`--hold-gains k_yaw=0.02,k_rate=0.02` sets gains for one run, over the profile's, for tuning. At full stick a turn costs speed (the drive scales both wheels to keep the curvature), so a hold that works hard shows as speed lost: read `speed kept` beside the steering effort.

**Ending a long run.** Put a file named `STOP` in the run's `--out` folder. The session in PIE finishes, the cases left are not started, and the runner ends as usual (PIE ended, the editor's settings put back). Do not kill the runner or its editor instead. Remove the file to run into that folder again.

**Frame lock.** The standard series is frame-locked (the robot profile's `locked_frame_s`, 0.0625 s). `--locked-frame-s 0` runs unlocked.

**The figures** (`level_measures.py`, `figures.version` 1) are described in `Docs/level-performance/README.md`. In short:
- per segment: the rider's and the chassis's error against the preference (mean, RMS, and the residual over the last 1.5 s) and their difference from the ground's own attitude;
- per transition (each seam and each event): the peak error, the time outside 1°, the fastest tilt over 0.3 s and the time to settle within 0.5°. The stop at the end of the run (the stick let go at speed) is a transition of its own: reported, not scored, and left out of the "level 3 s after the flat" check;
- over the run: the speed, stops nobody asked for, the least `level.reach` and speed scale, yaw and lateral drift, the steering effort, the drive wheels' share of the load, the longest a drive wheel was off the ground, the standing margin, and the legs' travel;
- for a pair: the rejection ratio (error RMS on over off) and the speed kept.

**Scoring.** A robot's profile gives its criteria as data (`level` `criteria`) and what each case should do (`level` `expect`): `pass`, `rates` (a run that switches something on the way: only the tilt rates are scored), `past_reach`, `parked` or `explore`. An assist-off run is a baseline and is never scored. A check whose value could not be measured is listed as not measured and fails nothing. The rejection ratio is scored where a course has a slope of 3° or more; the flat checks (the on run no worse than the off run, no hunting of the legs) only where the whole course is flat; a course of gentle slopes gets neither.

**History.** Each run is recorded in the robot's level history (`level` `history_file`; RAMMP Gen1's is `Docs/level-performance/gen1_level_history.jsonl`) unless you pass `--no-history`.

**Your robot** needs a `level` entry in its profile (`robots/__init__.py` lists its keys) and these adapter methods (`robots/rammp_gen1_editor.py` documents them): `drive`, `release_drive`, `set_control`, `level`, `mode`, `set_mode`, `commands`, `ground`. Only `drive` and `release_drive` are required. A robot without a level assist still runs the courses as a baseline.

## Stops (`stop_measures.py`)

`stop_measures.measure(samples, t0)` measures a stop the same way for every robot and every kind of stop (the stick let go, the emergency stop, a simulated power loss): the stopping distance (the furthest point reached), what it rolls back from there, the time to rest, yaw, the rider's pitch swing and rate, frames at the motors' torque limit, tread slip and frames the robot's other wheels bore nothing. `creep(samples, t_from, t_to)` is how far a stopped robot moved, and its trend. `from_drive_log` reads the per-frame drive logs the drive work's runs wrote.

A course's event list may fire any action control with `{"do": "trigger", "id": ...}`, the robot's stops among them (`safety.estop`, `safety.reset`, `safety.power_loss`, `safety.power_restore`); the event's record says whether it was taken (a reset is refused while the stick is held). An adapter may offer `trigger_control(id)`, `safety()` (the stops' state and status, whether the wheels' stop brakes are closed) and `motors()` (every motor's value, rate and command); `robots/rammp_gen1_editor.py` has them.

`Scripts/safety_checks/` holds three checks that go with it: `compare_traces.py A B --exact` (two frame-locked runs sample for sample: what shows that a change which should not alter driving does not), `check_motor_writers.py` (no code moves an actuator except where a stop reaches) and `pick_stop_default.py` (the rule a robot's default stop setting is picked by, applied to measured rows).

## The stability trace (`stability_trace.py`)

A curb controller's model of the robot -- the centre of mass, the contacts and the margins its crossing decides by,
and its debug view draws and graphs -- can be held against the physics. Set the development console variable
`Ramms.Curb.StabilityTrace <file>` in the editor (empty, `Ramms.Curb.StabilityTrace ""`, turns it off and closes the
file; a relative path is under the project's `Saved` folder): each curb controller in PIE appends a line of JSON to the
file every tick, debug view on or off -- the model's, and MuJoCo's whole robot centre of mass, the points that bear at
least 1% of its weight and the margins from them. Development and debug builds only (not Test or Shipping).
`python -I Scripts/curb_runner/stability_trace.py <file> [--crossing]` then gives, for each controller in the file (its
robot and kind), the model's centre of mass less the physics' in the chassis frame and the margins compared; a last
line cut short (the file read while PIE writes it) is left out. `Ramms.Curb.DebugPhysicsCom 1` draws the physics'
beside the model's in the debug view and its graphs. The view and the trace read the physics through the backend's
`PeekGroundSupport`, which never changes what the drives, the level assist or a crossing read.

## Tests

```
python -I Scripts/curb_runner/tests/test_stop_measures.py
python -I Scripts/curb_runner/tests/test_measures.py
python -I Scripts/curb_runner/tests/test_history.py
python -I Scripts/curb_runner/tests/test_level_measures.py
python -I Scripts/curb_runner/tests/test_course_session.py
python -I Scripts/curb_runner/tests/test_svg_plot.py
python -I Scripts/curb_runner/tests/test_stability_trace.py
python -I Scripts/level_maps/tests/test_level_terrain.py
```

These use synthetic traces with known answers. They need no editor, and they write nothing outside a temporary folder. `test_course_session.py` runs the course session itself against a stand-in `unreal` module and a made-up robot, then makes the rows, the history and the report from the traces it wrote.
