# Builds borders.json and the frame pictures for every Custom Card border, for profile pictures and banners.
#   The list (names, rarity, where each comes from) is Marvel Snap Zone's border page.
#   Moving borders: snap.fan's animated preview of each border on a card. The frame is cut out of each picture and
#     laid flat (borders/<id>.anim.webp, 24 pictures in a loop), with the first one as the still (borders/<id>.webp).
#   Others: Marvel Snap Zone's tilted 3D picture of the frame, laid flat (still only).
#   Borders with neither are drawn by the app from their colours.
# Run by .github/workflows/update-cards.yml. Needs Pillow and numpy.
import hashlib, io, json, os, re, statistics, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import numpy as np
from PIL import Image, ImageDraw

UA = {"User-Agent": "Mozilla/5.0 (compatible; SNAP-Stat-border-updater/1.0; +https://github.com/rhaddaddy/snap-stat)"}
OUT_DIR = "borders"; os.makedirs(OUT_DIR, exist_ok=True)
W_OUT, H_OUT, R = 200, 250, 25  # the ring is 12.5% of the width and 10% of the height (the app's border-image slice)
ANIM = "https://game-assets.snap.fan/ConvertedRenders/Borders/{}.webp"


TIMEOUT, TRIES, WORKERS = 15, 2, 8  # a slow site can't hold the run up: short waits, one more try, and several borders at once


def get(url, binary=False, method="GET"):
    for n in range(TRIES):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=UA, method=method), timeout=TIMEOUT)
            if method == "HEAD": return dict(r.headers)
            b = r.read()
            return b if binary else b.decode("utf-8", "replace")
        except Exception:
            if n == TRIES - 1: raise
            time.sleep(1.5)


def strip_tags(s): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


# ---------- 1. The list ----------
borders, seen = [], set()
for pg in range(1, 8):
    try: html = get("https://marvelsnapzone.com/borders/" + (f"?pg={pg}" if pg > 1 else ""))
    except Exception as e: print("page", pg, "failed:", e); break
    new = 0
    for m in re.finditer(r'<a class="msz-cat-i[^"]*" href="/borders/([^/"]+)/">(.*?)</a>', html, re.S):
        bid, body = m.group(1), m.group(2)
        if bid in seen or not re.fullmatch(r"[A-Za-z0-9_]+", bid): continue
        seen.add(bid); new += 1
        g = lambda pat: (lambda mm: strip_tags(mm.group(1)) if mm else "")(re.search(pat, body, re.S))
        img = re.search(r'<img[^>]+src="([^"]+)"', body)
        borders.append({"id": bid, "name": g(r'msz-cat-i__name">(.*?)</span>') or bid, "rarity": g(r'msz-badge[^"]*">(.*?)</span>'),
                        "added": g(r'msz-cat-i__date">(.*?)</span>').replace("Added in ", ""), "source": g(r'msz-cat-i__src">(.*?)</span>'),
                        "img": img.group(1) if img else f"https://static.marvelsnap.pro/borders/{bid}.webp"})
    if not new: break
print(len(borders), "borders listed", flush=True)
if len(borders) < 30: sys.exit("Too few borders found; leaving the old files alone.")
# A page of the list that didn't load would drop every border on it (borders are never taken out of the game)
try: prev_n = len(json.load(open("borders.json")).get("borders") or [])
except Exception: prev_n = 0
if len(borders) < prev_n * 0.9: sys.exit(f"Only {len(borders)} borders found (last time {prev_n}); leaving the old files alone.")

# snap.fan's names, where Marvel Snap Zone only has the id (e.g. "Champion" is the Grand Arena Border)
try:
    sf = get("https://snap.fan/cosmetics/borders/")
    for m in re.finditer(r'href="/cosmetics/borders/([A-Za-z0-9_]+)/"[^>]*>(.*?)</a>', sf, re.S):
        nm = strip_tags(m.group(2))
        for b in borders:
            if b["id"] == m.group(1) and nm and (b["name"] == b["id"] or not b["name"] or b["id"].startswith("Border")): b["name"] = nm[:60]
except Exception as e: print("snap.fan names:", e)

# Tidy names: "Faction_XMen" → "Faction · X Men", no "Border " in front, no source stuck on the end, and no two the same.
def spaced(x): return re.sub(r"([a-z])([A-Z])", r"\1 \2", x).replace("_", " ").strip()
for b in borders:
    n = b["name"]
    if n.startswith("Faction_"): n = "Faction · " + spaced(n[8:]).replace("XMen", "X-Men").replace("X Men", "X-Men").replace(" Of ", " of ").replace(" The ", " the ")
    if n == b["id"]: n = spaced(n)
    n = re.sub(r"^Border ", "", n)
    if b["source"] and n.endswith(" " + b["source"]) and n != b["source"]: n = n[: -len(b["source"]) - 1]
    b["name"] = n.strip()
fam = lambda n: n.split(" · ")[0]
for b in borders:
    same = [x for x in borders if x["name"] == b["name"]]
    if len(same) > 1 or " · " not in b["name"] and re.match(r"^(Chromatic|Web|Fire|Neon|Cosmic|Distressed)[A-Z]", b["id"]):
        suffix = spaced(re.sub(r"^(Chromatic|Web|Fire|Neon|Cosmic|Distressed|Metallic|Matte|Snowflakes)", "", b["id"]))
        if suffix: b["name"] = fam(b["name"]) + " · " + suffix


# ---------- 2. Laying a frame flat ----------
def build(side_tex, top_tex):
    """A flat frame from a right-side texture (inner edge on its left) and a top texture (inner edge at its bottom)."""
    W, H = W_OUT, H_OUT
    right = side_tex.resize((R, H), Image.LANCZOS); left = right.transpose(Image.FLIP_LEFT_RIGHT)
    top = top_tex.resize((W, R), Image.LANCZOS); bottom = top.transpose(Image.FLIP_TOP_BOTTOM)
    parts = [(top, (0, 0), [(0, 0), (W, 0), (W - R, R), (R, R)]), (bottom, (0, H - R), [(R, H - R), (W - R, H - R), (W, H), (0, H)]),
             (left, (0, 0), [(0, 0), (R, R), (R, H - R), (0, H)]), (right, (W - R, 0), [(W, 0), (W, H), (W - R, H - R), (W - R, R)])]
    fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for im, at, poly in parts:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); layer.paste(im.convert("RGBA"), at)
        m = Image.new("L", (W, H), 0); ImageDraw.Draw(m).polygon(poly, fill=255)
        a = Image.composite(layer.split()[3], Image.new("L", (W, H), 0), m); layer.putalpha(a)
        fr.alpha_composite(layer)
    return fr


BNW, BNH, BNB, BNR = 600, 240, 15, 27  # banners are 5:2; the ring is 2.5% of the width and the outer corners are rounded 4.5%


def build_banner(side_tex, top_tex):
    """The frame for a banner: the same textures run round a rounded rectangle, so the inside corners are rounded like the outside."""
    S = 2; W, H, B, Ro = BNW * S, BNH * S, BNB * S, BNR * S
    top = np.asarray(top_tex.convert("RGBA").resize((W, B), Image.LANCZOS), dtype=np.float32)    # row 0 is the outer edge
    side = np.asarray(side_tex.convert("RGBA").resize((B, H), Image.LANCZOS), dtype=np.float32)  # column 0 is the inner edge (a right-hand side)
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32) + 0.5
    dx = xs - np.clip(xs, Ro, W - Ro); dy = ys - np.clip(ys, Ro, H - Ro)
    dist = np.sqrt(dx * dx + dy * dy)
    depth = Ro - dist  # how far in from the outer edge, following the rounded corners
    cover = np.clip(depth + 0.5, 0, 1) * np.clip(B - depth + 0.5, 0, 1) * (dist > 0)
    v = np.clip(depth / B, 0, 1)
    tr = np.clip(np.rint(v * (B - 1)), 0, B - 1).astype(int); tc = np.clip(xs.astype(int), 0, W - 1)
    sr = np.clip(ys.astype(int), 0, H - 1); sc = np.clip(np.rint((1 - v) * (B - 1)), 0, B - 1).astype(int)
    d2 = dx * dx + dy * dy + 1e-6; wt = (dy * dy / d2)[..., None]; ws = 1 - wt
    px = top[tr, tc] * wt + side[sr, sc] * ws
    px[..., 3] *= cover
    im = Image.fromarray(np.clip(px, 0, 255).astype(np.uint8), "RGBA")
    return im.resize((BNW, BNH), Image.LANCZOS)


HW, HH, HR = 231, 200, 17  # a hexagon with flat top and bottom, like the game's profile pictures (width:height = 2:√3)


def build_hex(top_tex):
    """The same frame bent round a hexagon: the top texture (inner edge at the bottom) laid along all six sides, mitred at the corners."""
    W, H, R = HW, HH, HR
    cx, cy, a = W / 2, H / 2, H / 2
    P = [(W / 4, 0), (3 * W / 4, 0), (W, H / 2), (3 * W / 4, H), (W / 4, H), (0, H / 2)]
    k = (a - R) / a
    Q = [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in P]
    L = W / 2
    strip = top_tex.convert("RGBA").resize((int(L + 2 * R), R), Image.LANCZOS)
    sw, sh = strip.size
    fr = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for i in range(6):
        (x0, y0), (x1, y1) = P[i], P[(i + 1) % 6]
        ex, ey = x1 - x0, y1 - y0; n = (ex * ex + ey * ey) ** 0.5; ex, ey = ex / n, ey / n
        nx, ny = ey, -ex  # the side's outward normal is (ey, -ex) for a clockwise outline; the strip runs inwards
        ox, oy = (x0 + x1) / 2, (y0 + y1) / 2
        inx, iny = -nx, -ny
        # output (x, y) -> strip (u, v): u along the side from its middle, v inwards from the outer edge
        data = (ex, ey, -(ex * ox + ey * oy) + sw / 2, inx, iny, -(inx * ox + iny * oy))
        layer = strip.transform((W, H), Image.AFFINE, data, resample=Image.BICUBIC)
        m = Image.new("L", (W, H), 0); ImageDraw.Draw(m).polygon([P[i], P[(i + 1) % 6], Q[(i + 1) % 6], Q[i]], fill=255)
        a_ = Image.composite(layer.split()[3], Image.new("L", (W, H), 0), m); layer.putalpha(a_)
        fr.alpha_composite(layer)
    return fr


def flatten_tilted(im):
    """Marvel Snap Zone's tilted frame picture: take the left side of the frame and use it all round."""
    im = im.convert("RGBA")
    a = im.split()[3].point(lambda v: 255 if v > 40 else 0)
    box = a.getbbox()
    if not box: return None
    im, a = im.crop(box), a.crop(box)
    w, h = im.size
    segs = []
    for y in range(int(h * 0.3), int(h * 0.7)):
        row = [a.getpixel((x, y)) for x in range(w)]
        try: x0 = row.index(255); x1 = row.index(0, x0)
        except ValueError: continue
        if 2 < x1 - x0 < w * 0.45: segs.append((y, x0, x1))
    if len(segs) < 8: return None
    bw = int(statistics.median(x1 - x0 for _, x0, x1 in segs))
    tex = Image.new("RGBA", (bw, len(segs)))
    for i, (y, x0, _) in enumerate(segs): tex.paste(im.crop((x0, y, x0 + bw, y + 1)), (0, i))
    side = tex.transpose(Image.FLIP_LEFT_RIGHT)  # inner edge on the left, like a right-hand side
    top = side.rotate(90, expand=True)
    return build(side, top), build_hex(top), build_banner(side, top)


def line_fit(ys, xs):
    """A straight edge through the detections (Theil-Sen, so a few wrong ones don't tilt it). The card is nearly upright."""
    ys, xs = np.asarray(ys, float), np.asarray(xs, float)
    if len(ys) < 6: return None
    i, j = np.triu_indices(len(ys), 1)
    dy = ys[j] - ys[i]; ok = np.abs(dy) > 4
    if not ok.any(): return None
    a = float(np.clip(np.median((xs[j] - xs[i])[ok] / dy[ok]), -0.06, 0.06))
    return a, float(np.median(xs - a * ys))


def bar_edges(a, axis, lo, hi, start, sign):
    """Scan from inside the card art (start) outwards. Returns [(position, inner edge, frame thickness)]."""
    out = []
    for p in range(lo, hi, 2):
        line = a[p] if axis == 0 else a[:, p]
        seg = line[start:] if sign > 0 else line[start::-1]
        if len(seg) < 40: continue
        ref = seg[:10].mean(0)
        d = np.abs(seg - ref).sum(1)
        hit = np.nonzero(d[4:120] > 110)[0]
        if not len(hit): continue
        i = int(hit[0]) + 4
        rest = seg[i:i + 96].astype(float); lum = rest.mean(1)
        if len(lum) < 12: continue
        pad = np.pad(lum, 2, mode="edge")
        std = np.array([pad[q:q + 5].std() for q in range(len(lum))])
        run = np.convolve(((lum < 75) & (std < 7)).astype(int), np.ones(6, int), "valid")  # the dark, smooth background
        k = np.nonzero(run == 6)[0]
        out.append((p, start + sign * i, int(k[0]) if len(k) else 40))
    return out


def flatten_anim(data):
    """snap.fan's animated preview (a card with the border, turning slightly): cut the frame out of 24 of its pictures."""
    im = Image.open(io.BytesIO(data)); n = getattr(im, "n_frames", 1)
    if n < 2: return None
    W, H = im.size
    frames = []
    for k in range(24):
        im.seek(round(k * n / 24) % n); frames.append(np.asarray(im.convert("RGB"), dtype=np.int16))
    rows = (int(H * .24), int(H * .42)); cols = (int(W * .28), int(W * .5))
    s0, t0 = bar_edges(frames[0], 0, *rows, int(W * .8), 1), bar_edges(frames[0], 1, *cols, int(H * .15), -1)
    if len(s0) < 20 or len(t0) < 20: return None
    ts = int(np.clip(np.median([t for _, _, t in s0]), 16, 70)); tt = int(np.clip(np.median([t for _, _, t in t0]), 16, 70))
    # Only previews laid out like the usual one (the frame where it normally is, and clearly different from the art) are used.
    side_at = np.median([i for _, i, _ in s0]) / W; top_at = np.median([i for _, i, _ in t0]) / H
    f0 = line_fit([p for p, _, _ in s0], [i for _, i, _ in s0])
    if not f0: return None
    con = []
    for y in range(rows[0], rows[1], 3):
        x = int(round(f0[0] * y + f0[1]))
        if x - 16 >= 0 and x + ts <= W: con.append(np.abs(frames[0][y, x - 16:x - 4].mean(0) - frames[0][y, x + 2:x + ts].mean(0)).sum())
    if not (0.845 <= side_at <= 0.92 and 0.075 <= top_at <= 0.15 and con and np.median(con) >= 40):
        print("  preview not usable:", f"side {side_at:.3f} top {top_at:.3f} contrast {np.median(con) if con else 0:.0f}"); return None
    out = []
    for a in frames:
        s, t = bar_edges(a, 0, *rows, int(W * .8), 1), bar_edges(a, 1, *cols, int(H * .15), -1)
        fs, ft = line_fit([p for p, _, _ in s], [i for _, i, _ in s]), line_fit([p for p, _, _ in t], [i for _, i, _ in t])
        if not fs or not ft: continue
        img = Image.fromarray(a.astype(np.uint8))
        stex = Image.new("RGB", (ts, rows[1] - rows[0]))
        for j, y in enumerate(range(*rows)):
            x = int(round(fs[0] * y + fs[1])); stex.paste(img.crop((x, y, x + ts, y + 1)), (0, j))
        ttex = Image.new("RGB", (cols[1] - cols[0], tt))
        for j, x in enumerate(range(*cols)):
            y = int(round(ft[0] * x + ft[1])); ttex.paste(img.crop((x, y - tt + 1, x + 1, y + 1)), (j, 0))
        out.append((build(stex, ttex), build_hex(ttex), build_banner(stex, ttex)))
    return out if len(out) >= 12 else None


def color_of(bid):
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", bid).lower().replace("_", " ").split()
    pal = {"aqua": "#2ee6d6", "teal": "#2ee6d6", "black": "#2a2733", "blue": "#3b82f6", "gold": "#f2c14e", "gilded": "#e9b949", "green": "#34d27a",
           "orange": "#ff8a2a", "pink": "#ff5fb4", "purple": "#9b5cff", "rainbow": "rainbow", "red": "#ef4444", "silver": "#cfd6e2", "white": "#f4f4f8",
           "yellow": "#ffe14d", "copper": "#d07a43", "grey": "#9aa0ab", "gray": "#9aa0ab", "pop": "rainbow"}
    for w in reversed(words):
        if w in pal: return pal[w]
    fac = {"avengers": "#3b6fe0", "brotherhood": "#c0303c", "guardians": "#ff8a2a", "thunderbolts": "#34d27a", "slingers": "#e23b3b", "xmen": "#f2c14e", "mutants": "#c0303c"}
    for w in words:
        if w in fac: return fac[w]
    return ""


def effect(bid):
    b = bid.lower()
    if b.startswith("fire"): return "fire"
    if b.startswith("neon"): return "neon"
    if b.startswith("cosmic"): return "cosmic"
    if b.startswith("chromatic") or "refraction" in b: return "shimmer"
    if b in ("infinity", "ultralegendary"): return "infinity"
    if b.startswith("snowflakes") or b.startswith("ice"): return "frost"
    if b in ("overloaded", "champion") or "glyphs" in b: return "glow"
    return ""


# ---------- 3. Each border, reusing last time's pictures when the source hasn't changed ----------
try: prev_src = json.load(open(f"{OUT_DIR}/sources.json"))
except Exception: prev_src = {}
src_log, out, report = {}, [], {"anim": [], "still": [], "drawn": [], "kept": []}


def head_of(bid):
    """The moving preview's size and date (None when the check failed)."""
    try: return get(ANIM.format(bid), method="HEAD")
    except Exception: return None


def make(b, head):
    """One border: its pictures (made again only when the source changed) and its entry for the list."""
    bid = b["id"]; item = {"id": bid, "name": b["name"], "rarity": b["rarity"], "source": b["source"], "added": b["added"], "frame": "", "anim": "", "fx": "", "c": color_of(bid)}
    still_p, anim_p, hex_p, hexa_p = f"{OUT_DIR}/{bid}.webp", f"{OUT_DIR}/{bid}.anim.webp", f"{OUT_DIR}/{bid}.hex.webp", f"{OUT_DIR}/{bid}.hex.anim.webp"
    bn_p, bna_p = f"{OUT_DIR}/{bid}.bn.webp", f"{OUT_DIR}/{bid}.bn.anim.webp"
    item.update(hex="", hexAnim="", banner="", bannerAnim="")
    # moving version first
    sig = "a4:" + str(head.get("Content-Length") or head.get("content-length")) + ":" + str(head.get("Last-Modified") or head.get("ETag") or "") if head else ""
    src, kind = None, ""
    all6 = all(os.path.exists(f) for f in (still_p, anim_p, hex_p, hexa_p, bn_p, bna_p))
    # Unchanged, or the check itself failed (the site was down) for one that moves: keep last time's pictures
    if all6 and ((head and prev_src.get(bid) == sig) or (head is None and str(prev_src.get(bid, "")).startswith("a4:"))):
        item.update(frame=still_p, anim=anim_p, hex=hex_p, hexAnim=hexa_p, banner=bn_p, bannerAnim=bna_p); return item, (sig if head else prev_src.get(bid)), "kept"
    done = False
    if head:
        try:
            frames = flatten_anim(get(ANIM.format(bid), True))
            if frames:
                rect, hexes, bns = [f for f, _, _ in frames], [h for _, h, _ in frames], [b_ for _, _, b_ in frames]
                rect[0].save(still_p, "WEBP", quality=82, method=6)
                rect[0].save(anim_p, "WEBP", save_all=True, append_images=rect[1:], duration=100, loop=0, quality=68, method=4)
                hexes[0].save(hex_p, "WEBP", quality=82, method=6)
                hexes[0].save(hexa_p, "WEBP", save_all=True, append_images=hexes[1:], duration=100, loop=0, quality=68, method=4)
                bns[0].save(bn_p, "WEBP", quality=82, method=6)
                bns[0].save(bna_p, "WEBP", save_all=True, append_images=bns[1:], duration=100, loop=0, quality=66, method=4)
                item.update(frame=still_p, anim=anim_p, hex=hex_p, hexAnim=hexa_p, banner=bn_p, bannerAnim=bna_p); src, kind = sig, "anim"; done = True
        except Exception as e: print(bid, "animation failed:", e)
    net_fail = True
    if not done:
        for u in [b["img"], f"https://static.marvelsnap.pro/borders/{bid}.webp"]:
            try: data = get(u, True)
            except Exception: continue
            net_fail = False
            try:
                got = flatten_tilted(Image.open(io.BytesIO(data)))
                if got is not None:
                    got[0].save(still_p, "WEBP", quality=82, method=6); got[1].save(hex_p, "WEBP", quality=82, method=6); got[2].save(bn_p, "WEBP", quality=82, method=6)
                    item.update(frame=still_p, hex=hex_p, banner=bn_p); done = True; kind = "still"
                    for f in (anim_p, hexa_p, bna_p):
                        if os.path.exists(f): os.remove(f)
                    break
            except Exception: pass
    if not done and net_fail and os.path.exists(still_p):
        # Both pictures failed to download: keep what's there rather than deleting it
        ex = lambda f: f if os.path.exists(f) else ""
        item.update(frame=still_p, hex=ex(hex_p), banner=ex(bn_p), anim=ex(anim_p), hexAnim=ex(hexa_p), bannerAnim=ex(bna_p)); src, kind = prev_src.get(bid, ""), "kept"; done = True
    if not done:
        kind = "drawn"
        for f in (still_p, anim_p, hex_p, hexa_p, bn_p, bna_p):
            if os.path.exists(f): os.remove(f)
    if not item["anim"]: item["fx"] = effect(bid)
    return item, src, kind


# Checks, downloads and picture making all run several at a time; results keep the list's order
with ThreadPoolExecutor(WORKERS) as pool:
    heads = list(pool.map(head_of, [b["id"] for b in borders]))
    print(sum(h is not None for h in heads), "of", len(borders), "moving previews answered", flush=True)
    for item, src, kind in pool.map(make, borders, heads):
        if src is not None: src_log[item["id"]] = src
        report[kind].append(item["id"]); out.append(item)

# ---------- 4. A sheet to check them by eye, and the list ----------
pics = [(i["id"], Image.open(i["frame"]).convert("RGBA")) for i in out if i["frame"]]
if pics:
    cols, tw, th = 10, 100, 125
    sheet = Image.new("RGB", (cols * tw, ((len(pics) + cols - 1) // cols) * th), (30, 24, 60))
    for k, (bid, fr) in enumerate(pics):
        tile = Image.new("RGBA", (tw, th), (40, 120, 120, 255)); tile.alpha_composite(fr.resize((tw, th), Image.LANCZOS))
        sheet.paste(tile.convert("RGB"), ((k % cols) * tw, (k // cols) * th))
    sheet.save(f"{OUT_DIR}/preview.jpg", quality=78)
json.dump(src_log, open(f"{OUT_DIR}/sources.json", "w"), indent=0)
json.dump(report, open(f"{OUT_DIR}/report.json", "w"), indent=1)
body = {"source": "Marvel Snap Zone (marvelsnapzone.com) and snap.fan", "count": len(out), "borders": out}
try:
    prev = json.load(open("borders.json"))
    if prev.get("borders") == out: body["updated"] = prev.get("updated")
except Exception: pass
if not body.get("updated"): body["updated"] = datetime.now(timezone.utc).isoformat()
json.dump(body, open("borders.json", "w"), ensure_ascii=False, separators=(",", ":"))
print({k: len(v) for k, v in report.items()}, "drawn:", report["drawn"])
