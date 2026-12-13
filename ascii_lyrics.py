"""ascii-lyrics: live, synced ASCII-art lyrics for whatever Spotify is playing.

Keys:  q quit  |  c next color theme  |  r rain  |  SPACE jump  |  o bird  h horse  |  t next transition / 1-8 pick one  |  l retry lyrics  |  + / -  shift lyrics later / earlier by 0.1 s  |  0 reset offset
"""
import asyncio
import json
import math
import msvcrt
import os
import random
import re
import shutil
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyfiglet

CACHE_DIR = Path(os.environ.get("LOCALAPPDATA", ".")) / "ascii-lyrics" / "cache"
FPS = 30
TRANSITION = 0.55          # seconds for the decode transition between lines
# transition modes, picked with 't' (cycle) or the number keys 1-8
MODES = {1: "scramble", 2: "crt", 3: "typewriter", 4: "slide", 5: "neon",
         6: "particles", 7: "beat sync", 8: "auto"}
# --- glowing blue bird ('o'): pixel frames, facing right, wing up / mid / down / mid
_BIRD_PX = [  # wings high V / mid / down, facing right
    ['..#..............##...', '..##............###...', '...##..........####...', '...###........####....', '....###......####.....', '.....###....####......', '......###..####.......', '.......#######....##..', '..##...###########....', '.####.##########......', '...#########..........', '......#..#............', '......................', '......................'],
    ['......................', '......................', '......................', '..####.........####...', '....####......####....', '......####...####.....', '.......#########......', '.......#######....##..', '..##...###########....', '.####.##########......', '...#########..........', '......#..#............', '......................', '......................'],
    ['......................', '......................', '......................', '......................', '......................', '......................', '......................', '.......#######....##..', '..##...###########....', '.####.##########......', '...#########..##......', '......#..#..###.......', '...........###........', '..........##..........'],
]
_BIRD_SEQ = (0, 1, 2, 1)
_bird_cache = {}
BIRD_CORE, BIRD_EDGE, BIRD_GLOW = (190, 235, 255), (70, 170, 255), (18, 55, 110)


# --- galloping horse with jockey ('h'): drawn with shapes, shaded with a density ramp
HORSE_RAMP = " .:-=+*#%@"
HORSE_FRAMES = 8
_horse_cache = {}


def _horse_image(ph, S=4):
    """Grey-scale silhouette of a galloping horse + jockey at gait phase ph (0..1), facing right."""
    from PIL import Image, ImageDraw
    W, H = 240, 150
    img = Image.new("L", (W * S, H * S), 0)
    d = ImageDraw.Draw(img)
    oy = 8 + 3.5 * math.sin(2 * math.pi * ph * 2 + 0.9)       # body bobs twice per stride
    rad = math.radians

    def E(cx, cy, rx, ry):
        d.ellipse([(cx - rx) * S, (cy - ry + oy) * S, (cx + rx) * S, (cy + ry + oy) * S], fill=255)

    def L(a, b, w):
        d.line([(a[0] * S, (a[1] + oy) * S), (b[0] * S, (b[1] + oy) * S)], fill=255, width=int(w * S))

    def leg(hip, a1, a2, a3, l1, l2, l3, w1, w2):
        k = (hip[0] + l1 * math.sin(rad(a1)), hip[1] + l1 * math.cos(rad(a1)))
        f = (k[0] + l2 * math.sin(rad(a2)), k[1] + l2 * math.cos(rad(a2)))
        h = (f[0] + l3 * math.sin(rad(a3)), f[1] + l3 * math.cos(rad(a3)))
        for (p1, p2, w) in ((hip, k, w1), (k, f, w2), (f, h, max(3, w2 - 2))):
            L(p1, p2, w)
            E(p2[0], p2[1], w / 2, w / 2)
        E(h[0], h[1] + 0.5, 4, 3)                                # hoof

    tau = 2 * math.pi

    def front(p):
        a1 = 15 + 38 * math.sin(tau * p)
        fold = 15 + 70 * max(0, math.cos(tau * p))
        return a1, a1 - fold, a1 - fold * 0.4

    def hind(p):
        a1 = 20 + 35 * math.sin(tau * p)
        a2 = a1 - 55 - 25 * max(0, math.cos(tau * p))
        return a1, a2, a2 + 50 + 30 * max(0, math.cos(tau * p))

    # far legs, then near legs (rotary gallop: each leg has its own moment in the stride)
    for hip, fn, pp in (((165, 78), front, ph + 0.12), ((72, 74), hind, ph + 0.55),
                        ((158, 80), front, ph), ((80, 76), hind, ph + 0.45)):
        a1, a2, a3 = fn(pp)
        if fn is front:
            leg(hip, a1, a2, a3, 26, 24, 10, 12, 7)
        else:
            leg(hip, a1, a2, a3, 26, 26, 16, 16, 8)
    E(118, 64, 50, 22)                                          # barrel
    E(72, 60, 26, 24)                                           # hindquarters
    E(158, 62, 22, 22)                                          # chest
    L((160, 58), (186, 30), 22)                                 # neck
    L((186, 28), (210, 44), 15)                                 # head
    E(210, 46, 8, 8)                                            # muzzle
    E(186, 28, 11, 11)
    d.polygon([(180 * S, (14 + oy) * S), (184 * S, (24 + oy) * S), (188 * S, (22 + oy) * S)], fill=255)  # ear
    wave = 4 * math.sin(tau * ph)                               # tail streams and waves
    d.polygon([(x * S, (y + oy) * S) for x, y in ((50, 50), (30, 44 + wave), (10, 52 + wave), (2, 62 + wave),
                                                  (18, 58 + wave * 0.5), (34, 60), (50, 62))], fill=255)
    L((125, 46), (150, 22), 14)                                 # jockey torso, crouched forward
    E(156, 16, 8, 8)                                            # helmet
    L((148, 26), (176, 44), 5)                                  # arms to the reins
    L((132, 44), (148, 54), 9)                                  # thigh
    L((148, 54), (140, 64), 7)                                  # shin
    return img.resize((W, H), Image.LANCZOS)


def horse_frames(cols):
    """8 ASCII frames (lists of strings) of the gallop, `cols` wide. Cached per size."""
    if cols not in _horse_cache:
        from PIL import Image, ImageFilter
        frames = []
        for i in range(HORSE_FRAMES):
            img = _horse_image(i / HORSE_FRAMES)
            rows = max(4, int(cols * img.height / img.width / 2))
            cov = img.resize((cols, rows), Image.BOX).load()
            depth = img.filter(ImageFilter.GaussianBlur(6)).resize((cols, rows), Image.BOX).load()
            art = []
            for y in range(rows):
                line = []
                for x in range(cols):
                    v, dd = cov[x, y] / 255, depth[x, y] / 255
                    dens = v * (0.35 + 0.65 * dd)             # denser inside, lighter at the edges
                    n = len(HORSE_RAMP) - 1
                    line.append(HORSE_RAMP[min(n, int(dens * n + 0.15))] if v > 0.06 else " ")
                art.append("".join(line))
            while art and not art[0].strip():
                art.pop(0)
            frames.append(art)
        h = max(map(len, frames))
        _horse_cache[cols] = [[" " * cols] * (h - len(f)) + f for f in frames]   # bottoms aligned
    return _horse_cache[cols]


def sprite_frame(frames, i, scale, flip):
    """Half-block rows for a pixel frame (two pixel rows per text row)."""
    key = (id(frames), i, scale, flip)
    if key not in _bird_cache:
        px = ["".join(ch * scale for ch in row) for row in frames[i] for _ in range(scale)]
        if flip:
            px = [row[::-1] for row in px]
        if len(px) % 2:
            px.append("." * len(px[0]))
        _bird_cache[key] = ["".join(" ▀▄█"[(px[y][x] == "#") + 2 * (px[y + 1][x] == "#")]
                                    for x in range(len(px[0]))) for y in range(0, len(px), 2)]
    return _bird_cache[key]


GLYPHS = "!<>-_\\/[]{}=+*^?#%@&$01"


# --------------------------------------------------------------------------- media
class Media:
    """Polls the Windows media session (prefers Spotify) in a background thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.title = self.artist = self.album = ""
        self.duration = 0.0
        self.playing = False
        self._pos = 0.0
        self._pos_t = time.monotonic()
        self.source = ""
        self._raw = ("", "")           # title/artist exactly as the player reports them
        self.cover = None              # PIL RGB image of the album art
        self.accent = (220, 220, 230)  # single theme color taken from the cover
        threading.Thread(target=lambda: asyncio.run(self._loop()), daemon=True).start()

    def position(self):
        with self.lock:
            p = self._pos + (time.monotonic() - self._pos_t if self.playing else 0)
        return min(p, self.duration) if self.duration else p

    async def _loop(self):
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )
        mgr = await Manager.request_async()
        while True:
            try:
                await self._poll(mgr)
            except Exception:
                pass
            await asyncio.sleep(0.4)

    async def _poll(self, mgr):
        sessions = list(mgr.get_sessions())

        def is_playing(s):
            return s.get_playback_info().playback_status == 4

        def is_spotify(s):
            return "spotify" in s.source_app_user_model_id.lower()
        # 1) whatever is actually playing (Spotify first)  2) the app we were already following
        # 3) a paused Spotify  4) Windows' current session
        playing_now = sorted((s for s in sessions if is_playing(s)), key=lambda s: not is_spotify(s))
        sess = (playing_now[0] if playing_now else None) \
            or next((s for s in sessions if s.source_app_user_model_id == self.source), None) \
            or next((s for s in sessions if is_spotify(s)), None) \
            or mgr.get_current_session()
        if sess is None:
            with self.lock:
                self.title, self.playing = "", False
            return
        props = await sess.try_get_media_properties_async()
        tl = sess.get_timeline_properties()
        playing = sess.get_playback_info().playback_status == 4  # PLAYING

        pos = tl.position.total_seconds()
        if playing:
            lag = (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
            # browsers report the position only on play/pause/seek, so always add the time since
            if 0 <= lag < 86400:
                pos += lag
            if tl.end_time.total_seconds():
                pos = min(pos, tl.end_time.total_seconds())
        raw = (props.title, props.artist)
        title, artist = clean_meta(props.title, props.artist, sess.source_app_user_model_id)
        with self.lock:
            new_track = raw != self._raw
            self._raw = raw
            self.title, self.artist, self.album = title, artist, props.album_title
            self.duration = tl.end_time.total_seconds()
            self.source = sess.source_app_user_model_id
            cur = self._pos + (time.monotonic() - self._pos_t if self.playing else 0)
            # only resync when we drift / seek, to keep motion smooth
            if new_track or playing != self.playing or abs(cur - pos) > 0.35:
                self._pos, self._pos_t = pos, time.monotonic()
            self.playing = playing
        if new_track:
            cover = await self._read_cover(props)
            with self.lock:
                self.cover = cover
                self.accent = accent_from(cover) if cover else (220, 220, 230)

    @staticmethod
    async def _read_cover(props):
        try:
            import io
            from PIL import Image
            from winrt.windows.storage.streams import Buffer, InputStreamOptions
            st = await props.thumbnail.open_read_async()
            n = st.size
            buf = Buffer(n)
            await st.read_async(buf, n, InputStreamOptions.READ_AHEAD)
            return Image.open(io.BytesIO(bytes(buf))).convert("RGB")
        except Exception:
            return None


_JUNK = re.compile(
    r"\s*[\(\[][^\)\]]*\b(official|officiel|video|vid[ée]o|clip|audio|lyrics?|paroles|visuali[sz]er|"
    r"music video|mv|hd|hq|4k|live|remaster(ed)?)\b[^\)\]]*[\)\]]", re.I)
_CHANNEL_JUNK = re.compile(r"\s*(-\s*topic|vevo|officiel|official|music|tv)\s*$", re.I)


def clean_meta(title, artist, source):
    """Turn browser / YouTube style metadata into a clean (title, artist).
    'Damso - Coeur en miettes (Clip officiel)' by 'Damso Officiel' -> ('Coeur en miettes', 'Damso')."""
    browser = any(b in (source or "").lower() for b in ("chrome", "msedge", "firefox", "opera", "brave")) \
        or re.fullmatch(r"[0-9A-Fa-f]{16}", source or "")     # Firefox registers as a 16-hex-char id
    if not browser:
        return title, artist      # music apps already send clean title/artist
    t = _JUNK.sub("", title or "")
    t = re.sub(r"\s*(\||//)\s.*$", "", t)                    # 'Song | Some Show'
    t = re.sub(r"\s+(ft\.?|feat\.?)\s.*$", "", t, flags=re.I)   # drop featuring credits
    a = artist or ""
    for _ in range(2):
        a = _CHANNEL_JUNK.sub("", a)
    m = re.match(r"^\s*(.+?)\s+[-–—]\s+(.+)$", t)
    if m:                                                    # 'Artist - Title' in the video title
        a, t = m.group(1), m.group(2)
    t = t.strip(" \"'“”") or title
    return t, a.strip() or artist


def accent_from(img):
    """Most vivid of the cover's main colors, lightened so text stays readable."""
    import colorsys
    small = img.resize((64, 64)).quantize(8)
    pal = small.getpalette()
    best, score = None, -1
    for count, idx in small.getcolors():
        r, g, b = pal[idx * 3: idx * 3 + 3]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        sc = count * (0.15 + s) * (0.3 + v)
        if sc > score:
            best, score = (h, s, v), sc
    if best is None:
        return 220, 220, 230
    h, s, v = best
    r, g, b = colorsys.hsv_to_rgb(h, min(s, 0.55), max(v, 0.9))
    return int(r * 255), int(g * 255), int(b * 255)


# --------------------------------------------------------------------------- lyrics
LRC_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text):
    out = []
    for raw in text.splitlines():
        stamps = LRC_RE.findall(raw)
        words = LRC_RE.sub("", raw).strip()
        for m, s in stamps:
            out.append((int(m) * 60 + float(s), words))
    return sorted(out)


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ascii-lyrics/1.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def fetch_lyrics(title, artist, album, duration, force=False):
    """Returns (list[(t, line)] or None, plain_text or None). Raises OSError when offline.
    force=True ignores the cached copy (the 'l' key)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = re.sub(r"[^\w-]+", "_", f"{artist}-{title}")[:150] + ".json"
    cf = CACHE_DIR / key
    data = None
    if cf.exists() and not force:
        try:
            data = json.loads(cf.read_text("utf-8"))
        except ValueError:          # half-written file: search again
            data = None
    if data is None:
        q = {"track_name": title, "artist_name": artist}
        if duration:
            try:
                data = _get("https://lrclib.net/api/get?" + urllib.parse.urlencode(
                    {**q, "album_name": album, "duration": round(duration)}))
            except Exception:
                data = None
        if not data or not data.get("syncedLyrics"):
            try:
                res = _get("https://lrclib.net/api/search?" + urllib.parse.urlencode(q))
                if not res:   # free-text search copes better with odd titles
                    res = _get("https://lrclib.net/api/search?" + urllib.parse.urlencode(
                        {"q": f"{artist} {title}"}))
                synced = [r for r in res if r.get("syncedLyrics")]
                if synced:
                    data = (min(synced, key=lambda r: abs((r.get("duration") or 0) - duration))
                            if duration else synced[0])
                elif res and not data:
                    data = res[0]
            except ValueError:
                pass                # bad answer from the server: treat as not found
        data = data or {}
        if data.get("syncedLyrics") or data.get("plainLyrics"):   # never cache a miss: retry next time
            try:
                tmp = cf.with_suffix(f".{threading.get_ident()}.tmp")
                tmp.write_text(json.dumps(data), "utf-8")
                os.replace(tmp, cf)     # atomic: a crash never leaves a half-written cache file
            except OSError:
                pass                    # the cache is only a speed-up
    synced = parse_lrc(data.get("syncedLyrics") or "")
    return (synced or None), data.get("plainLyrics")


# --------------------------------------------------------------------------- audio
class Audio:
    """System-audio loopback capture -> bass level + spectrum bands."""

    def __init__(self, bands=48):
        self.bands = np.zeros(bands)
        self.level = 0.0
        self.beat = 0.0
        self._prev_bass = 0.0
        self._flux_avg = 0.01
        self._last_onset = 0.0
        self._dev_name = None
        self.ok = False
        self._n = bands
        try:
            self._start()
            self.ok = True
        except Exception:
            pass

    @staticmethod
    def _default_output(p):
        import pyaudiowpatch as pa
        return p.get_device_info_by_index(p.get_host_api_info_by_type(pa.paWASAPI)["defaultOutputDevice"])

    def check_device(self):
        """Reopen the capture when Windows switched output (speakers -> headphones...)."""
        import pyaudiowpatch as pa
        try:
            p = pa.PyAudio()      # a fresh instance: PortAudio only sees new devices on init
            if self._default_output(p)["name"] == self._dev_name:
                p.terminate()
                return
            if self.ok:
                self._stream.close()
                self._p.terminate()
            self._start(p)
            self.ok = True
        except Exception:
            self.ok = False
            self._dev_name = None     # device not ready yet (e.g. Bluetooth): retry next check
            try:
                p.terminate()
            except Exception:
                pass

    def _start(self, p=None):
        import pyaudiowpatch as pa
        p = p or pa.PyAudio()
        self._p = p
        spk = self._default_output(p)
        self._dev_name = spk["name"]
        if not spk.get("isLoopbackDevice"):
            for lb in p.get_loopback_device_info_generator():
                if spk["name"] in lb["name"]:
                    spk = lb
                    break
        self.rate = int(spk["defaultSampleRate"])
        ch = spk["maxInputChannels"]
        n = 2048
        freqs = np.fft.rfftfreq(n, 1 / self.rate)
        edges = np.geomspace(40, 16000, self._n + 1)
        self._idx = [np.where((freqs >= a) & (freqs < b))[0] for a, b in zip(edges[:-1], edges[1:])]
        self._win = np.hanning(n)
        self._buf = np.zeros(n)

        def cb(data, frames, info, status):
            x = np.frombuffer(data, dtype=np.float32).reshape(-1, ch).mean(axis=1)
            self._buf = np.concatenate([self._buf, x])[-n:]
            spec = np.abs(np.fft.rfft(self._buf * self._win))
            b = np.array([spec[i].mean() if len(i) else 0 for i in self._idx])
            b = np.clip(np.log1p(b) / 4.0, 0, 1)
            self.bands = np.maximum(b, self.bands * 0.82)
            bass = float(b[: self._n // 5].mean())          # ~40-130 Hz: kick drum range
            self.level = float(np.sqrt(np.mean(x ** 2))) if len(x) else 0
            # onset = sudden RISE of the bass (spectral flux), compared with its recent average
            flux = max(0.0, bass - self._prev_bass)
            self._prev_bass = bass
            now = time.monotonic()
            if flux > self._flux_avg * 2.8 + 0.006 and now - self._last_onset > 0.28:
                self._last_onset = now
                self.beat = 1.0
            self._flux_avg = self._flux_avg * 0.97 + flux * 0.03
            return (None, pa.paContinue)

        self._stream = p.open(format=pa.paFloat32, channels=ch, rate=self.rate, input=True,
                              input_device_index=spk["index"], frames_per_buffer=512,
                              stream_callback=cb)

    def tick(self):
        self.beat *= 0.85


# --------------------------------------------------------------------------- rendering
# all solid: big block font, then a smaller half-block pixel font
FONTS = ["ansi_shadow", "half5x7"]
_figs, _glyphs = {}, {}

# Color themes: (name, bright, mid, dim). "cover" is filled from the album art.
THEMES = [
    ("amber", (255, 176, 64), (214, 112, 28), (110, 50, 12)),
    ("cover", None, None, None),
    ("phosphor", (130, 255, 150), (50, 190, 85), (20, 85, 40)),
    ("ice", (160, 232, 255), (70, 160, 225), (28, 68, 120)),
    ("rose", (255, 150, 200), (215, 80, 145), (105, 32, 72)),
    ("violet", (200, 165, 255), (140, 95, 230), (62, 38, 115)),
    ("mono", (240, 240, 240), (160, 160, 168), (75, 75, 82)),
]
SETTINGS = CACHE_DIR.parent / "settings.json"


def fig(font):
    if font not in _figs:
        try:
            _figs[font] = pyfiglet.Figlet(font=font, width=10000)
        except Exception:
            _figs[font] = None
    return _figs[font]


def glyph(font, ch):
    """One character rendered in `font`, restyled. Returns (rows, tones) of equal width."""
    key = (font, ch)
    if key in _glyphs:
        return _glyphs[key]
    if font == "half5x7":
        # 5x7 bitmap, two pixel rows packed into one cell with half blocks
        f = fig("5x7")
        bm = f.renderText(ch).rstrip("\n").split("\n")
        hgt = f.Font.height + f.Font.height % 2
        bm = (bm + [""] * hgt)[:hgt]
        w = max(6, max(map(len, bm)))
        bm = [ln.ljust(w) for ln in bm]
        rows = []
        for y in range(0, hgt, 2):
            rows.append("".join(" ▀▄█"[(bm[y][x] != " ") + 2 * (bm[y + 1][x] != " ")] for x in range(w)))
        _glyphs[key] = (rows, [[0] * w for _ in rows])
        return _glyphs[key]
    f = fig(font)
    lines = f.renderText(ch).rstrip("\n").split("\n")
    h = max(f.Font.height, len(lines))
    lines += [""] * (h - len(lines))
    w = max(map(len, lines))
    lines = [ln.ljust(w) for ln in lines]
    rows, tones = [], []
    for y, ln in enumerate(lines):
        r, t = [], []
        for c in ln:
            r.append(c), t.append(0 if c == "█" else 1)   # solid blocks bright, outline darker
        rows.append("".join(r))
        tones.append(t)
    _glyphs[key] = (rows, tones)
    return rows, tones


def is_wide(ch):
    """Japanese / Chinese / Korean characters take two terminal columns."""
    return unicodedata.east_asian_width(ch) in "WF"


def text_width(s):
    return sum(2 if is_wide(c) else 1 for c in s)


_PUNCT = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "\u00a0": " "})


def strip_accents(text):
    """é -> e, ç -> c ... for Latin letters only (keeps Japanese etc. untouched)."""
    out = []
    for ch in text.translate(_PUNCT):
        base = unicodedata.normalize("NFKD", ch)
        if ord(ch) > 127 and base and ord(base[0]) < 128 and base[0].isalpha():
            out.append(base[0])
        else:
            out.append(ch)
    return "".join(out)


_FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def system_font(text):
    """A Windows font that can draw `text` (Japanese, Chinese, Korean...)."""
    hangul = any("\uac00" <= c <= "\ud7a3" or "\u1100" <= c <= "\u11ff" for c in text)
    names = (["malgunbd.ttf"] if hangul else []) + \
        ["YuGothB.ttc", "msyhbd.ttc", "msgothic.ttc", "malgunbd.ttf", "seguisym.ttf", "arialbd.ttf"]
    for n in names:
        if (_FONT_DIR / n).exists():
            return str(_FONT_DIR / n)
    return None


def bitmap_art(text, w, h):
    """Draw `text` with a system font and turn it into solid half-block art (2 pixels per row).
    Used for characters the block font doesn't have (Japanese, Chinese, Korean, symbols)."""
    from PIL import Image, ImageDraw, ImageFont
    path = system_font(text)
    if not path:
        return None
    for ph in (34, 30, 26, 22, 18, 16, 14, 12, 10):          # pixel height of the letters
        font = ImageFont.truetype(path, ph)
        lines, cur = [], ""
        for unit in re.findall(r"\S+\s*", text):          # wrap on spaces, or between CJK chars
            if font.getlength(cur + unit) <= w:
                cur += unit
                continue
            if cur.strip():
                lines.append(cur.rstrip())
                cur = ""
            for ch in unit:
                if font.getlength(cur + ch) <= w or not cur:
                    cur += ch
                else:
                    lines.append(cur.rstrip())
                    cur = ch
        if cur.strip():
            lines.append(cur.rstrip())
        asc, desc = font.getmetrics()
        line_h = (asc + desc + 1) // 2 * 2
        rows = []
        for n, ln in enumerate(lines):
            img = Image.new("L", (max(1, int(font.getlength(ln)) + 2), line_h), 0)
            ImageDraw.Draw(img).text((0, 0), ln, font=font, fill=255)
            px, iw = img.load(), img.width
            part = ["".join(" ▀▄█"[(px[x, y] > 110) + 2 * (px[x, y + 1] > 110)] for x in range(iw))
                    for y in range(0, line_h, 2)]
            while part and not part[0].strip():
                part.pop(0)
            while part and not part[-1].strip():
                part.pop()
            if n:
                rows.append("")
            rows += part
        if rows and len(rows) <= h and max(map(len, rows)) <= w:
            return rows, [[0] * len(r) for r in rows]
    return None


def art_for(text, w, h):
    """Word-wrap `text` into the largest font that fits w x h.
    Returns (rows, tones): rows are strings, tones are per-cell 0/1/2 brightness."""
    text = strip_accents(text.strip()) or "♪"
    block = fig("ansi_shadow")
    if block is None or any(ord(c) not in block.Font.chars for c in text if c != " "):
        try:
            art = bitmap_art(text, w, h)       # Japanese & co: drawn with a system font
            if art:
                return art
        except Exception:
            pass
    for font in FONTS:
        if fig("5x7" if font == "half5x7" else font) is None:
            continue
        try:
            def width(s):
                return sum(len(glyph(font, c)[0][0]) for c in s)
            words, lines, cur = text.split(), [], ""
            for wd in words:
                trial = (cur + " " + wd).strip()
                if width(trial) <= w:
                    cur = trial
                else:
                    if cur:
                        lines.append(cur)
                    cur = wd
            lines.append(cur)
            rows, tones = [], []
            for line in lines:
                gl = [glyph(font, c) for c in line]
                gh = len(gl[0][0])
                for y in range(gh):
                    rows.append("".join(g[0][y] for g in gl))
                    tones.append(sum((g[1][y] for g in gl), []))
                while rows and not rows[-1].strip():
                    rows.pop(), tones.pop()
            if rows and len(rows) <= h and max(map(len, rows)) <= w:
                return rows, tones
        except Exception:
            continue
    # last resort: plain text wrapped by screen width; "\0" fills the 2nd cell of wide chars
    rows, cur, cw = [], "", 0
    for ch in text:
        chw = 2 if is_wide(ch) else 1
        if cw + chw > w:
            rows.append(cur)
            cur, cw = "", 0
        cur += ch + ("\0" if chw == 2 else "")
        cw += chw
    rows = (rows + [cur])[:h] or [""]
    return rows, [[0] * len(r) for r in rows]


def mix(a, b, t):
    """Blend color a toward b by t (0..1)."""
    t = max(0.0, min(1.0, t))
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def fg(rgb):
    return f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


WHITE, GREY, DIM, BG = (245, 245, 245), (120, 120, 130), (55, 55, 62), (0, 0, 0)


class Renderer:
    def __init__(self):
        self.cur_art, self.prev_art = [], []
        self.cur_tones, self.prev_tones = [], []
        self.cur_key = None
        self.t_change = 0.0
        self.reveal = None
        self._cover_key = None
        self._cover_rows = []
        self.level = 0.0      # smoothed loudness
        self.jump_req = False  # set by SPACE: letters jump out of the screen
        self.birds = []        # flying birds: [t0, y_base, direction, duration, phase]
        self.horses = []       # galloping horses: [t0, direction, duration]
        self.pop = 0.0        # current pop size (extra zoom), decays quickly
        self._pop_t = None
        self._hit_t = -10.0   # time of the last pop (for shake + speed lines)
        self.mode = 1         # chosen mode (see MODES)
        self.style = 1        # style actually used for the current change (differs in auto mode)
        self.pending = None   # beat-sync: line waiting for the next bass hit
        self._ptcl = None     # particle paths for the current change
        self._last_beat = 0.0
        self.raining = False  # toggled with 'r'
        self.parts = []       # rain drops / splashes: [kind, x, y, vx, vy, t0, life, ch]
        self._last_now = None

    @staticmethod
    def layout(W, H):
        """Returns (spec_h, area_top, area_h, cover_cols, lyrics_x0, lyrics_w)."""
        spec_h = max(3, H // 7)
        area_top, area_h = 3, H - spec_h - 6
        cover_cols = 0
        if W >= 70 and area_h >= 8:
            cover_cols = min(2 * area_h, W // 3) // 2 * 2   # half-blocks: rows = cols / 2
        lx0 = 2 + (cover_cols + 3 if cover_cols else 0)
        return spec_h, area_top, area_h, cover_cols, lx0, W - lx0 - 2

    def set_line(self, key, text, w, h, now):
        if key == self.cur_key or (self.pending and self.pending[0] == key):
            return
        art, tones = art_for(text, w, h)
        if self.mode == 7 and self.cur_art:
            self.pending = (key, art, tones, now)     # shown on the next bass hit (see frame)
            return
        self._apply(key, art, tones, now)

    def _apply(self, key, art, tones, now):
        self.pending = None
        self.cur_key = key
        self.prev_art, self.prev_tones = self.cur_art, self.cur_tones
        self.cur_art, self.cur_tones = art, tones
        self.t_change = now
        self.reveal = [[random.random() for _ in row] for row in self.cur_art]
        self._ptcl = None
        if self.mode == 8:      # auto: the loudness picks the style
            if self.level < 0.15:
                self.style = random.choice((5, 3))      # calm: neon, typewriter
            elif self.level < 0.35:
                self.style = random.choice((4, 2))      # medium: slide, crt
            else:
                self.style = random.choice((6, 1))      # loud: particles, scramble
        else:
            self.style = self.mode

    def cover_rows(self, img, cols):
        """Album art as rows of truecolor '▀' cells (2 pixels per cell)."""
        key = (id(img), cols)
        if key != self._cover_key:
            self._cover_key = key
            px = img.resize((cols, cols)).load()
            rows = []
            for y in range(0, cols, 2):
                s = []
                for x in range(cols):
                    t, b = px[x, y], px[x, y + 1]
                    s.append(f"\x1b[38;2;{t[0]};{t[1]};{t[2]}m\x1b[48;2;{b[0]};{b[1]};{b[2]}m▀")
                rows.append("".join(s) + "\x1b[0m")
            self._cover_rows = rows
        return self._cover_rows

    def rain(self, W, now, bottom, mid, dim, keep_clear):
        """Rain toggled with 'r'. Falls harder when the music is louder; never drawn over the lyrics."""
        dt = min(0.1, now - self._last_now) if self._last_now else 1 / FPS
        self._last_now = now
        rnd = random.random
        if self.raining:
            for _ in range(int(W * 0.06 * (1 + 2 * self.level)) + (rnd() < 0.5)):
                vy = random.uniform(28, 40) * (1 + self.level)
                self.parts.append(["rain", rnd() * (W + 10), 2, -vy * 0.25, vy, now, 3, "/"])
        alive = []
        for p in self.parts:
            kind, x, y, vx, vy, t0, life, ch = p
            if now - t0 > life:
                continue
            x, y = x + vx * dt, y + vy * dt
            p[1], p[2] = x, y
            if y >= bottom:
                if kind == "rain" and rnd() < 0.4:
                    alive.append(["splash", x, bottom - 1, 0, 0, now, 0.15, random.choice(".,'")])
                continue
            alive.append(p)
            ix, iy = int(x), int(y)
            if not (2 <= iy < bottom and 0 <= ix < W):
                continue
            if keep_clear and keep_clear[0] <= ix < keep_clear[2] and keep_clear[1] <= iy < keep_clear[3]:
                continue
            self._put(iy, ix, ch, mix(dim, mid, 0.5) if kind == "rain" else mid)
        self.parts = alive[-2500:]

    def frame(self, W, H, now, media, audio, upcoming, status, offset, theme):
        grid = [[" "] * W for _ in range(H)]
        col = [[None] * W for _ in range(H)]
        beat = audio.beat if audio.ok else 0.0
        name, bright, mid, dim = theme
        if bright is None:   # "cover" theme: shades of the album's accent color
            bright = media.accent
            mid, dim = mix(bright, BG, 0.35), mix(bright, BG, 0.65)
        accent = bright
        tone_col = (bright, mid, dim)
        spec_h, area_top, area_h, cover_cols, lx0, lw = self.layout(W, H)
        lyr_bottom = H - spec_h - 3
        lvl = min(1.0, audio.level * 4) if audio.ok else 0.0
        self.level = self.level * 0.8 + lvl * 0.2
        onset = beat > 0.95 and self._last_beat < 0.9      # a fresh bass hit this frame
        self._last_beat = beat
        if self.pending and (self.mode != 7 or onset or now - self.pending[3] > 0.4):
            self._apply(*self.pending[:3], now)

        def put(y, x, ch, c):
            if 0 <= y < H and 0 <= x < W:
                grid[y][x], col[y][x] = ch, c
        self._put = put

        def put_text(y, x, s, c, maxw):
            """Write plain text; a wide (CJK) char fills two cells, the 2nd left empty."""
            end = x + maxw
            for ch in s:
                cw = 2 if is_wide(ch) else 1
                if x + cw > min(end, W):
                    break
                put(y, x, ch, c)
                if cw == 2:
                    put(y, x + 1, "", c)
                x += cw

        # header + progress bar
        hdr = f" ♪ {media.title} — {media.artist} " if media.title else " waiting for Spotify… "
        hdr += f"[{name}] [mode {self.mode} {MODES[self.mode]}"
        hdr += f" → {MODES[self.style]}] " if self.mode == 8 else "] "
        if self.raining:
            hdr += "[rain] "
        if offset:
            hdr += f"[offset {offset:+.1f}s] "
        if status:
            hdr += f"[{status}] "
        put_text(0, 0, hdr, WHITE, W)
        if media.duration:
            filled = int(media.position() / media.duration * W)
            for i in range(W):
                grid[1][i] = "━" if i < filled else "─"
                col[1][i] = accent if i < filled else DIM

        # spectrum at the bottom, in the accent color
        if audio.ok:
            nb = len(audio.bands)
            for x in range(W):
                hgt = audio.bands[x * nb // W] * spec_h
                for k in range(spec_h):
                    fill = hgt - k
                    if fill > 0:
                        y = H - 1 - k
                        grid[y][x] = "█" if fill >= 1 else "▄"
                        col[y][x] = mix(BG, accent, 0.25 + 0.35 * k / spec_h)

        def geom(art):
            """Top-left corner of `art` centred in the lyrics area."""
            aw = max(map(len, art)) if art else 0
            return (lx0 + max(0, (lw - aw) // 2), area_top + max(0, (area_h - len(art)) // 2), aw)

        ax0, ay0, aw = geom(self.cur_art)
        self.rain(W, now, lyr_bottom, mid, dim,
                  (ax0 - 2, ay0 - 1, ax0 + aw + 2, ay0 + len(self.cur_art) + 1) if self.cur_art else None)

        # upcoming line (dim, small)
        if upcoming:
            s = "› " + upcoming
            x0 = lx0 + max(0, (lw - text_width(s)) // 2)
            put_text(H - spec_h - 2, x0, s, GREY, lx0 + lw - x0)

        # album cover
        cover = {}
        if cover_cols and media.cover is not None:
            rows = self.cover_rows(media.cover, cover_cols)
            y0 = area_top + (area_h - len(rows)) // 2
            for r, s in enumerate(rows):
                cover[y0 + r] = s

        def cell_col(tone):
            # bright cells flash slightly toward white on bass hits
            return mix(tone_col[tone], WHITE, beat * 0.45) if tone == 0 else tone_col[tone]

        def draw(art, tones, src_row=None, colour=None, keep=None, dy=0):
            """Draw `art`; src_row maps a screen row offset -> art row (for squash effects),
            colour(tone) overrides the colour, keep(r, c) can hide cells."""
            if not art:
                return
            x0, y0, _ = geom(art)
            n = len(art)
            for sy in range(n):
                r = src_row(sy) if src_row else sy
                if r is None or not 0 <= r < n:
                    continue
                y = y0 + sy + dy
                if not 2 <= y < lyr_bottom:
                    continue
                for c, ch in enumerate(art[r]):
                    if ch == " " or not lx0 <= x0 + c < W:
                        continue
                    if keep and not keep(r, c):
                        continue
                    cc = colour(tones[r][c], r, c) if colour else cell_col(tones[r][c])
                    if cc is not None:
                        grid[y][x0 + c], col[y][x0 + c] = ch, cc

        t = now - self.t_change
        style = self.style

        def ease(p):
            return 1 - (1 - p) ** 3

        # ---- beat pop: letters zoom out of the screen on bass hits, with depth echoes behind
        dt = min(0.1, now - self._pop_t) if self._pop_t else 1 / FPS
        self._pop_t = now
        self.pop *= 0.87 ** (dt * 30)          # slower settle so the pop reads
        if self.jump_req:                 # SPACE pressed: make the letters jump
            self.jump_req = False
            self.pop, self._hit_t = 0.40, now
        popping = self.pop > 0.012 and self.cur_art

        def zoom(scale, colour, ox=0, oy=0):
            """Draw the current line scaled around its centre (nearest-neighbour)."""
            art, tones = self.cur_art, self.cur_tones
            x0, y0, aw = geom(art)
            ah = len(art)
            cx, cy = x0 + aw / 2 + ox, y0 + ah / 2 + oy
            for Y in range(int(cy - ah * scale / 2) - 1, int(cy + ah * scale / 2) + 2):
                r = int(math.floor((Y + 0.5 - cy) / scale + ah / 2))
                if not 0 <= r < ah or not 2 <= Y < lyr_bottom:
                    continue
                row = art[r]
                for X in range(int(cx - aw * scale / 2) - 1, int(cx + aw * scale / 2) + 2):
                    c = int(math.floor((X + 0.5 - cx) / scale + aw / 2))
                    if 0 <= c < len(row) and row[c] != " " and lx0 <= X < W:
                        grid[Y][X], col[Y][X] = row[c], colour(tones[r][c])

        if popping:
            s = 1 + self.pop
            since = now - self._hit_t
            ox = oy = 0
            if since < 0.45:                              # hop: up and back down
                oy = -int(round(3 * math.sin(math.pi * since / 0.45)))
            if since < 0.15:                              # impact shake
                ox = random.choice((-2, -1, 1, 2))
            if since < 0.3:           # comic-style speed lines bursting outward
                x0, y0, aw = geom(self.cur_art)
                ah = len(self.cur_art)
                cx, cy = x0 + aw / 2, y0 + ah / 2
                rx, ry = aw * s / 2 + 2, ah * s / 2 + 1
                grow = since / 0.3
                for i in range(20):
                    ang = i / 20 * 2 * math.pi + 0.15
                    dx, dy = math.cos(ang), math.sin(ang) * 0.5
                    ch = "─" if abs(dy) < 0.15 else ("│" if abs(dx) < 0.25 else ("╲" if dx * dy > 0 else "╱"))
                    for k in range(int(4 + 10 * grow)):
                        d = 1 + grow * 6 + k
                        X, Y = int(cx + dx * (rx + d * 2)), int(cy + dy * (ry + d))
                        if lx0 <= X < W and 2 <= Y < lyr_bottom:
                            put(Y, X, ch, mix(WHITE if k < 3 else bright, BG, grow * 0.7 + k * 0.04))
            # echoes: where the letters came from, fading into depth (3 layers on strong hits)
            for k, f in ((3, 0.65), (2, 0.4), (1, 0.15)):
                zoom(1 + self.pop * (1 - k / 4), lambda tone, f=f: mix(mid if tone == 0 else dim, BG, f), ox // 2, oy)
            flash = min(1.0, self.pop / 0.40) * 0.85
            zoom(s, lambda tone: mix(tone_col[tone], WHITE, flash), ox, oy)
        elif style == 1:
            # ---- mode 1: scramble / decode
            prog = min(1.0, t / TRANSITION)
            if prog < 1:
                x0, y0, _ = geom(self.prev_art)
                for r, line in enumerate(self.prev_art):
                    for c, ch in enumerate(line):
                        if ch != " " and random.random() > prog * 1.6:
                            put(y0 + r, x0 + c, random.choice(".:'`*"), dim)
            x0, y0, _ = geom(self.cur_art)
            for r, line in enumerate(self.cur_art):
                for c, ch in enumerate(line):
                    if ch == " ":
                        continue
                    rv = self.reveal[r][c]
                    if rv <= prog:
                        put(y0 + r, x0 + c, ch, cell_col(self.cur_tones[r][c]))
                    elif rv - prog < 0.35:
                        put(y0 + r, x0 + c, random.choice(GLYPHS), WHITE if random.random() < 0.2 else mid)
        elif style == 2:
            # ---- mode 2: CRT  (old line collapses into a glowing scan line, new one opens from it)
            OUT, LINE, IN = 0.28, 0.12, 0.38

            def squash(art, s):
                n = len(art)
                mid_r = (n - 1) / 2
                s = max(s, 1e-3)
                return lambda sy: int(round(mid_r + (sy - mid_r) / s)) if abs(sy - mid_r) <= mid_r * s + 0.5 else None

            def scanline(art, width_frac, c):
                if not art:
                    return
                x0, y0, aw = geom(art)
                yc = y0 + len(art) // 2
                half = int(aw / 2 * width_frac)
                xm = x0 + aw // 2
                for x in range(xm - half, xm + half + 1):
                    if lx0 <= x < W:
                        put(yc, x, "━", c)
                put(yc, xm, "●" if width_frac < 0.3 else "━", WHITE)

            if t < OUT and self.prev_art:
                p = t / OUT
                draw(self.prev_art, self.prev_tones, squash(self.prev_art, 1 - ease(p)),
                     lambda tone, r, c: mix(tone_col[tone], WHITE, p))
                if p > 0.6:
                    scanline(self.prev_art, 1.0, mix(bright, WHITE, p))
            elif t < OUT + LINE and self.prev_art:
                p = (t - OUT) / LINE
                scanline(self.cur_art or self.prev_art, 1 - 0.5 * math.sin(p * math.pi), WHITE)
            else:
                ti = t - (OUT + LINE if self.prev_art else 0)
                p = min(1.0, ti / IN)
                if p < 1:
                    draw(self.cur_art, self.cur_tones, squash(self.cur_art, ease(p)),
                         lambda tone, r, c: mix(WHITE, tone_col[tone], ease(p)))
                    if p < 0.5:
                        scanline(self.cur_art, 1.0, mix(WHITE, bright, p * 2))
                else:
                    draw(self.cur_art, self.cur_tones)
        elif style == 3:
            # ---- mode 3: typewriter (backspace the old line, type the new one with a cursor)
            ERASE, TYPE = 0.15, 0.65
            if t < ERASE and self.prev_art:
                cut = int(max(map(len, self.prev_art)) * (1 - t / ERASE))
                draw(self.prev_art, self.prev_tones, keep=lambda r, c: c < cut)
                x0, y0, _ = geom(self.prev_art)
                for yy in range(y0, y0 + len(self.prev_art)):
                    put(yy, x0 + cut, "▌", WHITE)
            elif self.cur_art:
                ti = t - (ERASE if self.prev_art else 0)
                p = min(1.0, ti / TYPE)
                cut = int(max(map(len, self.cur_art)) * p)
                draw(self.cur_art, self.cur_tones, keep=lambda r, c: c < cut)
                if p < 1 or (ti < TYPE + 1.5 and int(now * 2.5) % 2 == 0):   # cursor blinks a bit after
                    x0, y0, _ = geom(self.cur_art)
                    for yy in range(y0, y0 + len(self.cur_art)):
                        put(yy, x0 + cut + 1, "▌", bright)
        elif style == 4:
            # ---- mode 4: slide (old line pushed up and out, new one slides in from below)
            p = min(1.0, t / 0.45)
            e = ease(p)
            if p < 1 and self.prev_art:
                draw(self.prev_art, self.prev_tones, dy=-int(round(e * (len(self.prev_art) + 2))),
                     colour=lambda tone, r, c: mix(tone_col[tone], BG, e * 0.8))
            draw(self.cur_art, self.cur_tones, dy=int(round((1 - e) * (len(self.cur_art) + 2))))
        elif style == 5:
            # ---- mode 5: neon (old tube dies, new one stutters on letter by letter)
            OFF = 0.12
            if t < OFF and self.prev_art:
                draw(self.prev_art, self.prev_tones, colour=lambda tone, r, c: mix(tone_col[2], BG, t / OFF))
            ti = t - (OFF if self.prev_art else 0)
            if ti >= 0:
                pattern = ((0.0, 0.5), (0.06, 0), (0.12, 0.8), (0.17, 0), (0.30, 1.25), (0.34, 0.15), (0.40, 1.0))

                def ncol(tone, r, c):
                    tt = ti - ((c // 8) * 37 % 11) / 11 * 0.18     # each letter has its own delay
                    v = 0
                    for ts, val in pattern:
                        if tt >= ts:
                            v = val
                    if v <= 0:
                        return None
                    base = cell_col(tone)
                    return mix(base, WHITE, v - 0.9) if v > 1 else mix(BG, base, v)
                if ti > 0.6:                    # lit: steady, with a rare electric hum
                    hum = random.random() < 0.015
                    draw(self.cur_art, self.cur_tones,
                         colour=(lambda tone, r, c: mix(cell_col(tone), BG, 0.45)) if hum else None)
                else:
                    draw(self.cur_art, self.cur_tones, colour=ncol)
        elif style == 6:
            # ---- mode 6: particles (old letters burst into dots that fly into the new letters)
            D = 0.85
            p = min(1.0, t / D)
            if p < 1 and self.cur_art:
                if self._ptcl is None:
                    nx0, ny0, _ = geom(self.cur_art)
                    tgt = [(nx0 + c, ny0 + r) for r, row in enumerate(self.cur_art)
                           for c, ch in enumerate(row) if ch != " " and self.cur_tones[r][c] == 0]
                    src = []
                    if self.prev_art:
                        ox0, oy0, _ = geom(self.prev_art)
                        src = [(ox0 + c, oy0 + r) for r, row in enumerate(self.prev_art)
                               for c, ch in enumerate(row) if ch != " "]
                    tgt = random.sample(tgt, min(len(tgt), 350))
                    self._ptcl = []
                    for tx, ty in tgt:
                        sx, sy = random.choice(src) if src else (random.uniform(lx0, W), random.choice((2, lyr_bottom)))
                        self._ptcl.append((sx, sy, tx, ty, random.uniform(0, 0.25), random.uniform(-6, 6)))
                if p < 0.25 and self.prev_art:
                    draw(self.prev_art, self.prev_tones, colour=lambda tone, r, c: mix(tone_col[tone], BG, p * 4))
                for sx, sy, tx, ty, d, cv in self._ptcl:
                    q = max(0.0, min(1.0, (p - d) / 0.6))
                    e = ease(q)
                    x = sx + (tx - sx) * e + cv * math.sin(q * math.pi)
                    y = sy + (ty - sy) * e
                    if 2 <= y < lyr_bottom:
                        put(int(round(y)), int(round(x)), "*" if q < 0.7 else "·", mix(WHITE, bright, q))
                if p > 0.7:
                    f = (p - 0.7) / 0.3
                    draw(self.cur_art, self.cur_tones, colour=lambda tone, r, c: mix(BG, cell_col(tone), f))
            else:
                draw(self.cur_art, self.cur_tones)
        elif style == 7:
            # ---- mode 7: beat cut (the change waits for the next bass hit, then a white-hot cut)
            p = min(1.0, t / 0.35)
            if p < 1:
                glitch = t < 0.12
                shift = {r: random.choice((-2, -1, 1, 2)) for r in range(len(self.cur_art))
                         if glitch and random.random() < 0.3}
                x0, y0, _ = geom(self.cur_art)
                for r, line in enumerate(self.cur_art):
                    for c, ch in enumerate(line):
                        if ch != " ":
                            put(y0 + r, x0 + c + shift.get(r, 0), ch,
                                mix(WHITE, cell_col(self.cur_tones[r][c]), ease(p)))
            else:
                draw(self.cur_art, self.cur_tones)


        self._creatures(now, W, lyr_bottom, grid, put, mid, dim, bright, H)
        return self._compose(grid, col, cover, cover_cols, W, H)

    def _creatures(self, now, W, lyr_bottom, grid, put, mid, dim, bright, H):
        """Birds ('o') and horses ('h') drawn on top of the frame."""
        def sprite(fr, x0, y0, core, edge, glow):
            """Draw half-block sprite rows with a soft glow halo around them."""
            cells = {(y0 + r, x0 + c): ch for r, row in enumerate(fr) for c, ch in enumerate(row) if ch != " "}
            for (y, x) in cells:
                for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (0, -2), (0, 2), (-1, -1), (-1, 1), (1, -1), (1, 1)):
                    yy, xx = y + dy, x + dx
                    if (yy, xx) not in cells and 2 <= yy < lyr_bottom and 0 <= xx < W and grid[yy][xx] == " ":
                        put(yy, xx, "░", glow)
            for (y, x), ch in cells.items():
                if 2 <= y < lyr_bottom:
                    put(y, x, ch, core if ch == "█" else edge)

        # ---- glowing blue birds flying across ('o')
        scale = 2 if H >= 34 and W >= 110 else 1
        alive = []
        for b in self.birds:
            t0, yb, d, dur, ph = b
            p = (now - t0) / dur
            if p > 1:
                continue
            alive.append(b)
            fr = sprite_frame(_BIRD_PX, _BIRD_SEQ[int((now - t0) / 0.11) % 4], scale, d < 0)
            bw = len(fr[0])
            x0 = int(-bw + p * (W + bw)) if d > 0 else int(W - p * (W + bw))
            y0 = int(yb + 2.5 * math.sin(p * math.pi * 3 + ph))     # gentle up/down glide
            sprite(fr, x0, y0, BIRD_CORE, BIRD_EDGE, BIRD_GLOW)
        self.birds = alive

        # ---- galloping horses with jockey ('h'), shaded ASCII in the theme colours
        alive = []
        for hz in self.horses:
            t0, d, dur = hz
            p = (now - t0) / dur
            if p > 1:
                continue
            alive.append(hz)
            ground = lyr_bottom - 1
            cols = max(30, min(int(W * 0.45), 110, int((ground - 3) / 0.31)))
            fr = horse_frames(cols)[int((now - t0) / 0.07) % HORSE_FRAMES]
            bw = len(fr[0])
            x0 = int(-bw + p * (W + bw)) if d > 0 else int(W - p * (W + bw))
            y0 = ground - len(fr) + 1
            for k in range(8):                                                 # dust behind the hooves
                dx = (-k * 3 + bw // 3) if d > 0 else (bw - bw // 3 + k * 3)
                if random.random() < 0.6:
                    put(ground - (k % 2), x0 + dx + random.randint(-2, 2), random.choice(".·'`"), dim)
            for r, line in enumerate(fr):
                if d < 0:
                    line = line[::-1]
                y = y0 + r
                if not 2 <= y < lyr_bottom:
                    continue
                for c, ch in enumerate(line):
                    if ch != " ":
                        i = HORSE_RAMP.index(ch)
                        put(y, x0 + c, ch, bright if i >= 7 else (mid if i >= 4 else dim))
        self.horses = alive

    @staticmethod
    def _compose(grid, col, cover, cover_cols, W, H):
        """Turn the character/colour grid into one terminal string (cover rows spliced in)."""
        out, last = ["\x1b[H"], None
        cx0 = 2
        for y in range(H):
            x = 0
            while x < W:
                if x == cx0 and y in cover:
                    out.append(cover[y])
                    last = None
                    x += cover_cols
                    continue
                c = col[y][x]
                if c is not None and c != last:
                    out.append(fg(c))
                    last = c
                out.append(grid[y][x] if grid[y][x] != "\0" else "")
                x += 1
            if y < H - 1:
                out.append("\n")
        return "".join(out)


# --------------------------------------------------------------------------- main
def main():
    os.system("")  # enable ANSI on Windows consoles
    sys.stdout.reconfigure(encoding="utf-8")
    media, audio, rend = Media(), Audio(), Renderer()
    lyrics = {"key": None, "synced": None, "plain": None, "status": "", "force": False}
    offset = 0.0
    try:
        saved = json.loads(SETTINGS.read_text("utf-8"))
    except (OSError, ValueError):
        saved = {}
    names = [t[0] for t in THEMES]
    theme_i = names.index(saved["theme"]) if saved.get("theme") in names else 0
    rend.mode = saved["mode"] if saved.get("mode") in MODES else 1

    def save_settings():
        try:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps({"theme": THEMES[theme_i][0], "mode": rend.mode}), "utf-8")
        except Exception:
            pass

    def loader(title, artist, album, dur, key, force):
        lyrics["status"] = "fetching lyrics…"
        try:
            synced, plain = fetch_lyrics(title, artist, album, dur, force)
        except OSError:
            if lyrics["key"] == key:
                lyrics["status"] = "can't reach lyrics server, press l to retry"
            return
        if lyrics["key"] == key:
            lyrics["synced"], lyrics["plain"] = synced, plain
            lyrics["status"] = "" if synced else ("unsynced lyrics" if plain else "no lyrics found")

    sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J")
    try:
        last_size = None
        next_dev_check = time.monotonic() + 3
        while True:
            t0 = time.perf_counter()
            W, H = shutil.get_terminal_size((120, 35))
            W -= 1
            while msvcrt.kbhit():
                k = msvcrt.getwch()
                if k in "qQ\x1b":
                    return
                if k == "+":
                    offset += 0.1
                elif k == "-":
                    offset -= 0.1
                elif k == "0":
                    offset = 0.0
                elif k in "lL":            # search again, ignoring the cached copy
                    lyrics["key"], lyrics["force"] = None, True
                elif k in "oO":           # send a glowing blue bird across the screen
                    rend.birds.append([time.monotonic(), random.uniform(4, max(5, H * 0.45)),
                                       random.choice((1, -1)), random.uniform(3.5, 5.5),
                                       random.uniform(0, 6.3)])
                elif k in "hH":           # send a golden horse galloping across
                    rend.horses.append([time.monotonic(), random.choice((1, -1)), random.uniform(3.0, 4.5)])
                elif k == " ":
                    rend.jump_req = True
                elif k in "rR":
                    rend.raining = not rend.raining
                elif k in "tT":
                    rend.mode = rend.mode % len(MODES) + 1
                    save_settings()
                elif k in "12345678":
                    rend.mode = int(k)
                    save_settings()
                elif k in "cC":
                    theme_i = (theme_i + 1) % len(THEMES)
                    save_settings()

            if time.monotonic() > next_dev_check:
                audio.check_device()
                next_dev_check = time.monotonic() + 3
            if (W, H) != last_size:
                sys.stdout.write("\x1b[2J")
                rend.cur_key = None  # re-render art at new size
                last_size = (W, H)

            key = (media.title, media.artist)
            if media.title and key != lyrics["key"]:
                force, lyrics["force"] = lyrics["force"], False
                lyrics.update(key=key, synced=None, plain=None)
                rend.cur_key = None
                threading.Thread(target=loader, daemon=True,
                                 args=(media.title, media.artist, media.album, media.duration, key, force)).start()

            now = time.monotonic()
            pos = media.position() + offset
            _, _, art_h, _, _, art_w = rend.layout(W, H)
            upcoming = ""
            if not media.title:
                rend.set_line("idle", "play something", art_w, art_h, now)
            elif lyrics["synced"]:
                lines = lyrics["synced"]
                i = max((j for j, (t, _) in enumerate(lines) if t <= pos), default=-1)
                text = lines[i][1] if i >= 0 else media.title
                if not text:
                    text = "♪ ♪ ♪"
                if i + 1 < len(lines):
                    upcoming = lines[i + 1][1]
                rend.set_line((key, i), text, art_w, art_h, now)
            else:
                rend.set_line((key, "title"), media.title, art_w, art_h, now)
                upcoming = media.artist

            audio.tick()
            sys.stdout.write(rend.frame(W, H, now, media, audio, upcoming, lyrics["status"], offset, THEMES[theme_i]))
            sys.stdout.flush()
            time.sleep(max(0, 1 / FPS - (time.perf_counter() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
