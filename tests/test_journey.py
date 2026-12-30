import contextlib, glob, hashlib, io, json, os, shutil, subprocess, tempfile, unittest
from unittest import mock
from fileocd import catalog, cli
from tests.test_decide import Cat


class Short(Cat):
    def episodes(self, s): return [dict(e, minutes=1) for e in Cat.episodes(self, s)]


@unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class T(unittest.TestCase):
    def test_plan_apply_undo(self):
        with tempfile.TemporaryDirectory() as t:
            r = os.path.join(t, "Docs"); W = "The World at War (1973)/Season 01/The World at War (1973) - "
            def mk(rel, secs, title="", src="testsrc", size="640x360"):
                p = os.path.join(r, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=d={secs}:s={size}:r=5,noise=alls=40:allf=t", "-f", "lavfi", "-i", f"sine=d={secs}", "-metadata", "title=" + title, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-f", "matroska", p], check=True)
                return p
            a = mk(W + "S01E05 - Barbarossa (June–December 1941).mkv", 54); bad = mk(W + "S01E01 - A New Germany (1933–1939).mkv", 54, "The World at War - On Our Way: U.S.A. (1939 - 1942)")
            cp = os.path.join(r, "old", "stuff", "WaW copy $(touch PWNED).mkv"); os.makedirs(os.path.dirname(cp)); shutil.copy(a, cp)
            tree = lambda: {os.path.relpath(p, r): hashlib.md5(open(p, "rb").read()).hexdigest() for p in glob.glob(r + "/**", recursive=True) if os.path.isfile(p) and "_FileOCD" not in p}
            before = tree(); cfg = os.path.join(t, "c.json"); json.dump(dict(data=os.path.join(t, "d"), libraries=[dict(path=r, kind="tv")]), open(cfg, "w"))
            run = lambda *x: cli.main(["--config", cfg, *x])
            with mock.patch.object(cli, "Catalog", lambda *x, **k: Short()), contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()):
                run("plan", "--screen", "none"); self.assertEqual(tree(), before); plan = glob.glob(t + "/d/plan-*.json")[0]
                run("apply", plan); self.assertEqual(tree(), before); run("apply", plan, "--yes")
            self.assertIn("Every file accounted for: YES", o.getvalue()); now = tree()
            self.assertEqual(sorted(now.values()), sorted(before.values()))
            self.assertIn("The World at War (1973)/Season 01/The World at War - S01E05 - Barbarossa (June - December 1941) [360p - x264 - AAC 1.0].mkv", now)
            self.assertIn("_Duplicates/old/stuff/WaW copy $(touch PWNED).mkv", now); self.assertIn(os.path.relpath(bad, r), now); self.assertFalse(glob.glob("**/PWNED", recursive=True))
            with contextlib.redirect_stdout(io.StringIO()): run("undo")
            self.assertEqual(tree(), before)
            with contextlib.redirect_stdout(io.StringIO()): run("redo")
            self.assertEqual(tree(), now)

    def test_a_moved_file_is_not_read_again(self):
        with tempfile.TemporaryDirectory() as t:
            f = cli.Facts(os.path.join(t, "d")); a, b = os.path.join(t, "a"), os.path.join(t, "b"); open(a, "w").write("film")
            self.assertEqual(f.get(a, "x", lambda: 1), 1); os.rename(a, b); self.assertEqual(f.get(b, "x", lambda: 2), 1)
            c = os.path.join(t, "c"); shutil.copy2(b, c); self.assertEqual(f.get(c, "x", lambda: 4), 4)       # a twin that is still there lends nothing
            open(b, "a").write("changed"); self.assertEqual(f.get(b, "x", lambda: 3), 3); f.c.close()

    def test_folder_with_an_odd_series_name(self):               # "Mobile Suit GUNDAM 0079"
        class C(Short):
            def guesses(self, n): return [s for s in self.shows(n) if s["fit"] >= .98]
            def shows(self, n): return [s for s in Short.shows(self, n) if s["fit"] >= .98]
        with tempfile.TemporaryDirectory() as t:
            r = os.path.join(t, "Docs"); os.makedirs(r + "/WAW 0079"); one = os.path.join(t, "x.mkv")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=54:s=320x180:r=5", "-c:v", "libx264", "-preset", "ultrafast", one], check=True)
            for i, (e, n) in enumerate([(1, "A New Germany"), (5, "Barbarossa"), (7, "On Our Way U.S.A"), (26, "Remember")]): shutil.copy(one, f"{r}/WAW 0079/The World at War 0079 - S01E{e:02} - {n}.mkv")
            f = cli.Facts(os.path.join(t, "d"))
            with contextlib.redirect_stderr(io.StringIO()): v = cli.make_plan({}, dict(path=r, kind="tv"), f, C(), "none", 1)["verdicts"]
            f.c.close(); self.assertEqual({x.get("id", {}).get("show") for x in v.values()}, {"The World at War"}, v)


if __name__ == "__main__": unittest.main()
