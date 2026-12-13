import json
from pathlib import Path

import cv2
import numpy as np

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "game").is_dir())
DATA = ROOT / "data"
N = 64

# «уверен»: правило petit_cook.classify с порогами под расстояния этого модуля (см. research/recognition/REPORT.md)
MAX_DIST, MIN_RATIO = 16.0, 1.12


def imread(path, flags=cv2.IMREAD_COLOR):
    """cv2.imread не открывает пути с кириллицей на Windows — читаем байты сами."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def imwrite(path, img):
    ok, buf = cv2.imencode(Path(path).suffix or ".png", img)
    if ok:
        buf.tofile(str(path))
    return ok


def find_cells(im):
    h, w = im.shape[:2]
    k = min(1.0, 1125 / h)  # Хаф на большом разрешении медленный и не точнее: считаем на ≤1125 строк
    x0, x1 = int(w * 0.66), int(w * 0.94)
    part = im[:, x0:x1]
    if k < 1:
        part = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    hs = h * k
    g = cv2.medianBlur(cv2.cvtColor(part, cv2.COLOR_BGR2GRAY), 5)
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1, minDist=hs * 0.08, param1=80, param2=30,
                         minRadius=int(hs * 0.03), maxRadius=int(hs * 0.05))
    if c is None:
        return []
    cells = []
    for x, y, r in c[0] / k:
        x, y, r = int(round(x)) + x0, int(round(y)), int(round(r))
        if y - r < 0 or y + r >= h:
            continue
        cells.append((x, y, r))
    if not cells:
        return []
    rr = np.median([c[2] for c in cells])
    cells = [(x, y, int(rr)) for x, y, _ in cells]
    return sorted(cells, key=lambda t: (round(t[1] / rr / 2), t[0]))


_RING = np.linspace(0, 2 * np.pi, 72, endpoint=False)


def ring_color(im, x, y, r):
    xs = np.clip((x + 0.93 * r * np.cos(_RING)).astype(int), 0, im.shape[1] - 1)
    ys = np.clip((y + 0.93 * r * np.sin(_RING)).astype(int), 0, im.shape[0] - 1)
    return np.median(im[ys, xs].astype(float), axis=0)


def masks(n=N):
    yy, xx = np.mgrid[0:n, 0:n]
    c = (n - 1) / 2
    circle = (xx - c) ** 2 + (yy - c) ** 2 <= (0.86 * n / 2) ** 2
    keep = circle.copy()
    keep[(yy > n * 0.62) & (xx > n * 0.62)] = False  # число
    keep[(yy < n * 0.30) & (xx < n * 0.40)] = False  # звёзды
    keep[(yy < n * 0.30) & (xx > n * 0.45)] = False  # «Новое»
    return circle, keep


CIRCLE, KEEP = masks()


def cell_patch(im, x, y, r):
    crop = im[y - r:y + r, x - r:x + r]
    return cv2.resize(crop, (N, N), interpolation=cv2.INTER_AREA).astype(np.float32)


CUSTOM = DATA / "custom_icons"
# цвет фона кружка (BGR) по качеству предмета; 3 (Stellar, золотой) — оценка, на скриншотах ещё не встречался
QUALITY_BG = {0: (198, 203, 203), 1: (187, 181, 132), 2: (165, 133, 159), 3: (60, 166, 211)}  # 3 — измерено на золотых ячейках


def _lab(bgr):
    px = np.clip(np.asarray(bgr, np.float32), 0, 255).astype(np.uint8).reshape(1, 1, 3)
    return cv2.cvtColor(px, cv2.COLOR_BGR2LAB)[0, 0].astype(float)


QUALITY_LAB = {q: _lab(c) for q, c in QUALITY_BG.items()}


def bg_quality(bg, tol=22.0):
    """Качество по цвету фона кружка или None, если цвет ни на что не похож."""
    L = _lab(bg)
    d = {q: np.linalg.norm(L - v) for q, v in QUALITY_LAB.items()}
    q = min(d, key=d.get)
    return q if d[q] < (tol * 1.6 if q == 3 else tol) else None


def _premult(rgba, n, scales):
    """Иконка → для каждого масштаба (P, T): рендер на фоне bg равен P + T·bg."""
    im = rgba.astype(np.float32)
    a = im[..., 3:] / 255
    pm = np.concatenate([im[..., :3] * a, a], 2)
    out = []
    for s in scales:
        S = max(4, int(round(n * s)))
        r = cv2.resize(pm, (S, S), interpolation=cv2.INTER_AREA)
        P = np.zeros((n, n, 3), np.float32)
        A = np.zeros((n, n), np.float32)
        off = (n - S) // 2
        a0, a1 = max(0, -off), min(S, n - off)
        P[off + a0:off + a1, off + a0:off + a1] = r[a0:a1, a0:a1, :3]
        A[off + a0:off + a1, off + a0:off + a1] = r[a0:a1, a0:a1, 3]
        out.append((P, 1 - A))
    return out


class IconDB:
    """Шаблоны иконок: грубый отбор 16×16 по всем, точное сравнение 32×32 (масштабы × сдвиги) для top-K."""
    COARSE, FINE, SHIFT, BLUR = 16, 32, 2, 0.7

    # масштаб иконки к диаметру кружка на реальных скриншотах 0.90–1.00 (медиана 0.93)
    def __init__(self, scales=(0.88, 0.91, 0.94, 0.97, 1.00), kinds=None, prior=0.15, K=24, coarse_scales=(0.90, 0.97),
                 catalog="items"):
        """catalog: "items" — предметы и существа (data/game/items.json); "clothing" — одежда (data/game/clothing.json,
        имена вида "cloth:<id>"). Это разные базы: вкладку одежды распознаём только второй (см. detect_tab)."""
        self.scales, self.coarse_scales, self.prior, self.K = tuple(scales), tuple(coarse_scales), prior, K
        self.catalog = catalog
        self.names, self.rgba, self._quality = [], [], {}
        if catalog == "clothing":
            rows = json.loads((DATA / "game" / "clothing.json").read_text(encoding="utf-8"))
            entries = [(f"cloth:{k}", v["icon"], min(int(v.get("rank") or 0), 3))
                       for k, v in sorted(rows.items(), key=lambda t: int(t[0])) if v.get("recognize")]
        else:
            items = json.loads((DATA / "game" / "items.json").read_text(encoding="utf-8"))
            # квестовые двойники 48xxx нарисованы как обычные существа — пропускаем
            entries = [(n, v["icon"], v.get("quality")) for n, v in sorted(items.items())
                       if v.get("icon") and not 48000 <= v["id"] < 49000 and not (kinds and v["kind"] not in kinds)]
        for name, icon, q in entries:
            im = imread(DATA / "game" / "icons" / icon, cv2.IMREAD_UNCHANGED)
            if im is not None and im.ndim == 3 and im.shape[2] == 4:
                self.names.append(name)
                self.rgba.append(im)
                self._quality[name] = q
        self.custom = {}  # индекс -> ячейка со скриншота, подписанная пользователем
        self._build()
        index = CUSTOM / "index.json"
        if index.exists():
            for fname, name in json.loads(index.read_text(encoding="utf-8")).items():
                if name.startswith("cloth:") != (catalog == "clothing"):
                    continue
                im = imread(CUSTOM / fname)
                if im is not None:
                    self._add_custom(name, im)

    def _build(self):
        c, f = self.COARSE, self.FINE
        self.kc, self.kf = masks(c)[1], masks(f)[1]
        cp, ct, fp, ft = [], [], [], []
        for im in self.rgba:
            for P, T in _premult(im, c * 4, self.coarse_scales):
                P = cv2.GaussianBlur(cv2.resize(P, (c, c), interpolation=cv2.INTER_AREA), (0, 0), self.BLUR)
                T = cv2.GaussianBlur(cv2.resize(T, (c, c), interpolation=cv2.INTER_AREA), (0, 0), self.BLUR)
                cp.append(P[self.kc])
                ct.append(T[self.kc])
            for P, T in _premult(im, f * 4, self.scales):
                fp.append(cv2.resize(P, (f, f), interpolation=cv2.INTER_AREA)[self.kf])
                ft.append(cv2.resize(T, (f, f), interpolation=cv2.INTER_AREA)[self.kf])
        S, kf, C = len(self.scales), int(self.kf.sum()), len(self.coarse_scales)
        self.CP = np.array(cp, np.float32).reshape(-1, C, len(cp[0]), 3)
        self.CT = np.array(ct, np.float32).reshape(-1, C, len(cp[0]), 1)
        self.FP = np.array(fp, np.float32).reshape(-1, S, kf, 3)
        self.FT = np.array(ft, np.float32).reshape(-1, S, kf, 1)
        self.qual = np.array([q if q is not None else -1 for q in (self._quality.get(n) for n in self.names)])

    def _add_custom(self, name, patch):
        patch = cv2.resize(patch, (N, N), interpolation=cv2.INTER_AREA).astype(np.float32)
        i = len(self.names)
        self.custom[i] = patch
        self.names.append(name)
        self.rgba.append(None)
        c, f, S = self.COARSE, self.FINE, len(self.scales)
        pc = cv2.GaussianBlur(cv2.resize(patch, (c, c), interpolation=cv2.INTER_AREA), (0, 0), self.BLUR)[self.kc]
        pf = cv2.resize(patch, (f, f), interpolation=cv2.INTER_AREA)[self.kf]
        C = len(self.coarse_scales)
        self.CP = np.concatenate([self.CP, np.repeat(pc[None, None], C, 1)])
        self.CT = np.concatenate([self.CT, np.zeros((1, C, len(pc), 1), np.float32)])
        self.FP = np.concatenate([self.FP, np.repeat(pf[None, None], S, 1)])
        self.FT = np.concatenate([self.FT, np.zeros((1, S, len(pf), 1), np.float32)])
        q = self._quality.get(name)
        self.qual = np.append(self.qual, q if q is not None else -1)

    def learn(self, name, patch):
        """Запомнить ячейку как образец предмета name (переживает перезапуск)."""
        CUSTOM.mkdir(exist_ok=True)
        index_path = CUSTOM / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
        fname = f"{len(index):04d}.png"
        imwrite(CUSTOM / fname, np.clip(patch, 0, 255).astype(np.uint8))
        index[fname] = name
        index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        self._add_custom(name, patch)

    def rendered(self, idx, bg, scale):
        """Шаблон idx на фоне bg, 64×64 (для просмотра; match() его не использует)."""
        if idx in self.custom:
            return self.custom[idx]
        (P, T), = _premult(self.rgba[idx], N, (scale,))
        return P + T[..., None] * np.asarray(bg, np.float32)

    def match(self, patch, bg, top=3):
        bg = np.asarray(bg, np.float32)
        c, f, s = self.COARSE, self.FINE, self.SHIFT
        patch = np.asarray(patch, np.float32)
        pc = cv2.GaussianBlur(cv2.resize(patch, (c, c), interpolation=cv2.INTER_AREA), (0, 0), self.BLUR)[self.kc]
        dc = np.abs(self.CP + self.CT * bg - pc).mean(axis=(2, 3)).min(1)
        q = bg_quality(bg) if self.prior else None
        penalty = np.where((self.qual >= 0) & (self.qual != q), 1 + self.prior, 1.0) if q is not None else 1.0
        dc *= penalty
        K = min(self.K, len(dc))
        cand = np.argpartition(dc, K - 1)[:K]
        # сдвиги ±s пикселей сетки 32×32 (≈±6% радиуса): окна из патча с повтором края
        pf = cv2.copyMakeBorder(cv2.resize(patch, (f, f), interpolation=cv2.INTER_AREA), s, s, s, s, cv2.BORDER_REPLICATE)
        win = np.lib.stride_tricks.sliding_window_view(pf, (f, f), axis=(0, 1)).transpose(0, 1, 3, 4, 2)
        win = win.reshape(-1, f, f, 3)[:, self.kf]  # (W, k, 3)
        R = self.FP[cand] + self.FT[cand] * bg  # (K, S, k, 3)
        df = np.abs(R[:, :, None] - win[None, None]).mean(axis=(-1, -2)).reshape(K, -1).min(1)
        if q is not None:
            df *= penalty[cand]
        out, seen = [], set()
        for i in np.argsort(df):
            n = self.names[cand[i]]
            if n not in seen:  # несколько шаблонов одного предмета — один кандидат
                seen.add(n)
                out.append((float(df[i]), n))
            if len(out) == top:
                break
        return out


DIGIT_BROWN = np.array([40, 68, 90.])
R = 45
DIGIT_THR = 0.6
OUTLINE_MIN = 0.4


def load_digits():
    out = []
    for p in sorted((DATA / "digits").glob("*.png")):
        t = imread(p, cv2.IMREAD_GRAYSCALE)
        out.append((p.name[0], (t > 127).astype(np.float32)))
    return out


DIGITS = load_digits()
BORDERS = {}
for _, _t in DIGITS:
    _p = np.pad(_t, 2)
    BORDERS[id(_t)] = (cv2.dilate(_p, np.ones((5, 5), np.uint8)) > 0) & ~(cv2.dilate(_p, np.ones((3, 3), np.uint8)) > 0)


COUNT_SCALES = (0.95, 1.0, 1.05)  # радиус кружка известен с точностью ~±3%


def _digits(im, x, y, r, k):
    s = R / r * k
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR
    raw = im[y - r:y + int(1.15 * r), x - r:x + int(1.15 * r)]
    c = cv2.resize(raw, None, fx=s, fy=s, interpolation=interp)
    # маска цифр на исходном разрешении и только потом масштаб: иначе смешение с обводкой съедает штрихи («8» → «»)
    brown = (np.linalg.norm(raw.astype(np.float32) - DIGIT_BROWN.astype(np.float32), axis=2) < 60).astype(np.float32)
    m = (cv2.resize(brown, (c.shape[1], c.shape[0]), interpolation=interp) >= 0.5).astype(np.float32)
    y0, y1, x0, x1 = int(R * 1.30), int(R * 1.84), int(R * 1.25), int(R * 2.05)
    band = m[y0:y1, x0:x1]
    hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
    light = ((hsv[..., 2] > 175) & (hsv[..., 1] < 70))[y0:y1, x0:x1]
    hits = []
    for d, t in DIGITS:
        if t.shape[0] > band.shape[0] or t.shape[1] > band.shape[1]:
            continue
        res = cv2.matchTemplate(band, t, cv2.TM_CCOEFF_NORMED)
        for py, px in zip(*np.where(res > DIGIT_THR)):
            th, tw = t.shape
            if px < 2 or py < 2 or py + th + 2 > band.shape[0] or px + tw + 2 > band.shape[1]:
                continue
            border = BORDERS[id(t)]
            if light[py - 2:py + th + 2, px - 2:px + tw + 2][border].mean() < OUTLINE_MIN:
                continue
            hits.append((float(res[py, px]), int(px), int(py), tw, d))
    hits.sort(reverse=True)
    picked = []
    for sc, px, py, w, d in hits:
        if all(abs(px - q[1]) > 0.6 * w for q in picked):
            picked.append((sc, px, py, w, d))
    return picked


def read_count(im, x, y, r):
    """Число в правом нижнем углу кружка; нет числа — 1."""
    picked = max((_digits(im, x, y, r, k) for k in COUNT_SCALES), key=lambda p: sum(h[0] for h in p))
    if not picked:
        return 1
    picked.sort(key=lambda h: h[1])
    return int("".join(h[4] for h in picked))


if __name__ == "__main__":
    import sys
    db = IconDB()
    for fn in sys.argv[1:]:
        im = imread(fn)
        for k, (x, y, r) in enumerate(find_cells(im)):
            bg = ring_color(im, x, y, r)
            res = db.match(cell_patch(im, x, y, r), bg)
            print(k, (x, y), "x", read_count(im, x, y, r), " | ".join(f"{n} {d:.1f}" for d, n in res))


# ---------- какая вкладка рюкзака открыта ----------
# Выбранная кнопка на правой колонке вкладок — тёмный круг со светлым значком; значок сравниваем с шаблонами
# data/tab_glyphs/<вкладка>.png. От языка интерфейса не зависит. Порядок кнопок сверху вниз:
TAB_ORDER = ["food", "plants", "creatures", "clothing", "furniture", "misc"]
_GLYPHS = None


def _rail_buttons(im):
    h, w = im.shape[:2]
    x0, x1, y0, y1 = int(w * 0.92), int(w * 0.995), int(h * 0.22), int(h * 0.78)
    g = cv2.medianBlur(cv2.cvtColor(im[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), 5)
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1, minDist=h * 0.06, param1=60, param2=22,
                         minRadius=int(h * 0.025), maxRadius=int(h * 0.045))
    if c is None:
        return []
    out = []
    for x, y, r in c[0]:
        x, y, r = int(x) + x0, int(y) + y0, int(r)
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        d2 = xx ** 2 + yy ** 2
        ring = (d2 >= (0.82 * r) ** 2) & (d2 <= (0.95 * r) ** 2)
        patch = cv2.cvtColor(im[y - r:y + r + 1, x - r:x + r + 1], cv2.COLOR_BGR2GRAY)
        if patch.shape != ring.shape:
            continue
        bgv = float(np.median(patch[ring]))  # у выбранной кнопки фон тёмный (~74), у остальных светлый (~205)
        out.append({"x": x, "y": y, "r": r, "ring": bgv, "dark": bgv < 128})
    xs = np.median([b["x"] for b in out]) if out else 0
    return sorted([b for b in out if abs(b["x"] - xs) < h * 0.02], key=lambda b: b["y"])


def _glyph(im, b, g=32):
    x, y, r = b["x"], b["y"], b["r"]
    patch = cv2.cvtColor(im[y - r:y + r, x - r:x + r], cv2.COLOR_BGR2GRAY)
    yy, xx = np.mgrid[0:2 * r, 0:2 * r]
    inside = (xx - r) ** 2 + (yy - r) ** 2 <= (0.78 * r) ** 2
    m = ((np.abs(patch.astype(np.float32) - b["ring"]) > 60) & inside).astype(np.float32)
    return cv2.resize(m, (g, g), interpolation=cv2.INTER_AREA)


def detect_tab(im):
    """'food' | 'plants' | 'creatures' | 'clothing' | 'furniture' | 'misc' | None (колонки вкладок не видно)."""
    global _GLYPHS
    if _GLYPHS is None:
        _GLYPHS = {p.stem: imread(p, cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
                   for p in sorted((DATA / "tab_glyphs").glob("*.png"))}
    bs = _rail_buttons(im)
    dark = [b for b in bs if b["dark"]]
    if len(dark) != 1:
        return None
    by_index = TAB_ORDER[bs.index(dark[0])] if len(bs) == len(TAB_ORDER) else None
    if not _GLYPHS:
        return by_index
    g = _glyph(im, dark[0])
    sc = {k: float(1 - np.abs(g - t).mean() / max(1e-6, (g.mean() + t.mean()) / 2) / 2) for k, t in _GLYPHS.items()}
    best = max(sc, key=sc.get)
    return best if sc[best] > 0.6 else by_index
