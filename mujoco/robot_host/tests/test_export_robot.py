"""export_robot.py with an editor that is made up: what it leaves behind, when it all goes well and when it does not."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import export_robot  # noqa: E402


class Editor:
    """An editor with a level of the user's open, and what it is told to do."""

    def __init__(self, folder, **state):
        self.folder, self.did, self.plays, self.records = folder, [], True, True
        self.now = dict(dict(playing=False, seconds=5.0, robots=["Robot_C_0"], level="/Game/Mine", unsaved=[], chosen="", known=["rammp_gen1"], aliases=["Gen1"]), **state)

    def __call__(self, code=None, file=None, timeout=0):
        if file:
            if not self.records:
                return False, "no"
            made = os.path.join(self.to, "Robot_C_0")
            os.makedirs(made)
            with open(os.path.join(made, "robot.json"), "w") as f:
                f.write("new")
            return True, "[record_robot] %s: 3 components, 1 tables\n" % os.path.join(made, "robot.json")
        if "_ramms_record_to" in code:
            self.to = code.split("= ", 1)[1].strip("'").replace("\\\\", "\\")
        for what, sign in (("play", "editor_request_begin_play"), ("stop", "editor_request_end_play"), ("quit", "quit_editor")):
            if sign in code:
                self.did.append(what)
                self.now["playing"] = what == "play" and self.plays
        if "editor_request" not in code and "load_level" in code:
            self.did.append("back to " + code.split("load_level(")[1].strip("')"))
        return "begin_play" not in code or self.plays, "it said why"


class Export(unittest.TestCase):
    def setUp(self):
        there = tempfile.TemporaryDirectory()
        self.addCleanup(there.cleanup)
        self.root = there.name
        self.out = os.path.join(self.root, "Saved", "RobotHost", "rammp_gen1")
        os.makedirs(self.out)
        for name in ("robot.json", "scene.xml", "notes.txt"):
            self.write(self.out, name, "old")

    def write(self, folder, name, text):
        with open(os.path.join(folder, name), "w") as f:
            f.write(text)

    def has(self):
        out = {}
        for name in os.listdir(self.out):
            with open(os.path.join(self.out, name)) as f:
                out[name] = f.read()
        return out

    def export(self, *words, model=None, **state):
        self.editor = editor = Editor(self.root, **state)
        for key in ("plays", "records"):
            setattr(editor, key, state.pop(key, True))

        def scene(folder, host, port):
            self.write(folder, "scene.xml", "new")
            self.write(folder, "wheel.obj", "new")
            return "3 bodies, 5 kg"
        with unittest.mock.patch.multiple(export_robot, ROOT=self.root, editor=editor, state=lambda *a, **k: dict(editor.now), model=model or scene), \
                unittest.mock.patch.object(export_robot.time, "sleep"), unittest.mock.patch.object(sys, "argv", ["export_robot.py", *words]), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            export_robot.main()
        return said.getvalue()

    def left(self):
        return sorted(os.listdir(os.path.dirname(self.out)))

    def test_all_goes_well(self):
        said = self.export("rammp_gen1")
        self.assertEqual(self.has(), {"robot.json": "new", "scene.xml": "new", "wheel.obj": "new", "notes.txt": "old"})
        self.assertEqual(self.editor.did, ["play", "stop", "back to /Game/Mine"])
        self.assertEqual(self.left(), ["rammp_gen1"])
        self.assertIn("rammp_gen1", said.splitlines()[-1])

    def test_a_folder_of_ones_own(self):
        own = os.path.join(self.root, "a robot")
        said = self.export("gen1", "--out", own)
        self.assertEqual(sorted(os.listdir(own)), ["robot.json", "scene.xml", "wheel.obj"])
        self.assertIn('a robot"', said.splitlines()[-1])
        self.assertEqual(self.has()["robot.json"], "old")

    def test_a_model_that_does_not_come_leaves_the_old_robot(self):
        def none(folder, host, port):
            raise SystemExit("no bridge")
        with self.assertRaisesRegex(SystemExit, "no bridge"):
            self.export("rammp_gen1", model=none)
        self.assertEqual(set(self.has().values()), {"old"})
        self.assertEqual(self.editor.did, ["play", "stop", "back to /Game/Mine"])
        self.assertEqual(self.left(), ["rammp_gen1"])

    def test_a_level_that_does_not_play_gives_the_user_his_own_back(self):
        with self.assertRaisesRegex(SystemExit, "could not be played"):
            self.export("rammp_gen1", plays=False)
        self.assertEqual(self.editor.did[-1], "back to /Game/Mine")
        self.assertEqual(self.left(), ["rammp_gen1"])

    def test_what_is_refused_touches_nothing(self):
        for words, state, why in ((["ramp_gen1"], {}, "no robot called ramp_gen1"), (["rammp_gen1"], {"unsaved": ["Mine"]}, "not saved"), ([], {}, "nothing is playing"),
                                  (["rammp_gen1"], {"playing": True}, "is playing in the editor")):
            with self.assertRaisesRegex(SystemExit, why):
                self.export(*words, **state)
            self.assertEqual(self.editor.did, [])
        self.assertEqual(set(self.has().values()), {"old"})

    def test_the_one_that_plays(self):
        self.export(playing=True)
        self.assertEqual(self.editor.did, [])
        self.assertEqual(self.left(), ["Robot_C_0", "rammp_gen1"])

    def test_the_editors_own_code_is_python(self):
        for code in (export_robot.STATE, export_robot.PLAY % ("/Game/A", "/Game/A", "b"), export_robot.STOP % "", export_robot.BACK % "/Game/A", export_robot.QUIT):
            compile(code, "editor", "exec")


if __name__ == "__main__":
    unittest.main()
