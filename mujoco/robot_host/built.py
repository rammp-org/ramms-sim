"""What is built here from sources that are elsewhere, kept only for as long as it is of those: CMake goes by the files' times alone."""

import hashlib
import json
import os
import shutil
import time

KINDS = (".h", ".hpp", ".cpp", ".inl", ".py", ".txt")


def prints(roots):
    """Every source file under these folders (or, one that is a file, that one), by its real path, and what is in it."""
    out = {}
    for root in map(os.path.realpath, roots):
        for folder, folders, files in [(os.path.dirname(root), [], [os.path.basename(root)])] if os.path.isfile(root) else os.walk(root):
            folders[:] = [f for f in folders if f not in ("__pycache__", ".git", "Binaries", "Intermediate")]
            for name in files:
                if name.endswith(KINDS):
                    path = os.path.join(folder, name)
                    with open(path, "rb") as f:
                        out[path] = hashlib.sha1(f.read()).hexdigest()
    return out


def make(out, made_for, roots, configure, build):
    """configure() and build() into the folder out, as far as there is need. Afresh, where it was made for something else (made_for: which
    Python, which source folder), of another checkout's files (this one is a copy of it), or where a file is another now and no newer
    than what was built of the one before (put there with its old time): make would not see it."""
    stamp = os.path.join(out, "made_of.json")
    was, built = told(stamp)
    now = {"for": made_for, "files": prints(roots)}
    before = was.get("files", {})
    unseen = [p for p, what in now["files"].items() if before.get(p) != what and os.path.getmtime(p) <= built]
    if was.get("for") != made_for or unseen or not set(before) & set(now["files"]):
        shutil.rmtree(out, ignore_errors=True)
        configure()

    tell(stamp, now)                              # what is tried: one that fails goes on from there
    try:
        build()
    finally:
        tell(stamp, now)                          # and when that was: what was changed meanwhile, make may not have seen


def tell(stamp, what):
    """Written whole: another run that begins meanwhile reads this one or the one before, never a part (it would take that for none)."""
    new = "%s.%d" % (stamp, os.getpid())
    with open(new, "w", encoding="utf-8") as f:
        json.dump(what, f)
    patient(lambda: os.replace(new, stamp))


def told(stamp):
    """What it says, and when that was written; nothing, where there is none or it is no longer whole."""
    def read():
        with open(stamp, encoding="utf-8") as f:
            return json.load(f), os.fstat(f.fileno()).st_mtime
    try:
        return patient(read)
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return {}, 0.0


def patient(what):
    """what(), again for a while where Windows does not let it: one run reads the file as another puts the new one in its place."""
    for k in range(100):
        try:
            return what()
        except PermissionError:
            if k == 99:
                raise
            time.sleep(0.05)
