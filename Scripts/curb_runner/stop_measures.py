"""What a stop is measured by, the same way for every robot and every kind of stop (the stick let go, the emergency
stop, a simulated power loss).

A stop is a list of per-frame samples and the time it began. Each sample is a dict:

    t        simulated seconds
    xy       [x, y] of the chassis over the ground, cm (the middle between the two drive wheels)
    yaw      heading, degrees
    pitch    the rider's pitch, degrees (the seat's; the chassis' where there is none)
    torque   [left, right] drive-wheel motor torque, N*m (optional)
    tread    [left, right] drive-wheel tread speed, cm/s (optional: wheel rate times radius)
    others   the load on everything but the drive wheels, N (optional; None where it could not be read)
    brakes   True while the wheels' stop brakes are closed (optional)

measure(samples, t0, ...) gives:

    v0            speed along the heading over the 0.3 s before t0, cm/s (signed: reverse negative)
    distance      the furthest the chassis got along the way it was going, cm: the stopping distance
    rolls_back    what it came back from there by the end of the window, cm
    t_far         when it was furthest, s after t0
    t_rest        the first moment from which it stays under rest_speed to the end of the window, s after t0 (None: never)
    yaw           heading at the end less the heading at t0, degrees
    pitch_swing   the rider's largest pitch less the smallest over the window, degrees
    pitch_rate    the fastest the rider's pitch changed, degrees/s (over at least span seconds)
    at_limit      frames either drive wheel's torque was at torque_limit (0 without torques or a limit)
    peak_torque   N*m
    slip          the fastest a tread ran against the ground, cm/s (0 without tread speeds)
    lifted        frames the robot's other supports bore under 1 N (0 without the reading)
    drift         from where it stood at t_rest + settle to the end of the window, cm (None if it never rested)

Rates are taken over at least `span` seconds: unlocked, a frame's pose and its physics time are not of one instant,
and a frame-to-frame difference over a short frame is noise.

creep(samples, t_from, t_to) is how far the chassis moved and turned between two times, and its trend over the
second half (cm/s): what "a stopped robot stays put" is checked by.
"""
import math


def _along(samples, i, j, way_yaw):
    f = (math.cos(way_yaw), math.sin(way_yaw))
    return (samples[i]["xy"][0] - samples[j]["xy"][0]) * f[0] + (samples[i]["xy"][1] - samples[j]["xy"][1]) * f[1]


def _back(samples, i, span):
    j = i - 1
    while j > 0 and samples[i]["t"] - samples[j]["t"] < span:
        j -= 1
    return max(j, 0)


def measure(samples, t0, window=1.9, torque_limit=None, rest_speed=1.5, span=0.06, settle=0.5):
    idx = [i for i, s in enumerate(samples) if t0 <= s["t"] <= t0 + window]
    if len(idx) < 6:
        raise ValueError("too few samples in the window (%d)" % len(idx))
    i0 = idx[0]
    j0 = _back(samples, i0, 0.3)
    yaw0 = math.radians(samples[i0]["yaw"])
    dt0 = samples[i0]["t"] - samples[j0]["t"]
    v0 = _along(samples, i0, j0, yaw0) / dt0 if dt0 > 0 else 0.0
    way = 1.0 if v0 >= 0 else -1.0
    progress = [way * _along(samples, i, i0, yaw0) for i in idx]
    far = max(progress)
    i_far = idx[progress.index(far)]
    at_limit = lifted = 0
    peak = slip = rate = 0.0
    for i in idx:
        s = samples[i]
        j = _back(samples, i, span)
        dt = s["t"] - samples[j]["t"]
        torque = s.get("torque")
        if torque:
            peak = max(peak, max(abs(x) for x in torque))
            if torque_limit and any(abs(x) >= torque_limit for x in torque):
                at_limit += 1
        tread = s.get("tread")
        if tread and dt > 0:
            mid = range(j + 1, i + 1)
            mean = sum(0.5 * (samples[k]["tread"][0] + samples[k]["tread"][1]) for k in mid if samples[k].get("tread")) / max(1, len(mid))
            heading = math.radians(s["yaw"])
            slip = max(slip, abs(mean - _along(samples, i, j, heading) / dt))
        others = s.get("others")
        if others is not None and others == others and others <= 1.0:
            lifted += 1
        if dt > 0:
            rate = max(rate, abs(s["pitch"] - samples[j]["pitch"]) / dt)
    t_rest = None
    for i in reversed(idx):
        j = _back(samples, i, span)
        dt = samples[i]["t"] - samples[j]["t"]
        if dt <= 0 or math.hypot(samples[i]["xy"][0] - samples[j]["xy"][0], samples[i]["xy"][1] - samples[j]["xy"][1]) / dt >= rest_speed:
            break
        t_rest = samples[i]["t"]
    drift = None
    if t_rest is not None:
        later = [i for i in idx if samples[i]["t"] >= t_rest + settle]
        if later:
            a, b = samples[later[0]]["xy"], samples[idx[-1]]["xy"]
            drift = math.hypot(b[0] - a[0], b[1] - a[1])
    pitches = [samples[i]["pitch"] for i in idx]
    yaw = ((samples[idx[-1]]["yaw"] - samples[i0]["yaw"] + 180.0) % 360.0) - 180.0
    return {"v0": v0, "distance": far, "rolls_back": far - progress[-1], "t_far": samples[i_far]["t"] - t0,
            "t_rest": (t_rest - t0) if t_rest is not None else None, "yaw": yaw, "pitch_swing": max(pitches) - min(pitches),
            "pitch_rate": rate, "at_limit": at_limit, "peak_torque": peak, "slip": slip, "lifted": lifted, "drift": drift}


def creep(samples, t_from, t_to):
    """How far the chassis moved and turned between two times, and how fast it was still moving over the second
    half (cm/s: the distance between the half's ends over its time). None without samples on both sides."""
    idx = [i for i, s in enumerate(samples) if t_from <= s["t"] <= t_to]
    if len(idx) < 3:
        return None
    a, b = samples[idx[0]], samples[idx[-1]]
    half = next(i for i in idx if samples[i]["t"] >= 0.5 * (t_from + t_to))
    h = samples[half]
    moved = math.hypot(b["xy"][0] - a["xy"][0], b["xy"][1] - a["xy"][1])
    most = max(math.hypot(samples[i]["xy"][0] - a["xy"][0], samples[i]["xy"][1] - a["xy"][1]) for i in idx)
    dt = b["t"] - h["t"]
    return {"seconds": b["t"] - a["t"], "moved": moved, "most": most, "yaw": ((b["yaw"] - a["yaw"] + 180.0) % 360.0) - 180.0,
            "trend": (math.hypot(b["xy"][0] - h["xy"][0], b["xy"][1] - h["xy"][1]) / dt) if dt > 0 else 0.0}


def from_drive_log(rows, wheel_radius_cm=None):
    """Samples from the per-frame differential-drive log the drive work's runs write (rows with t, ch [x, y, z,
    pitch, yaw, roll], dd {L, R: [rate, target, applied torque]}, f {L, R: actuator force}, gs {o: other supports},
    rider / seat [pitch, roll]): the format of Saved/DriveWork's st_*.json."""
    out = []
    for r in rows:
        dd = r.get("dd") or {}
        force = r.get("f") or {}
        torque = None
        if dd.get("L") and dd.get("R"):
            torque = [force.get(s) if force.get(s) is not None else dd[s][2] for s in ("L", "R")]
        rider = r.get("rider") or r.get("seat")
        gs = r.get("gs")
        out.append({"t": r["t"], "xy": [r["ch"][0], r["ch"][1]], "yaw": r["ch"][4], "pitch": rider[0] if rider else r["ch"][3], "torque": torque,
                    "tread": [dd["L"][0] * wheel_radius_cm, dd["R"][0] * wheel_radius_cm] if wheel_radius_cm and dd.get("L") else None,
                    "others": sum(o[1] for o in gs["o"]) if gs else None})
    return out
