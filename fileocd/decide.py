"""Deciding what a file is.

Four witnesses are heard separately, because each can be wrong on its own:
  name      the file name (often written by an earlier tool, so never enough alone to change a file's identity)
  inside    the title stored inside the file by whoever made it
  screen    words read off the opening titles and end credits
  length    the running time against the catalogue's
Verdicts: sure (two witnesses agree, none objects), tidy (what the file already says about itself is backed by the
catalogue and by its length or screen, and only the formatting changes), unsure (the file is left exactly as it is)."""
import collections, datetime, re
from .names import SEASON_DIR, alike, key, parse, tidy, JUNK, SITE, spaced

CHANNEL = re.compile(r"(?i)^(?:bbc\s*(?:one|two|three|four|[1-4])?|itv|ch(?:annel)?\s*(?:4|5|four|five)|c4|pbs|hbo(?:\s+(?:docs?|films?|documentary))?|nat(?:ional)?\s*geo(?:graphic)?(?:\s+channel)?|ngc|discovery(?:\s+ch(?:annel)?)?|history(?:\s+ch(?:annel)?)|hc|cnn|nova|horizon|storyville|documentary)\b[\s\-:.]*")
STOP = set("that this with from their what when where into your have will them they were been than then over under part episode documentary film story series".split())


def variants(name):
    """The name as given, then without a channel's name in front."""
    if not name:
        return []
    out = [name]
    for full in (re.sub(r"\bMSG\b", "Mobile Suit Gundam", name), re.sub(r"\bMS\b(?=.*\bGundam\b)", "Mobile Suit", name, flags=re.I)):       # the usual short forms
        if full != name:
            out.append(full)
    for x in list(out):                          # "SEED (HD Remaster)", "Wing Remastered": the edition is not part of the title
        plain = tidy(re.sub(r"(?i)\s*\([^)]*\)|\b(?:hd\s+)?remaster(?:ed)?\b|\bblu-?ray\s+box\b.*", " ", x))
        if plain and key(plain) != key(x) and len(key(plain)) >= 4:
            out.append(plain)
    apart = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)            # AllInThePokerMovie
    if " " not in name and apart.count(" ") >= 2:
        out.append(apart)
    cut = tidy(CHANNEL.sub("", name))
    if cut and len(cut) >= 4 and key(cut) != key(name):
        out.append(cut)
    return out


def looser(name):
    """Last resort for a folder that finds nothing: without a number at the end or initials in front (Gundam 0079, MS SDG Brave Battle Warriors).
    Only used to collect candidates; the folder must still prove itself."""
    out = [tidy(re.sub(r"\s+\d{2,4}$", "", name)), tidy(re.sub(r"^(?:[A-Z]{2,4}\s+)+(?=\S+\s+\S)", "", name))] if name else []
    return [x for x in dict.fromkeys(out) if x != name and len(key(x)) >= 8]


def ep_like(a, b):
    """Episode titles, forgiving a trailing '(1933 - 1939)' that one side lacks."""
    s = alike(a, b)
    if s < .9 and a and b:
        ca, cb = (re.sub(r"\s*\([^)]*\d{4}[^)]*\)\s*$", "", x) for x in (a, b))
        if (ca != a) != (cb != b):
            s = max(s, alike(ca, cb) * .98)
    return s


def best_ep(eps, title):
    if not title or len(key(title)) < 3:
        return None
    r = sorted(((ep_like(title, e["name"]), i) for i, e in enumerate(eps)), reverse=True)
    if r and r[0][0] >= .88 and (len(r) == 1 or r[0][0] - r[1][0] > .04):
        return eps[r[0][1]]
    return None


def words_of(title):
    t = re.sub(r"\([^)]*\)", " ", title or "")
    return [w for w in key(t).split() if (len(w) >= 4 and w not in STOP) or w.isdigit()]


def seen(title, screens):
    """Is this title on screen? All its telling words must be in one frame; a one-word title needs a frame of its own."""
    want = words_of(title)
    if not want or not any(len(w) >= 4 for w in want):
        return False
    for s in screens:
        have = key(s).split()
        if len(want) == 1 and (len(have) > 9 or len(want[0]) < 5):
            continue
        joined = " " + " ".join(have) + " "
        if len(want) == 1 and " " in key(title) and f" {key(title)} " not in joined:
            continue                            # "The World at War" is not just any card with "world" on it
        hit = sum(f" {w} " in joined or (len(w) >= 6 and any(abs(len(h) - len(w)) <= 1 and alike(h, w) >= .85 for h in have)) for w in want)
        if hit >= max(1, len(want) if len(want) <= 3 else round(len(want) * .8)):
            return True
    return False


def credited(person, screens):
    """The director's full name in the credits. Two words side by side are very hard to match by chance."""
    w = key(person).split()
    return len(w) >= 2 and len("".join(w)) >= 8 and any(f" {w[0]} " in t and f" {w[-1]} " in t and 0 < t.index(f" {w[-1]} ") - t.index(f" {w[0]} ") < 30 for t in (f" {key(s)} " for s in screens))


def inside(meta, show=None):
    """Title stored in the file, with the release junk taken off. None if it says nothing useful."""
    t = meta["tags"].get("title") or ""
    if not t or not re.search(r"[A-Za-z]{3}", t):
        return None
    p = parse("/" + re.sub(r"(?i)\.(?:mp4|avi|mkv)(?:\.\w+)?$", "", SITE.sub("", t)).replace("/", "-") + ".x")
    p["raw"] = tidy(JUNK.sub("", spaced(SITE.sub("", t))))
    return p


def unsure(why, **k):
    return dict(verdict="unsure", why=why, **k)


def made(meta):
    """When the file itself was put together, by the clock of whoever made it. None when it does not say, or says nonsense (1904, 1970)."""
    try:
        t = datetime.datetime.strptime(meta["tags"].get("creation_time", "")[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return t if 1998 <= t.year <= datetime.date.today().year else None


def kin(files):
    """{path: series} for files made within a day of two or more files of that series, in exactly the same format: they came from one box set."""
    sets, out = {}, {}
    for p, f in files.items():
        m = f["meta"]
        if m["ok"] and made(m):
            sets.setdefault((m["tags"].get("encoder"), m.get("video"), m.get("res"), m.get("audio_full")), []).append((made(m), p, f["verdict"].get("id")))
    for l in sets.values():
        for t, p, _ in l:
            near = collections.Counter((i["show"], i["year"]) for u, q, i in l if i and q != p and abs((u - t).total_seconds()) <= 86400)
            if any(n >= 2 for n in near.values()):
                out[p] = {s for s, n in near.items() if n >= 2}
    return out


def by_other_copy(files, compare):
    """An unnamed copy of something this library already holds and has proven: same number, a shared name, and the same pictures or sound."""
    proven = {}
    for p, f in files.items():
        v = f["verdict"]
        if (v["verdict"] == "sure" or "titles in this folder match the series in order" in v["why"]) and len((v.get("id") or {}).get("eps", ())) == 1:
            proven.setdefault((v.get("was") or (0, v["id"]["eps"][0]))[1], []).append(p)
    for p, f in files.items():
        q, m = f["parse"], f["meta"]
        n = q["eps"][0] if len(q["eps"] or ()) == 1 else q["part"]
        if f["verdict"]["verdict"] != "unsure" or not m["ok"] or q["extra"] or n not in proven:
            continue
        text = " ".join(x for v in (q["show"], (q.get("folder") or (None,))[0]) for x in variants(v))
        hits = {}
        for o in proven[n]:
            i, was = files[o]["verdict"]["id"], files[o]["verdict"].get("was")
            if q["season"] in (None, was[0] if was else i["season"]) and set(words_of(i["show"])) & set(words_of(text)) and (i["show"], i["year"], i["season"]) not in hits and compare(o, p, files[o]["meta"], m)[0]:
                hits[(i["show"], i["year"], i["season"])] = o
        if len(hits) == 1:
            o = next(iter(hits.values()))
            i = dict(files[o]["verdict"]["id"])
            i.pop("edition", None)
            yield p, dict(verdict=files[o]["verdict"]["verdict"], why=f"same pictures or sound as a copy already proven: {o.rsplit('/', 1)[-1][:90]}", id=i, candidate=files[o]["verdict"].get("candidate"), witnesses=["another copy"], was=files[o]["verdict"].get("was"))


def lone(files):
    """The only file of a series, calling itself series 1 episode 1, and nothing but its name says so. That is what a careless tool writes when it
    knows the show and not the episode: "Edge of War - Hitler's False Flag" opened with Panama, 1989."""
    of = {}
    for p, f in files.items():
        i = f["verdict"].get("id")
        if i:
            of.setdefault((i["show"], i["year"]), []).append(p)
    for ps in of.values():
        v = files[ps[0]]["verdict"]
        if len(ps) == 1 and v["verdict"] == "tidy" and (v["id"]["season"], v["id"]["eps"][0]) == (1, 1) and "series title on screen" not in v.get("witnesses", ()):
            yield ps[0], unsure("the only episode here, filed as the very first one, and nothing in the file itself confirms it", candidate=v.get("candidate"), witnesses=v.get("witnesses"))


def swapped(files, compare, still):
    """Two episodes of a set that carry each other's numbers (08th MS Team 1 and 2). Said only when two other sets agree with each other and not
    with this one, the odd ones out fit exactly into each other's places, and the catalogue's own picture is found in one of them there."""
    same, odd = {}, {}
    for p, f in files.items():
        v = f["verdict"]
        if v["verdict"] != "unsure" and len(v["id"].get("eps", ())) == 1 and not f["parse"]["extra"]:
            i = v["id"]
            same.setdefault((i["show"], i["year"], i["season"], i["eps"][0]), {}).setdefault(p.rsplit("/", 1)[0], []).append(p)
    ok = lambda a, b: compare(a, b, files[a]["meta"], files[b]["meta"])[0]
    for k, dirs in same.items():
        one = {d: ps[0] for d, ps in dirs.items() if len(ps) == 1}
        for d, p in one.items():
            rest = [q for e, q in one.items() if e != d]
            if len(rest) >= 2 and not ok(p, rest[0]) and not ok(p, rest[1]) and ok(rest[0], rest[1]):
                odd.setdefault((d, k[:3]), {})[k[3]] = (p, rest[0])
    for (d, k), out in odd.items():
        true = {n: [m for m, (_, o) in out.items() if m != n and ok(p, o)] for n, (p, _) in out.items()}
        if len(out) < 2 or any(len(m) != 1 for m in true.values()) or len({m[0] for m in true.values()}) != len(out):
            continue
        said = [still(p, k, true[n][0], sorted(out)) for n, (p, _) in out.items()]          # True, False (another one's picture) or None
        if True in said and False not in said:
            for n, (p, _) in out.items():
                v = files[out[true[n][0]][1]]["verdict"]
                i = {x: y for x, y in v["id"].items() if x != "edition"}
                yield p, dict(verdict="sure", why=f"episodes {' and '.join(map(str, sorted(out)))} are swapped in this folder: two other copies and the catalogue's own picture agree", id=i, candidate=v.get("candidate"), witnesses=["another copy", "pictures"])


def index(known):
    """Exact episode titles of the series in this library, for decide_orphan. A title that two episodes share proves nothing and is left out."""
    out = {}
    for s, eps in known:
        for e in eps:
            k = key(re.sub(r"\s*\([^)]*\d{4}[^)]*\)\s*$", "", e["name"]))
            if e["ep"] is not None and len(k) >= 5 and words_of(k):
                out.setdefault(k, []).append((s, e))
    return {k: v[0] for k, v in out.items() if len(v) == 1}


def decide_orphan(p, meta, screens, known):
    """A folder that is really one episode of a series in this library, posing as a series of its own."""
    hits = {}
    for x in (p["show"], (p.get("folder") or (None,))[0]):
        for n in variants(x):
            if key(n) in known:
                s, e = known[key(n)]
                if key(n) != key(s["name"]):
                    hits[(s["id"], e["season"], e["ep"])] = (s, e)
    if len(hits) != 1:
        return None
    s, e = next(iter(hits.values()))
    want = e["minutes"] or s["minutes"]
    ins = inside(meta)
    # the episode's own title on screen proves nothing: any film called Genesis says GENESIS. The series must name itself.
    wit = ["name"] + ["screen"] * bool(seen(s["name"], screens)) + ["inside"] * bool(ins and key(s["name"]) in key(ins["raw"]))
    wit += ["being made in the same sitting as the rest of the set"] * ((s["name"], s["year"]) in (p.get("kin") or ()))
    base = dict(candidate=f"{s['name']} ({s['year']}) S{e['season']:02d}E{e['ep']:02d} {e['name']}", witnesses=wit, orphan=True)
    if want and not .68 <= meta["minutes"] / want <= 1.12:
        return unsure("has the name of an episode of " + s["name"] + ", but not its length", **base)
    if len(wit) < 2:
        return unsure("may be an episode of " + s["name"] + ": needs a second witness", **base)
    return dict(verdict="sure", why=f"an episode of {s['name']} that was filed as its own series; agreed by " + " and ".join(wit),
                id=dict(show=s["name"], year=s["year"], season=e["season"], eps=[e["ep"]], title=e["name"]), series=s, **base)


def decide_tv(p, meta, screens, cat, blank=False, known=None):
    """The orphan check only overrules when it is sure, or when there is no such series at all."""
    lost = decide_orphan(p, meta, screens, known) if known and meta["ok"] else None
    if lost and lost["verdict"] == "sure":
        lost["id"]["rating"] = getattr(cat, "rating", lambda s: None)(lost.pop("series"))
        return lost
    v = decide_series(p, meta, screens, cat, blank)
    if v["verdict"] != "unsure" and p.get("kin") and (v["id"]["show"], v["id"]["year"]) not in p["kin"] and not p.get("proven") and not {"inside", "screen"} & set(v["witnesses"]):
        n, y = sorted(p["kin"])[0]                # only its name speaks for it, and its brothers are all something else
        v = unsure(f"may belong to {n} ({y}): it was made in the same sitting as others of that set", conflict=True, candidate=v["candidate"], witnesses=v["witnesses"])
    return lost if lost and v["verdict"] == "unsure" and v["why"].startswith(("no series", "this file was made", "may belong")) else v


def in_order(eps):
    return sorted((e for e in eps if e["season"] and e["ep"] is not None), key=lambda e: (e["season"], e["ep"]))


def prove_folder(items, shows, episodes):
    """items: [(parse, minutes)] of one folder. Which one series do these files, taken together, belong to?
    One title can be a coincidence; most of a folder agreeing on number, title and length is not."""
    items = [(p, m) for p, m in items if (p["eps"] or p["part"]) and not p["extra"]]
    if len(items) < 3:
        return None
    best = []
    for s in shows:
        eps = episodes(s)
        reg, line = {(e["season"], e["ep"]): e for e in eps if e["ep"] is not None}, in_order(eps)
        fit = named = titled = 0
        for p, m in items:
            e = reg.get((p["season"], p["eps"][0])) if p["eps"] and p["season"] is not None else (line[p["part"] - 1] if p["part"] and 0 < p["part"] <= len(line) else None)
            titled += bool(p["title"])
            if e:
                want = e["minutes"] or s["minutes"]
                fit += bool(want and .68 <= m / want <= 1.12)
                named += bool(p["title"]) and ep_like(p["title"], e["name"]) >= .7
        if titled >= 3 and named >= max(3, .6 * titled) and fit >= .8 * len(items):
            best.append((named / titled, named, s, f"{named} of {titled} titles in this folder match the series in order"))
    best.sort(key=lambda b: -b[0])
    if not best or (len(best) > 1 and best[1][0] > best[0][0] - .15):
        return None
    return dict(best[0][2], proof=best[0][3])


def brothers(proven, items, episodes):
    """Season folders side by side under one show: where the pictures proved two or more to be one series and none to be another, a season whose titles match it is that series too."""
    out, side = {}, {}
    for d in proven:
        side.setdefault(d.rpartition("/")[0], []).append(d)
    for ds in side.values():
        ds = [d for d in ds if SEASON_DIR.match(d.rpartition("/")[2])]
        eyes = [proven[d] for d in ds if proven[d] and proven[d].get("seen")]
        if len(eyes) < 2 or len({x["id"] for x in eyes}) != 1:
            continue
        for d in ds:
            if not (proven[d] or {}).get("seen") and (not proven[d] or proven[d]["id"] == eyes[0]["id"]):
                own = prove_folder(items.get(d, ()), [{k: v for k, v in eyes[0].items() if k not in ("proof", "seen")}], episodes)
                if own:
                    out[d] = dict(own, seen=True, proof=own["proof"] + f", and its pictures were found in {len(eyes)} other seasons here")
    return out


def no_title(rest, eps, proven):
    """What stands beside the series name inside the file, and is no episode title: a number, a disc's label or, in a folder that is proven, the same number with the title in other words."""
    if re.fullmatch(r"(?i)[\s\W\d]*(?:p\d+\s*)?(?:episode|part|ep|s\d+e\d+)?[\s\W\d]*", re.sub(r"(?i)\s*\((?:bd|dvd|tv|\d{3,4})\b.*$", "", rest)):
        return True
    return bool(re.search(r"(?i)\b(?:disc|disk|dvd)\s*\d+\W*$", rest)) or proven and len(eps) == 1 and [int(x) for x in re.findall(r"(?<![\w.])\d{1,3}(?![\w.])", re.sub(r"\([^)]*\)?", "", rest))] == eps


def decide_series(p, meta, screens, cat, blank=False):
    if not meta["ok"]:
        return unsure("file will not open" + (": it is blank inside" if blank else ""), damaged=True)
    if p["extra"]:
        return unsure("looks like an extra, sample or trailer")
    folder, fyear = p.get("folder") or (None, None)
    ins = inside(meta)
    asked, shows = [], {}
    for n in [p["show"], p["show"] and p["year"] and f"{p['show']} {p['year']}", folder, ins and ins["show"]]:       # Sealab 2021: the year is part of the name
        for v in variants(n):
            if key(v) and key(v) not in asked and len(key(v)) >= 3:
                asked.append(key(v))
                for s in cat.shows(v):
                    if s["fit"] >= .93 and s["year"]:
                        shows[s["id"]] = s
    namesakes = dict(shows)
    if p.get("proven"):                         # the whole folder was matched to one series, episode by episode
        shows = {p["proven"]["id"]: p["proven"]}
    if not shows:
        return unsure("no series of this name in the catalogue")
    if made(meta) and min(s["year"] for s in shows.values()) > made(meta).year:
        s = min(shows.values(), key=lambda s: s["year"])
        return unsure(f"this file was made in {made(meta).year}, before {s['name']} ({s['year']}) existed", conflict=True)
    shows = {i: s for i, s in shows.items() if not made(meta) or s["year"] <= made(meta).year}
    title, found = p["title"], []
    for s in shows.values():
        eps = cat.episodes(s)
        reg = {(e["season"], e["ep"]): e for e in eps if e["ep"] is not None}
        by_no = [reg.get((p["season"], n)) for n in p["eps"]] if p["season"] is not None else []
        if not p["eps"] and p["part"] and len({e["season"] for e in reg.values()}) == 1:
            by_no = [reg.get((next(iter(reg))[0], p["part"]))]
        elif not p["eps"] and p["part"] and p.get("absolute") and p["season"] is None:
            by_no = in_order(eps)[p["part"] - 1:p["part"]]
        by_no = by_no if by_no and all(by_no) else []
        by_name = best_ep(eps, title)
        if by_name is None and title and p["show"]:       # "Show - S01E02 - Show The Real Title"
            for v in variants(p["show"]) + [s["name"]]:
                if key(title).startswith(key(v) + " "):
                    cut = tidy(re.sub(r"(?i)^\W*" + r"\W+".join(map(re.escape, v.split())), "", title))
                    cut = parse("/" + cut.replace("/", "-") + ".x")["title"] or cut
                    by_name = by_name or best_ep(eps, cut)
        by_in = None
        if ins:
            for t in (ins["title"], re.sub(r"(?i)^" + re.escape(s["name"]) + r"\W+", "", ins["raw"])):
                by_in = by_in or best_ep(eps, t)
            if by_in is None and ins["eps"] and alike(ins["show"], s["name"]) >= .9:
                by_in = reg.get((ins["season"], ins["eps"][0]))
        on = [e for e in eps if len(words_of(e["name"])) >= 1 and key(e["name"]) not in key(s["name"]) and seen(e["name"], screens)]
        for e in {id(x): x for x in ([by_name] if by_name else []) + (by_no if len(by_no) == 1 else []) + ([by_in] if by_in else []) + (on if len(on) == 1 else [])}.values():
            found.append(dict(show=s, e=e, name=e is by_name, number=by_no == [e], inside=e is by_in, screen=on == [e],
                              no_in=bool(by_in) and by_in is not e, no_on=len(on) == 1 and on[0] is not e, many=None))
        if len(by_no) > 1:
            whole = " ".join(e["name"] for e in by_no)
            found.append(dict(show=s, e=by_no[0], many=by_no, name=bool(title) and (alike(title, whole) >= .85 or all(seen(e["name"], [title]) for e in by_no)), number=True,
                              inside=False, screen=all(e in on for e in by_no), no_in=bool(by_in) and by_in not in by_no, no_on=False))
    if not found:
        return unsure("series is known, but no episode in the catalogue matches", show=sorted(shows.values(), key=lambda s: -s["fit"])[0]["name"])
    for f in found:
        n = len(f["many"] or [1])
        want = sum(e["minutes"] or 0 for e in f["many"]) if f["many"] else f["e"]["minutes"] or f["show"]["minutes"] or 0
        ratio = meta["minutes"] / want if want else None
        f["length"] = ratio is not None and .68 <= ratio <= 1.12
        f["ratio"], f["no_len"] = ratio, ratio is not None and not .55 <= ratio <= 1.35
        f["title_on"] = seen(f["show"]["name"], screens)
        f["wit"] = [w for w in ("name", "inside", "screen") if f[w]]
        f["score"] = 3 * len(f["wit"]) + f["number"] + f["length"] + f["title_on"] - 4 * (f["no_in"] + f["no_on"] + f["no_len"])
    found.sort(key=lambda f: -f["score"])
    f = found[0]
    rivals = [g for g in found[1:] if g["score"] >= f["score"] - 1 and (g["show"]["id"] != f["show"]["id"] or g["e"] is not f["e"])]
    # what the file says inside, when it names this series but none of its episodes
    odd = ins and not f["inside"] and ins["raw"] and key(f["show"]["name"]) in key(ins["raw"]) and (lambda rest: len(rest) >= 8 and ep_like(rest, f["e"]["name"]) < .5 and not no_title(rest, p["eps"] or [p["part"]], bool(p.get("proven"))))(
        tidy(re.sub(r"(?i)" + re.escape(f["show"]["name"]), "", ins["raw"])))
    say = f"{f['show']['name']} ({f['show']['year']}) S{f['e']['season']:02d}E{f['e']['ep'] or 0:02d} {f['e']['name']}"
    base = dict(candidate=say, witnesses=f["wit"] + ["number"] * f["number"] + ["length"] * f["length"] + ["series title on screen"] * f["title_on"])
    if f["no_in"] or odd:
        return unsure(f"name says one thing, the title inside says another: “{ins['raw'][:90]}”", conflict=True, **base)
    if f["no_on"]:
        return unsure("a different episode title was read off the screen", conflict=True, **base)
    if f["no_len"] and not (p.get("proven") and f["name"] and f["inside"] and f["number"] and f["ratio"] > 1):          # an hour-long finale names itself inside as well
        return unsure(f"runs {meta['minutes']:.0f} min, which does not fit the catalogue", conflict=True, **base)
    if not f["name"] and any(g["name"] for g in found) and len(f["wit"]) < 2:
        return unsure("the name points to a different episode than the screen or number does", conflict=True, **base)
    if rivals:
        return unsure("more than one series or episode fits equally well", **base)
    if f["e"]["ep"] is None:
        return unsure("matches a special with no agreed number", **base)
    same_no = f["number"]
    other = None
    if not f["many"] and f["show"].get("tmdb") and f["show"].get("src") != "tmdb":      # Jellyfin and Plex number by the other catalogue: Modern Marvels "Copper" is 13x35 in one, 13x37 in the other
        here, there = in_order(cat.episodes(f["show"])), in_order(cat.episodes(dict(f["show"], src="tmdb")))
        at = [e for e in there if key(e["name"]) == key(f["e"]["name"])]
        mine = (f["e"]["season"], f["e"]["ep"])
        if len(at) == 1 and (at[0]["season"], at[0]["ep"]) != mine or not at and there and mine not in {(e["season"], e["ep"]) for e in there}:
            # the same list cut into seasons differently (Turn A Gundam, 1 x 50 or 2 x 25): then every number can be translated, whatever the titles say
            same = len(here) == len(there) and sum(key(a["name"]) == key(b["name"]) for a, b in zip(here, there)) >= .6 * len(here)
            other = there[here.index(f["e"])] if same and f["e"] in here else None
            if other is None and len(at) == 1 and f["name"] and p["eps"] and ((p["season"], p["eps"][0]) == (at[0]["season"], at[0]["ep"]) or p.get("proven") and f["number"]):
                other = at[0]                   # the file has this title's number from the catalogue Jellyfin uses, or, in a proven folder, from the first one
                if not f["number"]:
                    same_no = f["number"] = True
                    base["witnesses"].append("number")
            if other is None or at and other is not at[0]:
                return unsure("right episode, but catalogues number this series differently, so its number was left", **base)
    if p["eps"] and not same_no and not f["inside"] and len(f["wit"]) < 3:
        return unsure("right episode, but catalogues number this series differently, so its number was left", **base)
    if not f["inside"] and not f["screen"] and not (p.get("proven") or {}).get("seen"):
        # An earlier tool may have copied the title in this name from the wrong catalogue page, so with two series of one name a title proves nothing.
        for s in namesakes.values():
            if abs(s["year"] - f["show"]["year"]) > 1 and (not made(meta) or s["year"] <= made(meta).year):
                for e in cat.episodes(s):
                    want = e["minutes"] or s["minutes"]
                    if p["eps"] and (e["season"], e["ep"]) == (p["season"], p["eps"][0]) and want and .68 <= meta["minutes"] / want <= 1.12:
                        return unsure(f"two series have this name, {f['show']['year']} and {s['year']}, and it could be either", **base)
    if p.get("hearsay") and not f["inside"] and not f["screen"] and p.get("looked_at") != f"{f['show']['name']} ({f['show']['year']})":
        same = ins and key(f["show"]["name"]) in key(ins["raw"]) and [int(x) for x in re.findall(r"\d+", key(ins["raw"]).replace(key(f["show"]["name"]), "", 1))][:1] == (p["eps"] or [p["part"]])[:1]
        if not same:
            return unsure("its name was written by an earlier tool that made mistakes, and nothing in the file itself confirms it", **base)
    base["was"] = (f["e"]["season"], f["e"]["ep"])           # its number before any translation: what other copies of it are called
    ident = dict(show=f["show"]["name"], year=f["show"]["year"], season=(other or f["e"])["season"], eps=[e["ep"] for e in f["many"] or [other or f["e"]]], rating=getattr(cat, "rating", lambda s: None)(f["show"]),
                 title=" & ".join(e["name"] for e in f["many"]) if f["many"] else f["e"]["name"])
    if p.get("proven") and f["number"] and f["length"]:
        return dict(verdict="sure" if p["proven"].get("seen") else "tidy", why=p["proven"]["proof"] + "; number and length fit", id=ident, **base)
    if p.get("proven") and f["name"] and f["number"] and (not f["no_len"] or f["inside"]):
        return dict(verdict="sure" if p["proven"].get("seen") else "tidy", why=p["proven"]["proof"] + "; name and number fit", id=ident, **base)
    if len(f["wit"]) >= 2:
        return dict(verdict="sure", why="agreed by " + " and ".join(f["wit"]), id=ident, **base)
    if f["name"] and f["number"] and same_no and (f["length"] or f["title_on"]):
        return dict(verdict="tidy", why="name, number and " + ("length" if f["length"] else "titles on screen") + " fit the catalogue", id=ident, **base)
    if f["screen"] and f["number"] and same_no:
        return dict(verdict="sure", why="episode title read off the screen, and the number agrees", id=ident, **base)
    return unsure("only one witness: " + (", ".join(base["witnesses"]) or "none"), **base)


def old_tag(stem):
    """[Documentary, 2006, George Butler, PG, 7.3, 40, 1080p, ...] from an earlier rename: worth keeping what it knew."""
    ours = re.search(r"\(([^()]*\b(?:19|20)\d\d\b[^()]*)\)\s*\[[^\]]+\]\s*$", stem)         # our own format keeps it in the round brackets
    m = ours or re.search(r"\[([^\]]+)\]\s*$", stem)
    f = [x.strip() for x in re.split(r"\s-\s|[,|]", m.group(1))] if m else []
    out = {}
    for i, x in enumerate(f):
        if re.fullmatch(r"(?:19|20)\d\d", x) and i <= 2:
            out["year"] = int(x)
            if i:
                out["genre"] = f[0]
        elif re.fullmatch(r"(?:G|PG|PG-13|R|NC-17|TV-(?:Y7?|G|PG|14|MA)|M|MA15\+|R18\+)", x):
            out["rating"] = x
        elif re.fullmatch(r"\d\.\d", x) and "score" not in out and x not in ("5.1", "7.1", "2.0", "1.0") and float(x) > 0:
            out["score"] = str(round(float(x) * 10))
        elif ours and re.fullmatch(r"\d{1,3}%?", x) and "score" not in out and i > 1:
            out["score"] = x.rstrip("%")
    return out


def shares(title, text):
    """Do most words of this title (or of the part before its colon) stand in the file's own name?"""
    have = set(words_of(text))
    return any(w and sum(x in have for x in w) >= .75 * len(w) for w in (words_of(title), words_of(title.split(":")[0])))


def decide_movie(p, meta, screens, cat, stem="", blank=False, server=None, pictured=None):
    """server: the TMDB number a media server (Plex) gave this very file. pictured: the film whose own pictures were found inside it."""
    if not meta["ok"]:
        return unsure("file will not open" + (": it is blank inside" if blank else ""), damaged=True)
    if p["extra"]:
        return unsure("looks like an extra, sample or trailer")
    if p["eps"] or p["of"]:
        return unsure("looks like part of a series, not a film")
    folder, fyear = p.get("folder") or (None, None)
    whole = None
    if p["part"] is not None:                                   # a slice of a film, unless the catalogue sells it under this very name: The Dark Knight Returns, Part 1
        whole = f"{p['show'] or folder} Part {p['part']}"
        named = [x for x in cat.films(whole) if x["year"] and max(alike(whole, t) for t in x["names"]) >= .95] if not p.get("absolute") else []
        if not named or folder and alike(folder, whole) < .95 and alike(folder, p["show"] or "") < .95:
            return unsure("one part of something longer")
        y = re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", stem)          # the year often follows the part number, where the parser takes it for a title
        p, folder = dict(p, show=whole, year=p["year"] or (int(y[-1]) if y else None)), None
    ins = inside(meta)
    tag = old_tag(stem)
    years = {y for y in (p["year"], p["tagyear"], fyear) if y}
    films = {}
    for n in [p["show"], folder, ins and ins["show"]]:
        for v in variants(n):
            if len(key(v)) >= 3 or years and key(v):
                for x in cat.films(v):
                    if x["fit"] >= .95 and x["year"] and (len(key(v)) >= 3 or x["fit"] == 1 and any(abs(y - a) <= 1 for y in years for a in x["years"])):       # "Up": only with its year
                        x["named"] = max([x.get("named", 0)] + [alike(a, t) for a in variants(p["show"]) + variants(folder) for t in x["names"]])
                        films[x["id"]] = x
    heard = server and cat.film(server)
    if heard and (heard["id"] in films or any(shares(t, " ".join([stem, *variants(p["show"]), *variants(folder)])) for t in heard["names"])):
        x = films.setdefault(heard["id"], heard)
        x["heard"], x["named"] = True, max([x.get("named", 0)] + [alike(a, t) for a in variants(p["show"]) + variants(folder) for t in x["names"]])
    if not films:
        return unsure("no film of this name in the catalogue")
    old = made(meta)
    if old and min(x["year"] for x in films.values()) > old.year:
        x = min(films.values(), key=lambda x: x["year"])
        return unsure(f"this file was made in {old.year}, before {x['title']} ({x['year']}) existed", conflict=True)
    films = {i: x for i, x in films.items() if not old or x["year"] <= old.year}
    found = []
    for x in films.values():
        yok = any(abs(y - a) <= 1 for y in years for a in x["years"])
        f = dict(x=x, name=x["named"] >= .95 and yok, noyear=bool(years) and not yok,
                 inside=bool(ins) and max(alike(ins["show"], t) for t in x["names"]) >= .93 and (not ins["year"] or abs(ins["year"] - x["year"]) <= 1),
                 screen=any(seen(t, screens) for t in x["names"][:4]),
                 credits=any(credited(d, screens) for d in (x["director"] or "").split(", ")),
                 length=any(abs(meta["minutes"] - r) <= max(3, r * .05) for r in x["runs"]), nolen=bool(x["runs"]) and not any(.75 <= meta["minutes"] / r <= 1.3 for r in x["runs"] if r))
        close = any(.88 <= meta["minutes"] / r <= 1.12 for r in x["runs"] if r)
        f["Plex"] = bool(x.get("heard")) and close                  # Plex read the same file name we did, so without the length it proves nothing
        f["pictures"] = x["id"] == pictured
        f["wit"] = [w for w in ("name", "inside", "screen", "credits", "length", "Plex", "pictures") if f[w]]
        f["score"] = len(f["wit"]) - 3 * f["noyear"] - 3 * f["nolen"]
        found.append(f)
    found.sort(key=lambda f: -f["score"])
    f = found[0]
    x = f["x"]
    base = dict(candidate=f"{x['title']} ({x['year']})", witnesses=f["wit"], film=[g["x"]["id"] for g in found[:3]])
    if whole and not f["length"]:
        return unsure("one part of something longer", **base)
    if f["noyear"]:
        return unsure(f"the catalogue's year is {x['year']}, the file says {', '.join(map(str, sorted(years)))}", conflict=True, **base)
    if f["nolen"]:
        return unsure(f"runs {meta['minutes']:.0f} min, the catalogue says {'/'.join(f'{r:.0f}' for r in x['runs'])}", conflict=True, **base)
    if len(found) > 1 and found[1]["score"] >= f["score"]:
        return unsure("more than one film of this name fits", **base)
    if len(words_of(x["title"])) < 2 and not {"inside", "credits", "length", "pictures"} & set(f["wit"]):       # "Spider" (2019) was Into the Spider-Verse: name, Plex and title card all fell for the one word
        return unsure("the name is one common word, and neither length, credits nor pictures back it up", **base)
    if len(f["wit"]) >= 2:
        good = max((t for t in x.get("proper") or x["names"]), key=lambda t: (max(alike(t, a) for a in variants(p["show"]) or [""]), t == x["title"]))
        g = [y for y in x["genres"] if y not in ("documentary film", "Documentary")]
        genre = tag.get("genre") or ("Documentary" if {"documentary film", "Documentary"} & set(x["genres"]) else (re.sub(r"\s+film$", "", g[0]).title() if g else None))
        return dict(verdict="sure", why="agreed by " + " and ".join(f["wit"]), **base,
                    id=dict(title=x["title"] if alike(x["title"], good) >= .9 else good, year=x["year"], genre=genre, director=x["director"], rating=tag.get("rating") or x.get("rating"), score=tag.get("score") or x.get("score"), minutes=meta["minutes"]))
    return unsure("only one witness: " + (", ".join(f["wit"]) or "none"), **base)
