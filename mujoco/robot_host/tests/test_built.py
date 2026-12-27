"""built.py: when what was built is still of the sources that are there."""

import os
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
