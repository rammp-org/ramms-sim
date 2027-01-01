"""What the rider's stick does on the way over a curb: the same rider in the bench's simulation (simulated.py) and in Unreal (curb_runner).

A ride is a dict of what he does, each left out where he does not: pause, pause_for, back, again and steer (scenarios.py's KEYS say what they
are). Only the standard library.
"""

import math

KEYS = ("pause", "pause_for", "back", "again", "steer")
LET_GO_S = 1.0                                    # one who lets go to be taken back pulls the stick back this much later
PAUSE_S = 2.0                                     # one who pauses on the way lets go of the stick for this long, unless told otherwise
PULLS_S = 5.0                                     # and, where the robot does not go back, for this long; then it is forward again


def pauses(s, at):
    """Whether he has let go of the stick for a while, this long (s) after the robot was asked on, to go on then."""
    begins = s.get("pause") or 0.0
    return begins > 0.0 and begins <= at < begins + s.get("pause_for", PAUSE_S)


def ahead(s, at, state, sent):
    """How far forward the rider holds the stick, this long (s) after the robot was asked on. state: what it says of itself (status, and
    backing_out). sent: when it began to go back, why it did not, or not on again, and when he was told that it is over, kept here."""
    let_go = s.get("back") or 0.0
    if let_go and at >= let_go:
        if state.get("backing_out"):
            sent.setdefault("at", at)
        elif "cannot go back" in state["status"]:
            sent.setdefault("no way", state["status"])
    if pauses(s, at):
        return 0.0
    if not let_go or at < let_go:
        return 1.0
    if "release the stick" in state["status"] and at >= sent.setdefault("told", at) + LET_GO_S:
        return 0.0
    if at < let_go + LET_GO_S:
        return 0.0
    if "at" not in sent:
        return -1.0 if at < let_go + LET_GO_S + PULLS_S else 1.0
    if not s.get("again") or at < sent["at"] + s["again"] or "no way on" in sent:
        return -1.0
    if "cannot go on from here" in state["status"]:
        # Told so for a moment, he lets it take him back after all.
        if at >= sent.setdefault("stuck", at) + LET_GO_S:
            sent["no way on"] = state["status"]
            return 0.0
    return 1.0


def stick(held, side):
    """The stick held this far forward and to the side: it goes round, all the way to the side hardly forward any more."""
    return min(held, max(0.3, math.sqrt(1.0 - side * side)))
