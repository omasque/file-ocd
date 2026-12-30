"""Free, keyless catalogues. TVMaze for series, Wikidata for films, TMDB only with your own key.
Only a title is ever sent. Answers are kept on disk, so a second run asks nothing."""
import hashlib, json, os, re, sqlite3, time, urllib.error, urllib.parse, urllib.request
from .names import alike, key

UA = {"User-Agent": "FileOCD/4 (open-source media renamer)", "Accept": "application/json"}


TMDB, ANILIST = "https://api.themoviedb.org/3/", "https://graphql.anilist.co"


class Offline(Exception):
    pass


class Catalog:
    def __init__(self, db, tmdb=None, offline=False):
        os.makedirs(os.path.dirname(os.path.abspath(db)), exist_ok=True)
        self.c = sqlite3.connect(db, isolation_level=None)
        self.c.execute("CREATE TABLE IF NOT EXISTS web(url TEXT PRIMARY KEY, at REAL, body TEXT)")
        self.tmdb, self.offline, self.last = tmdb, offline, {}

    def get(self, url, gap=0.6, post=None):
        """None means the catalogue answered 'no such thing'. A failed connection raises, so it is never read as 'not found'."""
        name, body, heads = url, None, dict(UA)
        if post is not None:
            post = json.dumps(post, sort_keys=True).encode()
            name, heads["Content-Type"] = url + "#" + hashlib.sha256(post).hexdigest(), "application/json"
        if url.startswith(TMDB):
            heads["Authorization"] = "Bearer " + self.tmdb       # never part of the address, so never stored or logged
        r = self.c.execute("SELECT body FROM web WHERE url=?", (name,)).fetchone()
        if r:
            return json.loads(r[0])
        if self.offline:
            raise Offline(url)
        host = urllib.parse.urlsplit(url).netloc
        for wait in (0, 5, 15, 40):
            time.sleep(max(wait, gap - (time.time() - self.last.get(host, 0)), 0))
            self.last[host] = time.time()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, post, heads), timeout=25) as f:
                    body = json.load(f)
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    body = None
                    break
                if e.code not in (429, 500, 502, 503):
                    raise Offline(f"{host}: {e.code}")
                ask = e.headers.get("Retry-After", "")
                time.sleep(min(int(ask), 120) if ask.isdigit() else 0)
            except (OSError, ValueError):
                pass
        else:
            raise Offline(host)
        self.c.execute("INSERT OR REPLACE INTO web VALUES(?,?,?)", (name, time.time(), json.dumps(body)))
        return body

    # ---- series
    def shows(self, name):
        q = urllib.parse.quote(re.sub(r"[^\w']+", " ", name).strip())      # a stray dash or colon makes the search find nothing
        out = []
        for r in self.get(f"https://api.tvmaze.com/search/shows?q={q}") or []:
            s = r["show"]
            out.append(dict(src="tvmaze", id=s["id"], name=s["name"], year=int(s["premiered"][:4]) if s.get("premiered") else None,
                            ended=int(s["ended"][:4]) if s.get("ended") else None, minutes=s.get("averageRuntime") or s.get("runtime"), kind=s.get("type"),
                            fit=alike(name, s["name"]), imdb=(s.get("externals") or {}).get("imdb")))
        if self.tmdb:
            for r in (self.get(f"{TMDB}search/tv?query={q}", .05) or {}).get("results", [])[:8]:
                y = int(r["first_air_date"][:4]) if r.get("first_air_date") else None
                names = [r["name"], r.get("original_name") or r["name"]]
                twin = next((s for s in out if y and s["year"] and abs(s["year"] - y) <= 1 and any(key(s["name"]) == key(n) for n in names)), None)
                if twin:
                    twin["tmdb"] = r["id"]
                else:
                    out.append(dict(src="tmdb", id=f"t{r['id']}", tmdb=r["id"], name=r["name"], year=y, ended=None, minutes=None, kind="Animation" if 16 in r.get("genre_ids", []) else None,
                                    fit=max(alike(name, n) for n in names), imdb=None))
            for s in out:                                       # TMDB may use quite another name, and then its numbers, which Jellyfin shows, would never be compared
                if s["src"] == "tvmaze" and s["imdb"] and s["fit"] >= .9 and not s.get("tmdb"):
                    found = (self.get(f"{TMDB}find/{s['imdb']}?external_source=imdb_id", .05) or {}).get("tv_results") or []
                    if len(found) == 1:
                        s["tmdb"] = found[0]["id"]
        return out

    def guesses(self, name):
        """Loose candidates for a folder that matches nothing exactly. Never used as proof: decide.prove_folder does that."""
        out = {s["id"]: s for s in self.shows(name)}
        ask = "query($q:String){Page(perPage:6){media(search:$q,type:ANIME){title{romaji english} synonyms}}}"
        found = self.get(ANILIST, 2.2, dict(query=ask, variables=dict(q=name))) or {}
        for m in ((found.get("data") or {}).get("Page") or {}).get("media") or []:
            for t in dict.fromkeys(x for x in (m["title"].get("english"), m["title"].get("romaji")) if x):
                for s in self.shows(t):
                    if s["fit"] >= .9:
                        out.setdefault(s["id"], s)
        return [s for s in out.values() if s["year"]]

    def rating(self, show):
        if not self.tmdb or not show.get("tmdb"):
            return None
        r = {x["iso_3166_1"]: x["rating"] for x in (self.get(f"{TMDB}tv/{show['tmdb']}/content_ratings", .05) or {}).get("results", [])}
        return r.get("US") or r.get("AU") or None

    def episodes(self, show):
        if show.get("src") == "tmdb":
            d = self.get(f"{TMDB}tv/{show['tmdb']}", .05) or {}
            nos, out = [s["season_number"] for s in d.get("seasons", [])], []
            for i in range(0, len(nos), 20):
                r = self.get(f"{TMDB}tv/{show['tmdb']}?append_to_response=" + ",".join(f"season/{n}" for n in nos[i:i + 20]), .05) or {}
                for n in nos[i:i + 20]:
                    out += [dict(season=n, ep=e["episode_number"], name=e["name"] or "", minutes=e.get("runtime"), date=e.get("air_date"), still=("https://image.tmdb.org/t/p/w300" + e["still_path"]) if e.get("still_path") else None) for e in (r.get(f"season/{n}") or {}).get("episodes", [])]
            return out
        eps = self.get(f"https://api.tvmaze.com/shows/{show['id']}/episodes?specials=1") or []
        n = {}
        out = []
        for e in eps:
            num = e.get("number")
            if num is None or e.get("type") == "significant_special":
                n[e["season"]] = n.get(e["season"], 0) + 1
                out.append(dict(season=0, ep=None, name=e["name"], minutes=e.get("runtime"), date=e.get("airdate")))
            else:
                out.append(dict(season=e["season"], ep=num, name=e["name"], minutes=e.get("runtime"), date=e.get("airdate"), still=((e.get("image") or {}).get("original"))))
        return out

    # ---- films
    FILM = {"Q11424", "Q93204", "Q506240", "Q24862", "Q24869", "Q202866", "Q226730", "Q18011172", "Q21191270", "Q5398426", "Q1261214", "Q10590726", "Q20650540", "Q17517379", "Q29168811", "Q336144", "Q28225717"}

    def films(self, title):
        out = self.tmdb_films(title) if self.tmdb else []
        return out or self.wikidata_films(title)

    def tmdb_films(self, title):
        out = []
        for n, r in enumerate((self.get(f"{TMDB}search/movie?query={urllib.parse.quote(title)}", .05) or {}).get("results", [])):
            near = max(alike(title, t) for t in (r["title"], r.get("original_title") or "")) >= .85
            if near or n < 4:                               # the first few may be the same film under another title
                x = self.film(r["id"])
                if x and max(alike(title, t) for t in x["names"]) >= .85:
                    out.append(dict(x, fit=max(alike(title, t) for t in x["names"])))
        return out

    def film(self, ident):
        """One film by its TMDB number, with the other titles it is known by in English."""
        d = self.get(f"{TMDB}movie/{ident}?append_to_response=credits,release_dates,alternative_titles", .05) or {}
        if not d.get("release_date"):
            return None
        other = [t["title"] for t in (d.get("alternative_titles") or {}).get("titles", []) if t["iso_3166_1"] in ("US", "GB", "AU", "CA", "NZ", "IE")]
        rel = {x["iso_3166_1"]: x["release_dates"] for x in (d.get("release_dates") or {}).get("results", [])}
        cert = next((x["certification"] for c in ("US", "AU") for x in rel.get(c, []) if x.get("certification")), None)
        home = int(d["release_date"][:4])
        years = sorted({home} | {int(x["release_date"][:4]) for l in rel.values() for x in l if x.get("type") in (1, 2, 3)})
        crew = [c["name"] for c in (d.get("credits") or {}).get("crew", []) if c["job"] == "Director"]
        while len(", ".join(crew)) > 60 and len(crew) > 1:   # whole names only
            crew.pop()
        return dict(src="tmdb", id=f"t{ident}", title=d["title"], proper=[t for t in (d["title"], d.get("original_title")) if t], names=[n for n in dict.fromkeys((d["title"], d.get("original_title"), *other)) if n],
                    # a film's year is when it was first shown anywhere, festivals included; release_date is often only the cinema date
                    year=min(y for y in years if home - 2 <= y <= home), years=years, director=", ".join(crew) or None, genres=[g["name"] for g in d.get("genres", [])],
                    runs=[float(d["runtime"])] if d.get("runtime") else [], rating=cert if cert not in ("NR", "Not Rated") else None,
                    score=str(round(d["vote_average"] * 10)) if d.get("vote_count", 0) >= 5 else None)

    def film_stills(self, ident, most=12):
        """Pictures from a film without lettering on them: usually real frames."""
        d = self.get(f"{TMDB}movie/{ident[1:]}/images", .05) if self.tmdb and ident[:1] == "t" else None
        return ["https://image.tmdb.org/t/p/w300" + b["file_path"] for b in (d or {}).get("backdrops", []) if not b.get("iso_639_1")][:most]

    def wikidata_films(self, title):
        q = urllib.parse.quote(title)
        hits = (self.get(f"https://www.wikidata.org/w/api.php?action=wbsearchentities&search={q}&language=en&type=item&limit=15&format=json", 1.2) or {}).get("search", [])
        ids = [h["id"] for h in hits if alike(title, h.get("label", "")) >= .85 or alike(title, (h.get("match") or {}).get("text", "")) >= .85]
        out = []
        if ids:
            ent = self.get("https://www.wikidata.org/w/api.php?action=wbgetentities&props=claims|labels|aliases&languages=en&format=json&ids=" + "|".join(ids[:15]), 1.2) or {}
            need = set()
            for e in (ent.get("entities") or {}).values():
                cl = e.get("claims") or {}
                if not ({self._id(c) for c in cl.get("P31", [])} & self.FILM):
                    continue
                years = sorted({int(t[1:5]) for t in (self._time(c) for c in cl.get("P577", [])) if t})
                dirs, gens = [self._id(c) for c in cl.get("P57", [])][:2], [self._id(c) for c in cl.get("P136", [])]
                need |= {x for x in dirs + gens if x}
                mins = [float(a) for a in (self._amount(c) for c in cl.get("P2047", [])) if a]
                names = [e.get("labels", {}).get("en", {}).get("value")] + [a["value"] for a in e.get("aliases", {}).get("en", [])]
                out.append(dict(src="wikidata", id=e["id"], title=names[0] or title, names=[n for n in names if n], year=years[0] if years else None, years=years,
                                dirs=dirs, gens=gens, runs=mins))
            lab = self._labels(need)
            for f in out:
                f["director"] = ", ".join(lab[d] for d in f.pop("dirs") if lab.get(d))[:60] or None
                f["genres"] = [lab[g] for g in f.pop("gens") if lab.get(g)]
                f["fit"] = max((alike(title, n) for n in f["names"]), default=0)
        return out

    def _labels(self, ids):
        ids, out = sorted(i for i in ids if i), {}
        for i in range(0, len(ids), 40):
            r = self.get("https://www.wikidata.org/w/api.php?action=wbgetentities&props=labels&languages=en&format=json&ids=" + "|".join(ids[i:i + 40]), 1.2) or {}
            out.update({k: v.get("labels", {}).get("en", {}).get("value") for k, v in (r.get("entities") or {}).items()})
        return out

    @staticmethod
    def _val(c):
        return (c.get("mainsnak", {}).get("datavalue") or {}).get("value")

    def _id(self, c):
        v = self._val(c)
        return v.get("id") if isinstance(v, dict) else None

    def _time(self, c):
        v = self._val(c)
        return v.get("time") if isinstance(v, dict) and v.get("time", "")[1:5].isdigit() else None

    def _amount(self, c):
        v = self._val(c)
        return v.get("amount", "").lstrip("+") if isinstance(v, dict) and str(v.get("unit", "")).endswith("Q7727") else None
