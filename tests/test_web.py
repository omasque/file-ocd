import json, os, tempfile, threading, time, unittest, urllib.error, urllib.request
from unittest import mock
from fileocd import cli, web
from fileocd.history import fingerprint


class T(unittest.TestCase):
    def test_locked_and_works(self):
        with tempfile.TemporaryDirectory() as t:
            r = os.path.join(t, "lib"); os.mkdir(r); a = os.path.join(r, "a.mkv")
            with open(a, "w") as f: f.write("A")
            d = os.path.join(t, "d"); os.mkdir(d); mv = dict(src=a, dst=os.path.join(r, "S", "b.mkv"), why="w", kind="rename", print=fingerprint(a))
            with open(d + "/plan-x.json", "w") as f: json.dump(dict(root=r, made=1, moves=[mv], left={}, verdicts={}), f)
            s = web.serve(dict(data=d, libraries=[dict(path=r, kind="tv")]), "127.0.0.1", 0); threading.Thread(target=s.serve_forever, daemon=True).start(); base = f"http://127.0.0.1:{s.server_port}"
            def q(u, b=None, k=web.key_for(d)):
                try: return json.load(urllib.request.urlopen(urllib.request.Request(base + u, None if b is None else json.dumps(b).encode(), {"X-FileOCD-Key": k})))
                except urllib.error.HTTPError as e: c = e.code; self.said = e.read(); e.close(); return c
            for u, b in (("/plans", None), ("/plan/plan-x.json", None), ("/history", None), ("/apply", {"plan": "plan-x.json", "pick": [0]}), ("/undo", {"to": 0})): self.assertEqual(q(u, b, "wrong"), 403)
            self.assertTrue(os.path.exists(a)); self.assertEqual(q("/plan/../web.key"), 404); self.assertEqual(q("/apply", {"plan": "plan-x.json", "pick": [7]}), 400)
            z = q("/apply", {"plan": "plan-x.json", "pick": [0]}); self.assertIsInstance(z, dict, self.said); self.assertEqual(z["done"], 1); self.assertTrue(os.path.exists(mv["dst"])); self.assertTrue(q("/plan/plan-x.json")["moves"][0]["done"])
            self.assertEqual(q("/undo", {"to": 0})[0]["moves"], 1); self.assertTrue(os.path.exists(a)); self.assertEqual(q("/redo", {})["done"], 1); s.shutdown(); s.server_close()


    def test_new_user_from_nothing(self):
        """First start, add a folder, look, stop: the way somebody who has just downloaded it goes."""
        with tempfile.TemporaryDirectory() as t:
            conf = os.path.join(t, "home", "config.json")
            with mock.patch.object(cli, "HOME", os.path.join(t, "home")): cli.first_config(conf)
            r = os.path.join(t, "Films"); os.mkdir(r); os.mkdir(os.path.join(r, "sub"))
            with open(os.path.join(r, "x.mkv"), "w") as f: f.write("not a film")
            s = web.serve(cli.config(conf), "127.0.0.1", 0, conf); threading.Thread(target=s.serve_forever, daemon=True).start(); k = web.key_for(os.path.join(t, "home"))
            def q(u, b=None, key=k):
                try: return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{s.server_port}{u}", None if b is None else json.dumps(b).encode(), {"X-FileOCD-Key": key})))
                except urllib.error.HTTPError as e: c = e.code; e.close(); return c
            self.assertEqual(q("/setup")["libraries"], []); self.assertEqual(q("/folders/add", dict(path=r, kind="movie"), "wrong"), 403)
            for bad in ("/", "/etc", os.path.expanduser("~"), r + "/none", "Films"): self.assertEqual(q("/folders/add", dict(path=bad, kind="movie")), 400, bad)
            self.assertEqual(q("/folders/add", dict(path=r, kind="movie")), {"ok": True}); self.assertEqual(q("/folders/add", dict(path=r + "/sub", kind="tv")), 400)
            self.assertEqual(q("/look", dict(path="/etc", how="quick")), 400); self.assertTrue(q("/look", dict(path=r, how="quick"))["running"])
            for _ in range(200):
                l = q("/setup")["look"]
                if not l["running"]: break
                time.sleep(.1)
            self.assertIsNone(l["error"]); self.assertEqual(q("/plan/" + l["plan"])["moves"], []); self.assertEqual(os.listdir(r).count("x.mkv"), 1)
            self.assertEqual(q("/folders/remove", dict(path=r)), {"ok": True}); self.assertEqual(q("/setup")["libraries"], []); s.shutdown(); s.server_close()


if __name__ == "__main__": unittest.main()
