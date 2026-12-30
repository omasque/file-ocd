import os, unittest
from fileocd import media, names
from fileocd.names import parse, alike, tv_path, movie_path, safe


class T(unittest.TestCase):
    def ck(self, name, **want):
        p = parse("/lib/" + name, "/lib")
        for k, v in want.items(): self.assertEqual(p[k], v, (name, k, p))

    def test_reading(self):
        self.ck("Show.S01E100.1080p.mkv", show="Show", season=1, eps=[100], title=None)                      # old: became E10
        self.ck("Show (2010)/Season 1/Show - S00E01 - Extra.mkv", season=0, eps=[1])                         # old: became S01E01
        self.ck("Show - S01E01-E02 - Double.mkv", eps=[1, 2], title="Double")                                # old: lost E02
        self.ck("Show.S02E03E04.720p.mkv", eps=[3, 4]); self.ck("Show 2x05 Name.avi", season=2, eps=[5], title="Name")
        self.ck("Memento.2000.1080p.BluRay.x264-GRP.mkv", show="Memento", year=2000)
        self.ck("BBC.The.Cosmos.-.A.Beginner's.Guide.2of6.Building.the.Universe.Xvid.MP3.UKNova.avi", show="BBC The Cosmos - A Beginner's Guide", part=2, of=6, title="Building the Universe")
        self.ck("The Trap - What Happened to Our Dreams of Freedom - Part Three.avi", show="The Trap - What Happened to Our Dreams of Freedom", part=3)
        self.ck("Horizon (1964) - S01E02 - - Total Isolation [SD | MPEG-4 Visual | MPEG Audio].mkv", show="Horizon", year=1964, title="Total Isolation")
        self.ck("The World at War (1973) - S01E14 - It's a Lovely Day Tomorrow Burma (1942–1944).mkv", title="It's a Lovely Day Tomorrow Burma (1942–1944)")
        self.ck("2001 A Space Odyssey (1968).mkv", show="2001 A Space Odyssey", year=1968); self.ck("1917.mkv", show="1917", year=None)
        self.ck("Roving Mars [Documentary, 2006, George Butler, PG, 7.3, 40, 1080p, x264, Dolby Digital, 5.1].mkv", show="Roving Mars", year=None, tagyear=2006)
        self.ck("In Search of Moebius - Jean Giraud {2007} {TV RiP {Xvid}].avi", show="In Search of Moebius - Jean Giraud", year=2007)
        self.ck("H.R. Giger Revealed (2010)/Shorts and extras/Documentary Pilot.avi", extra=True); self.ck("tvp-ecstasybandits-720p-sample.mkv", extra=True)

    def test_comparing(self):
        self.assertEqual(alike("The Bomb (February–September 1945)", "Bomb February - September 1945"), 1)
        self.assertLess(alike("The Final Solution Part 1", "The Final Solution Part 2"), .6); self.assertLess(alike("Barbarossa", "Hitler's Germany: Total War"), .6)
        self.assertEqual(alike("Part Three", "Part 3"), 1)

    def test_widescreen_resolution(self):
        for w, h, r in ((1920, 800, "1080p"), (1280, 534, "720p"), (3840, 1600, "2160p"), (720, 576, "576p"), (624, 352, "360p"), (1440, 1080, "1080p"), (960, 720, "720p"), (640, 480, "480p")):
            self.assertEqual(media.resolution(w, h), r)

    def test_writing(self):
        t = dict(res="1080p", video="x265", audio="DTS", channels="5.1", audio_full="DTS 5.1", ext=".mkv")
        self.assertEqual(tv_path(dict(show="Breaking Bad", year=2008, season=5, eps=[14], title="Ozymandias", rating="TV-MA"), t),
                         "Breaking Bad (2008)/Season 5/Breaking Bad - S05E14 - Ozymandias [1080p - x265 - DTS 5.1] (TV-MA).mkv")
        self.assertEqual(movie_path(dict(title="Inception", year=2010, genre="Sci-Fi", director="Christopher Nolan", rating="PG-13", score="87", minutes=148), t),
                         "Inception (2010)/Inception (Sci-Fi - 2010 - Christopher Nolan - PG-13 - 87 - 2h 28m) [1080p - x265 - DTS - 5.1].mkv")
        self.assertEqual(movie_path(dict(title="X", year=2010), dict(ext=".avi")), "X (2010)/X (2010).avi")
        self.assertIn("/Specials/", tv_path(dict(show="S", year=1, season=0, eps=[1, 2]), t)); self.assertIn("S00E01-E02", tv_path(dict(show="S", year=1, season=0, eps=[1, 2]), t))
        self.assertEqual(safe('What: "A/B" <c>? | d. '), "What 'A-B' c d"); self.assertEqual((safe("Titan A.E."), safe("Your Name.")), ("Titan A.E.", "Your Name")); self.assertLessEqual(len(safe("é" * 300).encode()), 200)


    def test_anime_numbering(self):
        for n, show, no, title in (("MS ZETA Gundam - Ep. 01 - The Black Gundam (720p DUAL Audio).mkv", "MS ZETA Gundam", 1, "The Black Gundam"), ("[EG]Gundam_Wing_Remastered_07_[EE0BB2B9].mkv", "Gundam Wing Remastered", 7, None),
                                   ("[HorribleSubs] Mobile Suit Gundam - Iron-Blooded Orphans - 12v2 [720p].mkv", "Mobile Suit Gundam - Iron-Blooded Orphans", 12, None), ("[Anime Time] The Witch From Mercury - 000 - Prologue.mkv", "The Witch From Mercury", 0, "Prologue"), ("Turn A Gundam - E50 - Golden Autumn.avi", "Turn A Gundam", 50, "Golden Autumn"),
                                   ("MS Gundam SEED (Original) - Phase 51 - After Phase (720p - JAP Audio).mkv", "MS Gundam SEED (Original)", 51, "After Phase")):
            q = parse("/r/" + n, "/r"); self.assertEqual((q["show"], q["part"], q["title"], q["absolute"]), (show, no, title, True), n)

    def test_number_in_front_inside_a_season_folder(self):       # Batman Beyond/Season 1/01 - Rebirth (Part I).mkv
        def g(n):
            q = parse("/r/" + n, "/r")
            return q["show"], (q.get("folder") or (None,))[0], q["season"], q["eps"] or q["part"], q["title"]
        for n, want in (("Batman Beyond (1080p Blu-Ray)/Season 1/01 - Rebirth (Part I).mkv", (None, "Batman Beyond", 1, [1], "Rebirth (Part I)")),
                        ("Spawn/Season 1/Episode 3 - Burning Visions.mkv", (None, "Spawn", 1, [3], "Burning Visions")),
                        ("Planetes 1080p/Planetes - 01 [x265 10 bit].mkv", ("Planetes", "Planetes", None, 1, None)),
                        ("One Punch Man/One Punch Man Season 2/One Punch Man S2 - 04.mkv", ("One Punch Man", "One Punch Man", 2, [4], None)),
                        ("New Batman/New Batman - 02 - Sins of the Father [Zeo] DVDRIP.avi", ("New Batman", "New Batman", None, 2, "Sins of the Father")),
                        ("Robotech - Complete Series/Season 1/S01E01 - Boobytrap.mkv", (None, "Robotech", 1, [1], "Boobytrap")),
                        ("Ergo.Proxy.2006.dualaudio.HPJ/S01E01 - Awakening.mkv", (None, "Ergo Proxy", 1, [1], "Awakening"))):
            self.assertEqual(g(n), want, n)
        for n in ("Films/Season 1/1917 - The Making.mkv", "Space/Apollo - 13.mkv", "Films/12 - Angry Men.mkv", "Docs/Season 1/10 Things.mkv"):       # a number that is part of a title stays one
            q = parse("/r/" + n, "/r"); self.assertFalse(q["eps"] or q["part"], n)

    def test_commentary_copy_is_an_extra(self):               # Avatar keeps "The Serpent's Pass" twice, once with the makers talking over it
        for n, want in (("12 - The Serpent's Pass (Commentary).mkv", True), ("18 - The Phoenix King (Commentatry).mkv", True), ("12 - The Serpent's Pass.mkv", False), ("Show - S01E01 - Commentary.mkv", False)):
            self.assertEqual(parse("/r/Avatar/Season 2/" + n, "/r")["extra"], want, n)

    def test_reads_its_own_names_back(self):
        from fileocd.decide import old_tag
        t = dict(res="1080p", video="x265", audio="AAC", audio_full="AAC 5.1", channels="5.1", ext=".mkv")
        for sep in (" - ", ", "):
            for title in ("Going Upriver", "Senna (Extended Cut)", "Mission - Impossible", "1984"):
                b = movie_path(dict(title=title, year=2004, genre="Documentary", director="A. One, B. Two", rating="PG-13", score="73", minutes=87), t, sep); q = parse("/r/" + b, "/r")
                self.assertEqual((q["show"], q["year"], q["eps"]), (title, 2004, []), b)
                o = old_tag(b.split("/")[-1][:-4]); self.assertEqual((o["year"], o["genre"], o["rating"], o["score"]), (2004, "Documentary", "PG-13", "73"))
            q = parse("/r/" + tv_path(dict(show="Cold War", year=1998, season=1, eps=[2], title="Iron Curtain - 1945 (Part 1)"), t, sep), "/r")
            self.assertEqual((q["show"], q["season"], q["eps"], q["title"], q["folder"]), ("Cold War", 1, [2], "Iron Curtain - 1945 (Part 1)", ("Cold War", 1998)))


if __name__ == "__main__": unittest.main()
