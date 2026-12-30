from unittest import mock
import unittest
from fileocd import pictures
from fileocd.decide import decide_tv, decide_movie, seen, old_tag, index, kin, prove_folder, brothers
from fileocd.names import parse, alike


class Cat:
    """The World at War, two series called Full Swing, and films that share a name."""
    S = [dict(id=1, name="The World at War", year=1973, minutes=60), dict(id=2, name="Full Swing", year=1996, minutes=30), dict(id=3, name="Full Swing", year=2023, minutes=45),
         dict(id=4, name="Nuclear Secrets", year=2007, minutes=60)]
    E = {1: [(1, 1, "A New Germany (1933 - 1939)"), (1, 5, "Barbarossa (June - December 1941)"), (1, 7, "On Our Way: U.S.A. (1939 - 1942)"), (1, 26, "Remember")],
         2: [(1, 3, "Eric Sykes, Jan Harvey and Henry Cooper")], 3: [(1, 3, "Money or Legacy")], 4: [(1, 1, "The Spy from Moscow"), (1, 2, "Superspy")]}
    F = [dict(id="a", title="The Trap", names=["The Trap"], year=2007, years=[2007], director="A", genres=["documentary film"], runs=[180.]), dict(id="b", title="The Trap", names=["The Trap"], year=1966, years=[1966], director="B", genres=[], runs=[105.]),
         dict(id="c", title="Roving Mars", names=["Roving Mars"], year=2006, years=[2006], director="George Butler", genres=["documentary film"], runs=[40.])]
    def shows(self, n): return [dict(s, fit=alike(n, s["name"])) for s in self.S]
    def episodes(self, s): return [dict(season=a, ep=b, name=c, minutes=s["minutes"]) for a, b, c in self.E[s["id"]]]
    def films(self, n): return [dict(f, fit=alike(n, f["title"])) for f in self.F]


def meta(minutes, title="", ok=True): return dict(ok=ok, minutes=minutes, tags={"title": title} if title else {}, subs=0)
def tv(path, m, scr=()): return decide_tv(parse("/r/" + path, "/r"), m, list(scr), Cat())
def film(path, m, scr=()): return decide_movie(parse("/r/" + path, "/r"), m, list(scr), Cat(), path.rsplit("/")[-1].rsplit(".", 1)[0])


class T(unittest.TestCase):
    W = "The World at War (1973)/Season 01/The World at War (1973) - "

    def test_title_inside_contradicts_name(self):                  # the real September mistake
        r = tv(self.W + "S01E05 - Barbarossa (June–December 1941).mkv", meta(80, "The World at War Special - Hitler's Germany: Total War (1939 - 1945)"))
        self.assertEqual(r["verdict"], "unsure"); self.assertTrue(r["conflict"])
        r = tv(self.W + "S01E01 - A New Germany (1933–1939).mkv", meta(55, "The World at War - On Our Way: U.S.A. (1939 - 1942)")); self.assertEqual(r["verdict"], "unsure")

    def test_agreement(self):
        r = tv(self.W + "S01E05 - Barbarossa (June–December 1941).mkv", meta(54, "The World at War - Barbarossa: (June - December 1941)")); self.assertEqual(r["verdict"], "sure"); self.assertEqual(r["id"]["eps"], [5])
        self.assertEqual(tv(self.W + "S01E26 - Remember.mkv", meta(54))["verdict"], "tidy"); self.assertEqual(tv(self.W + "S01E26 - Remember.mkv", meta(20))["verdict"], "unsure")

    def test_made_up_year_is_corrected_only_with_two_witnesses(self):
        n = "BBC - Nuclear Secrets Nzb (1964)/Season 01/BBC - Nuclear Secrets Nzb (1964) - S01E02 - Nuclear Secrets - Superspy.mkv"
        self.assertEqual(tv(n, meta(58, "Nuclear Secrets - e02 - Superspy"))["id"]["year"], 2007)

    def test_two_series_one_name(self):
        r = tv("Full Swing (1996)/Season 1/Full Swing - S01E03 - Eric Sykes, Jan Harvey and Henry Cooper.mkv", meta(44)); self.assertEqual(r["verdict"], "unsure")
        r = tv("Full Swing (1996)/Season 1/Full Swing - S01E03 - Eric Sykes, Jan Harvey and Henry Cooper.mkv", meta(44), ["MONEY OR LEGACY"]); self.assertEqual(r["verdict"], "unsure")

    def test_number_alone_is_not_enough(self):
        self.assertEqual(tv(self.W + "S01E05.mkv", meta(54))["verdict"], "unsure"); self.assertEqual(tv(self.W + "S01E05.mkv", meta(54), ["BARBAROSSA June-December 1941"])["verdict"], "sure")

    def test_episode_posing_as_a_series(self):                    # September made about 14 of these
        k = index([(dict(Cat.S[0], fit=1), Cat().episodes(Cat.S[0]))]); q = lambda n, m, scr=(): decide_tv(parse("/r/" + n, "/r"), m, list(scr), Cat(), known=k)
        n = "A New Germany (2023)/Season 01/A New Germany (2023) - S01E01 - A1.mkv"
        r = q(n, meta(54)); self.assertEqual(r["verdict"], "unsure"); r = q(n, meta(54), ["THE WORLD AT WAR"]); self.assertEqual((r["verdict"], r["id"]["eps"], r["id"]["year"]), ("sure", [1], 1973))
        self.assertEqual(q(n, meta(20), ["THE WORLD AT WAR"])["verdict"], "unsure"); self.assertEqual(q(n, meta(54), ["A NEW GERMANY"])["verdict"], "unsure")
        two = index([(dict(Cat.S[0], fit=1), Cat().episodes(Cat.S[0])), (dict(Cat.S[0], id=99, fit=1), Cat().episodes(Cat.S[0]))]); self.assertEqual(two, {})

    def test_too_old_to_be_that(self):                          # Warrior (2019) was really a World at War special, made in 2017
        n = "Full Swing (2023)/Season 01/Full Swing (2023) - S01E03 - Money or Legacy.mkv"; m = lambda when: dict(meta(44), tags={"creation_time": when})
        for when, want in (("2017-04-02T08:25:50.000000Z", "unsure"), ("2023-03-01T08:25:50Z", "tidy"), ("1904-01-01T00:00:00Z", "tidy"), ("1970-01-01T00:00:00Z", "tidy"), ("rubbish", "tidy")):
            self.assertEqual(tv(n, m(when))["verdict"], want, when)
        self.assertIn("made in 2005", tv("Nuclear Secrets (2007)/Season 01/Nuclear Secrets (2007) - S01E02 - Superspy.mkv", dict(meta(58), tags={"creation_time": "2005-04-02T08:25:50Z"}))["why"])
        f = "Roving Mars (2006)/Roving Mars.mkv"
        self.assertEqual(film(f, dict(meta(40), tags={"creation_time": "2009-01-01T00:00:00Z"}))["verdict"], "sure"); self.assertEqual(film(f, dict(meta(40), tags={"creation_time": "2003-01-01T00:00:00Z"}))["verdict"], "unsure")

    def test_a_title_proves_nothing_between_namesakes(self):       # Africa (2001) "Savanna Homecoming" was recorded the night Africa (2013) began
        class C(Cat):
            S = [dict(id=1, name="Africa", year=2001, minutes=60), dict(id=2, name="Africa", year=2013, minutes=60)]; E = {1: [(1, 1, "Savanna Homecoming")], 2: [(1, 1, "Kalahari")]}
        n = "Africa (2001)/Season 01/Africa (2001) - S01E01 - Savanna Homecoming.mkv"; go = lambda mins=59, scr=(), when="", **k: decide_tv(dict(parse("/r/" + n, "/r"), **k), dict(meta(mins), tags={"creation_time": when}), list(scr), C())
        self.assertIn("2013", go()["why"]); self.assertEqual(go(when="2013-01-02T22:06:55Z")["verdict"], "unsure"); self.assertEqual(go(proven=dict(C.S[0], proof="titles in order"))["verdict"], "unsure")
        self.assertEqual(go(scr=["SAVANNA HOMECOMING"])["verdict"], "sure"); self.assertEqual(go(when="2005-01-02T22:06:55Z")["verdict"], "tidy"); self.assertEqual(go(scr=["KALAHARI"])["verdict"], "unsure")

    def test_other_catalogue_has_another_name(self):            # "Lupin III" is "Lupin the 3rd" in TMDB, so its other numbering went unseen and Jellyfin showed 18 wrong titles
        import tempfile, os
        from fileocd.catalog import Catalog
        with tempfile.TemporaryDirectory() as d:
            c = Catalog(os.path.join(d, "c.db"), "k")
            c.get = lambda url, *a, **k: [dict(show=dict(id=1, name="Lupin III", premiered="1971-10-24", externals=dict(imdb="tt9")))] if "tvmaze" in url else dict(tv_results=[dict(id=31572)]) if "find/tt9" in url else dict(results=[dict(id=31572, name="Lupin the 3rd", first_air_date="1971-10-24")])
            self.assertEqual([s["tmdb"] for s in c.shows("Lupin III") if s["src"] == "tvmaze"], [31572])

    def test_two_catalogues_two_numbers(self):                  # Jellyfin showed Modern Marvels "Copper" as "Water"
        class C(Cat):
            S = [dict(id=1, name="Modern Marvels", year=1993, minutes=45, tmdb=6145)]; N = {None: 35, "tmdb": 37}
            def episodes(self, s): return [dict(season=13, ep=self.N[s.get("src")], name="Copper", minutes=45), dict(season=13, ep=33, name="Bricks", minutes=45)] + ([dict(season=13, ep=1, name="Bonus", minutes=45)] if s.get("src") else [])
        go = lambda n: decide_tv(parse("/r/Modern Marvels (1993)/Modern Marvels (1993) - " + n, "/r"), meta(45), [], C())
        self.assertIn("number this series differently", go("S13E35 - Copper.mkv")["why"]); self.assertEqual(go("S13E33 - Bricks.mkv")["verdict"], "tidy")

    def test_number_of_the_catalogue_jellyfin_uses(self):       # Sealab "I, Robot" is 1x02 in one catalogue and 1x01 in TMDB and in the file's name
        class C(Cat):
            S = [dict(id=1, name="Sealab", year=2000, minutes=12, tmdb=5)]; A = ["Radio Free", "I, Robot", "Happy Cake"]; B = ["I, Robot", "Happy Cake", "Radio Free", "Bonus"]
            def episodes(self, s): return [dict(season=1, ep=i, name=n, minutes=12) for i, n in enumerate(self.B if s.get("src") else self.A, 1)]
        go = lambda n, m=12, **k: decide_tv(dict(parse("/r/Sealab (2000)/Sealab (2000) - " + n, "/r"), **k), meta(m), [], C())
        r = go("S01E01 - I, Robot.mkv"); self.assertEqual((r["verdict"], r["id"]["eps"], r["id"]["title"]), ("tidy", [1], "I, Robot"))
        self.assertEqual(go("S01E02 - I, Robot.mkv")["verdict"], "unsure"); self.assertEqual(go("S01E03 - I, Robot.mkv")["verdict"], "unsure"); self.assertEqual(go("S01E01 - I, Robot.mkv", 30)["verdict"], "unsure")
        k = dict(proven=dict(C.S[0], proof="pictures", seen=True)); self.assertEqual(go("S01E02 - I, Robot.mkv", **k)["id"]["eps"], [1])      # the other catalogue's number, in a folder that is proven
        self.assertEqual(go("S01E03 - I, Robot.mkv", **k)["verdict"], "unsure")

    def test_what_the_inside_title_does_not_say(self):          # a disc's label is no episode title, and the same number with other words is another translation
        k = dict(proven=dict(Cat.S[0], proof="pictures", seen=True)); go = lambda t, **k: decide_tv(dict(parse("/r/" + self.W + "S01E05 - Barbarossa (June–December 1941).mkv", "/r"), **k), meta(54, t), [], Cat())["verdict"]
        self.assertEqual(go("The World at War Season 1 - Disc 2"), "tidy"); self.assertEqual(go("The World at War: Invasion Disc 2"), "tidy"); self.assertEqual(go("The World at War P1 S01E05"), "tidy")
        self.assertEqual(go("The World at War - 05 - Attack on the Soviet Union", **k), "sure"); self.assertEqual(go("The World at War - 05 - Attack on the Soviet Union"), "unsure")
        self.assertEqual(go("The World at War - 04 - Attack on the Soviet Union", **k), "unsure"); self.assertEqual(go("The World at War - Attack on the Soviet Union", **k), "unsure")

    def test_names_of_the_old_tool_prove_nothing(self):         # "X-Men - E03 - Armor - Awakening.mkv" was X-Men: Evolution; one of a proven NieR folder was Clone High
        n = "The World at War (1973)/The World at War - E05 - Barbarossa.mkv"; k = dict(proven=dict(Cat.S[0], proof="pictures", seen=True)); go = lambda t="", scr=(), n=n, **k: decide_tv(dict(parse("/r/" + n, "/r"), season=1, eps=[5], part=None, **k), meta(54, t), list(scr), Cat())
        self.assertEqual(go(**k)["verdict"], "unsure"); self.assertIn("earlier tool", go(**k)["why"]); self.assertEqual(go(looked_at="Full Swing (1996)", **k)["verdict"], "unsure")
        for r in (go(looked_at="The World at War (1973)", **k), go("The World at War - Barbarossa"), go(scr=["BARBAROSSA June-December 1941"]), go("The World at War - 05", **k), go(n="The.World.at.War.S01.DVDRip/The World at War - S01E05 - Barbarossa.mkv", **k)):
            self.assertIn(r["verdict"], ("sure", "tidy"))
        for tidy in ("The World at War (1973)/Season 1/The World at War - S01E05 - Barbarossa.mkv", n.replace("E05", "S01E05")):         # three "Samurai Champloo - S01E07 - A Risky Racket.avi" were Samurai Jack
            self.assertEqual(go(n=tidy, **k)["verdict"], "unsure"); self.assertIn(go(n=tidy, looked_at="The World at War (1973)", **k)["verdict"], ("sure", "tidy"))

    def test_odd_length_in_a_proven_folder(self):               # Love, Death & Robots: 7 to 21 minutes an episode
        k = dict(proven=dict(Cat.S[0], proof="pictures", seen=True)); go = lambda n, m, t="", **k: decide_tv(dict(parse("/r/" + self.W + n, "/r"), **k), meta(m, t), [], Cat())["verdict"]
        self.assertEqual(go("S01E26 - Remember.mkv", 38, **k), "sure"); self.assertEqual(go("S01E26 - Remember.mkv", 38), "unsure"); self.assertEqual(go("S01E26.mkv", 38, **k), "unsure"); self.assertEqual(go("S01E26 - Remember.mkv", 20, **k), "unsure")
        self.assertEqual(go("S01E26 - Remember.mkv", 110, "The World at War - Remember", **k), "sure"); self.assertEqual(go("S01E26 - Remember.mkv", 110, **k), "unsure")

    def test_seasons_of_one_folder_speak_for_each_other(self):  # Ninja Turtles: seasons 3, 4 and 7 were known by their pictures, season 1 only by its titles
        s = dict(id=1, name="TMNT", year=1987, minutes=24); eps = [dict(season=1, ep=i, name=n, minutes=24) for i, n in enumerate(("Turtle Tracks", "Enter the Shredder", "A Thing About Rats"), 1)]
        items = [(dict(eps=[e["ep"]], season=1, part=None, extra=False, title=e["name"]), 24) for e in eps]; bad = [(dict(i, title="Other Thing"), m) for i, m in items]
        seen = dict(s, proof="pictures", seen=True); go = lambda p, it=items: brothers(p, {"r/T/S01": it}, lambda _: eps)
        self.assertTrue(go({"r/T/S01": None, "r/T/S03": seen, "r/T/S04": seen})["r/T/S01"]["seen"])
        for p in ({"r/T/S01": None, "r/T/S03": seen}, {"r/T/S01": None, "r/U/S03": seen, "r/U/S04": seen}, {"r/T/S01": None, "r/T/S03": seen, "r/T/S04": dict(seen, id=2)}):
            self.assertEqual(go(p), {})
        self.assertEqual(go({"r/T/S01": None, "r/T/S03": seen, "r/T/S04": seen}, bad), {})

    def test_same_list_cut_into_other_seasons(self):            # Turn A Gundam: 50 in one season here, 25 + 25 where Jellyfin looks
        T = ["Howling Moon", "Coming of Age", "After Ceremony", "Midnight Daybreak"]
        class C(Cat):
            S = [dict(id=1, name="Turn", year=1999, minutes=24, tmdb=9)]
            def episodes(self, s): return [dict(season=1 + i // 2, ep=1 + i % 2, name=t if i != 2 else "After the Rite", minutes=24) if s.get("src") else dict(season=1, ep=i + 1, name=t, minutes=24) for i, t in enumerate(T)]
        go = lambda e, t: decide_tv(parse(f"/r/Turn (1999)/Turn (1999) - S01E{e:02} - {t}.mkv", "/r"), meta(24), [], C())["id"]
        self.assertEqual([(i["season"], i["eps"]) for i in (go(1, T[0]), go(3, T[2]), go(4, T[3]))], [(1, [1]), (2, [1]), (2, [2])])

    def test_made_in_the_same_sitting(self):
        def f(when, show=None, size="1080p"): return dict(meta=dict(meta(54), tags={"creation_time": when, "encoder": "x"}, video="x265", res=size, audio_full="AAC 5.1"), verdict=dict(verdict="sure", id=dict(show=show, year=1973)) if show else dict(verdict="unsure"))
        W = "The World at War"
        out = {"a": f("2017-04-02T08:04:46Z", W), "b": f("2017-04-02T08:15:25Z", W), "c": f("2017-04-02T08:03:36Z"), "d": f("2017-04-09T08:03:36Z"), "e": f("2017-04-02T08:03:36Z", size="720p"), "g": f("")}
        k = kin(out); self.assertEqual(k["c"], {(W, 1973)}); self.assertEqual((k.get("d"), k.get("e"), k.get("g"), k.get("a")), (None,) * 4)      # one other is not a set
        known = index([(dict(Cat.S[0], fit=1), Cat().episodes(Cat.S[0]))])
        def q(n, mins, kin): return decide_tv(dict(parse("/r/" + n, "/r"), kin=kin), meta(mins), [], Cat(), known=known)
        r = q("A New Germany (2023)/Season 01/A New Germany (2023) - S01E01 - A1.mkv", 54, {(W, 1973)}); self.assertEqual((r["verdict"], r["id"]["eps"]), ("sure", [1]))
        with mock.patch.object(Cat, "rating", lambda self, s: "TV-PG" if s["id"] == 1 else None, create=True):
            self.assertEqual(q("A New Germany (2023)/Season 01/A New Germany (2023) - S01E01 - A1.mkv", 54, {(W, 1973)})["id"]["rating"], "TV-PG")
        self.assertEqual(q("A New Germany (2023)/Season 01/A New Germany (2023) - S01E01 - A1.mkv", 20, {(W, 1973)})["verdict"], "unsure")
        n = "Nuclear Secrets (2007)/Season 01/Nuclear Secrets (2007) - S01E02 - Superspy.mkv"
        self.assertEqual(q(n, 58, None)["verdict"], "tidy"); self.assertEqual(q(n, 58, {("Nuclear Secrets", 2007)})["verdict"], "tidy")
        r = q(n, 58, {(W, 1973)}); self.assertEqual(r["verdict"], "unsure"); self.assertIn(W, r["why"])

    def test_short_words_still_count_on_screen(self):
        self.assertTrue(seen("The World at War", ["THE WORLD AT WAR"])); self.assertFalse(seen("The World at War", ["WORLD WAR II"])); self.assertFalse(seen("The World at War", ["AROUND THE WORLD"]))

    def test_year_that_belongs_to_the_title(self):              # Sealab 2021 is not a "Sealab" of 2021
        class C(Cat):
            S = [dict(id=1, name="Sealab 2021", year=2000, minutes=12)]; E = {1: [(1, 1, "I, Robot"), (1, 2, "Happy Cake")]}
        self.assertEqual(decide_tv(parse("/r/Sealab 2021/Sealab.2021.S01E02.Happy.Cake.DVDRip.mkv", "/r"), meta(12), [], C())["id"]["show"], "Sealab 2021")

    def test_folder_proof(self):
        eps = [dict(season=1 + (i > 5), ep=i if i < 6 else i - 5, name=n, minutes=25) for i, n in enumerate("The Black Gundam|Departure|In the Capsule|Emma's Decision|Parting|To Earth|Escape from Side One".split("|"), 1)]
        s = dict(id=7, name="Zeta Gundam", year=1985, minutes=25); items = lambda t, m=24: [(parse(f"/r/z/MS ZETA Gundam - Ep. {i:02d} - {n}.mkv", "/r"), m) for i, n in enumerate(t, 1)]
        good = [e["name"] for e in eps]; f = lambda it: prove_folder(it, [s], lambda _: eps)
        self.assertIn("7 of 7", f(items(good))["proof"]); self.assertIsNone(f(items(good, 90))); self.assertIsNone(f(items(good[::-1]))); self.assertIsNone(f(items(good[:2])))

    @unittest.skipUnless(pictures.np, "needs numpy")
    def test_film_known_by_its_pictures(self):
        from fileocd import cli
        have = {"a": ["a1", "a2"], "b": ["b1"], "c": []}
        class F:
            def get(self, p, w, make): return make()
        def go(films, score):
            with mock.patch.object(cli.pictures, "fetch", lambda u: u), mock.patch.object(cli.pictures, "key_frames", lambda p: p), mock.patch.object(cli.pictures, "likeness", lambda st, fr: [score.get(u, .6) for u in st]):
                return cli.film_by_pictures(F(), "x", {f: have[f] for f in films}, [f"o{i}" for i in range(8)])
        self.assertEqual(go(["a", "b", "c"], {"a2": .97}), "a")
        self.assertIsNone(go(["a"], {"a2": .97, "o3": .93}))        # an outsider looks just as alike: worth nothing
        self.assertIsNone(go(["a", "b"], {"a2": .97, "b1": .97}))   # two films at once
        self.assertIsNone(go(["a"], {"a2": .85}))

    @unittest.skipIf(pictures.np is None, "needs numpy")
    def test_series_known_by_its_pictures(self):               # several candidates share one pass through each file, and what is known is not looked for again
        import tempfile, os
        from fileocd import cli
        class C:
            tmdb = True
            def episodes(self, s): return [dict(season=1, ep=i, name=f"E{i}", still=f"{s['id']}-{i}") for i in range(1, 9)]
        asked = []
        def likeness(stills, shots):
            asked.append(len(stills)); return [.95 if b == shots else .3 for b in stills]
        with tempfile.TemporaryDirectory() as d:
            facts, items = cli.Facts(d), []
            for i in range(1, 6):
                open(f"{d}/{i}.mkv", "w").write("x" * i); items.append((f"{d}/{i}.mkv", dict(eps=[i], season=1, part=None)))
            with mock.patch.object(cli.pictures, "fetch", lambda u: u), mock.patch.object(cli.pictures, "key_frames", lambda p: "b-" + os.path.basename(p)[0]), mock.patch.object(cli.pictures, "likeness", likeness):
                for _ in range(2):
                    r = cli.by_pictures(C(), facts, [dict(id=i, name=i, year=1, tmdb=1) for i in "ab"], items); self.assertEqual((r["id"], r["seen"]), ("b", True))
                    self.assertEqual(asked, [16] * 5)
                facts.c.execute("DELETE FROM fact WHERE what LIKE 'look %'")
                self.assertIsNone(cli.by_pictures(C(), facts, [dict(id="a", name="a", year=1, tmdb=1)], items))

    def test_film_year_is_first_shown(self):
        from fileocd.catalog import Catalog
        c = Catalog.__new__(Catalog); c.tmdb = "x"
        film = {"id": 1, "title": "Ice", "release_date": "2008-06-11"}
        more = {**film, "alternative_titles": {"titles": [{"iso_3166_1": "GB", "title": "Frozen World"}, {"iso_3166_1": "DE", "title": "Eis"}]}, "runtime": 101, "credits": {"crew": [{"job": "Director", "name": n * 25} for n in "ABC"]}, "release_dates": {"results": [
            {"iso_3166_1": "US", "release_dates": [{"release_date": "2007-09-01T0", "type": 1}, {"release_date": "2008-06-11T0", "type": 3}]},
            {"iso_3166_1": "FR", "release_dates": [{"release_date": "1999-01-01T0", "type": 3}]}]}}
        c.get = lambda url, wait: {"results": [film]} if "search" in url else more
        f = c.tmdb_films("Ice")[0]
        self.assertEqual((f["year"], f["director"]), (2007, "A" * 25 + ", " + "B" * 25))
        self.assertEqual(f["names"], ["Ice", "Frozen World"])
        self.assertEqual(c.tmdb_films("Frozen World")[0]["fit"], 1); self.assertEqual(c.tmdb_films("Hot Soup"), [])

    def test_plex_is_a_witness_not_the_judge(self):
        def x(i, title, year, run): return dict(id=i, title=title, names=[title], year=year, years=[year], runs=[run], director="", genres=["Documentary"], rating=None, score=None)
        L = {"1": x("t1", "Gonzo", 2008, 120.), "2": x("t2", "Unlocked", 2017, 98.), "3": x("t3", "Battle of Britain", 1969, 133.), "5": dict(x("t5", "Bit", 2019, 90.)), "6": dict(x("t6", "Hearts of Darkness: A Filmmaker's Apocalypse", 1991, 96.), names=["Hearts of Darkness: A Filmmaker's Apocalypse", "Hearts of Darkness"], proper=["Hearts of Darkness: A Filmmaker's Apocalypse"]), "4": x("t4", "All In: The Poker Movie", 2009, 100.)}
        class C(Cat):
            def films(self, n): return [dict(f, fit=1) for f in L.values() if f["title"] == n == "Bit"]
            def film(self, i): return L[i]
        def go(name, mins, i): return decide_movie(parse("/r/" + name, "/r"), meta(mins), [], C(), name.rsplit(".", 1)[0], server=i)
        g = go("Gonzo.Life.and.Work.of.Dr.H.S.Thompson.avi", 119, "1"); self.assertEqual((g["verdict"], g["witnesses"]), ("sure", ["length", "Plex"]))
        self.assertEqual(go("Gonzo.Life.and.Work.of.Dr.H.S.Thompson.avi", 60, "1")["verdict"], "unsure")       # wrong length
        self.assertEqual(go("Conspiracy.avi", 98, "2")["verdict"], "unsure")                                   # Plex's wild guess: not a word in common
        self.assertEqual(go("the.untold.battle.of.britain.ws.pdtv.xvid-ftp.avi", 59, "3")["verdict"], "unsure")
        self.assertEqual(go("Bit (2019).mkv", 98, "5")["verdict"], "unsure"); self.assertEqual(go("Bit (2019).mkv", 91, "5")["verdict"], "sure")
        L["7"] = x("t7", "Spider", 2019, 105.); spider = lambda mins: decide_movie(parse("/r/Spider (2019)/Spider.mkv", "/r"), meta(mins), ["SPIDER"], C(), "Spider", server="7")["verdict"]
        self.assertEqual((spider(117), spider(105)), ("unsure", "sure"))       # really Into the Spider-Verse: the name, Plex and the title card all share one word
        self.assertEqual(go("Hearts of Darkness (1991).avi", 96, "6")["id"]["title"], "Hearts of Darkness: A Filmmaker's Apocalypse")
        self.assertEqual(go("AllInThePokerMovie.avi", 101, "4")["verdict"], "sure")

    @unittest.skipIf(pictures.np is None, "needs numpy")
    def test_stills(self):
        np = pictures.np; g = np.random.default_rng(3); pic = lambda: np.kron(g.integers(0, 255, (9, 16)), np.ones((4, 4))).astype(np.uint8)
        eps, bumper = [pic() for _ in range(4)], pic(); files = [b"".join(x.tobytes() for x in (pic(), bumper, np.roll(e, 3, 1), pic())) for e in eps]
        t = [pictures.likeness([e.tobytes() for e in eps], f) for f in files]; self.assertEqual(pictures.judge(t, [0, 1, 2, 3]), (4, 0)); self.assertEqual(pictures.judge(t, [1, 0, 2, 3]), (2, 2))
        t = [pictures.likeness([bumper.tobytes()], f) for f in files]; self.assertEqual(pictures.judge(t, [0, None, None, None]), (0, 0))      # in every file: proves nothing

    def test_films(self):
        self.assertEqual(film("The Trap.avi", meta(60))["verdict"], "unsure"); self.assertEqual(film("The Trap (1966).avi", meta(104))["id"]["director"], "B")
        self.assertEqual(film("The Trap (1966).avi", meta(180))["verdict"], "unsure"); self.assertEqual(film("Roving Mars (2006)/Roving Mars.mkv", meta(0, ok=False))["verdict"], "unsure")
        r = film("Roving Mars (2006)/Roving Mars [Documentary, 2006, George Butler, PG, 7.3, 40, 1080p, x264, Dolby Digital, 5.1].mkv", meta(40)); self.assertEqual((r["id"]["rating"], r["id"]["score"]), ("PG", "73"))
        self.assertEqual(film("Roving Mars (2012)/Roving Mars.mkv", meta(40))["verdict"], "unsure")

    def test_film_sold_in_two_parts(self):                      # Batman: The Dark Knight Returns, Part 1 and Part 2 are two films
        x = lambda i, t, y, run: dict(id=i, title=t, names=[t], year=y, years=[y], runs=[run], director="", genres=["Animation"], rating=None, score=None)
        L = [x("p1", "Batman: The Dark Knight Returns, Part 1", 2012, 76.), x("p2", "Batman: The Dark Knight Returns, Part 2", 2013, 76.), x("w", "Che", 2008, 260.), x("u", "Up", 2009, 96.), x("u2", "Up!", 1976, 80.)]
        class C(Cat):
            def films(self, n): return [dict(f, fit=alike(n, f["title"])) for f in L]
        go = lambda n, mins: decide_movie(parse("/r/" + n, "/r"), meta(mins), [], C(), n.rsplit("/")[-1].rsplit(".", 1)[0])
        for n, w in (("Batman The Dark Knight Returns, Part 1 (2012)/Batman The Dark Knight Returns, Part 1 [Animation, 2012, X, 720p].mkv", "p1"), ("Batman.The.Dark.Knight.Returns.Part.Two.2013.720p.mkv", "p2")):
            r = go(n, 76); self.assertEqual((r["verdict"], r.get("film", [0])[0]), ("sure", w), r["why"])
        self.assertEqual(go("Batman The Dark Knight Returns, Part 1 (2012)/x Part 1.mkv", 40)["verdict"], "unsure")
        self.assertEqual(go("Che Part 1 (2008).mkv", 130)["why"], "one part of something longer")
        self.assertEqual(go("Up (2009)/Up [Animation, 2009, Pete Docter, 1080p].mkv", 96)["film"][0], "u"); self.assertEqual(go("Up.mkv", 96)["verdict"], "unsure"); self.assertEqual(go("Up (2009)/Up.mkv", 60)["verdict"], "unsure")

    def test_director_in_credits(self):
        self.assertEqual(film("The Trap (1966).avi", meta(110), ["DIRECTED BY B"])["verdict"], "sure")
        self.assertTrue(__import__("fileocd.decide").decide.credited("George Butler", ["ae DIRECTED BY GEORGE BUTLER x"])); self.assertFalse(__import__("fileocd.decide").decide.credited("George Butler", ["George Smith", "A Butler"]))

    def test_screen(self):
        self.assertTrue(seen("The Spy from Moscow", ["x THE SPY FROM MOSC0W", "THE SPY FROM MOSCOW"])); self.assertFalse(seen("Remember", ["we will always remember them on this day of all days here now"]))


if __name__ == "__main__": unittest.main()
