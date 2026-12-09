"""The curb showcase map's course: its stations, where each one stands, and everything the map builder
(make_showcase_map.py, inside the editor), the tests and the tour (tour.py, plain CPython) need to agree on. No
`unreal` import; only the standard library and the curb and level maps' terrain modules.

A station is one of the curb maps' terrains (curb_terrain.py), the curb cut built here, or a level-assist lane
(level_terrain.py), moved to its place on the course. Each keeps its own frame: the robot starts on its near road
heading +X, as on the test maps, so a station is the test map's terrain translated by its `offset` (x, y; heights
are the terrain's own, over the level's floor at FLOOR_TOP_Z). The stations stand on one grass ground; a robot moves
between them by starting the level again at another (ARammsShowcaseGameMode, ?Station= / ramms.Showcase.Station).

Units are centimetres. Progress along a station is measured from its start along its heading: the Auto camera ranges
(ARammsShowcaseCamera ActiveFrom / ActiveTo) are in it, and so is the tour's "past the far edge".
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("curb_maps", "level_maps"):
    path = os.path.normpath(os.path.join(HERE, "..", sub))
    if path not in sys.path:
        sys.path.insert(0, path)
import curb_terrain as ct  # noqa: E402
import level_terrain as lt  # noqa: E402

MAP = "/Game/Maps/Showcase/Map_CurbShowcase"
GAME_MODE = "/Script/Ramms.RammsShowcaseGameMode"
FLOOR_TOP_Z = ct.FLOOR_TOP_Z

CELL_X = 1900.0  # station grid pitch along the stations' heading
CELL_Y = 1700.0  # and across it
GROUND_MARGIN = 900.0  # grass past the outermost pad
CAMERA_HEIGHT = 120.0  # station cameras' height over the road at the start
PAD_GAP = 150.0  # the least clear grass between two stations' pads

# Materials the builder assigns, by role (make_showcase_map.py makes them).
ROAD, WALK, LANE, GRASS = "road", "walk", "lane", "grass"


# --- the curb cut ------------------------------------------------------------------------------------------------------

CUT_RISE = 15.24  # a 6 in curb's height, reached by ramps instead of faces
CUT_SLOPE = lt.RAMP_1_12  # 1:12, the steepest a curb ramp may be (ADA 405.2)
CUT_DEPTH = 300.0  # the raised sidewalk between the ramps
CUT_WIDTH = 500.0  # across the path, as the curb maps' pads


class CurbCutLayout(object):
    """A 6 in sidewalk reached by a 1:12 ramp up and left by one down: no faces. Built in the curb maps' frame (the
    robot at ct.START heading +X, the near ramp's foot at ct.E0), from curb_terrain's Plane and Box, so it answers the
    same questions as a curb_terrain.Layout (boxes, surface_z, start_pose)."""

    def __init__(self):
        g = ct.tand(CUT_SLOPE)
        self.run = CUT_RISE / g
        x0 = ct.E0[0]
        y = ct.E0[1]
        z = FLOOR_TOP_Z + 1.0  # the roads 1 cm over the floor, as the curb maps' are
        self.edges = (x0, x0 + self.run, x0 + self.run + CUT_DEPTH, x0 + 2 * self.run + CUT_DEPTH)
        a, b, c, d = self.edges
        near = ct.Plane("near", (x0, y), z, (0.0, 0.0))
        up = ct.Plane("ramp_up", (a, y), z, (g, 0.0))
        top = ct.Plane("top", (b, y), z + CUT_RISE, (0.0, 0.0))
        down = ct.Plane("ramp_down", (c, y), z + CUT_RISE, (-g, 0.0))
        far = ct.Plane("far", (d, y), z, (0.0, 0.0))
        self.planes = {p.name: p for p in (near, up, top, down, far)}
        along = (1.0, 0.0)
        e = (-0.5 * CUT_WIDTH, 0.5 * CUT_WIDTH)
        origin = (a, y)
        # A valley (road into ramp, ramp into road) is the higher of two planes: those boxes overlap. A crest (ramp
        # onto the sidewalk and off it) is the lower: each box's top ends exactly on the fold line.
        self.boxes = [
            ct.Box("Cut_Road_Near", near, origin, along, (-ct.NEAR_BACK, ct.UNDER), e, ct.ROAD_THICK),
            ct.Box("Cut_Ramp_Up", up, origin, along, (0.0, b - a), e, ct.SIDEWALK_THICK),
            ct.Box("Cut_Sidewalk", top, origin, along, (b - a, c - a), e, ct.SIDEWALK_THICK),
            ct.Box("Cut_Ramp_Down", down, origin, along, (c - a, d - a), e, ct.SIDEWALK_THICK),
            ct.Box("Cut_Road_Far", far, origin, along, (d - a - ct.UNDER, d - a + ct.FAR_REACH), e, ct.ROAD_THICK),
        ]

    def surface_z(self, x, y):
        z = FLOOR_TOP_Z
        for b in self.boxes:
            if b.contains(x, y):
                z = max(z, b.plane.z(x, y))
        return z

    def start_pose(self):
        p = (ct.START[0], ct.START[1], self.planes["near"].z(*ct.START) + ct.START_ABOVE_SURFACE)
        return p, (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)


# --- stations ------------------------------------------------------------------------------------------------------------

class Station(object):
    """One station: its id (?Station= / ramms.Showcase.Station), order, title, caption, kind ("curb", "cut" or "level"),
    the terrain's layout in its own frame and the offset that places it."""

    def __init__(self, order, sid, title, caption, kind, cell, terrain=None):
        self.order = order
        self.id = sid
        self.title = title
        self.caption = caption
        self.kind = kind
        self.terrain = terrain or sid
        if kind == "curb":
            self.layout = ct.Layout(ct.BY_ID[self.terrain])
        elif kind == "cut":
            self.layout = CurbCutLayout()
        elif kind == "level":
            self.layout = lt.layout(self.terrain)
        else:
            raise ValueError("%s: a station is a curb, a cut or a level lane, not %r" % (sid, kind))
        col, row = cell
        if kind == "level":
            # A lane starts at x = 0 on its centreline (y = 0): its start lines up with the curb stations' (x = 270).
            local_start = self.layout.start("centre", "fwd")["origin"]
            self.offset = (col * CELL_X + ct.START[0] - local_start[0], row * CELL_Y + ct.START[1] - local_start[1])
        else:
            self.offset = (col * CELL_X, row * CELL_Y)

    # --- the frame ---
    def world(self, p):
        """A point of the terrain's frame, in the world (z, when given, is unchanged)."""
        return (p[0] + self.offset[0], p[1] + self.offset[1]) + tuple(p[2:])

    def local(self, p):
        return (p[0] - self.offset[0], p[1] - self.offset[1]) + tuple(p[2:])

    def surface_z(self, x, y):
        """The topmost surface at a world point: what a trace from above finds."""
        lx, ly = self.local((x, y))
        return self.layout.surface_z(lx, ly)

    # --- geometry ---
    def boxes(self):
        """[(label, centre, x_axis, z_axis, size, material)], world."""
        out = []
        slabs = self.layout.slabs if self.kind == "level" else self.layout.boxes
        for b in slabs:
            centre, x_axis, z_axis, size = b.placement()
            if self.kind == "level":
                material = LANE
            elif "Road" in b.label:
                material = ROAD
            else:
                material = WALK
            out.append(("%s_%s" % (self.id, b.label), self.world(centre), x_axis, z_axis, size, material))
        return out

    def footprint(self):
        """(x0, y0, x1, y1): the world box around the station's pads' tops."""
        slabs = self.layout.slabs if self.kind == "level" else self.layout.boxes
        pts = [self.world(c) for b in slabs for c in b.corners2d()]
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))

    def start(self):
        """The robot's start (ARammsShowcaseStation's transform): (location, x axis, z axis), world."""
        if self.kind == "level":
            s = self.layout.start("centre", "fwd")
            return self.world(tuple(s["xyz"])), tuple(s["x_axis"]), tuple(s["z_axis"])
        loc, x_axis, z_axis = self.layout.start_pose()
        return self.world(loc), x_axis, z_axis

    def heading(self):
        """The station's path direction, level (x, y)."""
        _, x_axis, _ = self.start()
        return ct.norm((x_axis[0], x_axis[1]))

    def progress(self, x, y):
        """How far a world point is along the station's path from its start (cm)."""
        loc, _, _ = self.start()
        h = self.heading()
        return (x - loc[0]) * h[0] + (y - loc[1]) * h[1]

    def path_point(self, progress, lateral=0.0, above=0.0):
        """The world point `progress` along the path and `lateral` to its right (+Y heading +X), `above` the surface."""
        loc, _, _ = self.start()
        h = self.heading()
        x = loc[0] + h[0] * progress - h[1] * lateral
        y = loc[1] + h[1] * progress + h[0] * lateral
        return (x, y, self.surface_z(x, y) + above)

    # --- where things happen along the path ---
    def edges(self):
        """Progress (cm from the start) of the near and far edges the robot crosses; a lane's (or a cut's) ramps
        count as its edges."""
        if self.kind == "level":
            return (0.0, self.run_length())
        if self.kind == "cut":
            a, b, c, d = self.layout.edges
            return (a - ct.START[0], d - ct.START[0])
        L = self.layout
        far = ct.add(ct.E0, ct.mul(L.n, L.s.depth))
        # The path crosses each edge where it meets y = START.y.
        near_p = ct.E0[0] - ct.START[0]
        far_p = L.e1[0] - ct.START[0]
        del far
        return (near_p, far_p)

    def run_length(self):
        """How far a run goes: past the far edge onto the far road (curbs, cut), or the lane's run."""
        if self.kind == "level":
            return self.layout.start("centre", "fwd")["length"]
        return self.edges()[1] + 180.0

    def probes(self):
        """[(label, x, y, z)] world points whose surface the builder's traces must find."""
        out = [("start", ) + self.path_point(0.0)[:2] + (self.surface_z(*self.path_point(0.0)[:2]),)]
        if self.kind == "level":
            for p in frange(60.0, self.run_length(), 120.0):
                x, y, z = self.path_point(p)
                out.append(("lane %.0f" % p, x, y, z))
            return out
        near, far = self.edges()
        for label, at in (("near edge", near), ("far edge", far)):
            for d, side in ((-6.0, "before"), (6.0, "after")):
                x, y, z = self.path_point(at + d)
                out.append(("%s %s" % (side, label), x, y, z))
        x, y, z = self.path_point(0.5 * (near + far))
        out.append(("sidewalk", x, y, z))
        return out

    # --- cameras and the sign ---
    def cameras(self):
        """[dict(label, location, look_at, active_from, active_to, dolly_offset, dolly_seconds)]: the station's
        cameras. Auto cuts by progress: the approach, the near crossing, the far crossing; the dolly is chosen by
        hand."""
        near, far = self.edges()
        end = self.run_length()
        z0 = self.surface_z(*self.path_point(0.0)[:2])
        cams = []

        def cam(label, progress, lateral, height, look_progress, active, dolly=(0.0, 0.0, 0.0), seconds=8.0):
            loc = self.path_point(progress, lateral)
            loc = (loc[0], loc[1], z0 + height)
            look = self.path_point(look_progress, 0.0, 40.0)
            cams.append({"label": label, "location": loc, "look_at": look, "active_from": active[0],
                         "active_to": active[1], "dolly_offset": dolly, "dolly_seconds": seconds})

        if self.kind == "level":
            third = end / 3.0
            for i, label in enumerate(("Lane start", "Lane middle", "Lane end")):
                mid = third * (i + 0.5)
                cam(label, mid, -650.0, 170.0, mid, (third * i - (300.0 if i == 0 else 0.0), third * (i + 1) + (400.0 if i == 2 else 0.0)))
        else:
            # Ahead and to the left, looking back down the path at the robot coming.
            cam("Approach", near + 260.0, -330.0, CAMERA_HEIGHT, 0.0, (-400.0, near - 90.0))
            # Square to the path at the near edge, low: the wheels on the curb.
            cam("Near curb", near + 20.0, -420.0, 60.0, near, (near - 90.0, 0.5 * (near + far)))
            # The far edge from the other side.
            cam("Far curb", far - 20.0, 420.0, 60.0, far, (0.5 * (near + far), end + 400.0))
        # A crane over the path from behind, rising as it moves in: by hand only.
        back = -260.0
        h = self.heading()
        cam("Dolly", back, -160.0, 200.0, 0.5 * (near + far) if self.kind != "level" else end * 0.25, (0.0, -1.0),
            dolly=(h[0] * 500.0, h[1] * 500.0, 120.0), seconds=10.0)
        return cams

    def sign(self):
        """(location, yaw_deg, text): a title sign standing off the path's left side ahead of the robot, facing
        back down the path."""
        x0, y0, x1, y1 = self.footprint()
        near, far = self.edges()
        p = self.path_point(0.5 * (near + far))
        h = self.heading()
        # Left of the path (-Y heading +X): past the pads' side, measured across the heading.
        left = max(0.0, (p[0] - x0) * -h[1] + (p[1] - y0) * h[0]) if abs(h[1]) > 1e-9 else p[1] - y0
        loc = self.path_point(0.5 * (near + far), -(left + 140.0))
        yaw = math.degrees(math.atan2(-h[1], -h[0])) + 25.0  # back down the path, turned toward it
        return (loc[0], loc[1], FLOOR_TOP_Z), yaw, "%d  %s" % (self.order, self.title)


def frange(a, b, step):
    out = []
    x = a
    while x <= b + 1e-9:
        out.append(x)
        x += step
    return out


STATIONS = [
    Station(1, "S0", "6 in curb", "A standard 6 in (15 cm) curb, straight on: up onto the sidewalk, across it, and down "
            "the far side. Hold forward with curb assist on: the robot crosses by itself and pauses whenever you let go.",
            "curb", (0, 0)),
    Station(2, "S4", "4 in curb", "A low 4 in (10 cm) curb, straight on.", "curb", (1, 0)),
    Station(3, "S8", "8 in curb", "A tall 8 in (20 cm) curb. A robot refuses a curb taller than it can climb, and its "
            "Curb tab says why.", "curb", (2, 0)),
    Station(4, "A15", "15 deg approach", "The curb meets the path 15 deg off square. Some robots must face a curb "
            "square on; watch what each one does.", "curb", (0, 1)),
    Station(5, "A30", "30 deg approach", "The curb meets the path 30 deg off square.", "curb", (1, 1)),
    Station(6, "CUT", "Curb ramp", "The step-free way: a 1:12 (4.8 deg) curb ramp up to the sidewalk and another down, "
            "driven in the normal drive mode.", "cut", (2, 1)),
    Station(7, "X6", "Gutters", "A curb at the foot of a 6 deg gutter, and the road past the sidewalk rising 6 deg away "
            "from it: the robot is tilted before it reaches the curb.", "curb", (0, 2)),
    Station(8, "G6", "Graded street", "A curb on a street climbing 6 deg along it: the robot crosses it leaning sideways.",
            "curb", (1, 2)),
    Station(9, "LEVEL", "Level assist", "Grades and cross-slopes with level assist on: 5 deg up, cross-falls of 4 deg "
            "each way, then 5 deg down while falling sideways. Watch the rider stay level.", "level", (0, 3),
            terrain="TRANSITIONS"),
]
BY_ID = {s.id: s for s in STATIONS}


def ground():
    """(centre, size) of the grass ground box under every station, its top at FLOOR_TOP_Z."""
    fps = [s.footprint() for s in STATIONS]
    x0 = min(f[0] for f in fps) - GROUND_MARGIN
    y0 = min(f[1] for f in fps) - GROUND_MARGIN
    x1 = max(f[2] for f in fps) + GROUND_MARGIN
    y1 = max(f[3] for f in fps) + GROUND_MARGIN
    return ((0.5 * (x0 + x1), 0.5 * (y0 + y1), FLOOR_TOP_Z - 50.0), (x1 - x0, y1 - y0, 100.0))


def overlaps():
    """[(a, b)]: stations whose pads come closer than PAD_GAP."""
    bad = []
    for i, a in enumerate(STATIONS):
        fa = a.footprint()
        for b in STATIONS[i + 1:]:
            fb = b.footprint()
            if fa[0] - PAD_GAP < fb[2] and fb[0] - PAD_GAP < fa[2] and fa[1] - PAD_GAP < fb[3] and fb[1] - PAD_GAP < fa[3]:
                bad.append((a.id, b.id))
    return bad


if __name__ == "__main__":
    for s in STATIONS:
        loc, _, _ = s.start()
        print("%d %-5s %-16s start (%.0f, %.0f, %.1f) edges %s run %.0f footprint %s"
              % (s.order, s.id, s.title, loc[0], loc[1], loc[2], tuple(round(e) for e in s.edges()), s.run_length(),
                 tuple(round(v) for v in s.footprint())))
    print("ground", ground())
    print("overlaps", overlaps() or "none")
