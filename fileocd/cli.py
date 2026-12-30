"""web (start here) | plan (only looks) | apply | undo | redo | history"""
import argparse, collections, concurrent.futures, hashlib, json, os, re, sqlite3, subprocess, sys, time
from . import __version__, decide, library, media, names, pictures, plan as planner
from .catalog import Catalog, Offline
from .history import History, fingerprint


HOME = os.path.join(os.path.expanduser("~"), ".fileocd")


def default_config():
    return os.environ.get("FILEOCD_CONFIG") or next((p for p in (os.path.join(HOME, "config.json"), "/etc/fileocd.json") if os.path.exists(p)), os.path.join(HOME, "config.json"))


def first_config(path):
    """The first start: an empty list of folders, filled in on the web page."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:
        json.dump({"data": HOME, "separator": " - ", "libraries": []}, f, indent=1)


def config(path):
    """JSON: {"data": "/var/lib/fileocd", "separator": " - ", "keys": "/etc/fileocd.keys", "libraries": [{"path": "...", "kind": "tv"|"movie"}]}"""
    c = json.load(open(path, encoding="utf-8"))
    for l in c["libraries"]:
        if why := bad_folder(l["path"], l["kind"]):
            raise SystemExit(f"bad library in {path}: {l['path']}: {why}")
        l["match"] = re.compile(l.get("match", ""))      # only top folders that fit; the rest is not looked at
    if c.get("keys"):                                # {"tmdb": "read access token"}, readable by its owner only
        if os.stat(c["keys"]).st_mode & 0o077:
            raise SystemExit(f"{c['keys']} can be read by others: chmod 600 it")
        c.update(json.load(open(c["keys"])))
    return c


def bad_folder(path, kind):
    """Why this folder may not be a library, or None."""
    if kind not in ("tv", "movie"):
        return "say whether it holds TV or films"
    if not os.path.isabs(path):
        return "give the whole path, from the first slash"
    real = os.path.realpath(path)
    if real.startswith("/private/") and not re.match(r"/private/(tmp|var/folders)/", real):          # a Mac keeps /etc and /var in here
        real = real[8:]
    if real in ("/", "/private", os.path.realpath(os.path.expanduser("~"))) or re.match(r"/(bin|boot|dev|etc|lib\w*|proc|root|run(?!/media)|sbin|sys|usr|var|System|Library|Applications)(/|$)", real):
        return "that is a system or home folder. Choose the folder that holds the films or shows"


class Facts:
    """What we learned about each file, remembered by path, size and date so an interrupted scan carries on."""
    def __init__(self, data):
        os.makedirs(data, exist_ok=True)
        self.c = sqlite3.connect(os.path.join(data, "facts.db"), isolation_level=None, check_same_thread=False, timeout=60)
        self.c.executescript("PRAGMA journal_mode=WAL; CREATE TABLE IF NOT EXISTS fact(path TEXT, what TEXT, size INT, mtime REAL, body TEXT, PRIMARY KEY(path, what)); CREATE INDEX IF NOT EXISTS same ON fact(size, mtime)")

    def get(self, path, what, make):
        st = os.stat(path)
        rows = self.c.execute("SELECT path, body FROM fact WHERE what=? AND size=? AND mtime=?", (what, st.st_size, st.st_mtime)).fetchall()
        old = next((r for r in rows if r[0] == path), None) or next((r for r in rows if not os.path.exists(r[0])), None)
        if old:                                                  # else the same size to the byte and the same moment, and gone from where it was: it moved
            if old[0] != path:
                self.c.execute("INSERT OR REPLACE INTO fact VALUES(?,?,?,?,?)", (path, what, st.st_size, st.st_mtime, old[1]))
                self.c.execute("DELETE FROM fact WHERE path=? AND what=?", (old[0], what))
            return json.loads(old[1])
        v = make()
        self.c.execute("INSERT OR REPLACE INTO fact VALUES(?,?,?,?,?)", (path, what, st.st_size, st.st_mtime, json.dumps(v)))
        return v

    def known(self, path, what):
        """What get() would answer without doing the work, or None."""
        def not_yet():
            raise LookupError
        try:
            return self.get(path, what, not_yet)
        except LookupError:
            return None

    def moved(self, a, b):
        self.c.execute("DELETE FROM fact WHERE path=?", (b,))
        self.c.execute("UPDATE fact SET path=? WHERE path=?", (b, a))


def gather(facts, files, work, jobs):
    with concurrent.futures.ThreadPoolExecutor(jobs) as x:
        for n, r in enumerate(x.map(work, files), 1):
            if n % 25 == 0:
                print(f"  looked at {n} of {len(files)}", file=sys.stderr, flush=True)
            yield r


def by_pictures(cat, facts, cands, items, keep=8):
    """items: [(path, parse)] of one folder. The series whose stills are found in the files that claim those numbers, or None."""
    items = [(p, q) for p, q in items if q["eps"] or q["part"]]
    if pictures.np is None or not cat.tmdb or len(items) < 4:
        return None
    items = items[::max(1, len(items) // keep)][:keep]
    asks, won = [], []
    for s in cands:
        if not s.get("tmdb"):
            continue
        eps = [e for e in cat.episodes(dict(s, src="tmdb")) if e.get("still")]
        reg, line, claim = {(e["season"], e["ep"]): e for e in eps}, decide.in_order(eps), []
        for _, q in items:
            claim.append(reg.get((q["season"], q["eps"][0])) if q["eps"] and q["season"] is not None else next((e for i, e in enumerate(line, 1) if i == (q["part"] or q["eps"][0]) and len(line) >= i), None))
        if sum(c is not None for c in claim) < 4:
            continue
        others = [e for e in line if e not in claim][:8]               # stills that should NOT turn up, to keep it honest
        want = [c for c in claim if c] + others
        asks.append((s, claim, want, "look " + hashlib.sha256("".join(e["still"] for e in want).encode()).hexdigest()[:16], []))
    stills = {}
    for p, _ in items:                              # every series that could be it is looked for in one go through the file: the going through is what takes time
        known = {a[3]: facts.known(p, a[3]) for a in asks}
        todo = [a for a in asks if known[a[3]] is None]
        for a in todo:
            stills[a[3]] = stills.get(a[3]) or [pictures.fetch(e["still"]) for e in a[2]]
        found = iter(pictures.likeness([b for a in todo for b in stills[a[3]]], pictures.key_frames(p)) if todo else ())
        for a in todo:
            mine = [round(float(next(found)), 3) for _ in a[2]]
            known[a[3]] = facts.get(p, a[3], lambda: mine)
        for a in asks:
            a[4].append(known[a[3]])
    for s, claim, want, _, table in asks:
        right, wrong = pictures.judge(table, [want.index(c) if c else None for c in claim])
        if right >= 3 and not wrong:
            won.append((right, s))
    won.sort(key=lambda x: -x[0])
    if not won or (len(won) > 1 and won[1][0] == won[0][0]):
        return None
    return dict(won[0][1], proof=f"the catalogue's own pictures were found in {won[0][0]} of {len(items)} files tested, each in the right episode and nowhere else", seen=True)


def film_by_pictures(facts, p, films, control):
    """films: {id: its pictures}. Which of them is this file? Its own pictures must be in it, clearly more than pictures of films it is not."""
    won = []
    for f, own in films.items():
        if not own or pictures.np is None:
            continue
        others = [u for u in control if u not in own][:12]
        def look():
            return [round(float(x), 3) for x in pictures.likeness([pictures.fetch(u) for u in own + others], pictures.key_frames(p))]
        s = facts.get(p, "film " + hashlib.sha256("".join(own + others).encode()).hexdigest()[:16], look)
        best = max(s[:len(own)])
        if len(others) >= 6 and best >= .9 and best - max(s[len(own):]) >= .08:
            won.append(f)
    return won[0] if len(won) == 1 else None


def make_plan(cfg, lib, facts, cat, screens="needed", jobs=3):
    root = lib["path"]
    files = [p for p in planner.walk(root) if planner.is_video(p) and (not lib.get("match") or lib["match"].search(os.path.relpath(p, root).split(os.sep)[0]))]
    out = {}

    known, proven, kin = {}, {}, {}
    try:                                                 # {"path under the library": "Series (year)"}: somebody looked at frames of this file and knows the series
        looked = json.load(open(os.path.join(cfg.get("data", ""), "looked_at.json")))
    except FileNotFoundError:
        looked = {}
    heard = library.plex(cfg["plex"]["folder"], cfg["plex"]["paths"]) if lib["kind"] == "movie" and cat.tmdb and cfg.get("plex") else {}

    def judge(p, m, b, scr, pic=None):
        q = names.parse(p, root)
        q["proven"], q["kin"] = proven.get(os.path.dirname(p)), kin.get(p)
        q["looked_at"] = looked.get(os.path.relpath(p, root))
        try:
            v = decide.decide_tv(q, m, scr, cat, b, known) if lib["kind"] == "tv" else decide.decide_movie(q, m, scr, cat, os.path.splitext(os.path.basename(p))[0], b, heard.get(p), pic)
        except Offline as e:
            v = decide.unsure(f"catalogue could not be reached ({e})")
        return dict(parse=q, meta=m, verdict=v)

    def look(p):
        m = facts.get(p, "probe2", lambda: media.probe(p))
        return p, m, False if m["ok"] else facts.get(p, "blank", lambda: media.blank(p))
    seen = {}
    for p, m, b in gather(facts, files, look, jobs):
        seen[p] = (m, b)
        out[p] = judge(p, m, b, [])
    if lib["kind"] == "tv":                              # second look, now that we know which series live here
        ids, found, dirs = {}, [], collections.defaultdict(list)
        for p in files:
            if out[p]["meta"]["ok"]:
                dirs[os.path.dirname(p)].append(p)
        for d, ps in dirs.items():
            if len(ps) < 4 and sum(out[p]["verdict"]["verdict"] == "unsure" for p in ps) < 3:
                continue
            q, cand = [out[p]["parse"] for p in ps], {}
            common = [n for n, _ in collections.Counter(x for y in q for x in (y["show"], (y.get("folder") or (None,))[0]) if x and len(names.key(x)) >= 3).most_common(3)]
            for find in (decide.variants, decide.looser):        # looser names only if the usual ones proved nothing
                new = {}
                for v in dict.fromkeys(v for n in common for v in find(n)):
                    try:
                        new.update({s["id"]: s for s in cat.guesses(v) if s["id"] not in cand})
                    except Offline:
                        pass
                if not new and find is decide.looser:
                    break
                cand.update(new)
                proven[d] = decide.prove_folder([(out[p]["parse"], out[p]["meta"]["minutes"]) for p in ps], cand.values(), cat.episodes)
                if screens != "none":
                    first = sorted(new.values(), key=lambda s: (s["id"] != (proven[d] or {}).get("id"), -s["fit"]))[:5]
                    try:
                        look_at = by_pictures(cat, facts, first, [(p, out[p]["parse"]) for p in ps if not out[p]["parse"]["extra"]])
                    except (Offline, OSError, subprocess.TimeoutExpired):
                        look_at = None
                    proven[d] = look_at or proven[d]
                if proven[d]:
                    break
            if proven[d]:
                print(f"  {os.path.relpath(d, root)[:90]}: {proven[d]['name']} ({proven[d]['year']}), {proven[d]['proof']}", file=sys.stderr, flush=True)
        for d, v in decide.brothers({d: proven.get(d) for d in dirs}, {d: [(out[p]["parse"], out[p]["meta"]["minutes"]) for p in ps] for d, ps in dirs.items()}, cat.episodes).items():
            proven[d] = v
            print(f"  {os.path.relpath(d, root)[:90]}: {v['name']} ({v['year']}), {v['proof']}", file=sys.stderr, flush=True)
        for f in out.values():
            if f["verdict"]["verdict"] != "unsure":
                ids[(f["verdict"]["id"]["show"], f["verdict"]["id"]["year"])] = 1
        for n, y in ids:
            for s in cat.shows(n):
                if s["name"] == n and s["year"] == y:
                    found.append((s, cat.episodes(s)))
        known.update(decide.index(found))
        for p in files:
            if out[p]["verdict"]["verdict"] == "unsure" or proven.get(os.path.dirname(p)):
                out[p] = judge(p, *seen[p], [])
        kin.update(decide.kin(out))
        for p in kin:
            out[p] = judge(p, *seen[p], [])
    if lib["kind"] == "movie" and screens != "none":
        control = [u for i in sorted({f["verdict"]["film"][0] for f in out.values() if f["verdict"]["verdict"] == "sure" and f["verdict"].get("film")}, key=lambda i: hashlib.sha256(i.encode()).digest()) for u in cat.film_stills(i, 1)][:16]
        doubt = [p for p in files if out[p]["verdict"]["verdict"] == "unsure" and out[p]["verdict"].get("film") and out[p]["verdict"]["why"].startswith(("only one", "more than"))]
        print(f"  comparing pictures for {len(doubt)} films", file=sys.stderr, flush=True)
        theirs = {p: {f: cat.film_stills(f) for f in out[p]["verdict"]["film"]} for p in doubt}       # the catalogue is asked from one thread only
        def by_eye(p):
            try:
                return p, film_by_pictures(facts, p, theirs[p], control)
            except (Offline, OSError, subprocess.TimeoutExpired):
                return p, None
        for p, f in gather(facts, doubt, by_eye, jobs):
            if f:
                out[p] = judge(p, *seen[p], [], f)
                print(f"  {os.path.basename(p)[:80]}: known by its pictures, {out[p]['verdict'].get('candidate')}", file=sys.stderr, flush=True)
    read = [] if screens in ("none", "pictures") else [p for p in files if seen[p][0]["ok"] and not out[p]["parse"]["extra"] and (screens == "all" or out[p]["verdict"]["verdict"] == "unsure")
                                         and not out[p]["verdict"]["why"].startswith("no ")]
    if read:
        print(f"  reading the screen of {len(read)} files", file=sys.stderr, flush=True)
    for p, scr in gather(facts, read, lambda p: (p, facts.get(p, "screen2", lambda: media.read_screen(p, seen[p][0]["minutes"]))), jobs):
        out[p] = judge(p, *seen[p], scr)
    def compare(a, b, ma, mb):
        fa, fb = (facts.get(x, "frames", lambda x=x, m=m: media.frame_hashes(x, m["minutes"])) for x, m in ((a, ma), (b, mb)))
        return planner.same_programme(a, b, ma, mb, fa, fb)
    def compare_well(a, b, ma, mb):                          # the same moment did not match: look for the shots anywhere
        ok, why = compare(a, b, ma, mb)
        if ok or pictures.np is None or not why.startswith("pictures"):
            return ok, why
        sb = os.stat(b)
        n = facts.get(a, f"anywhere {sb.st_size} {sb.st_mtime}", lambda: pictures.anywhere(pictures.key_frames(a), pictures.key_frames(b)))
        return (True, f"{n} of 10 shots found, though not at the same moment") if n >= 4 else (False, why)
    def still(p, k, ep, rivals):
        s = next((s for s in cat.shows(k[0]) if (s["name"], s["year"]) == k[:2] and s.get("tmdb")), None)
        pic = {e["ep"]: e["still"] for e in cat.episodes(dict(s, src="tmdb")) if e["season"] == k[2] and e["ep"] in rivals and e.get("still")} if s and cat.tmdb and pictures.np is not None else {}
        if len(pic) < 2:
            return None
        got = dict(zip(pic, facts.get(p, "stills " + hashlib.sha256("".join(pic.values()).encode()).hexdigest()[:16], lambda: [round(float(x), 3) for x in pictures.likeness([pictures.fetch(u) for u in pic.values()], pictures.key_frames(p))])))
        best = max(got, key=got.get)
        return best == ep if got[best] >= .8 and got[best] - sorted(got.values())[-2] >= .05 else None
    if lib["kind"] == "tv" and screens != "none":
        met = set()
        for look, only in ((compare, None), (compare_well, met)):      # a folder with a match gets a second, slower look at the rest
            for p, v in decide.by_other_copy({p: f for p, f in out.items() if only is None or f["verdict"]["verdict"] != "unsure" or os.path.dirname(p) in only}, look):
                print(f"  {os.path.basename(p)[:80]}: {v['why']}", file=sys.stderr, flush=True)
                out[p]["verdict"] = v
                met.add(os.path.dirname(p))
        try:
            for p, v in list(decide.swapped(out, compare_well, still)):
                print(f"  {os.path.basename(p)[:80]}: {v['why']}", file=sys.stderr, flush=True)
                out[p]["verdict"] = v
        except (Offline, OSError, subprocess.TimeoutExpired) as e:
            print(f"  could not check for swapped episodes: {e}", file=sys.stderr)
    if lib["kind"] == "tv":
        for p, v in list(decide.lone(out)):
            out[p]["verdict"] = v
    size = collections.Counter(os.path.getsize(p) for p in files)
    exact = planner.find_identical([p for p in files if size[os.path.getsize(p)] > 1])

    r = planner.build(root, lib["kind"], out, exact, compare_well, cfg.get("separator", " - "))
    r["verdicts"] = {p: {k: v for k, v in f["verdict"].items()} for p, f in out.items()}
    for m in r["moves"]:
        m["print"] = fingerprint(m["src"])
    r["made"] = time.time()
    return r


def summary(r):
    k = collections.Counter(m["kind"] for m in r["moves"])
    print(f"{r['root']}\n  rename {k['rename']}, companions {k['companion']}, duplicates set aside {k['duplicate']}, wrong info files set aside {k['info']}, already right {len(r['already_right'])}, left alone {len(r['left'])}")
    why = collections.Counter(w.split(":")[0].split("(")[0].strip()[:80] for w in r["left"].values())
    for w, n in why.most_common(14):
        print(f"    {n:5}  {w}")


def count(root):
    """Inventory used before and after: every file by size and inode. A rename changes neither."""
    out = collections.Counter()
    for d, ds, fs in os.walk(root):
        ds[:] = [x for x in ds if x != "_FileOCD"]
        for f in fs:
            if f in (".ignore", ".plexignore"):          # our own markers, see history.py
                continue
            s = os.lstat(os.path.join(d, f))
            out[(s.st_size, s.st_ino)] += 1
    return out


def carry_out(h, data, r, moves):
    """Apply, then prove that every file is still there. If the count is off by one byte, the batch is put back."""
    before = count(r["root"])
    b, done, refused = h.apply(moves, f"{os.path.basename(r['root'])}: {len(moves)} moves")
    facts = Facts(data)
    for m in done:
        facts.moved(m["src"], m["dst"])
    ok = before == count(r["root"])
    if not ok:
        h.undo()
    return dict(batch=b, done=len(done), refused=[e for _, e in refused], accounted=ok)


def main(argv=None):
    a = argparse.ArgumentParser(prog="fileocd", description=__doc__)
    a.add_argument("--config", default=default_config())
    a.add_argument("--version", action="version", version=__version__)
    s = a.add_subparsers(dest="cmd")
    x = s.add_parser("plan", help="look at everything and write a plan; changes nothing")
    x.add_argument("--screen", choices=["none", "pictures", "needed", "all"], default="needed", help="pictures: only compare with the catalogue's own stills, eight files a folder. needed, all: also read titles and credits off the picture: slow, about a minute a file"); x.add_argument("--jobs", type=int, default=3); x.add_argument("--offline", action="store_true"); x.add_argument("--only")
    x = s.add_parser("apply", help="carry out a plan"); x.add_argument("plan"); x.add_argument("--yes", action="store_true"); x.add_argument("--match", default="")
    x = s.add_parser("undo"); x.add_argument("steps", nargs="?", type=int, default=1); x.add_argument("--to", type=int)
    s.add_parser("redo"); s.add_parser("history")
    x = s.add_parser("web", help="the web page"); x.add_argument("--host", default="127.0.0.1"); x.add_argument("--port", type=int, default=3105)
    argv = sys.argv[1:] if argv is None else argv
    o = a.parse_args(argv if any(c in s.choices for c in argv) or {"-h", "--help", "--version"} & set(argv) else [*argv, "web"])
    if o.cmd == "web" and not os.path.exists(o.config):
        first_config(o.config)
    if not os.path.exists(o.config):
        raise SystemExit(f"no settings at {o.config}. Run 'python3 -m fileocd' once and add your folders on the page.")
    cfg = config(o.config)
    data = cfg["data"]
    if o.cmd == "plan":
        facts, cat = Facts(data), Catalog(os.path.join(data, "catalog.db"), cfg.get("tmdb"), o.offline)
        same = [l for l in cfg["libraries"] if l["path"] == o.only]      # the whole path means that one; part of a path means all that contain it
        for l in same or [l for l in cfg["libraries"] if not o.only or o.only in l["path"]]:
            r = make_plan(cfg, l, facts, cat, o.screen, o.jobs)
            f = os.path.join(data, f"plan-{os.path.basename(l['path']).replace(' ', '_')}-{time.strftime('%Y%m%d-%H%M%S')}.json")
            json.dump(r, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            summary(r)
            print("  plan:", f)
        return
    if o.cmd == "web":
        from . import web
        try:
            web.serve(cfg, o.host, o.port, o.config).serve_forever()
        except KeyboardInterrupt:
            print()
        return
    h = History(os.path.join(data, "history.db"), [l["path"] for l in cfg["libraries"]])
    if o.cmd == "apply":
        r = json.load(open(o.plan, encoding="utf-8"))
        mv = [m for m in r["moves"] if o.match in m["src"]]
        if not o.yes:
            print(f"{len(mv)} moves in this plan. Add --yes to carry them out.")
            return
        res = carry_out(h, data, r, mv)
        print(f"batch {res['batch']}: {res['done']} done, {len(res['refused'])} refused. Every file accounted for: {'YES' if res['accounted'] else 'NO, batch undone'}")
        for e in res["refused"]:
            print("  refused:", e)
        if not res["accounted"]:
            sys.exit(2)
    elif o.cmd == "undo":
        for b, n, p in h.undo(o.steps, o.to):
            print(f"batch {b}: {n} moves put back" + "".join("\n  " + q for q in p))
    elif o.cmd == "redo":
        r = h.redo(); print("nothing to redo" if not r else f"batch {r[0]}: {len(r[1])} moves done again")
    else:
        for b in h.batches():
            print(f"{b['id']:4}  {time.strftime('%d %b %H:%M', time.localtime(b['at']))}  {b['state']:7} {b['n']:6} moves  {b['label']}")


if __name__ == "__main__":
    main()
