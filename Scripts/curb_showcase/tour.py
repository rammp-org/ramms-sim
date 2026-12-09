#!/usr/bin/env python3
"""The curb showcase's unattended tour: station after station, the robot drives its course by itself, in a loop.

    python Scripts/curb_showcase/tour.py                      # every station, round and round, until Ctrl+C
    python Scripts/curb_showcase/tour.py --once               # once round
    python Scripts/curb_showcase/tour.py --stations S0,S8,CUT # some, in this order
    python Scripts/curb_showcase/tour.py --view Dolly --once  # a view other than Auto (Robot, or a camera's name)

It needs ramms-tools (pip install 'ramms-tools @ git+https://github.com/rammp-org/ramms-tools.git') and the showcase
map playing: in the editor (Play), `-game`, or a package started with -RCWebControlEnable. It works through the robot's
control surface over Remote Control, as a person at the HUD would:

  1. showcase.station + showcase.go: the level starts again at the station, with the same robot; the tour waits for
     the robot to stand at the station's start.
  2. showcase.camera: the view (Auto: the station's cameras cut as the robot moves); curb.assist on, or level.assist
     on at the level-assist lane. The caption shows for --read seconds before the robot moves.
  3. drive.forward held at --speed: curb assist takes each curb as the robot reaches it, and the held stick drives
     the crossing. A robot that refuses a curb (one past its height or approach limits) stops at it; after --stall
     seconds without progress the tour leaves its curb status on screen for --hold seconds and goes on.
  4. The run ends past the far edge (or at the lane's end), the stick is let go, and the next station starts.

Ctrl+C releases the stick before exiting (ramms-tools does). The robot's own controls stay usable throughout: the
tour only commands drive.forward, and a person's input takes over while they press.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import showcase_course as sc  # noqa: E402

try:
    from ramms_tools.control import ControlError
    from ramms_tools.robot import Robot, RobotNotFound
    from ramms_tools.unreal_remote import UnrealRemote, UnrealRemoteError
except ImportError:  # pragma: no cover - a hint, not a test
    sys.exit("tour.py needs ramms-tools: pip install 'ramms-tools @ git+https://github.com/rammp-org/ramms-tools.git'")

# curb.phase labels that mean no crossing is under way (the approach and the drive to the edge are part of one).
NOT_CROSSING = ("idle", "done", "aborted", "faulted")


def log(msg):
    print("[tour %s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def progress(robot):
    """How far the robot's base body is along its station's path (cm): showcase.progress. (A simulated robot's actor
    stays where it was spawned while its bodies move, so its actor location says nothing.)"""
    return robot.surface.get("showcase.progress")


def station_title(robot):
    """The station the robot is at: showcase.caption is named for it."""
    axis = robot.surface.describe(refresh=True).axis("showcase.caption")
    return axis.label if axis is not None else ""


def station_labels(robot):
    """{order: index} of the robot's showcase.station choices ("3. 8 in curb" -> 3)."""
    axis = robot.surface.describe(refresh=True).axis("showcase.station")
    if axis is None:
        raise ControlError("this robot has no showcase.station control: is the showcase map playing?")
    out = {}
    for i, label in enumerate(axis.enum_labels):
        head = str(label).split(".", 1)[0].strip()
        if head.isdigit():
            out[int(head)] = i
    return out


def find_robot(ue, deadline, station=None, tolerance=100.0):
    """The robot, once there is one with the showcase's controls (and, with `station`, once it stands at that
    station's start, within `tolerance` cm)."""
    last = None
    while time.time() < deadline:
        try:
            robot = Robot.find(ue=ue)
            if robot.surface.describe(refresh=True).axis("showcase.station") is not None:
                if station is None:
                    return robot
                if station_title(robot) == station.title and abs(progress(robot)) <= tolerance:
                    return robot
        except (RobotNotFound, UnrealRemoteError, ControlError, OSError) as e:
            last = e
        time.sleep(1.0)
    raise TimeoutError("no robot at %s in time (last: %s)" % (station.id if station else "the map", last))


def go_to(robot, station, timeout):
    """Start the level again at `station`; the robot standing at its start."""
    index = station_labels(robot).get(station.order)
    if index is None:
        raise ControlError("the map offers no station %d (%s)" % (station.order, station.id))
    robot.surface.set("showcase.station", float(index))
    robot.surface.trigger("showcase.go")
    time.sleep(2.0)  # the old world goes away first
    return find_robot(robot.ue, time.time() + timeout, station=station)


def setting(robot, control, choice):
    cs = robot.surface
    if cs.has(control):
        try:
            cs.set_enum(control, choice)
        except (ControlError, UnrealRemoteError, ValueError) as e:
            log("  %s %s: %s" % (control, choice, e))


def crossing(robot):
    cs = robot.surface
    if not cs.has("curb.phase"):
        return False
    try:
        phase = cs.get_enum("curb.phase").lower()
    except (ControlError, UnrealRemoteError):
        return False
    return not any(phase.startswith(p) for p in NOT_CROSSING)


def curb_status(robot):
    cs = robot.surface
    if not cs.has("curb.status"):
        return ""
    try:
        return cs.text("curb.status")
    except (ControlError, UnrealRemoteError):
        return ""


def run_station(robot, station, args):
    """Drive the station's course; a line saying how it went."""
    setting(robot, "showcase.camera", args.view)
    if station.kind == "level":
        setting(robot, "level.assist", "On")
    setting(robot, "curb.assist", "On")
    time.sleep(args.read)
    end = station.run_length()
    t0 = time.time()
    best, t_best = None, t0
    result = None
    with robot.surface.keep_alive({"drive.forward": args.speed}):
        while True:
            time.sleep(0.25)
            now = time.time()
            p = progress(robot)
            if best is None or p > best + 3.0:
                best, t_best = p, now
            if p >= end:
                result = "done in %.0f s" % (now - t0)
                break
            limit = args.crossing_stall if crossing(robot) else args.stall
            if now - t_best > limit:
                result = "stopped %.0f cm along: %s" % (p, curb_status(robot) or "no progress")
                break
            if now - t0 > args.timeout:
                result = "out of time %.0f cm along" % p
                break
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=30010, help="Remote Control's HTTP port")
    ap.add_argument("--stations", default="", help="ids in order, separated by commas (default: all, in the map's order)")
    ap.add_argument("--once", action="store_true", help="go round once, then stop (default: round and round)")
    ap.add_argument("--view", default="Auto", help="showcase.camera: Auto, Robot, or a station camera's name (Dolly ...)")
    ap.add_argument("--speed", type=float, default=1.0, help="the stick held forward, 0.25..1 (RAMMP Gen1 needs full stick up a 5 deg slope)")
    ap.add_argument("--read", type=float, default=4.0, help="seconds the caption shows before the robot moves")
    ap.add_argument("--hold", type=float, default=4.0, help="seconds at the end of each station")
    ap.add_argument("--stall", type=float, default=10.0, help="seconds without progress, no crossing under way, to give up")
    ap.add_argument("--crossing-stall", type=float, default=45.0, help="the same while a crossing is under way")
    ap.add_argument("--timeout", type=float, default=240.0, help="seconds a station may take")
    ap.add_argument("--load-timeout", type=float, default=120.0, help="seconds to wait for a station to start")
    args = ap.parse_args(argv)

    ids = [s.strip() for s in args.stations.split(",") if s.strip()] or [s.id for s in sc.STATIONS]
    unknown = [i for i in ids if i not in sc.BY_ID]
    if unknown:
        ap.error("no station %s (the stations are %s)" % (", ".join(unknown), ", ".join(s.id for s in sc.STATIONS)))
    ue = UnrealRemote(host=args.host, http_port=args.port, timeout=10.0)
    robot = find_robot(ue, time.time() + args.load_timeout)
    log("robot %s" % robot.name)
    rounds = 0
    while True:
        rounds += 1
        for sid in ids:
            station = sc.BY_ID[sid]
            log("%d. %s (%s)" % (station.order, station.title, station.id))
            robot = go_to(robot, station, args.load_timeout)
            log("  %s" % run_station(robot, station, args))
            time.sleep(args.hold)
        if args.once:
            log("round %d done" % rounds)
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[tour] stopped")
        sys.exit(130)
