#!/bin/bash
# PIE check of the RAMMP Gen1 MuJoCo pawn's motor boards (URammsMotorBoardsDriveMode) driven over RTPS by rammp-drive's
# drive_node, with hmi_stub as the HMI: arming the boards selects their drive mode, the chair drives forward and turns
# left in place, and drive_node stopping mid-drive leaves the boards in FAULT(WATCHDOG) holding the wheels. The wheels
# taken back by hand, driven off and given to the boards again are held where they are then, and a simulation reset
# starts the boards afresh: neither sends the chair back to where a board last held. Needs a
# running editor (Scripts/editor_remote_exec.py) and rammp-drive built: RAMMP_DRIVE_BIN is its build's apps folder (with
# drive_node/ and hmi_stub/ in it), or a folder holding both executables. Domain 46, RAMMS's. PYTHON overrides the
# interpreter. Exit status: nonzero if any check failed (PIE is still ended).
S=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$S/../.." && pwd); cd "$ROOT" || exit 1
PY=${PYTHON:-}
if [ -z "$PY" ]; then
    for c in python3 python "/c/Program Files/Epic Games/UE_5.8/Engine/Binaries/ThirdParty/Python3/Win64/python.exe"; do
        if "$c" -c "import sys" >/dev/null 2>&1; then PY=$c; break; fi
    done
fi
[ -n "$PY" ] || { echo "!! no Python found: set PYTHON"; exit 1; }
find_app(){ for p in "$RAMMP_DRIVE_BIN/$1/$1" "$RAMMP_DRIVE_BIN/$1/$1.exe" "$RAMMP_DRIVE_BIN/$1" "$RAMMP_DRIVE_BIN/$1.exe"; do
                [ -f "$p" ] && { echo "$p"; return 0; }; done; return 1; }
DRIVE_NODE=$(find_app drive_node) || { echo "!! no drive_node under RAMMP_DRIVE_BIN ($RAMMP_DRIVE_BIN)"; exit 1; }
HMI_STUB=$(find_app hmi_stub) || { echo "!! no hmi_stub under RAMMP_DRIVE_BIN ($RAMMP_DRIVE_BIN)"; exit 1; }
LOG=${TMPDIR:-/tmp}/ramms_drive_node.log
FAIL=0
op(){ if ! "$PY" Scripts/editor_remote_exec.py --code "unreal._ramms_rammp_gen1_op='$*'" >/dev/null 2>&1; then
          echo "!! could not set the op '$*'"; FAIL=1; return 1; fi
      "$PY" Scripts/editor_remote_exec.py --file "$S/rammp_gen1_op.py" 2>&1 | grep -E "\[rammp_gen1\]|Error\]" | sed 's/^\[Info\] //; s/^\[Error\] //'
      local st=${PIPESTATUS[0]}; if [ "$st" -ne 0 ]; then echo "!! $* failed"; FAIL=1; fi; return "$st"; }
DN=""
cleanup(){ [ -n "$DN" ] && kill "$DN" 2>/dev/null; op end; op rtps off; sleep 3; }
trap cleanup EXIT

op rtps on || exit 1
op begin || exit 1
sleep 25
op state
op expect_mode differential
"$DRIVE_NODE" --input hmi --status 1 >"$LOG" 2>&1 &
DN=$!
disown "$DN"   # killed on purpose below: no job notice
sleep 3

echo "--- forward: the HMI enables the drive, stick 0.6 forward 4 s, then centred"
op mark
"$HMI_STUB" --enable --stick 0,0 --for 1 --stick 0,0.6 --for 4 --stick 0,0 --for 3 >/dev/null 2>&1
op boards
op expect_mode motor_boards
op expect_moved x 60 300
op expect_yaw -8 8

echo "--- turn left in place: stick 0.6 left 3 s, then centred"
op mark
"$HMI_STUB" --enable --stick -0.6,0 --for 3 --stick 0,0 --for 3 >/dev/null 2>&1
op expect_yaw -170 -30
op expect_axle_moved 0 20

echo "--- the MIB gone mid-drive: drive_node stopped while the stick is forward"
"$HMI_STUB" --enable --stick 0,0.6 --for 6 >/dev/null 2>&1 &
STUB=$!
sleep 3
kill -9 "$DN" 2>/dev/null; DN=""
sleep 3
op boards
op mark
sleep 2
op expect_moved x -5 5
wait "$STUB"

echo "--- the wheels taken back by hand and driven off, then given to the boards again: held where they are now"
op mode differential
op hold_stick -0.5
sleep 3
op release_stick
sleep 2
op boards
op mark
op mode motor_boards
sleep 3
op expect_moved x -5 5
op boards

echo "--- the simulation reset: the boards start again, and the chair stands where it starts"
op trigger sim.reset
sleep 1
op mark
sleep 3
# (Its wheels run free with the boards disarmed, so it rolls a few centimetres as it settles.)
op expect_moved x -10 10
op boards

echo "--- drive_node's last lines"
tail -n 8 "$LOG"
trap - EXIT
cleanup
[ "$FAIL" -eq 0 ] && echo "PASS" || echo "FAIL"
exit "$FAIL"
