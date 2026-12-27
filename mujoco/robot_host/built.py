"""What is built here from sources that are elsewhere, kept only for as long as it is of those: CMake goes by the files' times alone."""

import hashlib
import json
import os
import shutil

KINDS = (".h", ".cpp", ".inl", ".py", ".txt")


def prints(roots):
    """Every source file under these folders, by its real path, and what is in it."""
    out = {}
    for root in roots:
        for folder, folders, files in os.walk(os.path.realpath(root)):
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
    try:
        with open(stamp, encoding="utf-8") as f:
            was = json.load(f)
        built = os.path.getmtime(stamp)
    except (OSError, ValueError):
        was, built = {}, 0.0
    now = {"for": made_for, "files": prints(roots)}
    before = was.get("files", {})
    unseen = [p for p, what in now["files"].items() if before.get(p) != what and os.path.getmtime(p) <= built]
    if was.get("for") != made_for or unseen or not set(before) & set(now["files"]):
        shutil.rmtree(out, ignore_errors=True)
        configure()

    def tell():
        with open(stamp, "w", encoding="utf-8") as f:
            json.dump(now, f)
    tell()                                        # what is tried: one that fails goes on from there
    build()
    tell()                                        # and when it was done: what was changed meanwhile, make may not have seen
