import os, tempfile, unittest
from fileocd import plan
from fileocd.history import History
from fileocd.names import parse
from fileocd.decide import by_other_copy, lone, swapped


def meta(**k): return dict(dict(ok=True, minutes=50, subs=0, size=1, tags={}, ext=".mkv", w=1280, h=720, res="720p", video="x264", audio="AAC", channels="2.0", audio_full="AAC 2.0", ch=2), **k)
def sure(show, year, s, e, title): return dict(verdict="sure", why="t", id=dict(show=show, year=year, season=s, eps=[e], title=title))
NO = dict(verdict="unsure", why="unsure")


class T(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory(); self.r = os.path.join(self.t.name, "TV"); os.mkdir(self.r)
    def tearDown(self): self.t.cleanup()

    def lib(self, files, exact=(), same=(True, "same")):
        f = {}
        for rel, v in files.items():
            p = os.path.join(self.r, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as x: x.write(rel)
            if v: f[p] = dict(parse=parse(p, self.r), meta=v[1] if isinstance(v, tuple) else meta(), verdict=v[0] if isinstance(v, tuple) else v)
        r = plan.build(self.r, "tv", f, [[os.path.join(self.r, x) for x in g] for g in exact], lambda *a: same)
        rel = lambda p: os.path.relpath(p, self.r)
        return {rel(m["src"]): rel(m["dst"]) for m in r["moves"]}, {rel(k): v for k, v in r["left"].items()}, r

    def test_buried_and_loose_files_come_to_the_right_level(self):
        mv, _, r = self.lib({"TV/TV/Show/Season 01/a.mkv": sure("Show", 2010, 1, 1, "A"), "TV/TV/Show/Season 01/a.en.srt": None, "show.s01e02.mkv": sure("Show", 2010, 1, 2, "B"), "SHOW (2010)/s1/c.mkv": sure("Show", 2010, 1, 3, "C")})
        self.assertEqual({os.path.dirname(d) for d in mv.values()}, {"Show (2010)/Season 1"}); self.assertEqual(len(mv), 4)
        self.assertEqual(mv["TV/TV/Show/Season 01/a.en.srt"], "Show (2010)/Season 1/Show - S01E01 - A [720p - x264 - AAC 2.0].en.srt")
        h = History(os.path.join(self.t.name, "d", "h.db"), [self.r]); _, done, ref = h.apply(r["moves"], "t"); self.assertEqual((len(done), ref), (4, []))
        self.assertEqual(sorted(x.casefold() for x in os.listdir(self.r)), ["_fileocd", "show (2010)"]); self.assertEqual(h.undo()[0][1:], (4, [])); h.c.close()
        self.assertTrue(os.path.exists(os.path.join(self.r, "TV/TV/Show/Season 01/a.en.srt")))

    def test_unsure_is_untouched_and_folder_is_not_split(self):
        mv, left, _ = self.lib({"Old Name/a.mkv": sure("Show", 2010, 1, 1, "A"), "Old Name/b.mkv": NO}); self.assertEqual(mv, {}); self.assertEqual(len(left), 2)
        mv, left, _ = self.lib({"Show (2010)/a.mkv": sure("Show", 2010, 1, 1, "A"), "Show (2010)/b.mkv": NO}); self.assertEqual(list(mv), ["Show (2010)/a.mkv"])

    def test_mostly_proven_goes_and_the_unsure_stay(self):
        fs = {f"Old Name/{i}.mkv": sure("Show", 2010, 1, i, f"T{i}") for i in range(1, 5)}; fs.update({"Old Name/8.mkv": NO, "Old Name/9.mkv": NO})
        mv, left, _ = self.lib(fs); self.assertEqual(sorted(mv), [f"Old Name/{i}.mkv" for i in range(1, 5)]); self.assertEqual(sorted(left), ["Old Name/8.mkv", "Old Name/9.mkv"])
        fs["Old Name/7.mkv"] = NO; mv, left, _ = self.lib(fs); self.assertEqual(mv, {}); self.assertIn("4 known here and 3 not", left["Old Name/1.mkv"])

    def test_identical_copies(self):
        mv, _, _ = self.lib({"X/Season 1/a.mkv": sure("Show", 2010, 1, 1, "A"), "Y/deep/er/a.mkv": NO}, [["X/Season 1/a.mkv", "Y/deep/er/a.mkv"]])
        self.assertEqual(mv["Y/deep/er/a.mkv"], "_Duplicates/Y/deep/er/a.mkv"); self.assertTrue(mv["X/Season 1/a.mkv"].startswith("Show (2010)/"))
        mv, left, _ = self.lib({"Patlabor - S01E01 - One.mkv": NO, "Redline (2009).mkv": NO}, [["Patlabor - S01E01 - One.mkv", "Redline (2009).mkv"]]); self.assertNotIn("Redline (2009).mkv", mv); self.assertIn("nothing proves", left["Redline (2009).mkv"])

    def test_best_copy_kept_only_when_same_programme(self):
        fs = {"A/a.mkv": (sure("Show", 2010, 1, 1, "A"), meta(size=9)), "B/a.mkv": (sure("Show", 2010, 1, 1, "A"), meta(w=1920, h=800, res="1080p", video="x265", size=5))}
        mv, _, _ = self.lib(fs); self.assertEqual(mv["A/a.mkv"], "_Duplicates/A/a.mkv"); self.assertIn("1080p", mv["B/a.mkv"])
        mv, left, _ = self.lib(fs, same=(False, "different")); self.assertEqual(mv, {}); self.assertEqual(len(left), 2)

    def test_a_set_is_not_broken_up_for_spares(self):          # Turn A Gundam: 13 of 50 would have left for a pack that itself stayed put
        hd = lambda v: (v, meta(w=1920, h=1080, res="1080p")); S = lambda e: sure("Show", 2010, 1, e, "E%d" % e)
        mv, left, _ = self.lib({"Show (2010)/Season 1/1.mkv": S(1), "Show (2010)/Season 1/2.mkv": S(2), "Pack/a/1.mkv": hd(S(1)), "Pack/a/x.mkv": NO})
        self.assertFalse([d for d in mv.values() if d.startswith("_Dup")]); self.assertEqual(set(mv), {"Show (2010)/Season 1/1.mkv", "Show (2010)/Season 1/2.mkv"})
        mv, left, _ = self.lib({"Show (2010)/Season 1/1.mkv": hd(S(1)), "Old/a/1.mkv": S(1), "Old/a/x.mkv": NO}); self.assertFalse([d for d in mv.values() if d.startswith("_Dup")]); self.assertIn("gap", left["Old/a/1.mkv"])
        mv, _, _ = self.lib({"Show (2010)/Season 1/1.mkv": hd(S(1)), "Show (2010)/Season 1/2.mkv": hd(S(2)), "Old/a/1.mkv": S(1), "Old/a/2.mkv": S(2)}); self.assertEqual(sum(d.startswith("_Dup") for d in mv.values()), 2)

    def test_proof_outweighs_a_name(self):                     # "Gundam (1979)" 1-12 were Iron-Blooded Orphans, known by pictures
        weak = dict(sure("Old", 1979, 1, 1, "Rising"), verdict="tidy"); mv, _, _ = self.lib({"Old (1979)/01.mkv": weak, "ibo/01.mkv": sure("New", 2015, 1, 1, "Iron")}, [["Old (1979)/01.mkv", "ibo/01.mkv"]])
        self.assertTrue(mv["ibo/01.mkv"].startswith("New (2015)/")); self.assertTrue(mv["Old (1979)/01.mkv"].startswith("_Duplicates/"))

    def test_known_by_another_copy(self):
        f = lambda n, v: dict(parse=parse("/r/" + n, "/r"), meta=meta(), verdict=v); a, b, c = "/r/Show Wing/1.mkv", "/r/Wing HD/[EG]Wing_HD_01.mkv", "/r/Other/[EG]Other_Thing_01.mkv"
        files = {a: f("Show Wing/Show Wing - S01E01.mkv", sure("Show Wing", 1995, 1, 1, "Star")), b: f("Wing HD/[EG]Wing_HD_01_[EE0BB2B9].mkv", NO), c: f("Other/[EG]Other_Thing_01_[EE0BB2B9].mkv", NO)}
        r = dict(by_other_copy(files, lambda *x: (True, ""))); self.assertEqual(list(r), [b]); self.assertEqual(r[b]["id"]["title"], "Star"); self.assertEqual(dict(by_other_copy(files, lambda *x: (False, ""))), {})
        t = dict(sure("Show Wing", 1995, 1, 1, "Star"), verdict="tidy", why="47 of 49 titles in this folder match the series in order; number and length fit"); files[a]["verdict"] = t     # Gundam Wing: a whole set in order counts, and lends no more than it has
        r = dict(by_other_copy(files, lambda *x: (True, ""))); self.assertEqual(list(r), [b]); self.assertEqual(r[b]["verdict"], "tidy")
        files[a]["verdict"] = dict(t, why="name, number and length agree"); self.assertEqual(dict(by_other_copy(files, lambda *x: (True, ""))), {})

    def test_other_copies_are_found_by_the_old_number(self):    # Turn A Gundam 26 is 2x01 for Jellyfin, but every copy still says 26
        f = lambda n, v: dict(parse=parse("/r/" + n, "/r"), meta=meta(), verdict=v); a, b, c = "/r/Turn/26.avi", "/r/Turn HD/S01E26.mkv", "/r/Turn HD/S01E01.mkv"
        files = {a: f("Turn/Turn - E26 - X.avi", dict(sure("Turn", 1999, 2, 1, "X"), was=(1, 26))), b: f("Turn HD/Turn (S01E26).mkv", NO), c: f("Turn HD/Turn (S01E01).mkv", NO)}
        r = dict(by_other_copy(files, lambda *x: (True, ""))); self.assertEqual({p: (v["id"]["season"], v["id"]["eps"], v["was"]) for p, v in r.items()}, {b: (2, [1], (1, 26))})

    def test_a_lone_first_episode_proves_nothing(self):         # Edge of War "Hitler's False Flag" was about Panama
        t = lambda n, e=1, **k: dict(verdict=dict(sure(n, 2012, 1, e, "A"), verdict="tidy", witnesses=["name", "number", "length"], **k)); on = t("C"); on["verdict"]["witnesses"].append("series title on screen")
        f = {"a": t("A"), "b1": t("B"), "b3": t("B", 3), "c": on, "d": dict(verdict=sure("D", 2012, 1, 1, "A")), "e": t("E", 2), "n": dict(verdict=NO)}
        self.assertEqual(set(dict(lone(f))), {"a"}); self.assertEqual(dict(lone(f))["a"]["verdict"], "unsure")

    def test_two_episodes_swapped(self):                        # 08th MS Team: the 1080p copy has 1 and 2 the wrong way round
        T = ["War for Two", "Gundams in the Jungle", "Time Limit"]; files, true = {}, {}
        for d in "abc":
            for e in (1, 2, 3): p = f"/r/{d}/{e}.mkv"; files[p] = dict(parse=dict(extra=None), meta=meta(), verdict=sure("Team", 1996, 1, e, T[e - 1])); true[p] = {1: 2, 2: 1}.get(e, e) if d == "a" else e
        same, right = lambda a, b, *m: (true[a] == true[b], ""), lambda p, k, ep, r: true[p] == ep
        r = dict(swapped(files, same, right)); self.assertEqual({p: v["id"]["eps"] for p, v in r.items()}, {"/r/a/1.mkv": [2], "/r/a/2.mkv": [1]}); self.assertEqual(r["/r/a/1.mkv"]["id"]["title"], T[1])
        self.assertEqual(dict(swapped(files, same, lambda *x: None)), {}); self.assertEqual(dict(swapped(files, same, lambda *x: False)), {})      # no picture, no change
        self.assertEqual(dict(swapped({p: f for p, f in files.items() if "/c/" not in p}, same, right)), {})                                      # one against one proves nothing
        true["/r/a/2.mkv"] = 9; self.assertEqual(dict(swapped(files, same, right)), {})

    def test_info_file_that_lies_is_set_aside(self):            # an old .nfo said Patlabor was Attack on Titan, and Jellyfin believed it
        def go(kind, files, nfo):
            for rel, t in nfo.items():
                p = os.path.join(self.r, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(t)
            f = {}
            for rel, v in files.items():
                p = os.path.join(self.r, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(rel); f[p] = dict(parse=parse(p, self.r), meta=meta(), verdict=v)
            return {os.path.relpath(m["src"], self.r): (m["kind"], os.path.relpath(m["dst"], self.r)) for m in plan.build(self.r, kind, f, [], lambda *a: (True, ""))["moves"]}
        ep = lambda t, s, e: f"<episodedetails><title>{t}</title><season>{s}</season><episode>{e}</episode></episodedetails>"
        r = go("tv", {"Show/a.mkv": sure("Show", 2010, 1, 1, "Alpha"), "Show/b.mkv": sure("Show", 2010, 1, 2, "Beta")},
               {"Show/a.nfo": ep("Shingeki - 14", 1, 1), "Show/a-thumb.jpg": "x", "Show/a.en.srt": "x", "Show/b.nfo": ep("Beta", 1, 2), "Show/b-thumb.jpg": "x", "Show/tvshow.nfo": "<tvshow><title>Other Thing</title></tvshow>"})
        self.assertEqual({k for k, v in r.items() if v[0] == "info"}, {"Show/a.nfo", "Show/a-thumb.jpg", "Show/tvshow.nfo"}); self.assertEqual(r["Show/a.nfo"][1], "_Duplicates/Show/a.nfo")
        self.assertEqual({k for k, v in r.items() if v[0] == "companion"}, {"Show/a.en.srt", "Show/b.nfo", "Show/b-thumb.jpg"})

    def test_info_file_of_a_film(self):
        i = dict(title="Belluscone - Una storia siciliana", year=2014); p = os.path.join(self.r, "x.nfo")
        def says(t): open(p, "w").write(t); return plan.misleads(p, i, "movie")
        self.assertIsNone(says("<movie><title>Belluscone: A Sicilian Story</title><year>2014</year><tmdbid>290643</tmdbid></movie>")); self.assertEqual(says("<movie><title>The Avengers</title><year>2014</year><tmdbid></tmdbid><x>24428</x></movie>"), "The Avengers"); self.assertEqual(says("<movie><title>The Avengers</title><year>2012</year><tmdbid>24428</tmdbid></movie>"), "The Avengers (2012)")
        self.assertTrue(says("<movie><title>Belluscone - Una Storia Siciliana</title><year>2019</year><tmdbid>1</tmdbid></movie>"))          # a namesake: Off the Rails 2003 and 2016
        self.assertTrue(says("<movie><title>Belluscone.2014.XviD-CRiMSON</title></movie>")); self.assertIsNone(says("ripped by CRiMSON")); self.assertIsNone(says("<movie><title>Belluscone - Una Storia Siciliana</title></movie>"))

    def test_never_onto_a_file_that_stays(self):
        d = "Show (2010)/Season 1/Show - S01E01 - A [720p - x264 - AAC 2.0].mkv"
        mv, left, _ = self.lib({d: NO, "z/a.mkv": sure("Show", 2010, 1, 1, "A")}); self.assertEqual(mv, {}); self.assertIn("already has", left["z/a.mkv"])

    def test_one_folder_one_spelling(self):
        mv, _, _ = self.lib({"SHOW (2010)/Season 1/s01e09.mkv": NO, "SHOW (2010)/Season 1/a.mkv": sure("Show", 2010, 1, 1, "A"), "x.mkv": sure("Show", 2010, 1, 2, "B")})
        self.assertEqual({os.path.dirname(d) for d in mv.values()}, {"SHOW (2010)/Season 1"})
        mv, _, _ = self.lib({"other (2011)/a.mkv": sure("Other", 2011, 1, 1, "A")}); self.assertIn("Other (2011)/Season 1", {os.path.dirname(d) for d in mv.values()})

    def test_file_is_spelled_like_its_folder(self):             # the catalogue says "Turn a Gundam"
        mv, _, _ = self.lib({"Turn A Gundam (1999)/Season 1/x.mkv": NO, "in/1.mkv": sure("Turn a Gundam", 1999, 1, 2, "Moon")})
        self.assertEqual(mv["in/1.mkv"], "Turn A Gundam (1999)/Season 1/Turn A Gundam - S01E02 - Moon [720p - x264 - AAC 2.0].mkv")

    def test_season_folder_is_not_split(self):
        mv, _, _ = self.lib({"Show (2010)/Season 01/x.mkv": NO, "Show (2010)/Season 01/a.mkv": sure("Show", 2010, 1, 1, "A")}); self.assertEqual({os.path.dirname(d) for d in mv.values()}, {"Show (2010)/Season 01"})
        mv, _, _ = self.lib({"Two (2010)/Season 01/a.mkv": sure("Two", 2010, 1, 1, "A")}); self.assertIn("Two (2010)/Season 1", {os.path.dirname(d) for d in mv.values()})

    def test_an_episode_called_final_cut_is_no_edition(self):
        mv, _, _ = self.lib({"Batman Beyond/Season 2/09 - Final Cut.mkv": sure("Batman Beyond", 1999, 2, 9, "Final Cut")})
        self.assertTrue(next(iter(mv.values())).startswith("Batman Beyond (1999)/Season 2/"))

    def test_editions_are_not_spare_copies(self):
        mv, left, _ = self.lib({"Show (2010) {edition-Remastered}/Season 1/a.mkv": (sure("Show", 2010, 1, 1, "A"), meta(w=1920, h=1080, res="1080p")), "Show (2010)/Season 1/a.mkv": sure("Show", 2010, 1, 1, "A")})
        self.assertEqual({d.split("/")[0] for d in mv.values()}, {"Show (2010) {edition-Remastered}", "Show (2010)"}); self.assertEqual(left, {})
        fr = [1 << i | 1 << (i + 9) for i in range(12)]; ok, why = plan.same_programme("a", "b", meta(), meta(w=960), fr, [~x & (1 << 256) - 1 for x in fr]); self.assertFalse(ok); self.assertIn("another shape", why)

    def test_stray_goes_back_to_its_own_set(self):               # the real World at War case
        hd, sd, old = meta(res="1080p", video="x265"), meta(audio="AC3"), meta(res="480p", video="XviD")
        def files(m): return {"W (1973)/Season 1/a.mkv": (sure("W", 1973, 1, 6, "Banzai"), sd), "W (1973) {edition-Remastered}/Season 1/b.mkv": (sure("W", 1973, 1, 2, "Distant War"), hd),
                              "Banzai (2023)/Season 01/x.mkv": (dict(sure("W", 1973, 1, 6, "Banzai"), orphan=True, candidate="W S01E06"), m)}
        mv, _, _ = self.lib(files(hd)); self.assertTrue(mv["Banzai (2023)/Season 01/x.mkv"].startswith("W (1973) {edition-Remastered}/Season 1/W - S01E06 - Banzai"))
        self.assertNotIn("_Duplicates", " ".join(mv.values()))
        mv, left, _ = self.lib(files(old)); self.assertNotIn("Banzai (2023)/Season 01/x.mkv", mv); self.assertIn("which set", left["Banzai (2023)/Season 01/x.mkv"])

    def test_same_bytes_two_series(self):                        # Gundam (1979) E01 was really Iron-Blooded Orphans 01
        a, b = "Gundam (1979)/Gundam - E01 - Rising.mkv", "ibo/[HS] Iron-Blooded Orphans - 01 [720p].mkv"
        mv, left, _ = self.lib({a: dict(sure("Gundam", 1979, 1, 1, "Rising"), verdict="tidy"), b: NO}, [[a, b]]); self.assertEqual(mv, {}); self.assertEqual(set(left), {a, b})

    def test_other_language_is_not_a_spare(self):
        mv, left, _ = self.lib({"S (2010)/Season 1/a.mkv": (sure("S", 2010, 1, 1, "A"), meta(w=1920, h=1080, res="1080p", langs=["jpn"])), "x/b.mkv": (sure("S", 2010, 1, 1, "A"), meta(langs=["eng", "jpn"]))})
        self.assertIn("only this one has eng", left["x/b.mkv"]); self.assertNotIn("x/b.mkv", mv)

    def test_buried_show_with_extras(self):
        mv, left, _ = self.lib({"Pack 1/1a. Zeta (1985)/Zeta - Ep. 01 - A.mkv": sure("Zeta", 1985, 1, 1, "A"), "Pack 1/1a. Zeta (1985)/Extras/op.mkv": NO, "Pack 1/2. Movie/m.mkv": NO})
        self.assertEqual(mv["Pack 1/1a. Zeta (1985)/Zeta - Ep. 01 - A.mkv"].split("/")[0], "Zeta (1985)"); self.assertEqual(mv["Pack 1/1a. Zeta (1985)/Extras/op.mkv"], "Zeta (1985)/Extras/op.mkv"); self.assertIn("Pack 1/2. Movie/m.mkv", left)

    def test_byte_compare(self):
        a, b, c, z, y = (os.path.join(self.r, n) for n in "abczy"); big = bytearray(os.urandom(6 << 20))
        for n, data in ((a, big), (b, big), (z, bytes(6 << 20)), (y, bytes(6 << 20))):
            with open(n, "wb") as f: f.write(data)
        big[1700001] ^= 1
        with open(c, "wb") as f: f.write(big)
        self.assertEqual(plan.find_identical([a, b, c, z, y]), [[a, b]])


if __name__ == "__main__": unittest.main()
