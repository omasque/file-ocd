"""Turning verdicts into a plan. The plan is only a list of moves: nothing here touches a file."""
import collections, html, os, re
from . import media, names
from .history import HOME, fingerprint
from .names import SIDECAR, VIDEO

DUPES = "_Duplicates"
IGNORE = {HOME, DUPES}
PICTURE = {".jpg", ".jpeg", ".png", ".tbn"}


def walk(root):
    """Every file under root, never following links, skipping our own folders and hidden ones."""
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if x not in IGNORE and not x.startswith((".", "$", "System Volume")) and not os.path.islink(os.path.join(d, x)))
        for f in sorted(fs):
            p = os.path.join(d, f)
            if not os.path.islink(p):
                yield p


def is_video(p):
    return os.path.splitext(p)[1].lower() in VIDEO and not os.path.basename(p).startswith("._")


def identical(a, b, chunk=8 << 20):
    """Byte for byte."""
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            p, q = x.read(chunk), y.read(chunk)
            if p != q:
                return False
            if not p:
                return True


def find_identical(files, seen_blank=media.blank):
    """Groups of byte-identical files: same size, then samples, then every byte. Blank files are not duplicates, they are damage."""
    size = collections.defaultdict(list)
    for f in files:
        size[os.path.getsize(f)].append(f)
    out = []
    for s, l in size.items():
        if len(l) < 2 or s < 1 << 20:
            continue
        fp = collections.defaultdict(list)
        for f in l:
            fp[fingerprint(f)].append(f)
        for g in fp.values():
            while len(g) > 1:
                same = [g[0]] + [x for x in g[1:] if identical(g[0], x)]
                if len(same) > 1 and not seen_blank(same[0]):
                    out.append(same)
                g = [x for x in g if x not in same]
    return out


def same_programme(a, b, ma, mb, fa=None, fb=None):
    """Two encodes of the same thing: near enough the same length, and the pictures or the sound match."""
    if not (ma["ok"] and mb["ok"]) or abs(ma["minutes"] - mb["minutes"]) > max(1.0, .03 * ma["minutes"]):
        return False, f"lengths {ma['minutes']:.0f} and {mb['minutes']:.0f} min"
    pic, n = media.same_picture(fa or media.frame_hashes(a, ma["minutes"]), fb or media.frame_hashes(b, mb["minutes"]))
    if n >= 6 and pic >= .75:
        return True, f"{pic:.0%} of {n} frames match"
    t = ma["minutes"] * 60 * .3
    if abs(ma["w"] / ma["h"] - mb["w"] / mb["h"]) > .06:
        return False, "same length but the picture is another shape: another edition"
    snd = media.same_sound(media.sound_print(a, t), media.sound_print(b, t))
    if snd < .25:
        return True, f"same sound ({snd:.0%} of bits differ)"
    return False, f"pictures {pic:.0%} of {n}, sound differs by {snd:.0%}"


def misleads(nfo, i, kind):
    """Jellyfin believes an .nfo beside a video more than the video's name. What does this one claim, if that is not what the file was proven to be?"""
    try:
        with open(nfo, encoding="utf-8-sig", errors="replace") as f:
            t = f.read(400000)
    except OSError:
        return None
    get = lambda tag: (lambda m: html.unescape(m.group(1)).strip() if m else "")(re.search(rf"<{tag}>\s*(.*?)\s*</{tag}>", t, re.S))
    root, title = re.search(r"<(movie|episodedetails|tvshow)\b", t), get("title")
    if not root or not title:
        return None
    year = int(get("year")) if re.fullmatch(r"(?:19|20)\d\d", get("year")) else None
    if root.group(1) == "tvshow":
        return title if names.alike(title, i["show"]) < .8 or (year and year > 1970 and abs(year - i["year"]) > 1) else None
    if kind == "movie":                              # another title is fine if the year fits and it knows its catalogue number: a translation
        if year and i["year"] and abs(year - i["year"]) > 1:
            return f"{title} ({year})"
        off = names.alike(title, i["title"]) < .8 and names.key(i["title"]) not in names.key(title)
        return title if off and not (year and i["year"] and abs(year - i["year"]) <= 1 and re.search(r"<(?:tmdbid|imdbid)>\s*\w", t)) else None
    no = [get("season"), get("episode")]
    wrong = no[1].isdigit() and int(no[1]) not in i["eps"] or no[0].isdigit() and int(no[0]) != i["season"]
    return title if wrong or names.alike(title, i["title"]) < .7 else None


def home_set(p, facts, root):
    """A stray episode goes back to the set it was cut from: same picture size, codec and sound. None: the plain set. False: cannot tell."""
    i, look = facts[p]["verdict"]["id"], lambda f: (f["meta"]["res"], f["meta"]["video"], f["meta"]["audio"])
    sets = collections.defaultdict(collections.Counter)
    for q, f in facts.items():
        folder = f["parse"].get("folder")
        if folder and folder[0] and f["meta"].get("ok") and folder[1] == i["year"] and names.key(folder[0]) == names.key(i["show"]):
            sets[names.edition(q, root)][look(f)] += 1
    if len(sets) < 2:
        return next(iter(sets), None)
    fit = [e for e, c in sets.items() if c.most_common(1)[0][0] == look(facts[p])]
    return fit[0] if len(fit) == 1 else False


def build(root, kind, facts, exact, compare=same_programme, sep=" - "):
    """facts: path -> dict(parse, meta, verdict). Returns dict(moves, left, notes)."""
    taken = {p.casefold() for p in walk(root)}
    target, left, moves, notes, dup, own = {}, {}, [], [], {}, {}
    path_of = names.tv_path if kind == "tv" else names.movie_path
    for p, f in facts.items():
        v = f["verdict"]
        if v["verdict"] == "unsure":
            left[p] = v["why"]
        else:
            ed = names.edition(p, root)                 # an episode called "Final Cut" is not an edition of its series
            v["id"].setdefault("edition", None if kind == "tv" and ed and names.key(ed) in names.key(v["id"]["title"]) else ed)
            if v.get("orphan") and not v["id"]["edition"]:
                ed = home_set(p, facts, root)
                if ed is False:
                    left[p] = f"known ({v['candidate']}), but it is not clear which set of the series it belongs to"
                    continue
                v["id"]["edition"] = ed
            target[p] = os.path.join(root, path_of(v["id"], f["meta"], sep))

    def to_dupes(p, keep, why):
        dup[p] = keep
        own[p] = target.pop(p, None)
        left.pop(p, None)
        moves.append(dict(src=p, dst=os.path.join(root, DUPES, os.path.relpath(p, root)), why=f"{why}; kept: {os.path.relpath(keep, root)}", kind="duplicate"))

    # 1. byte-identical copies: keep the one we could identify; if they claim different things and none is proven, leave all
    for g in exact:
        g = [p for p in g if p in facts]
        if len(g) < 2:
            continue
        known = [p for p in g if p in target]
        if len({target[p].casefold() for p in known}) > 1:      # they disagree: what was proven outweighs what only the names say
            known = [p for p in known if facts[p]["verdict"]["verdict"] == "sure"] or known
        claims = {names.key((facts[p]["parse"]["show"] or "") + " " + (facts[p]["parse"]["title"] or "")) for p in g}
        shows = [facts[p]["parse"]["show"] for p in g if facts[p]["parse"]["show"] and (kind != "tv" or facts[p]["parse"]["eps"] or facts[p]["parse"]["part"])]
        clash = any(names.alike(a, b) < .8 for a in shows for b in shows) and not any(facts[p]["verdict"]["verdict"] == "sure" for p in known)      # same bytes, two series: a name alone cannot settle it
        if len({target[p].casefold() for p in known}) > 1 or (not known and len(claims) > 1) or clash:
            for p in g:
                target.pop(p, None)
                left[p] = "identical files under different names, and nothing proves which name is right"
            continue
        keep = min(known or g, key=lambda p: (facts[p]["parse"]["extra"], os.path.relpath(p, root).count(os.sep) != (2 if kind == "tv" else 1), len(p), p))
        for p in g:
            if p != keep:
                to_dupes(p, keep, "byte-for-byte identical")
    # 2. several files for one film or episode: same programme -> keep the best; different -> leave them all
    slot = collections.defaultdict(list)
    for p in target:
        i = facts[p]["verdict"]["id"]
        slot[(names.key(i.get("show") or i["title"]), i["year"], i.get("season"), tuple(i.get("eps", ())), i.get("edition"))].append(p)
    for ps in slot.values():
        if len(ps) < 2:
            continue
        ps.sort(key=lambda p: media.quality(facts[p]["meta"]), reverse=True)
        proof = [compare(ps[0], q, facts[ps[0]]["meta"], facts[q]["meta"]) for q in ps[1:]]
        if all(ok for ok, _ in proof):
            for q, (_, why) in zip(ps[1:], proof):
                more = set(facts[q]["meta"].get("langs", [])) - set(facts[ps[0]]["meta"].get("langs", []))
                if more:
                    target.pop(q)
                    left[q] = f"a better copy exists ({os.path.relpath(ps[0], root)}), but only this one has {', '.join(sorted(more))} sound"
                    continue
                to_dupes(q, ps[0], "better copy kept, same programme: " + why)
        else:
            for p in ps:
                target.pop(p)
                left[p] = "several different files claim to be this one (" + "; ".join(w for ok, w in proof if not ok) + ")"
    # 3. never split a folder: if it would be renamed while something in it is unsure, the whole folder waits
    def top(p):                                  # the show's own folder, however deep it is buried
        parts = os.path.relpath(p, root).split(os.sep)[:-1]
        while len(parts) > 1 and (names.SEASON_DIR.match(parts[-1]) or names.EXTRA_DIR.match(parts[-1])):
            parts.pop()
        return os.sep.join(parts) or None
    extra = lambda p: names.EXTRA_DIR.match(os.path.basename(os.path.dirname(p))) is not None
    vids = collections.defaultdict(list)
    for p in facts:
        if p not in dup and top(p):
            vids[top(p)].append(p)
    exactly = {p for g in exact for p in g}
    held = True
    while held:
        held = False
        for p, keep in list(dup.items()):              # a spare is only set aside if its better copy is in its own place, and no set is broken up for it
            stuck = keep not in target and p not in exactly
            hole = any(q in left and not facts[q]["parse"]["extra"] and not extra(q) for q in (facts if top(p) else ()) if q not in dup and top(q) == top(p))
            if stuck or hole:
                del dup[p]
                moves[:] = [m for m in moves if m["src"] != p]
                if stuck and not hole and own[p]:
                    target[p] = own[p]                  # it is the copy that counts, then
                else:
                    left[p] = f"a better copy exists ({os.path.relpath(keep, root)}), but setting this one aside would leave a gap in its set"
                if top(p):
                    vids[top(p)].append(p)
                held = True
        for t, ps in vids.items():
            goes = {top(target[p]) for p in ps if p in target}
            stay = [p for p in ps if p not in target and not extra(p)]
            going = sum(p in target and not extra(p) for p in ps)
            if goes and stay and goes != {t} and going < 2 * len(stay):      # mostly proven: those go, the unsure stay as they are. Mostly unsure: nothing is pulled out of the set
                for p in ps:
                    if p in target:
                        target.pop(p)
                        left[p] = f"known, but waiting: {going} known here and {len(stay)} not, too few to split the folder"
                        held = True
    # one season, one folder: if "Season 01" keeps something, newcomers join it instead of opening a "Season 1" beside it
    if kind == "tv":
        stays = {os.path.dirname(p) for p in walk(root) if p not in target and p not in dup and is_video(p)}
        number = lambda d: (lambda m: m and (0 if m.group(2) else int(m.group(1))))(names.SEASON_DIR.match(os.path.basename(d)))
        for p, d in list(target.items()):
            here, f = os.path.split(d)
            for s in stays:
                if s != here and os.path.dirname(s).casefold() == os.path.dirname(here).casefold() and number(s) is not None and number(s) == number(here):
                    target[p] = os.path.join(s, f)
    # one folder, one spelling: if a folder that differs only in capitals will still hold something, use its spelling
    have = {}
    for p in walk(root):
        d = os.path.dirname(p)
        while d != root and len(d) > len(root):
            have.setdefault(d.casefold(), collections.Counter())[d] += p not in target and p not in dup
            d = os.path.dirname(d)
    for p, d in list(target.items()):
        parts, at = os.path.relpath(d, root).split(os.sep), root
        for part in parts[:-1]:
            here = os.path.join(at, part)
            c = have.get(here.casefold())
            if c and here not in c or c and not c[here] and any(c.values()):
                keep = max(c, key=lambda x: c[x])
                here = os.path.join(at, os.path.basename(keep)) if c[keep] else here
            at = here
        f, shown = parts[-1], re.sub(r" \(\d{4}\).*$", "", os.path.relpath(at, root).split(os.sep)[0])
        if f.casefold().startswith(shown.casefold() + " "):        # and the file spells it like its folder: Turn A Gundam, not the catalogue's Turn a Gundam
            f = shown + f[len(shown):]
        target[p] = os.path.join(at, f)
    # 4. no two files to one name, and never onto a file that is staying
    want = collections.Counter(d.casefold() for d in target.values())
    for p, d in list(target.items()):
        if want[d.casefold()] > 1 or (d.casefold() in taken and d.casefold() != p.casefold() and not any(q.casefold() == d.casefold() and target.get(q, q) != q for q in target)):
            target.pop(p)
            left[p] = "another file already has that name"
    # 5. companions travel with their video
    files = [p for p in walk(root) if p not in facts]
    bydir = collections.defaultdict(list)
    for p in files:
        bydir[os.path.dirname(p)].append(p)
    going = set()

    def add(src, dst, why, k):
        if src != dst and dst.casefold() not in going and (dst.casefold() not in taken or dst.casefold() == src.casefold()):
            going.add(dst.casefold())
            moves.append(dict(src=src, dst=dst, why=why, kind=k))
            return True
        return src == dst
    for p, d in target.items():
        add(p, d, facts[p]["verdict"]["why"], "rename")
        stem, new = os.path.splitext(p)[0], os.path.splitext(d)[0]
        mine = []
        for c in bydir[os.path.dirname(p)]:
            rest = c[len(stem):]
            if c.startswith(stem) and re.match(r"(?:[.\-_][\w.\- ]{1,30})?\.\w+$", rest) and os.path.splitext(c)[1].lower() in SIDECAR:
                mine.append((c, rest))
        i, aside = facts[p]["verdict"]["id"], lambda c, says: add(c, os.path.join(root, DUPES, os.path.relpath(c, root)), f"tells Jellyfin this is “{says[:80]}”", "info")
        lie = next((x for x in (misleads(c, i, kind) for c, rest in mine if rest.lower() == ".nfo") if x), None)
        for c, rest in mine:
            if lie and (rest.lower() == ".nfo" or kind == "tv" and os.path.splitext(c)[1].lower() in PICTURE):       # its picture came from the same wrong page
                aside(c, lie)
            else:
                add(c, new + rest, "goes with its video", "companion")
        alone = sum(os.path.dirname(q) == os.path.dirname(p) for q in facts) == 1
        whole = kind == "tv" and top(p) and all(q in target and (facts[q]["verdict"]["id"]["show"], facts[q]["verdict"]["id"]["year"]) == (i["show"], i["year"]) for q in vids[top(p)] if not extra(q))
        for c in bydir[os.path.dirname(p)] if kind == "movie" and alone else bydir[os.path.join(root, top(p))] if whole else ():
            if os.path.basename(c).lower() == ("movie.nfo" if kind == "movie" else "tvshow.nfo") and misleads(c, i, kind):
                aside(c, misleads(c, i, kind))
    moved = {m["src"] for m in moves}
    for t, ps in vids.items():                       # whatever else was in a folder that moves away entirely
        goes = {top(target[p]) for p in ps if p in target}
        if len(goes) == 1 and goes != {t} and all(p in target or extra(p) for p in ps):
            for c in files + [p for p in ps if p not in target]:
                if c not in moved and top(c) == t:
                    add(c, os.path.join(root, goes.copy().pop(), os.path.relpath(c, os.path.join(root, t))), "goes with its folder", "companion")
    for p in facts:
        if p in target and target[p] == p:
            notes.append(p)
    return dict(root=root, kind=kind, moves=[m for m in moves if m["src"] != m["dst"]], left=left, already_right=notes)
