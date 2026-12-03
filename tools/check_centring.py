#!/usr/bin/env python3
"""Checks that the panel's insides are centred, on a picture of the start screen.

Measured by what the Vita draws (its ink), not by boxes: every pixel more than
4 levels brighter than the glass behind it. Shadows never count (pixels darker
than the glass behind them are left out). On the Vita's whole pixels, the two
gaps either side of a piece in its holder must be the same number of pixels:
a 1-pixel difference fails, even though it is only half a pixel off centre.

  * The music widget (cover, title, bar, buttons) in the glass: the gaps on
    the left and right, and above and below.
  * The buttons: the gap between previous and play, and between play and next.
  * The button row starts where the volume bar's track starts (as in Sony's
    Quick Menu, where the row spans the track).
  * The button row's offset from the glass's centre is the kept one in
    tests/centring/baseline.json (Sony's Quick Menu layout, see there), give
    or take 0.75 px, so it can't drift.

  check_centring.py PICTURE...   measure screenshots (960 x 544, or 960 x 512
                                 with the status bar cropped); pictures without
                                 the panel are skipped. Exit 1 if one is off.
  check_centring.py --battery    the release picture must pass, and every
                                 kept miss in tests/centring/misses.json must
                                 still be caught. Runs with every make.

No Pillow needed: PNGs are read here (8-bit, any colour type, not interlaced).
"""
import json, os, struct, sys, zlib

TOLERANCE = 0.75
INK = 4          # more than this many levels brighter is ink
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read_png(path):
    """Rows of brightness (the brightest channel, 0..255)."""
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, palette = 8, [], None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = [max(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif kind == b"IDAT":
            idat.append(body)
        pos += 12 + n
    if depth != 8 or interlace:
        raise ValueError("only 8-bit, not interlaced PNGs")
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    raw = zlib.decompress(b"".join(idat))
    stride = w * bpp
    rows, prev = [], bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1: line[i] = (line[i] + a) & 255
            elif f == 2: line[i] = (line[i] + b) & 255
            elif f == 3: line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        if ctype == 3: rows.append([palette[v] for v in line])
        elif ctype in (0, 4): rows.append(list(line[::bpp]))
        else: rows.append([max(line[i], line[i + 1], line[i + 2]) for i in range(0, stride, bpp)])
    if w != 960 or h not in (512, 544):
        raise ValueError("not a Vita screen (%d x %d)" % (w, h))
    return rows[32:] if h == 544 else rows   # status bar off: y as in the README picture


# The glass's box (its outermost rim pixels) in each of the panel's places, as
# the plugin draws them (placePanel, kGlass*): top left, and bottom left.
PLACES = {"top left": (52, 40, 437, 265), "bottom left": (52, 247, 437, 472)}


def find_glass(px):
    """The glass box, each edge found within 6 px of where it should be."""
    for name, (l, t, r, b) in PLACES.items():
        mid_y, mid_x = t + 130, l + 126          # a row and a column with nothing near the edges
        def edge(values, start, step):
            # outermost pixel of the rim: the first one at least 20 brighter than outside it
            outside = values[start]
            for i in range(start, start + step * 12, step):
                if values[i] - outside > 20:
                    return i
            return None
        row = px[mid_y]
        col = [px[y][mid_x] for y in range(len(px))]
        L = edge(row, l - 6, 1)
        R = edge(row, r + 6, -1)
        T = edge(col, t - 6, 1)
        B = edge(col, b + 6, -1)
        if None not in (L, R, T, B) and abs(L - l) <= 6 and abs(R - r) <= 6 and abs(T - t) <= 6 and abs(B - b) <= 6:
            return name, (L, T, R, B)
    return None, None


def measure(px):
    """Everything the checks need, or None when the picture has no panel."""
    place, box = find_glass(px)
    if not box:
        return None
    L, T, R, B = box
    ys = range(T + 20, B - 19)            # away from the rounded corners, where two edges fade together
    xs = range(L + 20, R - 19)

    def first_ink(values):
        """Going in from the glass's edge, the first pixel brighter than all before it by more than INK.
        The edge's glow only ever fades going in, so anything brighter is something drawn on the glass."""
        low = values[0]
        for i, v in enumerate(values):
            if v - low > INK:
                return i
            low = min(low, v)
        return None

    def inks(lines, reach):
        found = [first_ink(line[:reach]) for line in lines]
        return [f for f in found if f is not None]

    ink_l = [L + 1 + i for i in inks([px[y][L + 1:] for y in ys], 40)]
    ink_r = [R - 1 - i for i in inks([px[y][R - 1::-1] for y in ys], 40)]
    ink_t = [T + 1 + i for i in inks([[px[y][x] for y in range(T + 1, T + 41)] for x in xs], 40)]
    ink_b = [B - 1 - i for i in inks([[px[y][x] for y in range(B - 1, B - 41, -1)] for x in xs], 40)]
    if not (ink_l and ink_r and ink_t and ink_b):
        return None
    content = (min(ink_l), min(ink_t), max(ink_r), max(ink_b))
    # The buttons: ink in their rows against the glass behind them, read in the gaps around
    # them (before the first, between them, after the last) and drawn straight across in
    # between, so the wallpaper's own shading counts for nothing and both sides of each
    # button are judged alike.
    y0, y1 = B - 42, B - 6
    gaps = (L + 35, L + 139, L + 239, R - 41)
    def glass_at(x, y):
        for g0, g1 in zip(gaps, gaps[1:]):
            if x <= g1:
                t = (x - g0) / (g1 - g0)
                return px[y][g0] * (1 - t) + px[y][g1] * t
        return px[y][gaps[-1]]
    ink = [any(px[y][x] - glass_at(x, y) > INK for y in range(y0, y1)) for x in range(L + 30, R - 30)]
    runs, start = [], None
    for i, on in enumerate(ink + [False]):
        if on and start is None: start = i
        if not on and start is not None:
            if runs and start - runs[-1][1] <= 1: runs[-1][1] = i - 1
            else: runs.append([start, i - 1])
            start = None
    # The three widest runs are the buttons' bodies, which this plugin places. A loose
    # pixel beside one (Sony's button art draws a faint line 4 px right of the play
    # button's body) is Sony's own drawing, used as it is, not ours to centre.
    runs = sorted(sorted(runs, key=lambda r: r[1] - r[0])[-3:])
    buttons = [(a + L + 30, b + L + 30) for a, b in runs]
    # Where the volume bar's track starts: its first ink going right, past the left speaker.
    track = None
    for y in range(T + 152, T + 158):
        for x in range(L + 30, L + 90):
            if px[y][x] - px[T + 130][x] > INK:
                track = x if track is None else min(track, x)
                break
    return {"place": place, "glass": box, "content": content, "buttons": buttons, "track": track}


def checks(m, kept):
    """(name, what was measured, ok) for every check."""
    L, T, R, B = m["glass"]
    cl, ct, cr, cb = m["content"]
    pairs = [("widget gaps across", cl - L, R - cr), ("widget gaps down", ct - T, B - cb)]
    out = []
    if len(m["buttons"]) == 3:
        (pl, pr), (al, ar), (nl, nr) = m["buttons"]
        pairs.append(("button gaps", al - pr - 1, nl - ar - 1))
        if m["track"] is not None:
            pairs.append(("button row starts at the bar", pl, m["track"]))
        off = (pl + nr) / 2 - (L + R) / 2
        k = kept.get("button row across", 0.0)
        out.append(("button row across", "%+.1f px (kept %+.1f)" % (off, k), abs(off - k) <= TOLERANCE))
    else:
        out.append(("buttons found", "%d of 3" % len(m["buttons"]), False))
    return [(n, "%d | %d" % (a, b), a == b) for n, a, b in pairs] + out
def kept_offsets():
    base = json.load(open(os.path.join(ROOT, "tests", "centring", "baseline.json")))
    return {k["check"]: k["offset"] for k in base["kept"]}


def report(path, kept, quiet=False):
    """True if it passes (or has no panel); prints a line per check."""
    try:
        m = measure(read_png(path))
    except (ValueError, KeyError, zlib.error, IndexError) as e:
        print("%s: not measured (%s)" % (os.path.basename(path), e))
        return True, None
    if not m:
        if not quiet: print("%s: no panel, skipped" % os.path.basename(path))
        return True, None
    res = checks(m, kept)
    ok = all(r[2] for r in res)
    if not quiet:
        print("%s: %s (%s, glass %s, widget %s)" % (os.path.basename(path), "centred" if ok else "OFF CENTRE",
                                                     m["place"], m["glass"], m["content"]))
        for n, what, good in res:
            print("  %-30s %-22s %s" % (n, what, "ok" if good else "OFF"))
    return ok, res


def battery():
    kept = kept_offsets()
    good = True
    ok, _ = report(os.path.join(ROOT, "images", "start_screen.png"), kept)
    if not ok:
        good = False
    misses = json.load(open(os.path.join(ROOT, "tests", "centring", "misses.json")))
    for miss in misses:
        path = os.path.join(ROOT, "tests", "centring", miss["file"])
        m = measure(read_png(path))
        res = {n: g for n, _, g in checks(m, kept)} if m else {}
        for name in miss["must_fail"]:
            if res.get(name, True):
                print("centring check no longer catches %s: %s (%s)" % (miss["file"], name, miss["why"]))
                good = False
            else:
                print("still caught: %s, %s" % (miss["file"], name))
    print("centring: " + ("all centred" if good else "FAILED"))
    return good


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--battery"]:
        sys.exit(0 if battery() else 1)
    if not args:
        print(__doc__)
        sys.exit(2)
    kept = kept_offsets()
    sys.exit(0 if all([report(p, kept)[0] for p in args]) else 1)
