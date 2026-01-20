from __future__ import annotations

from typing import List, Dict, Any, Tuple
from collections import defaultdict
import numpy as np

from .api import VectorRect, FigureObject, ExtractedSeries, SeriesPoint

def _x_center(r: VectorRect) -> float:
    return 0.5 * (r.bbox.x0 + r.bbox.x1)

def _x_overlap(a, b) -> float:
    ix0 = max(a.x0, b.x0)
    ix1 = min(a.x1, b.x1)
    if ix1 <= ix0:
        return 0.0
    return (ix1 - ix0) / max(1e-9, min(a.width(), b.width()))

def group_into_stacks(rects: List[VectorRect], overlap_thr: float = 0.80) -> List[List[VectorRect]]:
    if not rects:
        return []
    rs = sorted(rects, key=lambda r: _x_center(r))
    stacks: List[List[VectorRect]] = []
    cur = [rs[0]]
    for r in rs[1:]:
        last = cur[-1]
        if _x_overlap(last.bbox, r.bbox) >= overlap_thr:
            cur.append(r)
        else:
            stacks.append(cur)
            cur = [r]
    if cur:
        stacks.append(cur)
    return stacks

def extract_stacked_bar_series(rects: List[VectorRect], fig: FigureObject) -> List[ExtractedSeries]:
    if fig.y_mapping is None:
        return []
    if not fig.x_ticks:
        return []

    stacks = group_into_stacks(rects)

    cleaned: List[List[VectorRect]] = []
    for st in stacks:
        st2 = [r for r in st if r.bbox.height() >= 4.0 and r.bbox.width() >= 2.0]
        if st2:
            cleaned.append(st2)

    if not cleaned:
        return []

    for st in cleaned:
        st.sort(key=lambda r: r.bbox.y0)

    seg_counts = [len(st) for st in cleaned]
    k_med = int(np.median(seg_counts)) if seg_counts else 0
    if k_med <= 1:
        return []

    series_by_seg: Dict[int, List[SeriesPoint]] = defaultdict(list)

    for st in cleaned:
        st.sort(key=lambda r: r.bbox.y0)
        if len(st) < k_med:
            continue

        x_cent = np.median([_x_center(r) for r in st])
        xt = min(fig.x_ticks, key=lambda t: abs(t.anchor_x - x_cent))
        x_label = xt.raw if xt.value is None else xt.value

        for j in range(k_med):
            r = st[j]
            y1 = r.bbox.y1
            y0 = r.bbox.y0
            v1 = fig.y_mapping.a * y1 + fig.y_mapping.b
            v0 = fig.y_mapping.a * y0 + fig.y_mapping.b
            seg = max(0.0, float(v1 - v0))
            series_by_seg[j].append(SeriesPoint(x=x_label, y=seg))

    if not series_by_seg:
        return []

    out: List[ExtractedSeries] = []
    for j in sorted(series_by_seg.keys()):
        pts = series_by_seg[j]
        out.append(
            ExtractedSeries(
                series_id=f"{fig.object_id}_stack_{j+1}",
                name=f"stack_{j+1}",
                method="vector_rectangles_stacked",
                confidence=1.0,
                values=pts,
            )
        )
    return out
