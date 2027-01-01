"""export_robot.py with an editor that is made up: what it leaves behind, when it all goes well and when it does not."""

import contextlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import export_robot  # noqa: E402


class Editor:
    """An editor with a level of the user's open, and what it is told to do."""

    def __init__(self, folder, **state):
        self.folder, self.did, self.plays, self.records, self.deaf = folder, [], True, True, 0      # deaf: to so many stops
        self.now = dict(dict(pid=7, playing=False, seconds=5.0, robots=["Robot_C_0"], level="/Game/Mine", unsaved=[], chosen="", known=["rammp_gen1"], aliases=["Gen1"]), **state)

    def __call__(self, code, timeout=0):
        if "record_robot.py" in code:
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
                if what == "stop":
                    self.robot = code.split("set_console_robot('")[1].split("'")[0]
                    self.deaf -= 1
                    if self.deaf >= 0:
                        continue
                self.now["playing"] = what == "play" and self.plays
        if "editor_request" not in code and "load_level" in code:
            self.did.append("back to " + code.split("load_level(")[1].split(")")[0].strip("'"))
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
        for key, usual in (("plays", True), ("records", True), ("deaf", 0)):
            setattr(editor, key, state.pop(key, usual))
        editor.now = {k: v for k, v in editor.now.items() if k not in ("plays", "records", "deaf")}

        def scene(folder, host, port):
            self.write(folder, "scene.xml", "new")
            self.write(folder, "wheel.obj", "new")
            return "3 bodies, 5 kg"
        with unittest.mock.patch.multiple(export_robot, ROOT=self.root, editor=editor, state=lambda *a, **k: dict(editor.now), model=model or scene), \
                unittest.mock.patch.dict(export_robot._editor, pid=None), unittest.mock.patch.object(export_robot.time, "sleep"), unittest.mock.patch.object(sys, "argv", ["export_robot.py", *words]), \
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

    def test_the_editor_is_as_it_was(self):
        self.export("rammp_gen1", chosen="rammp_gen2", level="/RammsPrivateAssets/Maps/Test")
        self.assertEqual(self.editor.robot, "rammp_gen2")
        self.assertEqual(self.editor.did[-1], "back to /RammsPrivateAssets/Maps/Test")
        self.export("rammp_gen1", level="/Temp/Untitled_1")
        self.assertEqual(self.editor.did[-1], "stop")

    def test_one_that_does_not_hear(self):
        self.export("rammp_gen1", deaf=2)
        self.assertEqual(self.editor.did, ["play", "stop", "stop", "stop", "back to /Game/Mine"])
        said = self.export("rammp_gen1", deaf=99)
        self.assertIn("STILL PLAYING", said)
        self.assertNotIn("back to /Game/Mine", self.editor.did)         # (not while it plays)

    def test_an_editor_that_is_gone_is_not_waited_for(self):
        asked = []
        for there, says, times in ((0, "the editor is gone", 1), (1, "STILL PLAYING", 20)):
            asked.clear()
            with unittest.mock.patch.multiple(export_robot, editor=lambda code, timeout=0: (False, ""), state=lambda *a, **k: asked.append(1), running=lambda pid: there), \
                    unittest.mock.patch.object(export_robot.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as said:
                export_robot.stop({"pid": 7, "chosen": "", "level": "/Game/Mine"})
            self.assertIn(says, said.getvalue())
            self.assertEqual(len(asked), times)

    def test_whether_a_process_is_there(self):
        """Asked for by its number: of a python, not an editor, only Linux says so."""
        ended = export_robot.subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        self.assertEqual(export_robot.running(ended.pid), 0)
        self.assertEqual(export_robot.running(os.getpid()), 0 if os.name == "nt" else 1)
        self.assertGreaterEqual(export_robot.running(), 0)

    def test_what_else_is_in_the_folder_stays(self):
        def deep(folder, host, port):
            self.write(folder, "scene.xml", "new")
            os.makedirs(os.path.join(folder, "meshes"))
            self.write(os.path.join(folder, "meshes"), "wheel.obj", "new")
            return ""
        os.makedirs(os.path.join(self.out, "meshes"))
        self.write(os.path.join(self.out, "meshes"), "my work", "mine")
        self.export("rammp_gen1", model=deep)
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "meshes"))), ["my work", "wheel.obj"])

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

    def opening(self, answers, running=0):
        """Exported with no editor there at first: what became of the one that was opened, and of what was asked of each."""
        editor, asked, ended = Editor(self.root), [], []

        class Process:
            pid = 9
            poll = staticmethod(lambda: 0 if ended else None)
            terminate = staticmethod(lambda: ended.append("terminated"))

            @staticmethod
            def wait(seconds):
                if not ended:
                    raise export_robot.subprocess.TimeoutExpired("editor", seconds)

        def tell(code, timeout=0):
            asked.append(code)
            done = editor(code)
            if "quit_editor" in code:
                ended.append("quit")
            return done

        def scene(folder, host, port):
            self.write(folder, "scene.xml", "new")
            return ""
        with unittest.mock.patch.multiple(export_robot, ROOT=self.root, editor=tell, model=scene, program=lambda project: "UnrealEditor", running=lambda: running,
                                          state=lambda tries=1, starting=False: dict(editor.now, pid=answers) if starting or export_robot._editor["pid"] else None), \
                unittest.mock.patch.dict(export_robot._editor, pid=None), unittest.mock.patch.object(export_robot.time, "sleep"), \
                unittest.mock.patch.object(export_robot.subprocess, "Popen", lambda *a, **k: Process), unittest.mock.patch.object(sys, "argv", ["export_robot.py", "rammp_gen1"]), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                export_robot.main()
            except SystemExit as why:
                return str(why), asked, ended
        return "", asked, ended

    def test_one_is_opened_and_closed(self):
        why, asked, ended = self.opening(answers=9)
        self.assertEqual((why, ended), ("", ["quit"]))
        self.assertEqual(self.has()["scene.xml"], "new")

    def test_another_editor_that_answers_is_left_alone(self):
        why, asked, ended = self.opening(answers=7)
        self.assertIn("another editor", why)
        self.assertEqual((asked, ended), ([], ["terminated"]))          # nothing was asked of it, and the one that was opened is gone

    def test_none_is_opened_beside_one_that_does_not_answer(self):
        why, asked, ended = self.opening(answers=9, running=1)
        self.assertIn("does not answer", why)
        self.assertEqual((asked, ended), ([], []))

    def test_what_is_asked_is_for_one_editor_only(self):
        """The code that is sent does nothing in another process: here, in this one."""
        ran = []
        with unittest.mock.patch.object(export_robot.subprocess, "run", lambda words, **k: ran.append(words[-1]) or unittest.mock.Mock(returncode=0, stdout="")):
            for pid, does in ((os.getpid(), True), (os.getpid() + 1, False), (None, True)):
                with unittest.mock.patch.dict(export_robot._editor, pid=pid):
                    export_robot.editor("done.append(1)")
                done = []
                try:
                    exec(ran[-1], {"done": done})
                except RuntimeError:
                    pass
                self.assertEqual(bool(done), does, pid)

    def test_what_of_a_robot_is_its_own(self):
        """record_robot.py: what is as the component's C++ class has it is left to that; of a struct, field by field."""
        with open(os.path.join(os.path.dirname(export_robot.__file__), "record_robot.py"), encoding="utf-8") as f:
            code = f.read().rsplit("\nmain()", 1)[0]
        unreal = types.ModuleType("unreal")
        kinds = {k: type(k, (), {}) for k in ("EnumBase", "Name", "Text", "StructBase", "Array", "FixedArray", "Set", "Map", "DataTable", "Object")}
        for name, kind in kinds.items():
            setattr(unreal, name, kind)

        class Struct(kinds["StructBase"]):
            def __init__(self, text):
                self.export_text = lambda: text

        class Component:
            gain, speed, tuning, same, cleared, empty = 1.0, 2.0, None, None, None, None

            def __init__(self, **values):
                self.values = values

            get_name = lambda self: "Curb"
            get_class = lambda self: self
            get_component_tick_interval = lambda self: 0.0

            def get_editor_property(self, name):
                return self.values[name]
        unreal.SceneComponent, unreal.ActorComponent = type("SceneComponent", (), {}), Component
        unreal.get_default_object = lambda kind: Component(gain=1.0, speed=2.0, tuning=Struct('(A=1.0,B=(X=1,Y=2),C="a,(b",D=(3,4))'), same=Struct("(A=1)"), cleared="a", empty=None)
        pawn = types.SimpleNamespace(get_name=lambda: "R", get_class=lambda: types.SimpleNamespace(get_path_name=lambda: "/R"), get_components_by_class=lambda kind: [
            Component(gain=1.0, speed=3.0, tuning=Struct('(A=1.0,B=(X=1,Y=5),C="a,(b",D=(3,4))'), same=Struct("(A=1)"), cleared=None, empty=None)])
        with unittest.mock.patch.dict(sys.modules, unreal=unreal):
            of = {}
            exec(code, of)
            made, = of["record"](pawn, {})["components"]
            self.assertEqual(of["fields"]('(A=1.0,B=(X=1,Y=2),C="a,(b",D=(3,4))'), [("A", "1.0"), ("B", "(X=1,Y=2)"), ("C", '"a,(b"'), ("D", "(3,4)")])
            # A quote is ended by one that is not escaped, a backslash before it or not.
            self.assertEqual(of["fields"](r'(A="C:\\",B="say \"(\"",C=3)'), [("A", r'"C:\\"'), ("B", r'"say \"(\""'), ("C", "3")])
            for value, default, left in (("(X=0,Y=40)", "(X=0,Y=0)", "(X=0,Y=40)"),                                            # a vector is read whole or not at all
                                         ("(A=1,Seat=(Up=2,At=(X=0,Y=4),Of=(1,2)))", "(A=1,Seat=(Up=1,At=(X=0,Y=0),Of=(1,2)))", "(Seat=(Up=2,At=(X=0,Y=4)))"),
                                         ("(Feet=((A=1,B=2),(A=1,B=3)))", "(Feet=((A=1,B=2)))", "(Feet=((A=1,B=2),(A=1,B=3)))"),       # a list
                                         ('(By=(("a", (B=1)),("b", (B=2))))', '(By=(("a", (B=1))))', '(By=(("a", (B=1)),("b", (B=2))))')):  # a map
                self.assertEqual(of["own_text"](value, default), left)
        self.assertEqual(made["own"], {"speed": 3.0, "tuning": {"struct": "Struct", "text": "(B=(X=1,Y=5))"}, "cleared": None})
        self.assertEqual(set(made["props"]), {"gain", "speed", "tuning", "same", "cleared", "empty"})

    def test_the_editors_own_code_is_python(self):
        for code in (export_robot.STATE, export_robot.PLAY % ("/Game/A", "/Game/A", "b"), export_robot.STOP % "", export_robot.BACK % "/Game/A", export_robot.QUIT):
            compile(code, "editor", "exec")


if __name__ == "__main__":
    unittest.main()
