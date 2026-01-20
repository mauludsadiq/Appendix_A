from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .api import AxisMapping, BBox, ExtractConfig, PageAdapter, TextBlock, Tick

_RE_YEAR = re.compile(r"^\d{4}$")
_RE_INT = re.compile(r"^-?\d+$")
_RE_FLOAT = re.compile(r"^-?\d+(\.\d+)?$")
_RE_YNUM = re.compile(r"^-?\d+(\.\d+)?%?$")
_RE_YNUM_COMMAS = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?%?$")
_RE_XCAT = re.compile(r"^[A-Za-z][A-Za-z0-9 \-/]{0,15}$")


def _norm_text(s: str) -> str:
    return " ".join((s or "").strip().split())


def _center_x(b: BBox) -> float:
    return 0.5 * (b.x0 + b.x1)


def _center_y(b: BBox) -> float:
    return 0.5 * (b.y0 + b.y1)


def _parse_numeric_tick(raw: str) -> Tuple[Optional[float], Optional[str]]:
    s = _norm_text(raw)
    if not s:
        return None, None

    unit_hint: Optional[str] = None
    if s.endswith("%"):
        unit_hint = "%"
        s = s[:-1].strip()

    s_nocomma = s.replace(",", "")
    if _RE_FLOAT.match(s_nocomma) or _RE_INT.match(s_nocomma):
        try:
            return float(s_nocomma), unit_hint
        except ValueError:
            return None, unit_hint

    return None, unit_hint


def _is_x_tick_candidate(s: str) -> bool:
    s = _norm_text(s)
    if not s:
        return False
    if _RE_YEAR.match(s) or _RE_INT.match(s):
        return True
    if _RE_XCAT.match(s):
        return True
    return False


def _is_y_tick_candidate(s: str) -> bool:
    s = _norm_text(s)
    if not s:
        return False
    if _RE_YNUM.match(s) or _RE_YNUM_COMMAS.match(s):
        return True
    return False


def _intersects(b: BBox, chart: BBox) -> bool:
    return not (b.x1 < chart.x0 or b.x0 > chart.x1 or b.y1 < chart.y0 or b.y0 > chart.y1)


def _stable_sort_textblocks_by_x(blocks: List[TextBlock]) -> List[TextBlock]:
    return sorted(blocks, key=lambda t: (_center_x(t.bbox), t.bbox.y0, t.bbox.x0))


def _stable_sort_textblocks_by_y(blocks: List[TextBlock]) -> List[TextBlock]:
    return sorted(blocks, key=lambda t: (_center_y(t.bbox), t.bbox.x0, t.bbox.y0))


def _group_by_near_y(blocks: List[TextBlock], tol_pt: float = 6.0) -> List[List[TextBlock]]:
    groups: List[List[TextBlock]] = []
    group_y: List[float] = []

    for tb in _stable_sort_textblocks_by_y(blocks):
        yc = _center_y(tb.bbox)
        placed = False
        for gi in range(len(groups)):
            if abs(yc - group_y[gi]) <= tol_pt:
                groups[gi].append(tb)
                group_y[gi] = sum(_center_y(x.bbox) for x in groups[gi]) / len(groups[gi])
                placed = True
                break
        if not placed:
            groups.append([tb])
            group_y.append(yc)

    return [_stable_sort_textblocks_by_x(g) for g in groups]


def _dedupe_ticks_x(ticks: List[Tick]) -> List[Tick]:
    seen = set()
    out: List[Tick] = []
    for t in sorted(ticks, key=lambda z: (z.anchor_x, z.anchor_y, z.raw)):
        key = (t.raw, int(round(t.anchor_x)))
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def _dedupe_ticks_y(ticks: List[Tick]) -> List[Tick]:
    seen = set()
    out: List[Tick] = []
    for t in sorted(ticks, key=lambda z: (z.anchor_y, z.anchor_x, z.value if z.value is not None else 1e18)):
        key = (float(t.value) if t.value is not None else None, int(round(t.anchor_y)))
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def detect_ticks(page: PageAdapter, chart_bbox: BBox, cfg: ExtractConfig) -> Tuple[List[Tick], List[Tick]]:
    text_blocks = page.extract_text_blocks()

    in_chart = [tb for tb in text_blocks if _intersects(tb.bbox, chart_bbox)]
    in_chart = [TextBlock(text=_norm_text(tb.text), bbox=tb.bbox, font_size=tb.font_size) for tb in in_chart if _norm_text(tb.text)]

    # X ticks: bottom band
    x_candidates = [
        tb
        for tb in in_chart
        if (_center_y(tb.bbox) <= chart_bbox.y0 + cfg.x_tick_zone_bottom_share * chart_bbox.height())
        and _is_x_tick_candidate(tb.text)
    ]
    x_groups = _group_by_near_y(x_candidates, tol_pt=6.0)

    best_group: List[TextBlock] = []
    best_key = (-1, 1e18)
    for g in x_groups:
        if not g:
            continue
        count = len(g)
        y_center = sum(_center_y(tb.bbox) for tb in g) / count
        key = (count, y_center)
        if key[0] > best_key[0] or (key[0] == best_key[0] and key[1] < best_key[1]):
            best_key = key
            best_group = g

    x_ticks: List[Tick] = []
    for tb in _stable_sort_textblocks_by_x(best_group):
        raw = tb.text
        v: Optional[float] = None
        if _RE_YEAR.match(raw) or _RE_INT.match(raw):
            try:
                v = float(raw.replace(",", ""))
            except ValueError:
                v = None
        x_ticks.append(Tick(raw=raw, value=v, unit_hint=None, anchor_x=_center_x(tb.bbox), anchor_y=tb.bbox.y0))

    # Y ticks: left band
    y_candidates = [
        tb
        for tb in in_chart
        if (_center_x(tb.bbox) <= chart_bbox.x0 + cfg.y_tick_zone_left_share * chart_bbox.width())
        and _is_y_tick_candidate(tb.text)
    ]
    y_ticks: List[Tick] = []
    for tb in _stable_sort_textblocks_by_y(y_candidates):
        val, unit_hint = _parse_numeric_tick(tb.text)
        if val is None:
            continue
        y_ticks.append(Tick(raw=tb.text, value=val, unit_hint=unit_hint, anchor_x=tb.bbox.x1, anchor_y=_center_y(tb.bbox)))

    return _dedupe_ticks_x(x_ticks), _dedupe_ticks_y(y_ticks)


def fit_y_axis_mapping(y_ticks: List[Tick], cfg: ExtractConfig) -> Optional[AxisMapping]:
    pts = [(t.anchor_y, t.value) for t in y_ticks if t.value is not None]
    if len(pts) < 2:
        return None

    pts = sorted(pts, key=lambda p: p[0])
    ys = [p[0] for p in pts]
    vs = [p[1] for p in pts]

    if len(set(round(y, 6) for y in ys)) < 2:
        return None
    if len(set(round(v, 12) for v in vs)) < 2:
        return None

    y_mean = sum(ys) / len(ys)
    v_mean = sum(vs) / len(vs)

    var_y = sum((y - y_mean) ** 2 for y in ys)
    if var_y <= 0:
        return None

    cov = sum((y - y_mean) * (v - v_mean) for y, v in zip(ys, vs))
    a = cov / var_y
    b = v_mean - a * y_mean

    # slope should be positive in PDF coordinates for standard axis
    if a <= 0:
        return None

    ss_tot = sum((v - v_mean) ** 2 for v in vs)
    ss_res = sum((v - (a * y + b)) ** 2 for y, v in zip(ys, vs))
    r2 = 1.0 - (ss_res / ss_tot if ss_tot > 0 else 1.0)

    if r2 < cfg.axis_r2_accept:
        return None

    return AxisMapping(a=float(a), b=float(b), r2=float(r2))
