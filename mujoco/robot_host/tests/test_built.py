"""built.py: when what was built is still of the sources that are there."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import built  # noqa: E402


class Built(unittest.TestCase):
    def setUp(self):
        there = tempfile.TemporaryDirectory()
        self.addCleanup(there.cleanup)
        self.there, self.out = there.name, os.path.join(there.name, "out")
        self.source("one", "a.cpp", "1")

    def source(self, folder, name, text, age=None):
        path = os.path.join(self.there, folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        if age is not None:
            os.utime(path, (os.path.getmtime(path) - age,) * 2)

    def make(self, folder="one", made_for="this", fails=False):
        done = []

        def configure():
            done.append("configured")
            os.makedirs(self.out)

        def build():
            if fails:
                raise SystemExit("no")
            done.append("built")
        try:
            built.make(self.out, made_for, [os.path.join(self.there, folder)], configure, build)
        except SystemExit:
            done.append("failed")
        return done

    def test_afresh_only_where_it_must(self):
        afresh, on = ["configured", "built"], ["built"]
        self.assertEqual(self.make(), afresh)
        self.assertEqual(self.make(), on)
        self.source("one", "a.cpp", "2", age=-5)                        # changed as one changes a file: make sees that
        self.assertEqual(self.make(), on)
        self.source("one", "a.cpp", "3", age=1000)                      # put there with its old time: it does not
        self.assertEqual(self.make(), afresh)
        self.assertEqual(self.make(made_for="another Python"), afresh)
        self.source("two", "a.cpp", "3", age=1000)
        self.assertEqual(self.make("two", "another Python"), afresh)     # the same, in a checkout of its own
        self.source("two", "notes.md", "x", age=1000)
        self.assertEqual(self.make("two", "another Python"), on)

    def test_one_that_was_broken_off(self):
        self.assertEqual(self.make(fails=True), ["configured", "failed"])
        self.assertEqual(self.make(), ["built"])
        self.source("one", "a.cpp", "2", age=-5)
        self.assertEqual(self.make(fails=True), ["failed"])
        self.source("one", "a.cpp", "1", age=1000)                      # as it was before, with its old time: some of it may be of the other
        self.assertEqual(self.make(), ["configured", "built"])

    def test_a_change_during_a_build_that_fails(self):
        """What make has read before the change, and written after it, it takes for new."""
        self.make()

        def build():
            self.source("one", "a.cpp", "2")
            now = os.path.getmtime(os.path.join(self.out, "made_of.json"))
            os.utime(os.path.join(self.there, "one", "a.cpp"), (now + 0.001,) * 2)
            time.sleep(0.05)
            raise SystemExit("elsewhere")
        with self.assertRaises(SystemExit):
            built.make(self.out, "this", [os.path.join(self.there, "one")], lambda: None, build)
        self.assertEqual(self.make(), ["configured", "built"])

    def test_one_file_of_a_folder(self):
        self.source("one", "CMakeLists.txt", "x")
        one = os.path.join(self.there, "one", "CMakeLists.txt")
        self.assertEqual(list(built.prints([one])), [os.path.realpath(one)])

    def test_others_that_read_it_meanwhile(self):
        """What a run finds there is whole, however many write it."""
        os.makedirs(self.out)
        stamp = os.path.join(self.out, "made_of.json")
        what = {"files": {str(k): "x" * 40 for k in range(3000)}}
        built.tell(stamp, what)
        writer = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import built\nwhat = {'files': {str(k): 'x' * 40 for k in range(3000)}}\n"
                                                         "for _ in range(60): built.tell(%r, what)" % (os.path.dirname(built.__file__), stamp)])
        while writer.poll() is None:
            with open(stamp, encoding="utf-8") as f:
                self.assertEqual(json.load(f), what)
        self.assertEqual(writer.returncode, 0)
        self.assertEqual(os.listdir(self.out), ["made_of.json"])


if __name__ == "__main__":
    unittest.main()
