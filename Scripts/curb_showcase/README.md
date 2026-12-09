# Curb showcase

`/Game/Maps/Showcase/Map_CurbShowcase`: nine stations for demoing curb crossings and level assist, with captions,
cameras and an unattended tour. How to use it is in [Curb showcase](../../doc/curb_showcase.md); this folder builds it.

| File | What it is |
|---|---|
| `showcase_course.py` | The stations: which terrain, where each stands, its start, captions, cameras and sign, and the checks' probe points. Plain Python, shared by the builder, the tests and the tour |
| `make_showcase_map.py` | Builds the map and its materials in the editor |
| `make_showcase_input.py` | Writes the showcase's keys (`/Game/Input/Showcase`) |
| `tour.py` | The unattended tour, through the robot's control surface (ramms-tools) |
| `tests/test_showcase_course.py` | The course's layout: no pads overlapping, the stations their terrains moved, the curb ramp step-free, cameras covering every run |

The stations reuse the test maps' terrains: `Scripts/curb_maps/curb_terrain.py` for the curbs,
`Scripts/level_maps/level_terrain.py` for the level-assist lane, and a 1:12 curb ramp built here from the same
planes and boxes. Each keeps its own frame, moved by its grid offset, so a station is exactly its test map's terrain.

## Building

Build `RammsEditor` first: the map's game mode, stations and cameras are C++ (`Source/Ramms/Showcase`). Then, with no
editor of this project open:

```
UnrealEditor-Cmd Ramms.uproject -run=pythonscript -script="<absolute path>/Scripts/curb_showcase/make_showcase_input.py"
UnrealEditor-Cmd Ramms.uproject -run=pythonscript -script="<absolute path>/Scripts/curb_showcase/make_showcase_map.py"
```

The commandlet resolves a relative `-script` against the engine's folder, so give the absolute path. Either script
also runs inside an open editor through `Scripts/editor_remote_exec.py --file`.

The map is built from an empty level, never edited in place. Before it is kept, line traces from above must find
every station's surfaces where `showcase_course.py` says they are (within 0.2 cm), and the saved map must reference
nothing of the optional private plugin. Change a station in `showcase_course.py` and build the map again; don't edit
the map by hand.

## Tests

```
python -I Scripts/curb_showcase/tests/test_showcase_course.py
```

The C++ side's tests are `Ramms.Showcase.*` (`Source/Ramms/Tests/RammsShowcaseTest.cpp`).
