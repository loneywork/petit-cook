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
        self._flower = set()
        if catalog == "flowers":
            # только цветочные растения, бутоны и ростки (панель посадки); у всех ростков одна иконка — один шаблон
            items = json.loads((DATA / "game" / "items.json").read_text(encoding="utf-8"))
            entries, seen = [], set()
            for n, v in sorted(items.items()):
                if v.get("category") != "Flower Plant" or not v.get("icon"):
                    continue
                key = (DATA / "game" / "icons" / v["icon"]).read_bytes()
                if key in seen:
                    continue
                seen.add(key)
                entries.append((SEEDLING if n.endswith(" Seedling") else n, v["icon"], None if n.endswith(" Seedling") else v.get("quality")))
        elif catalog == "clothing":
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
        if self.catalog != "clothing":
            items = json.loads((DATA / "game" / "items.json").read_text(encoding="utf-8"))
            self._flower = {n for n in self.names if (items.get(n) or {}).get("category") == "Flower Plant" or n == SEEDLING}
        self.flower = np.array([n in self._flower for n in self.names])
        self._petals = {}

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
        self.flower = np.append(self.flower, name in self._flower)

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
        df = self._flower_rank(patch, bg, q, cand, df)
        out, seen = [], set()
        for i in np.argsort(df):
            n = self.names[cand[i]]
            if n not in seen:  # несколько шаблонов одного предмета — один кандидат
                seen.add(n)
                out.append((float(df[i]), n))
            if len(out) == top:
                break
        return out


    # Цветовые варианты одного вида цветка нарисованы одинаково и отличаются лишь цветом лепестков (малая доля пикселей):
    # для цветочных кандидатов фон качества — строгое условие, к расстоянию добавляется разница цвета лепестков (Lab).
    FLOWER_Q, PETAL_W = 1.0, 0.6

    def _petal(self, idx, bg):
        """(Lab лепестков шаблона, где их искать на ячейке — маска с запасом на сдвиг) или None."""
        key = (idx, tuple(int(v) // 8 for v in bg))
        if key not in self._petals:
            if idx in self.custom:
                img, fg = self.custom[idx], None
            else:
                (P, T), = _premult(self.rgba[idx], N, (0.94,))
                img, fg = P + T[..., None] * np.asarray(bg, np.float32), T < 0.5
            m = petal_mask(img, bg, fg)
            self._petals[key] = (lab_median(img, m), cv2.dilate(m.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0) \
                if m.sum() >= 12 else None
        return self._petals[key]

    def _flower_rank(self, patch, bg, q, cand, df):
        fl = self.flower[cand]
        if not fl.any():
            return df
        df = df.copy()
        if q is not None:
            df[fl & (self.qual[cand] >= 0) & (self.qual[cand] != q)] *= (1 + self.FLOWER_Q) / (1 + self.prior)
        near = fl & (df <= df.min() * 2.5 + 4)
        if near.sum() < 2:
            return df
        mine = petal_mask(patch, bg)
        col = {}
        for j in np.nonzero(near)[0]:
            t = self._petal(int(cand[j]), bg)
            if t is not None and (mine & t[1]).sum() >= 8:
                col[j] = float(np.linalg.norm((lab_median(patch, mine & t[1]) - t[0]) * (0.5, 1, 1)))
        if col:
            best = min(col.values())  # штраф — относительно лучшего по цвету: расстояния остаются сравнимы с MAX_DIST
            for j, v in col.items():
                df[j] += self.PETAL_W * (v - best)
        return df


SEEDLING = "Flower Seedling"  # общая иконка всех ростков цветов (53021_Env_3Flower_huamiao): цвет по иконке не узнать
_KEEP_PETAL = None


def petal_mask(img, bg, fg=None):
    """Пиксели лепестков: не фон, не зелёные стебли/листья, не тени; вне угла с числом."""
    global _KEEP_PETAL
    if _KEEP_PETAL is None:
        yy, xx = np.mgrid[0:N, 0:N]
        _KEEP_PETAL = masks(N)[0] & ~((yy > N * 0.62) & (xx > N * 0.62))  # без угла с числом
    hsv = cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
    if fg is None:
        fg = np.linalg.norm(img.astype(np.float32) - np.asarray(bg, np.float32), axis=2) > 35
    h, sat, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    green = (h >= 36) & (h <= 90) & (sat > 70)
    # цветные лепестки — насыщенные и не зелёные; белые и кремовые — очень светлые (тени на ячейке сюда не попадают)
    return fg & _KEEP_PETAL & (((sat > 70) & ~green & (v > 100)) | ((v > 215) & (sat < 70)))


def lab_median(img, m):
    lab = cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB).astype(np.float32)
    return np.median(lab[m], axis=0)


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


# ---------- квадратные ячейки: режим строительства («Объекты», тёмные) и панель посадки («Переключение прокруткой», светлые) ----------
# Ячейки — скруглённые квадраты одного цвета в сетке/ряд. Иконка занимает долю SQ_ICON стороны ячейки, центр сдвинут на
# SQ_SHIFT; для сравнения вырезаем квадрат, в котором иконка имеет тот же масштаб, что в кружке рюкзака (IconDB не меняется).
SQ_COLORS = {"build": (75, 83, 90), "hotbar": (182, 204, 210)}  # BGR, измерено на samples/flower_build.png, flower_hotbar.png
SQ_TOL = 24.0
SQ_ICON, SQ_SHIFT = 0.88, (0.0, 0.02)


def _square_comps(im, color):
    h, w = im.shape[:2]
    d = np.linalg.norm(im.astype(np.float32) - np.float32(color), axis=2)
    m = cv2.morphologyEx((d < SQ_TOL).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    lo, hi = max(24, 0.035 * min(h, w)), 0.9 * min(h, w)
    return [tuple(int(v) for v in s[:4]) for s in st[1:]
            if lo <= s[2] <= hi and 0.85 <= s[2] / s[3] <= 1.18 and s[4] >= 0.3 * s[2] * s[3]], m


def _ring_ok(m, x, y, s):
    """Доля пикселей цвета ячейки в полосе у края квадрата (углы скруглены — пропускаем)."""
    a, b = int(s * 0.06), int(s * 0.14)
    box = m[y:y + s, x:x + s]
    if box.shape != (s, s):
        return 0.0
    band = np.zeros((s, s), bool)
    band[a:b, int(s * .2):int(s * .8)] = band[s - b:s - a, int(s * .2):int(s * .8)] = True
    band[int(s * .2):int(s * .8), a:b] = band[int(s * .2):int(s * .8), s - b:s - a] = True
    return float(box[band].mean())


def find_square_cells(im):
    """→ (вид 'build'|'hotbar'|None, [{x, y, s, row, col, bg}]) — ячейки по строкам слева направо."""
    best = (None, [], None)
    for kind, color in SQ_COLORS.items():
        comps, m = _square_comps(im, color)
        if len(comps) > len(best[1]):
            best = (kind, comps, m)
    kind, comps, m = best
    if len(comps) < 2:
        return None, []
    s = int(np.median([c[2] for c in comps]))
    comps = [c for c in comps if abs(c[2] - s) < 0.12 * s and abs(c[3] - s) < 0.15 * s]
    if len(comps) < 2:
        return None, []
    xs, ys = sorted(c[0] for c in comps), sorted(c[1] for c in comps)

    def pitch(v):
        d = [b - a for a, b in zip(v, v[1:]) if b - a > 0.9 * s]
        return float(np.median([x / max(1, round(x / min(d))) for x in d])) if d else None
    px, py = pitch(xs), pitch(ys)
    if px is None or px > 1.6 * s:
        return None, []
    py = py if py and py <= 1.6 * s else px
    # сетка от самой левой/верхней ячейки с шагом px/py; ячейка засчитывается, если край квадрата — цвет ячейки
    x0, y0 = min(xs), min(ys)
    h, w = im.shape[:2]
    cols = int((w - x0 - s) // px) + 1
    rows = int((h - y0 - s) // py) + 1
    cells = []
    for r in range(rows):
        for c in range(cols):
            x, y = int(round(x0 + c * px)), int(round(y0 + r * py))
            if _ring_ok(m, x, y, s) >= 0.6:
                cells.append({"x": x, "y": y, "s": s, "row": r, "col": c})
    # сетка могла захватить соседние ячейки слева (если самая левая не нашлась как компонент) — дотягиваемся влево
    for r in range(rows):
        c = -1
        while True:
            x, y = int(round(x0 + c * px)), int(round(y0 + r * py))
            if x < 0 or _ring_ok(m, x, y, s) < 0.6:
                break
            cells.append({"x": x, "y": y, "s": s, "row": r, "col": c})
            c -= 1
    # панель посадки — один ряд (≥2 ячеек), режим строительства — сетка (≥4 ячеек)
    if len(cells) < (2 if kind == "hotbar" else 4) or (kind == "hotbar" and len({c["row"] for c in cells}) > 1):
        return None, []
    cmin = min(c["col"] for c in cells)
    for c in cells:
        c["col"] -= cmin
        c["bg"] = [float(v) for v in np.median(im[c["y"] + int(s * .08):c["y"] + int(s * .14), c["x"] + int(s * .3):c["x"] + int(s * .7)].reshape(-1, 3), 0)]
    cells.sort(key=lambda c: (c["row"], c["col"]))
    return kind, cells


def square_patch(im, c):
    """Квадрат вокруг иконки ячейки → N×N, иконка того же масштаба, что в кружке рюкзака (≈0.93 диаметра)."""
    s = c["s"]
    side = SQ_ICON * s / 0.93
    cx, cy = c["x"] + s * (0.5 + SQ_SHIFT[0]), c["y"] + s * (0.5 + SQ_SHIFT[1])
    x0, y0 = int(round(cx - side / 2)), int(round(cy - side / 2))
    k = int(round(side))
    bg = np.float32(c["bg"])
    crop = np.empty((k, k, 3), np.float32)
    crop[:] = bg
    h, w = im.shape[:2]
    a0, b0 = max(0, -y0), max(0, -x0)
    a1, b1 = min(k, h - y0), min(k, w - x0)
    crop[a0:a1, b0:b1] = im[y0 + a0:y0 + a1, x0 + b0:x0 + b1]
    # всё, что за краем ячейки (соседняя ячейка, фон панели), — цвет ячейки
    yy, xx = np.mgrid[0:k, 0:k]
    out = (xx + x0 < c["x"]) | (xx + x0 >= c["x"] + s) | (yy + y0 < c["y"]) | (yy + y0 >= c["y"] + s)
    crop[out] = bg
    return cv2.resize(crop, (N, N), interpolation=cv2.INTER_AREA)


def _digit_masks(g=(16, 11)):
    out = []
    for d, t in DIGITS:
        ys, xs = np.nonzero(t)
        t = t[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        out.append((d, cv2.resize(t, (g[1], g[0]), interpolation=cv2.INTER_AREA) > 0.5, t.shape[1] / t.shape[0]))
    return out


_SQ_DIGITS = None


def read_square_count(im, c):
    """Число в правом нижнем углу квадратной ячейки: светлые цифры на тёмной ячейке или тёмные на светлой."""
    global _SQ_DIGITS
    if _SQ_DIGITS is None:
        _SQ_DIGITS = _digit_masks()
    s = c["s"]
    x0, y0 = c["x"] + int(s * 0.45), c["y"] + int(s * 0.62)
    reg = im[y0:c["y"] + int(s * 0.97), x0:c["x"] + int(s * 0.97)].astype(np.float32)
    if reg.size == 0:
        return 1
    bg = np.float32(c["bg"])
    lum = reg.mean(2) - bg.mean()
    sat = reg.max(2) - reg.min(2)
    m = ((lum > 60) if bg.mean() < 128 else (lum < -60)) & (sat < 60)
    m = m.astype(np.uint8)
    n, lbl, st, _ = cv2.connectedComponentsWithStats(m)
    # цифры: высота ≈0.15 стороны, нижний край ≈0.86 стороны, стоят вплотную и кончаются у правого края
    comps = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        bottom = (y0 - c["y"] + y + h) / s
        if 0.11 * s <= h <= 0.20 * s and 0.82 <= bottom <= 0.99 and w <= 0.16 * s and a >= 0.2 * w * h:
            comps.append(st[i])
    comps.sort(key=lambda cc: -cc[0])
    run = []
    for cc in comps:
        if not run:
            if (x0 - c["x"] + cc[0] + cc[2]) / s < 0.74:
                break
            run.append(cc)
        elif run[-1][0] - (cc[0] + cc[2]) <= 0.05 * s and abs(cc[1] + cc[3] - run[-1][1] - run[-1][3]) <= 0.04 * s:
            run.append(cc)
    comps = run[::-1]
    digits = ""
    g = _SQ_DIGITS[0][1].shape
    for x, y, w, h, _ in comps:
        p = cv2.resize(m[y:y + h, x:x + w].astype(np.float32), (g[1], g[0]), interpolation=cv2.INTER_AREA) > 0.5
        asp = w / h
        sc = [((p & t).sum() / max(1, (p | t).sum()) - 0.5 * abs(asp - a), d) for d, t, a in _SQ_DIGITS]
        digits += max(sc)[1]
    return int(digits) if digits else 1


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
