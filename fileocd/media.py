"""Looking inside files. Programs are always run with a list of arguments, never through a shell."""
import json, os, re, subprocess, tempfile

CONTAINER = {"matroska": ".mkv", "webm": ".mkv", "avi": ".avi", "asf": ".wmv", "ogg": ".ogm", "flv": ".flv"}
VCODEC = {"h264": "x264", "hevc": "x265", "av1": "AV1", "vp9": "VP9", "vp8": "VP8", "mpeg4": "XviD", "msmpeg4v3": "DivX", "mpeg2video": "MPEG2", "mpeg1video": "MPEG1", "wmv3": "WMV", "wmv2": "WMV", "vc1": "VC-1", "theora": "Theora"}
ACODEC = {"aac": "AAC", "ac3": "AC3", "eac3": "EAC3", "dts": "DTS", "truehd": "TrueHD", "mp3": "MP3", "mp2": "MP2", "flac": "FLAC", "opus": "Opus", "vorbis": "Vorbis", "wmav2": "WMA"}
VRANK = {"AV1": 5, "x265": 4, "VP9": 3, "x264": 3, "VC-1": 2, "XviD": 1, "DivX": 1}
CHAN = {1: "1.0", 2: "2.0", 3: "2.1", 6: "5.1", 7: "6.1", 8: "7.1"}


def run(cmd, timeout=120):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return None


def resolution(w, h):
    """By width as well as height: a widescreen 1920x800 film is 1080p."""
    for name, ww, hh in (("2160p", 3000, 1700), ("1440p", 2400, 1300), ("1080p", 1700, 960), ("720p", 1100, 660), ("576p", 10 ** 6, 540), ("480p", 780, 440), ("360p", 560, 330)):
        if w >= ww or h >= hh:
            return name
    return "240p"


def probe(path):
    r = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-show_chapters", "file:" + path])
    try:
        return describe(json.loads(r.stdout), path)
    except (AttributeError, ValueError):
        return describe({}, path)


def describe(j, path):
    fmt, st = j.get("format") or {}, j.get("streams") or []
    v = next((s for s in st if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = [s for s in st if s.get("codec_type") == "audio"]
    ext = os.path.splitext(path)[1].lower()
    d = dict(ok=bool(v), ext=ext, minutes=float(fmt.get("duration") or 0) / 60, subs=sum(s.get("codec_type") == "subtitle" for s in st), size=int(fmt.get("size") or 0))
    d["tags"] = {k.lower(): str(x).strip() for k, x in (fmt.get("tags") or {}).items()}
    if not v:
        return d
    kind = next((CONTAINER[k] for k in str(fmt.get("format_name", "")).split(",") if k in CONTAINER), None)
    if kind and not (kind == ".avi" and ext == ".divx"):
        d["ext"] = kind
    elif str(fmt.get("format_name", "")).startswith("mov") and ext not in (".mp4", ".m4v", ".mov"):
        d["ext"] = ".mp4"
    d.update(w=int(v.get("width") or 0), h=int(v.get("height") or 0), video=VCODEC.get(v["codec_name"], v["codec_name"].upper()))
    d["res"] = resolution(d["w"], d["h"])
    d["langs"] = sorted({str((s.get("tags") or {}).get("language", "und")).lower()[:3] for s in a} - {"und"})
    if a:
        best = max(a, key=lambda s: int(s.get("channels") or 0))
        d["audio"] = ACODEC.get(best.get("codec_name"), str(best.get("codec_name", "")).upper())
        d["ch"] = int(best.get("channels") or 0)
        d["channels"] = CHAN.get(d["ch"], f"{d['ch']}.0")
        d["audio_full"] = f"{d['audio']} {d['channels']}"
    return d


def quality(m):
    """Best copy first: readable, resolution, codec, sound, subtitles, then size."""
    return (m["ok"], m.get("w", 0) * m.get("h", 0) // 150000 if m["ok"] else 0, VRANK.get(m.get("video"), 0), m.get("ch", 0), bool(m["subs"]), m["size"])


def blank(path, n=24):
    """True when every sample is zeros: the right size on disk, but nothing in it."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        for i in range(n):
            f.seek(size * i // n)
            if f.read(65536).strip(b"\0"):
                return False
    return True


def frame_hashes(path, minutes, n=12):
    """Difference hashes of n frames spread over the film: the same picture in another encode gives nearly the same bits."""
    out = []
    for i in range(n):
        t = minutes * 60 * (0.08 + 0.84 * i / (n - 1))
        r = run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", "file:" + path, "-frames:v", "1", "-vf", "scale=17:16:flags=area,format=gray", "-f", "rawvideo", "-"], 60)
        b = r.stdout if r else b""
        if len(b) != 17 * 16 or max(b) - min(b) < 24:
            out.append(None)                                  # black or flat frame says nothing
            continue
        bits = 0
        for y in range(16):
            for x in range(16):
                bits = bits << 1 | (b[y * 17 + x] > b[y * 17 + x + 1])
        out.append(bits)
    return out


def same_picture(a, b):
    """(share of frames that match, frames compared). 256-bit hashes; unrelated frames differ by about 128."""
    d = [bin(x ^ y).count("1") for x, y in zip(a, b) if x is not None and y is not None]
    return (sum(v <= 60 for v in d) / len(d) if d else 0.0), len(d)


def sound_print(path, start, secs=120):
    r = run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(secs), "-i", "file:" + path, "-map", "0:a:0", "-ac", "1", "-f", "chromaprint", "-fp_format", "raw", "-"], 120)
    b = r.stdout if r else b""
    return [int.from_bytes(b[i:i + 4], "little") for i in range(0, len(b) - 3, 4)]


def same_sound(a, b, slide=40):
    """Lowest share of differing bits over small time shifts. Same recording: under 0.25. Unrelated: about 0.5."""
    best = 1.0
    for s in range(-slide, slide + 1):
        x, y = (a[s:], b) if s >= 0 else (a, b[-s:])
        n = min(len(x), len(y))
        if n >= 200:
            best = min(best, sum(bin(p ^ q).count("1") for p, q in zip(x[:n], y[:n])) / (32 * n))
    return best


LOOKS = ("scale=1280:-2:flags=lanczos,format=gray", "scale=1280:-2:flags=lanczos,format=gray,lut=y=if(gt(val\\,185)\\,0\\,255)")


def read_screen(path, minutes, head=150, tail=75, every=3):
    """Words on screen in the opening titles and the end credits, one string per frame.
    Each frame is read twice: as it is, and with only its bright lettering kept, which rescues titles laid over a picture."""
    total, texts = minutes * 60, []
    with tempfile.TemporaryDirectory() as d:
        for tag, start, secs in (("a", 0, min(head, total)), ("z", max(0, total - tail), tail if total > head + tail else 0)):
            for i, look in enumerate(LOOKS):
                if secs:
                    run(["ffmpeg", "-v", "error", "-threads", "1", "-ss", f"{start:.1f}", "-t", f"{secs:.1f}", "-i", "file:" + path, "-an", "-sn", "-vf", f"fps=1/{every},{look}", os.path.join(d, f"{tag}%03d-{i}.png")], 240)
        for f in sorted(os.listdir(d)):
            r = run(["env", "OMP_THREAD_LIMIT=1", "tesseract", os.path.join(d, f), "-", "--psm", "11", "-l", "eng"], 60)
            t = re.sub(r"\s+", " ", r.stdout.decode("utf-8", "ignore")).strip() if r else ""
            if re.search(r"[A-Za-z]{4,}", t):
                texts.append(t)
    return texts
