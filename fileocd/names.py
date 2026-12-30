"""Reading names, comparing names, and writing the house format (docs/FILENAME_FORMAT.md)."""
import difflib, os, re, unicodedata

VIDEO = {".mkv", ".mp4", ".avi", ".m4v", ".mov", ".wmv", ".ts", ".m2ts", ".webm", ".mpg", ".mpeg", ".divx", ".ogm", ".flv", ".vob"}
SIDECAR = {".srt", ".sub", ".idx", ".ssa", ".ass", ".vtt", ".nfo", ".jpg", ".jpeg", ".png", ".tbn"}
JUNK = re.compile(r"""(?ix)[\s._\-\[\({]*\b(?: \d{3,4}[pi]\b | 4k\b | uhd\b | blu-?ray | b[dr]-?rip | bdremux | remux\b | web-?dl | web-?rip | web\b(?=[\s._]h?\.?26)
    | hdtv | pdtv | dsr\b | dvb-?c?\b | dvd-?rip | dvdr?\b | vhs-?rip | tv[\s._-]?rip | satrip | xvid | divx | [xh][\s._]?26[45] | hevc | avc\b | av1\b | aac\b | ac-?3 | dts\b | ddp?\d | e-?ac-?3
    | mp3\b | flac | 10-?bit | 8-?bit | hdr\b | proper\b | repack | internal\b | limited\b | docu\b | ws\b | nzb\b | mvgroup | uknova | hq\b | sd\b(?=[\s._]*[\]|x]) | unknown\s+unknown ) .*$""")
SITE = re.compile(r"(?i)^\s*(?:\[?\s*(?:www\.)?[\w-]+\.(?:com|org|net|to|info)\s*\]?\s*[-_]*\s*)")
EP = re.compile(r"(?i)(?<![a-z0-9])s(\d{1,2})[\s._-]*e(\d{1,4})((?:[\s._-]*(?:e|-|&|\+)[\s._-]*e?\d{1,4}(?![\dp]))*)")
XEP = re.compile(r"(?<![\dx.])(\d{1,2})x(\d{2,3})(?![\dx])")
NOF = re.compile(r"(?i)(?<![\d.])(?:part\s*|ep(?:isode)?\s*|pt\.?\s*)?(\d{1,2})\s*of\s*(\d{1,2})(?!\d)")
PART = re.compile(r"(?i)\b(?:part|pt|episode|ep)[\s._-]*(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|[ivx]{1,5})\b")
ABSNO = re.compile(r"(?i)(?:^|[\s(-])(?:ep\.?|episode|phase|e)[\s._-]*(\d{2,3})(?:v\d)?(?![\dp])(?:\s+of\s+\d+)?")          # Ep. 07, Phase 07, E07: counted through the whole series
FANSUB = re.compile(r"^\[[^\]]+\]\s*(.+?)\s*(?:-\s*)?(?<![\d.])(\d{2,3})(?:v\d)?(?!\d)(?:\s*-\s*([^\[]+?))?\s*(?=[\[(]|$)")   # [Group] Show - 07 - Title [1080p][CRC]
LEAD = re.compile(r"(?i)^(?:(?:episode|ep)\s*(\d{1,3})\s+-|(\d{2})\s+-)\s+(\S.*)$")
DASHNO = re.compile(r"(?i)^(.+?)(?:\s+S(\d{1,2}))?\s+-\s+(\d{2,3})(?:v\d)?(?:\s+-\s+([^\[]+?))?\s*(?=[\[(]|$)")
SEASON_DIR = re.compile(r"(?i)^(?:season|series|s)[\s._-]*(\d{1,3})$|^(specials?)$")
YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
EXTRA_DIR = re.compile(r"(?i)^(?:(?:\w{1,3}\.\s+)?(?:[^()]*\s)?extras|ops?\s+and\s+eds?|\w+\s+scenes|extras?|bonus.*|features?|featurettes|shorts.*|samples?|trailers?|deleted scenes|behind the scenes|interviews?|menus?)$")
EXTRA_NAME = re.compile(r"(?i)\((?:with\s+)?commentat?r?y\)|(?:^|[\s._-])(?:samples?|trailers?|teaser|extras?|menus?|easter[\s._]egg|deleted[\s._]scenes?|bonus|slideshow|alternate|promo)(?:$|[\s._\-\]\)])")
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
SMALL = set("a an the of and or in on at to for from with by vs is as it".split())


def roman(s):
    v, n, p = dict(i=1, v=5, x=10), 0, 0
    for ch in reversed(s.lower()):
        n += v[ch] if v[ch] >= p else -v[ch]
        p = max(p, v[ch])
    return n


def num(s):
    s = s.lower()
    return int(s) if s.isdigit() else WORDS.get(s) or roman(s)


def spaced(s):
    """Scene.Dots_and_underscores to spaces, but keep a normal sentence's full stops."""
    if s.count(" ") < 2 and re.search(r"[._]\S+[._]", s) or "_" in s and " " not in s:
        s = re.sub(r"(?<=\d)\.(?=\d[.\s]\d)|[._]", " ", s)
    s = re.sub(r"[\u200b-\u200f\ufeff]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def tidy(s):
    s = re.sub(r"\[[^\]]*\]?|\{[^}]*\}?", " ", s)
    s = re.sub(r"\(\s*\)|^\s*[-–—.,]+\s*|\s*[-–—,]+\s*$", " ", s)
    s = re.sub(r"\s+-\s+(?:-\s+)+", " - ", s)
    return re.sub(r"\s+", " ", s).strip(" -–—._")


def key(s):
    s = unicodedata.normalize("NFKD", re.sub("[\u2010-\u2015\u2026]", " ", s or "").replace("\u2019", "")).encode("ascii", "ignore").decode().lower().replace("&", " and ").replace("'", "")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\b(?:the|a|an)\b", " ", s)
    s = re.sub(r"\bpt\b", "part", s)
    return re.sub(r"\s+", " ", " ".join(str(WORDS[w]) if w in WORDS else w for w in s.split())).strip()


def alike(a, b):
    """0..1. Numbers must agree: 'Part 1' is not 'Part 2', however similar the letters are."""
    a, b = key(a), key(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return min(0.5, difflib.SequenceMatcher(None, a, b).ratio())
    return difflib.SequenceMatcher(None, a.replace(" ", ""), b.replace(" ", "")).ratio() * .999


def parse(path, root=None):
    """What a path claims. Every field may be None: a guess is never filled in."""
    stem, ext = os.path.splitext(os.path.basename(path))
    out = dict(show=None, title=None, year=None, season=None, eps=[], part=None, of=None, absolute=False, extra=False, dirs=[], ext=ext.lower(), tagyear=None)
    if root:
        rel = os.path.relpath(os.path.dirname(path), root)
        out["dirs"] = [] if rel == "." else rel.split(os.sep)
    dirs = out["dirs"]
    out["extra"] = any(EXTRA_DIR.match(d) for d in dirs) or bool(EXTRA_NAME.search(stem))
    old = re.fullmatch(r"[^\[\]]+? - (S\d+)?E\d{2,3} - .*[^\]]", stem)       # our own tool of September wrote names like this into "Show (Year)" folders, many of them wrong
    out["hearsay"] = bool(old) and not re.search(r"(?i)\b(480|720|1080|2160)p|x26[45]|hevc|web-?(dl|rip)|blu-?ray|dvdrip", stem) and (not old.group(1) or bool(re.search(r"\((19|20)\d\d\)$", (dirs or [""])[0]) and not re.search(r"\((19|20)\d\d\) - S\d", stem)))
    tag = re.search(r"\[[^\]]*?\b((?:19|20)\d\d)\b[^\]]*\]\s*$", stem)
    if tag:
        out["tagyear"] = int(tag.group(1))
    own = re.match(r"^(.+?) \(([^()]*(?: - |, | \| )[^()]*)\) \[[^\[\]]+\]$", stem)       # a film we named ourselves
    own_year = own and re.search(r"(?:^| - |, | \| )((?:19|20)\d\d)(?= - |, | \| |$)", own.group(2))
    if own_year and not EP.search(stem):
        out["show"], out["year"] = own.group(1), int(own_year.group(1))
        out["folder"] = next((folder_name(d) for d in reversed(dirs)), None)
        if out["folder"] is None:
            del out["folder"]
        return out
    s = SITE.sub("", stem)
    s = spaced(s)
    m = EP.search(s) or XEP.search(s)
    if m:
        out["season"], first = int(m.group(1)), int(m.group(2))
        out["eps"] = [first]
        if m.re is EP and m.group(3):
            more = [int(x) for x in re.findall(r"\d+", m.group(3))]
            if len(more) == 1 and re.match(r"[\s._]*-", m.group(3)) and first < more[0] <= first + 9:
                out["eps"] = list(range(first, more[0] + 1))
            else:
                out["eps"] += [x for x in more if x > first]
        before, after = s[:m.start()], s[m.end():]
        out["title"] = tidy(JUNK.sub("", after)) or None
        s = before
    elif dirs and SEASON_DIR.match(dirs[-1]) and LEAD.match(s):          # Season 1/01 - Rebirth: the folder holds the rest of the number
        m = LEAD.match(s)
        out["season"], out["eps"] = (lambda d: 0 if d.group(2) else int(d.group(1)))(SEASON_DIR.match(dirs[-1])), [int(m.group(1) or m.group(2))]
        out["title"], s = tidy(JUNK.sub("", m.group(3))) or None, ""
    elif DASHNO.match(s) and any(key(DASHNO.match(s).group(1)) == key(folder_name(d)[0]) for d in dirs):      # Planetes - 01: the folder proves where the name ends
        m = DASHNO.match(s)
        out["title"] = tidy(JUNK.sub("", m.group(4) or "")) or None
        if m.group(2):
            out["season"], out["eps"] = int(m.group(2)), [int(m.group(3))]
        else:
            out["part"], out["absolute"] = int(m.group(3)), True
        s = m.group(1)
    elif ABSNO.search(s) or FANSUB.match(s):
        m = ABSNO.search(s)
        if m:
            before, after, no = s[:m.start()], s[m.end():], m.group(1)
        else:
            m = FANSUB.match(s)
            before, after, no = m.group(1), m.group(3) or "", m.group(2)
        out["part"], out["absolute"] = int(no), True
        out["title"] = tidy(JUNK.sub("", after)).strip("'\u2018\u2019 ") or None
        s = re.sub(r"^\[[^\]]+\]\s*", "", before)
    else:
        m = NOF.search(s)
        if m and int(m.group(1)) <= int(m.group(2)):
            out["part"], out["of"] = int(m.group(1)), int(m.group(2))
            out["title"] = tidy(JUNK.sub("", s[m.end():])) or None
            s = s[:m.start()]
        else:
            m = PART.search(s)
            if m:
                out["part"] = num(m.group(1))
                out["title"] = tidy(JUNK.sub("", s[m.end():])) or None
                s = s[:m.start()]
    if out["title"] and not key(out["title"]):
        out["title"] = None
    s = JUNK.sub("", s)
    ys = [y for y in YEAR.finditer(s) if y.start() > 0]
    if ys:
        y = ys[-1]
        if re.match(r"^[\s\)\]}.\-]*$", s[y.end():]) or s[y.start() - 1] in "([{":
            out["year"] = int(y.group(1))
            s = s[:y.start()]
    out["show"] = tidy(s.rstrip("([{ ")) or None
    for d in reversed(dirs):
        sm = SEASON_DIR.match(d)
        if sm:
            if out["season"] is None:
                out["season"] = 0 if sm.group(2) else int(sm.group(1))
            continue
        out["folder"] = folder_name(d)
        break
    return out


def edition(path, root):
    """Remastered, Extended...: another edition is another thing, never a spare copy."""
    rel = os.path.relpath(path, root)
    m = re.search(r"\{edition-([^}]+)\}", rel)
    if m:
        return m.group(1).strip()
    m = re.search(r"(?i)\b(remaster(?:ed)?|extended|uncut|unrated|director'?s[\s._]cut|theatrical|final[\s._]cut|imax|redux|special[\s._]edition)\b", re.sub(r"\b(?:19|20)\d\d\b", "", rel))
    if not m:
        return None
    w = re.sub(r"[\s._]+", " ", m.group(1)).title().replace("'S", "'s")
    return {"Remaster": "Remastered", "Imax": "IMAX", "Directors Cut": "Director's Cut"}.get(w, w)


def folder_name(d):
    d = JUNK.sub("", spaced(SITE.sub("", d)))
    d = re.sub(r"(?i)\{edition-[^}]*\}", "", d)
    y = [m for m in YEAR.finditer(d) if m.start() > 0]
    yr = int(y[-1].group(1)) if y and (d[y[-1].start() - 1] in "([{" or not d[y[-1].end():].strip(" )]}")) else None
    if yr:
        d = d[:y[-1].start()]
    if not yr:                                   # Ergo Proxy 2006 dualaudio HPJ
        d = re.sub(r"(?i)\s+(?:19|20)\d\d\s+(?:dual[\s-]?audio|complete)\b.*$", "", d)
    d = re.sub(r"(?i)\s*[(-]\s*(?:the\s+)?(?:complete|full|animated)\s+(?:series|collection)\b.*$", "", d)
    d = re.sub(r"(?i)[\s._-]+s(?:eason|eries)?[\s._]*\d{1,2}\s*$", "", d)
    return tidy(d.rstrip("([{ ")), yr


# ---- writing names
FULL = str.maketrans({":": None, "?": None, "*": None, '"': "'", "<": None, ">": None, "|": None, "/": "-", "\\": "-"})


def safe(s, limit=200):
    """A name that works on every disk, share, Mac and Windows box."""
    s = re.sub("[\u2010-\u2015]", "-", str(s))
    s = unicodedata.normalize("NFC", str(s)).translate(FULL)
    s = "".join(ch for ch in s if ch >= " " and ch not in "\u200b\u200c\u200d\u200e\u200f\ufeff")
    s = re.sub(r"\s+", " ", s).strip()
    if not re.search(r"\b\w\.\w\.$", s):            # Titan A.E. keeps its dot: a year or details always follow it
        s = s.rstrip(". ")
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)$", s):
        s += "_"
    while len(s.encode()) > limit:
        s = s[:-1].rstrip()
    return s


def runtime(minutes):
    if not minutes:
        return None
    m = int(round(minutes))
    return f"{m // 60}h {m % 60}m" if m >= 60 else f"{m}m"


def group(items, sep, a, b):
    items = [safe(i) for i in items if i not in (None, "", "NA")]
    return f" {a}{sep.join(items)}{b}" if items else ""


def tv_path(i, tech, sep=" - "):
    """Show (Year)/Season 1/Show - S01E01 - Title [res - video - audio] (rating).ext"""
    show = safe(i["show"], 120)
    folder = f"{show} ({i['year']})"
    if i.get("edition"):
        folder += f" {{edition-{safe(i['edition'])}}}"
    sub = "Specials" if i["season"] == 0 else f"Season {i['season']}"
    ep = f"S{i['season']:02d}" + "-".join(f"E{e:02d}" for e in i["eps"])
    title = f" - {safe(i['title'], 110)}" if i.get("title") else ""
    name = f"{show} - {ep}{title}" + group([tech.get("res"), tech.get("video"), tech.get("audio_full")], sep, "[", "]") + group([i.get("rating")], sep, "(", ")")
    return os.path.join(folder, sub, name + tech["ext"])


def movie_path(i, tech, sep=" - "):
    """Film (Year)/Title (genre - year - director - rating - score - runtime) [res - video - audio - channels].ext"""
    t = safe(i["title"], 110)
    name = t + group([i.get("genre"), i["year"], i.get("director"), i.get("rating"), i.get("score"), runtime(i.get("minutes"))], sep, "(", ")") \
        + group([tech.get("res"), tech.get("video"), tech.get("audio"), tech.get("channels")], sep, "[", "]")
    return os.path.join(f"{t} ({i['year']})" + (f" {{edition-{safe(i['edition'])}}}" if i.get("edition") else ""), name + tech["ext"])
