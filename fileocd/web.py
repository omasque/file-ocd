"""The web page: look at a plan, untick what you do not like, apply, step back. Python's own server, no packages.
Needs the key printed at start. Listens on this machine only unless told otherwise."""
import glob, hmac, http.server, json, os, re, secrets, shutil, subprocess, sys, threading
from . import __version__, cli
from .history import History

PAGE = open(os.path.join(os.path.dirname(__file__), "page.html"), encoding="utf-8").read()


def key_for(data):
    p = os.path.join(data, "web.key")
    if not os.path.exists(p):
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(24))
    return open(p).read().strip()


class Look:
    """A look round one library, as its own process, so the page stays quick and Stop always works."""
    def __init__(self, data, conf):
        self.log, self.conf, self.p, self.path, self.plans, self.data = os.path.join(data, "look.log"), conf, None, None, set(), data
        self.stopped = False

    def running(self):
        return self.p is not None and self.p.poll() is None

    def start(self, path, how):
        self.path, self.how, self.stopped = path, how, False
        self.plans = set(glob.glob(os.path.join(self.data, "plan-*.json")))
        with open(self.log, "w") as f:
            self.p = subprocess.Popen([sys.executable, "-m", "fileocd", "--config", self.conf, "plan", "--only", path, "--screen", "needed" if how == "careful" else "none"],
                                      stdout=f, stderr=f, stdin=subprocess.DEVNULL, start_new_session=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def stop(self):
        if self.running():
            self.stopped = True
            os.killpg(self.p.pid, 15)            # its own group, so the picture readers stop too
            self.p.wait(20)

    def state(self):
        if self.p is None:
            return None
        with open(self.log, errors="replace") as f:
            t = f.read()[-20000:]
        n = re.findall(r"looked at (\d+) of (\d+)", t)
        new = sorted(set(glob.glob(os.path.join(self.data, "plan-*.json"))) - self.plans)
        good = not self.running() and self.p.returncode == 0 and bool(new)
        return dict(path=self.path, how=self.how, running=self.running(), stopped=self.stopped, done=int(n[-1][0]) if n else 0, of=int(n[-1][1]) if n else 0, plan=os.path.basename(new[-1]) if good else None,
                    error=None if self.running() or good or self.stopped else (t.strip().splitlines() or ["it stopped without saying why"])[-1][:300])


def serve(cfg, host, port, conf=None):
    data = cfg["data"]
    os.makedirs(data, exist_ok=True)
    key, busy, look = key_for(data), threading.Lock(), Look(data, conf)
    roots = [l["path"] for l in cfg["libraries"]]
    plans = lambda: sorted(glob.glob(os.path.join(data, "plan-*.json")), key=os.path.getmtime, reverse=True)

    class H(http.server.BaseHTTPRequestHandler):
        server_version, sys_version = "FileOCD", ""

        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json"):
            b = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", len(b)), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                         ("X-Frame-Options", "DENY"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'")):
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(b)

        def ok(self):                      # a header, not a cookie: another website cannot send it for you
            return hmac.compare_digest(self.headers.get("X-FileOCD-Key", "").encode(), key.encode())

        def do_GET(self):
            if self.path == "/":
                return self.send(200, PAGE, "text/html")
            if not self.ok():
                return self.send(403, {"error": "wrong key"})
            if self.path == "/setup":
                return self.send(200, dict(version=__version__, missing=[t for t in ("ffmpeg", "ffprobe", "tesseract") if not shutil.which(t)], look=look.state(), fixed=conf is None,
                                           libraries=[dict(path=l["path"], kind=l["kind"], there=os.path.isdir(l["path"]), part=bool(l.get("match") and getattr(l["match"], "pattern", l["match"]))) for l in cfg["libraries"]]))
            if self.path == "/plans":
                return self.send(200, [os.path.basename(p) for p in plans()])
            if self.path.startswith("/plan/"):
                p = next((p for p in plans() if os.path.basename(p) == self.path[6:]), None)
                if not p:
                    return self.send(404, {"error": "no such plan"})
                r = json.load(open(p, encoding="utf-8"))
                v = r["verdicts"]
                return self.send(200, dict(root=r["root"], made=r["made"], moves=[dict(i=i, src=os.path.relpath(m["src"], r["root"]), dst=os.path.relpath(m["dst"], r["root"]), why=m["why"], kind=m["kind"], done=not os.path.lexists(m["src"]))
                                 for i, m in enumerate(r["moves"])], left=[dict(src=os.path.relpath(p, r["root"]), why=w, maybe=v.get(p, {}).get("candidate")) for p, w in r["left"].items()]))
            if self.path == "/history":
                h = History(os.path.join(data, "history.db"), roots)
                try:
                    return self.send(200, h.batches())
                finally:
                    h.c.close()
            self.send(404, {"error": "not found"})

        def do_POST(self):
            if not self.ok():
                return self.send(403, {"error": "wrong key"})
            q = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4 << 20)) or "{}")
            if self.path == "/look/stop":
                look.stop()
                return self.send(200, look.state() or {})
            if not busy.acquire(timeout=3):
                return self.send(409, {"error": "still busy with the last change"})
            h = None
            try:
                h = History(os.path.join(data, "history.db"), roots)
                answer = self.change(h, q)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                answer = 400, {"error": f"bad request: {e}"}
            finally:
                if h:
                    h.c.close()
                busy.release()
            self.send(*answer)                  # only once the lock is free, so a quick second click works

        def change(self, h, q):
            if self.path == "/look":
                if look.running():
                    return 409, {"error": "a look is already under way"}
                if conf is None or q["path"] not in roots or q["how"] not in ("quick", "careful"):
                    return 400, {"error": "choose one of your folders"}
                if not os.path.isdir(q["path"]):
                    return 400, {"error": "that folder is not there. Is the disk plugged in?"}
                look.start(q["path"], q["how"])
                return 200, look.state()
            if self.path in ("/folders/add", "/folders/remove"):
                return self.folders(q)
            if self.path == "/apply":
                p = next((p for p in plans() if os.path.basename(p) == q.get("plan")), None)
                if not p:
                    return 404, {"error": "no such plan"}
                r = json.load(open(p, encoding="utf-8"))
                return 200, cli.carry_out(h, data, r, [r["moves"][i] for i in sorted(set(q["pick"])) if i >= 0])
            if self.path == "/undo":
                return 200, [dict(batch=b, moves=n, problems=x) for b, n, x in h.undo(to=int(q["to"]))]
            if self.path == "/redo":
                r = h.redo()
                return 200, dict(done=len(r[1]) if r else 0, refused=[e for _, e in r[2]] if r else [])
            return 404, {"error": "not found"}

        def folders(self, q):
            if conf is None:
                return 400, {"error": "the folders are set in the settings file"}
            path, kind = os.path.normpath(str(q["path"]).strip()), q.get("kind")
            raw = json.load(open(conf, encoding="utf-8"))
            if self.path.endswith("remove"):
                raw["libraries"] = [l for l in raw["libraries"] if l["path"] != path]
            else:
                why = cli.bad_folder(path, kind) or (None if os.path.isdir(path) else "there is no folder there")
                inside = lambda a, b: os.path.commonpath([os.path.realpath(a), os.path.realpath(b)]) == os.path.realpath(b)
                if not why and any(inside(path, r) or inside(r, path) for r in roots):
                    why = "it is already on the list, or overlaps one that is"
                if why:
                    return 400, {"error": why}
                raw["libraries"].append({"path": path, "kind": kind})
            shutil.copy2(conf, conf + ".before")            # the last good list, should the power go during the next line
            with open(conf, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=1)
            cfg["libraries"] = cli.config(conf)["libraries"]
            roots[:] = [l["path"] for l in cfg["libraries"]]
            return 200, {"ok": True}

    s = http.server.ThreadingHTTPServer((host, port), H)
    s.look = look
    print(f"File OCD is running. Open this in your browser:\n\n  http://{host if host != '0.0.0.0' else 'THIS-COMPUTER'}:{s.server_port}/#{key}\n\nCtrl+C stops it.", flush=True)
    return s
