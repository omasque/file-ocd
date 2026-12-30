"""Safe moves with full history.

Rules this module enforces, whatever the caller asks for:
  * nothing is ever deleted and nothing is ever overwritten;
  * a file never leaves the disk it is on (a rename, never a copy and delete);
  * nothing outside the allowed library folders is touched;
  * every step is on disk in the history BEFORE it happens, so a power cut can be recovered;
  * any number of batches can be undone, newest first, and redone.
"""
import ctypes, errno, hashlib, json, os, sqlite3, time

HOME = "_FileOCD"          # history copy, kept inside each library
SAMPLE = 1 << 20


class Refused(Exception):
    pass


def fingerprint(path):
    """Cheap identity: size plus five 1 MB samples. Used to notice a file that changed since we last saw it."""
    size = os.path.getsize(path)
    h = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        for off in sorted({0, size // 4, size // 2, size * 3 // 4, max(0, size - SAMPLE)}):
            f.seek(off)
            h.update(f.read(SAMPLE))
    return h.hexdigest()


_libc = ctypes.CDLL(None, use_errno=True)


def rename_noreplace(src, dst):
    """Rename that fails if dst exists. The kernel checks when it can; NTFS/exFAT mounts need the fallback."""
    try:
        r = _libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
        if r == 0:
            return
        e = ctypes.get_errno()
    except AttributeError:
        e = errno.ENOSYS
    if e not in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP):
        raise OSError(e, os.strerror(e), src, None, dst)
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "target exists", dst)
    os.rename(src, dst)


def fsync_dir(d):
    try:
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


class History:
    def __init__(self, db, roots):
        self.roots = [os.path.realpath(r) for r in roots]
        os.makedirs(os.path.dirname(os.path.abspath(db)), exist_ok=True)
        self.c = sqlite3.connect(db, isolation_level=None, timeout=30)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS batch(id INTEGER PRIMARY KEY, at REAL, label TEXT, state TEXT);
            CREATE TABLE IF NOT EXISTS op(id INTEGER PRIMARY KEY, batch INT, kind TEXT, src TEXT, dst TEXT,
                size INT, print TEXT, why TEXT, state TEXT);
            CREATE INDEX IF NOT EXISTS op_batch ON op(batch, id);""")
        self.recover()

    # ---- guards
    def root_of(self, path):
        real = os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))
        for r in self.roots:
            if real.startswith(r + os.sep):
                return r
        raise Refused(f"outside the allowed folders: {path}")

    def _check(self, src, dst):
        self.root_of(src)
        self.root_of(self._existing_parent(dst) + os.sep + "x")
        if os.path.islink(src):
            raise Refused(f"is a link, left alone: {src}")
        if ".." in dst.split(os.sep):
            raise Refused(f"bad target: {dst}")
        if len(os.fsencode(os.path.basename(dst))) > 255:
            raise Refused(f"name too long: {dst}")
        d = os.path.dirname(dst)                        # Macs and Windows see Show and SHOW as one name
        if os.path.isdir(d):
            for n in os.listdir(d):
                if n != os.path.basename(dst) and n.casefold() == os.path.basename(dst).casefold() and os.path.join(d, n) != src:
                    raise Refused(f"same name in other capitals already there: {os.path.join(d, n)}")
        if os.stat(src).st_dev != os.stat(self._existing_parent(dst)).st_dev:
            raise Refused(f"target is on another disk: {dst}")

    @staticmethod
    def _existing_parent(p):
        p = os.path.dirname(p)
        while not os.path.isdir(p):
            p = os.path.dirname(p)
        return p

    # ---- doing things
    def _op(self, batch, kind, src, dst, size=None, fp=None, why=""):
        cur = self.c.execute("INSERT INTO op(batch,kind,src,dst,size,print,why,state) VALUES(?,?,?,?,?,?,?,'doing')",
                             (batch, kind, src, dst, size, fp, why))
        return cur.lastrowid

    def _state(self, op, state):
        self.c.execute("UPDATE op SET state=? WHERE id=?", (state, op))

    def _mkdirs(self, batch, d):
        todo = []
        while not os.path.isdir(d):
            todo.append(d)
            d = os.path.dirname(d)
        for d in reversed(todo):
            i = self._op(batch, "mkdir", None, d)
            os.mkdir(d)
            self._state(i, "done")

    def _move(self, src, dst):
        if src != dst and src.casefold() == dst.casefold() and os.path.lexists(dst):
            if not os.path.samefile(src, dst):
                raise FileExistsError(errno.EEXIST, "target exists", dst)
            tmp = dst + ".fileocd-case"            # same name, other capitals: two hops on NTFS/exFAT
            rename_noreplace(src, tmp)
            try:
                rename_noreplace(tmp, dst)
            except OSError:
                rename_noreplace(tmp, src)
                raise
        else:
            rename_noreplace(src, dst)
        fsync_dir(os.path.dirname(dst))
        fsync_dir(os.path.dirname(src))

    def apply(self, moves, label, prune=True, again=False):
        """moves: dicts with src, dst, why and (optional) print from planning. Returns (batch id, done, refused)."""
        bid = self.c.execute("INSERT INTO batch(at,label,state) VALUES(?,?,'doing')", (time.time(), label)).lastrowid
        if not again:                                   # a new change closes the way forward, as in any editor
            self.c.execute("UPDATE batch SET state='dropped' WHERE state='undone'")
        done, refused = [], []
        for m in moves:
            src, dst, op = m["src"], m["dst"], None
            try:
                self._check(src, dst)
                if m.get("print") and fingerprint(src) != m["print"]:
                    raise Refused(f"file changed since the plan was made: {src}")
                fp = m.get("print") or fingerprint(src)
                self._mkdirs(bid, os.path.dirname(dst))
                op = self._op(bid, "move", src, dst, os.path.getsize(src), fp, m.get("why", ""))
                self._move(src, dst)
                self._state(op, "done")
                done.append(m)
            except (OSError, Refused) as e:
                if op:
                    self._state(op, "failed")
                refused.append((m, str(e)))
        if prune:
            for d in sorted({os.path.dirname(m["src"]) for m in done}, key=len, reverse=True):
                self._prune(bid, d)
        self.c.execute("UPDATE batch SET state='done' WHERE id=?", (bid,))
        self._mirror(bid)
        return bid, done, refused

    def _prune(self, bid, d):
        """Take away folders this batch emptied. rmdir can only remove an empty folder."""
        while d not in self.roots and os.path.isdir(d) and not os.listdir(d):
            i = self._op(bid, "rmdir", d, None)
            os.rmdir(d)
            self._state(i, "done")
            d = os.path.dirname(d)

    # ---- going back and forward
    def batches(self):
        return [dict(r) for r in self.c.execute(
            "SELECT b.*, (SELECT count(*) FROM op WHERE batch=b.id AND kind='move' AND state IN('done','undone')) n FROM batch b ORDER BY id")]

    def ops(self, bid):
        return [dict(r) for r in self.c.execute("SELECT * FROM op WHERE batch=? ORDER BY id", (bid,))]

    def undo(self, steps=1, to=None):
        """Undo the newest `steps` batches, or everything after batch `to`. Stops at the first batch with a problem."""
        rows = [r["id"] for r in self.c.execute("SELECT id FROM batch WHERE state IN('done','part') ORDER BY id DESC")]
        rows = [b for b in rows if b > to] if to is not None else rows[:steps]
        out = []
        for b in rows:
            n, problems = self._reverse(b)
            out.append((b, n, problems))
            if problems:
                break
        return out

    def _reverse(self, bid):
        n, problems = 0, []
        ops = [o for o in self.ops(bid) if o["state"] == "done"]
        for o in ops:                                   # look before touching anything
            if o["kind"] == "move":
                if not os.path.lexists(o["dst"]):
                    problems.append(f"no longer there: {o['dst']}")
                elif fingerprint(o["dst"]) != o["print"]:
                    problems.append(f"changed since: {o['dst']}")
                elif os.path.lexists(o["src"]) and not os.path.samefile(o["src"], o["dst"]):
                    problems.append(f"old name is taken: {o['src']}")
        if problems:
            return 0, problems
        for o in reversed(ops):
            try:
                if o["kind"] == "move":
                    os.makedirs(os.path.dirname(o["src"]), exist_ok=True)
                    self._state(o["id"], "undoing")
                    self._move(o["dst"], o["src"])
                    n += 1
                elif o["kind"] == "rmdir":
                    os.makedirs(o["src"], exist_ok=True)
                elif o["kind"] == "mkdir" and os.path.isdir(o["dst"]) and not os.listdir(o["dst"]):
                    os.rmdir(o["dst"])
                self._state(o["id"], "undone")
            except OSError as e:
                self._state(o["id"], "done")
                problems.append(str(e))
                break
        self.c.execute("UPDATE batch SET state=? WHERE id=?", ("part" if problems else "undone", bid))
        self._mirror(bid)
        return n, problems

    def redo(self):
        """Put back the oldest undone batch, as a new entry, so history only ever grows."""
        r = self.c.execute("SELECT id,label FROM batch WHERE state='undone' AND id > "
                           "(SELECT coalesce(max(id),0) FROM batch WHERE state IN('done','part')) ORDER BY id LIMIT 1").fetchone()
        if not r:
            return None
        moves = [{"src": o["src"], "dst": o["dst"], "print": o["print"], "why": o["why"]}
                 for o in self.ops(r["id"]) if o["kind"] == "move"]
        later = [x["id"] for x in self.c.execute("SELECT id FROM batch WHERE state='undone' AND id>? ORDER BY id", (r["id"],))]
        res = self.apply(moves, r["label"], again=True)
        self.c.execute("UPDATE batch SET state='redone' WHERE id=?", (r["id"],))
        new = res[0]
        for x in later:                                 # keep the rest of the redo queue after the new entry
            new += 1
            self.c.execute("UPDATE op SET batch=? WHERE batch=?", (-new, x))
            self.c.execute("UPDATE batch SET id=? WHERE id=?", (-new, x))
        self.c.execute("UPDATE op SET batch=-batch WHERE batch<0")
        self.c.execute("UPDATE batch SET id=-id WHERE id<0")
        return res

    def recover(self):
        """After a crash: work out from the disk itself whether each half-finished step happened."""
        for o in self.c.execute("SELECT * FROM op WHERE state IN('doing','undoing')").fetchall():
            if o["kind"] == "move":
                tmp = o["dst"] + ".fileocd-case"
                if os.path.lexists(tmp) and not os.path.lexists(o["src"]):
                    rename_noreplace(tmp, o["src"])
                there, back = os.path.lexists(o["dst"]), os.path.lexists(o["src"])
                self._state(o["id"], "done" if there and not back else ("undone" if o["state"] == "undoing" else "failed"))
            elif o["kind"] == "mkdir":
                self._state(o["id"], "done" if os.path.isdir(o["dst"]) else "failed")
            else:
                self._state(o["id"], "failed" if os.path.isdir(o["src"]) else "done")
        self.c.execute("UPDATE batch SET state='done' WHERE state='doing'")

    def _mirror(self, bid):
        """A plain-text copy inside each library, so history survives losing this machine."""
        b = dict(self.c.execute("SELECT * FROM batch WHERE id=?", (bid,)).fetchone())
        by = {}
        for o in self.ops(bid):
            by.setdefault(self.root_of(o["dst"] or o["src"]), []).append({k: o[k] for k in ("kind", "src", "dst", "size", "print", "why", "state")})
        for root, ops in by.items():
            d = os.path.join(root, HOME)
            os.makedirs(d, exist_ok=True)
            for hide in (d, os.path.join(root, "_Duplicates")):      # hidden from Jellyfin and Plex
                for ign in (".ignore", ".plexignore"):
                    p = os.path.join(hide, ign)
                    if os.path.isdir(hide) and not os.path.exists(p):
                        open(p, "w").write("*\n" if ign == ".plexignore" else "")
            with open(os.path.join(d, "history.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"batch": b, "ops": ops}, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
