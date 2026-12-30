import os, tempfile, unittest
from unittest import mock
from fileocd import history
from fileocd.history import History


def tree(root):
    return {os.path.relpath(os.path.join(d, f), root): open(os.path.join(d, f), "rb").read()
            for d, _, fs in os.walk(root) for f in fs if history.HOME not in d}


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.r = os.path.join(self.t.name, "lib"); os.mkdir(self.r)
        self.h = History(os.path.join(self.t.name, "db", "h.db"), [self.r])

    def tearDown(self): self.h.c.close(); self.t.cleanup()
    def p(self, *a): return os.path.join(self.r, *a)

    def put(self, name, data):
        os.makedirs(os.path.dirname(self.p(name)), exist_ok=True); open(self.p(name), "w").write(data); return self.p(name)

    def mv(self, a, b): return {"src": self.p(a), "dst": self.p(b)}

    def test_never_overwrites(self):
        self.put("a.mkv", "A"); self.put("b.mkv", "B")
        _, done, ref = self.h.apply([self.mv("a.mkv", "b.mkv")], "x")
        self.assertEqual((len(done), len(ref)), (0, 1)); self.assertEqual(tree(self.r), {"a.mkv": b"A", "b.mkv": b"B"})

    def test_never_overwrites_when_kernel_cannot_check(self):
        self.put("a.mkv", "A"); self.put("b.mkv", "B")
        with mock.patch.object(history, "_libc", object()):
            _, done, ref = self.h.apply([self.mv("a.mkv", "b.mkv"), self.mv("a.mkv", "c.mkv")], "x")
        self.assertEqual((len(done), len(ref)), (1, 1)); self.assertEqual(tree(self.r), {"c.mkv": b"A", "b.mkv": b"B"})

    def test_many_steps_back_and_forward(self):
        self.put("one/deep/a.mkv", "A"); self.put("b.mkv", "B"); states = [tree(self.r)]
        for mvs in ([self.mv("one/deep/a.mkv", "Show/Season 1/a.mkv")], [self.mv("b.mkv", "Show/Season 1/b.mkv")],
                    [self.mv("Show/Season 1/a.mkv", "Other/a.mkv"), self.mv("Show/Season 1/b.mkv", "Other/b.mkv")]):
            self.h.apply(mvs, "s"); states.append(tree(self.r))
        self.assertFalse(os.path.exists(self.p("one")))
        self.h.undo(); self.assertEqual(tree(self.r), states[2])
        self.h.undo(steps=2); self.assertEqual(tree(self.r), states[0]); self.assertTrue(os.path.isdir(self.p("one/deep")))
        self.assertFalse(os.path.exists(self.p("Show")))
        for i in (1, 2, 3): self.assertFalse(self.h.redo()[2]); self.assertEqual(tree(self.r), states[i])
        self.assertIsNone(self.h.redo())
        self.h.undo(to=0); self.assertEqual(tree(self.r), states[0])

    def test_redo_repeats_the_last_thing_undone_not_an_older_one(self):        # 30 Dec: the film rehearsal redid the World at War trial instead
        self.put("a.mkv", "A"); self.put("b.mkv", "B")
        self.h.apply([self.mv("a.mkv", "a2.mkv")], "old"); self.h.undo(); self.h.apply([self.mv("b.mkv", "b2.mkv")], "new"); self.assertIsNone(self.h.redo())
        self.h.undo(); self.assertEqual(set(tree(self.r)), {"a.mkv", "b.mkv"}); self.h.redo(); self.assertEqual(set(tree(self.r)), {"a.mkv", "b2.mkv"}); self.assertIsNone(self.h.redo())

    def test_spares_are_hidden_from_media_servers(self):
        self.put("a.mkv", "A"); self.h.apply([self.mv("a.mkv", "_Duplicates/a.mkv")], "x"); self.assertTrue(os.path.exists(self.p("_Duplicates", ".ignore"))); self.assertFalse(os.path.exists(self.p(".ignore")))
        self.h.undo(); self.assertTrue(os.path.exists(self.p("a.mkv")))

    def test_undo_refuses_when_file_changed_or_name_taken(self):
        self.put("a.mkv", "A"); self.h.apply([self.mv("a.mkv", "z.mkv")], "x"); self.put("a.mkv", "NEW")
        _, n, prob = self.h.undo()[0]; self.assertEqual(n, 0); self.assertTrue(prob)
        self.assertEqual(tree(self.r), {"a.mkv": b"NEW", "z.mkv": b"A"})

    def test_refuses_outside_links_and_changed(self):
        out = os.path.join(self.t.name, "out.mkv"); open(out, "w").write("o"); os.symlink(out, self.p("l.mkv")); a = self.put("a.mkv", "A")
        os.symlink(self.t.name, self.p("escape"))
        bad = [{"src": out, "dst": self.p("x")}, {"src": a, "dst": out + "2"}, {"src": self.p("l.mkv"), "dst": self.p("y")},
               {"src": a, "dst": self.p("escape", "a.mkv")}, {"src": a, "dst": self.p("q" * 256)}, {"src": a, "dst": self.p("n"), "print": "old"}]
        _, done, ref = self.h.apply(bad, "x"); self.assertEqual((len(done), len(ref)), (0, 6)); self.assertEqual(open(a).read(), "A")

    def test_crash_mid_move_is_recovered(self):
        a = self.put("a.mkv", "A"); real = self.h._state
        with mock.patch.object(self.h, "_state", side_effect=lambda i, s: (_ for _ in ()).throw(KeyboardInterrupt) if s == "done" else real(i, s)):
            with self.assertRaises(KeyboardInterrupt): self.h.apply([self.mv("a.mkv", "b.mkv")], "x")
        self.assertEqual(tree(self.r), {"b.mkv": b"A"})
        h2 = History(os.path.join(self.t.name, "db", "h.db"), [self.r]); h2.undo(); self.assertEqual(tree(self.r), {"a.mkv": b"A"}); h2.c.close()

    def test_other_capitals_is_the_same_name(self):
        self.put("d/A.mkv", "A"); self.put("b.mkv", "B")
        _, done, ref = self.h.apply([self.mv("b.mkv", "d/a.mkv")], "x"); self.assertEqual((len(done), len(ref)), (0, 1))
        _, done, ref = self.h.apply([self.mv("d/A.mkv", "d/a.mkv")], "x"); self.assertEqual((len(done), ref), (1, [])); self.h.undo(); self.assertIn("d/A.mkv", tree(self.r))

    def test_no_delete_calls_in_code(self):
        import glob
        for f in glob.glob(os.path.join(os.path.dirname(history.__file__), "*.py")):
            s = open(f).read()
            for bad in ("os.remove(", "os.unlink(", "rmtree(", "os.replace(", "shell=True", ".unlink("): self.assertNotIn(bad, s, f)


if __name__ == "__main__": unittest.main()
