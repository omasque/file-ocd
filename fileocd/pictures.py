"""Which episodes are these, judged only by looking? The catalogue has one still per episode; we look for each still inside the files.
One look-alike proves nothing (a bumper is in every episode), so a still counts only if ONE file has it and the others do not,
and a folder counts only if several stills land in the files that claim those numbers and none lands anywhere else.
Needs numpy; without it this witness simply stays silent."""
import subprocess, urllib.request
try:
    import numpy as np
except ImportError:
    np = None

W, H, TW, TH = 64, 36, 44, 24
SIZES = ((64, 36), (70, 39), (58, 33), (64, 42), (64, 48), (52, 36))       # the still may be framed or cropped differently


def _gray(args, data=None, secs=240):
    return subprocess.run(["ffmpeg", "-v", "error", *args, "-an", "-sn", "-vf", f"scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"], input=data, stdin=None if data else subprocess.DEVNULL, capture_output=True, timeout=secs).stdout


def key_frames(path, secs=240):
    """A new shot nearly always starts on a key frame, so these are one picture per shot, at a tenth of the work.
    H.264: with the frames between dropped first, three threads share the work and the pictures are the same to the byte (HEVC and XviD differ or fail, so not those)."""
    kind = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name", "-of", "csv=p=0", "file:" + path], stdin=subprocess.DEVNULL, capture_output=True, timeout=60).stdout.decode()
    if kind.strip().strip(",") == "h264":
        with subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", "file:" + path, "-map", "0:v:0", "-c", "copy", "-bsf:v", "noise=drop=not(key)", "-f", "nut", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as cut:
            try:
                out = subprocess.run(["ffmpeg", "-v", "error", "-threads", "3", "-i", "-", "-an", "-sn", "-fps_mode", "passthrough", "-vf", f"scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"], stdin=cut.stdout, capture_output=True, timeout=secs)
            finally:
                cut.kill()
        if out.returncode == 0 and out.stdout:
            return out.stdout
    return _gray(["-skip_frame", "nokey", "-threads", "1", "-i", "file:" + path, "-fps_mode", "passthrough"])


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "FileOCD/4"}), timeout=25) as f:
        return _gray(["-i", "pipe:0", "-frames:v", "1"], f.read())


def _norm(x):
    x = x - x.mean(1, keepdims=True)
    return x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-3)


def _resize(a, w, h):
    y, x = np.linspace(0, a.shape[1] - 1, h), np.linspace(0, a.shape[2] - 1, w)
    i, j = np.floor(y).astype(int).clip(0, a.shape[1] - 2), np.floor(x).astype(int).clip(0, a.shape[2] - 2)
    fy, fx = (y - i)[None, :, None], (x - j)[None, None, :]
    g = lambda p, q: a[:, p][:, :, q]
    return (g(i, j) * (1 - fy) * (1 - fx) + g(i + 1, j) * fy * (1 - fx) + g(i, j + 1) * (1 - fy) * fx + g(i + 1, j + 1) * fy * fx).astype(np.float32)


def likeness(stills, frames):
    """Best likeness (0..1) of every still to any shot of one file, letting the frame slide and zoom a little."""
    s = np.stack([np.frombuffer(b, np.uint8) for b in stills]).astype(np.float32).reshape(-1, H, W)
    t = _norm(s[:, (H - TH) // 2:(H + TH) // 2, (W - TW) // 2:(W + TW) // 2].reshape(len(s), -1))
    v = np.frombuffer(frames, np.uint8)
    v = v[:len(v) // (W * H) * (W * H)].reshape(-1, H, W).astype(np.float32)
    v, best = v[v.std((1, 2)) > 8], np.zeros(len(t), np.float32)
    if not len(v):
        return best
    # first a rough look at everything, then a careful one at the few shots that could be it
    rough = np.zeros((len(t), len(v)), np.float32)
    for _, _, z in _views(v, 3):
        np.maximum(rough, t @ _norm(z).T, out=rough)
    for k in range(len(t)):
        few = v[np.argpartition(-rough[k], min(5, len(v) - 1))[:6]]
        best[k] = max(rough[k].max(), max(float((t[k:k + 1] @ _norm(z).T).max()) for _, _, z in _views(few, 1)))
    return best


def _views(v, step):
    for w, h in SIZES:
        z = _resize(v, w, h)
        for y in range(max(0, (h - TH) // 2 - 6), min(h - TH, (h - TH) // 2 + 6) + 1, step):
            for x in range(max(0, (w - TW) // 2 - 6), min(w - TW, (w - TW) // 2 + 6) + 1, step):
                yield w, h, z[:, y:y + TH, x:x + TW].reshape(len(z), -1)


def judge(table, claims, lo=.8, gap=.05):
    """table[file][still], claims[file] = index of the still that file should have, or None. Returns (right, wrong)."""
    right = wrong = 0
    m = np.asarray(table)
    for s in range(m.shape[1]):
        o = np.argsort(-m[:, s])
        if m[o[0], s] >= lo and (len(o) < 2 or m[o[0], s] - m[o[1], s] >= gap):
            right, wrong = right + (claims[o[0]] == s), wrong + (claims[o[0]] != s)
    return right, wrong


def anywhere(a, b, n=10):
    """How many of n shots from the middle of a turn up anywhere in b. The same programme cut a few seconds differently: 4 or more. Another episode: 0 or 1."""
    v = np.frombuffer(a, np.uint8)
    v = v[:len(v) // (W * H) * (W * H)].reshape(-1, W * H)
    v = v[v.std(1) > 25]
    if len(v) < 40:
        return 0
    return int((likeness([v[int(len(v) * (.2 + .6 * i / (n - 1)))].tobytes() for i in range(n)], b) >= .93).sum())
