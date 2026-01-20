from __future__ import annotations

from .stacked_bar import extract_stacked_bar_series
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

import numpy as np

from appendix_a.core.api import BBox, ExtractConfig, ExtractedSeries, FigureObject, PageAdapter, SeriesPoint, VectorCurve, VectorRect


def _inside(b: BBox, c: BBox) -> bool:
    return b.x0 >= c.x0 and b.x1 <= c.x1 and b.y0 >= c.y0 and b.y1 <= c.y1


def extract_series_vector(page: PageAdapter, fig: FigureObject, cfg: ExtractConfig) -> FigureObject:
    if fig.render_mode != "vector" or fig.chart_bbox is None:
        fig.checks.status = "unusable"
        fig.checks.warnings.append("vector_preconditions_failed")
        return fig

    rects = [r for r in page.extract_vector_rects() if _inside(r.bbox, fig.chart_bbox)]
    curves = [c for c in page.extract_vector_curves() if _inside(c.bbox, fig.chart_bbox)]

    if fig.chart_type == "bar":
        fig.series = _extract_bars(rects, fig)
    elif fig.chart_type == "stacked_bar":
        fig.series = _extract_stacked_bars(rects, fig)
    elif fig.chart_type == "line_vector":
        fig.series = _extract_lines(curves, fig)
    else:
        fig.checks.status = "unusable"
        fig.checks.warnings.append(f"unsupported_chart_type:{fig.chart_type}")
        return fig

    if not fig.series:
        fig.checks.status = "unusable"
        fig.checks.warnings.append("no_series_extracted")
        return fig

    _compute_confidence(fig)
    fig.checks.status = "ok"
    return fig


def _extract_bars(rects: List[VectorRect], fig: FigureObject) -> List[ExtractedSeries]:
    if fig.y_mapping is None or not fig.x_ticks:
        return []

    bars: List[VectorRect] = []
    for r in rects:
        w = r.bbox.width()
        h = r.bbox.height()
        if 3.0 <= w <= 140.0 and h >= 5.0 and w <= 0.9 * fig.chart_bbox.width():
            bars.append(r)

    if not bars:
        return []

    groups: Dict[str, List[float]] = defaultdict(list)
    for r in bars:
        xc = 0.5 * (r.bbox.x0 + r.bbox.x1)
        tick = min(fig.x_ticks, key=lambda t: abs(t.anchor_x - xc))
        xkey = tick.raw
        y_top = r.bbox.y1
        val = fig.y_mapping.map_y(y_top)
        groups[xkey].append(float(val))

    pts: List[SeriesPoint] = []
    for xkey, vals in groups.items():
        pts.append(SeriesPoint(x=xkey, y=float(np.median(vals))))

    pts.sort(key=lambda p: str(p.x))

    return [
        ExtractedSeries(
            series_id=f"{fig.object_id}_s1",
            name="Series 1",
            method="vector_rect",
            confidence=1.0,
            values=pts,
        )
    ]


def _group_into_stacks(rects: List[VectorRect]) -> List[List[VectorRect]]:
    if not rects:
        return []
    rs = sorted(rects, key=lambda r: (r.bbox.x0 + r.bbox.x1) * 0.5)
    stacks: List[List[VectorRect]] = []
    cur = [rs[0]]
    for r in rs[1:]:
        last = cur[-1]
        ov = _x_overlap(last.bbox, r.bbox)
        if ov >= 0.80:
            cur.append(r)
        else:
            stacks.append(cur)
            cur = [r]
    stacks.append(cur)
    return stacks


def _x_overlap(b1: BBox, b2: BBox) -> float:
    inter_x0 = max(b1.x0, b2.x0)
    inter_x1 = min(b1.x1, b2.x1)
    if inter_x1 <= inter_x0:
        return 0.0
    inter_w = inter_x1 - inter_x0
    return inter_w / max(1e-9, min(b1.width(), b2.width()))


def _extract_stacked_bars(rects: List[VectorRect], fig: FigureObject) -> List[ExtractedSeries]:
    if fig.y_mapping is None or not fig.x_ticks:
        return []

    candidates: List[VectorRect] = []
    for r in rects:
        w = r.bbox.width()
        h = r.bbox.height()
        if 3.0 <= w <= 140.0 and h >= 3.0 and w <= 0.9 * fig.chart_bbox.width():
            candidates.append(r)

    if not candidates:
        return []

    stacks = _group_into_stacks(candidates)
    if not stacks:
        return []

    stack_xkey: List[str] = []
    for st in stacks:
        xc = float(np.median([(r.bbox.x0 + r.bbox.x1) * 0.5 for r in st]))
        tick = min(fig.x_ticks, key=lambda t: abs(t.anchor_x - xc))
        stack_xkey.append(tick.raw)

    stacks_sorted = []
    for xkey, st in zip(stack_xkey, stacks):
        segs = sorted(st, key=lambda r: (r.bbox.y0 + r.bbox.y1) * 0.5)
        stacks_sorted.append((xkey, segs))

    max_k = max(len(segs) for _, segs in stacks_sorted)
    series_pts: List[List[SeriesPoint]] = [[] for _ in range(max_k)]

    for xkey, segs in stacks_sorted:
        for k, seg in enumerate(segs):
            v0 = float(fig.y_mapping.map_y(seg.bbox.y0))
            v1 = float(fig.y_mapping.map_y(seg.bbox.y1))
            dv = max(0.0, v1 - v0)
            series_pts[k].append(SeriesPoint(x=xkey, y=dv))

    out: List[ExtractedSeries] = []
    for k in range(max_k):
        pts = series_pts[k]
        if not pts:
            continue
        pts.sort(key=lambda p: str(p.x))
        out.append(
            ExtractedSeries(
                series_id=f"{fig.object_id}_stack_{k+1}",
                name=f"Stack {k+1}",
                method="vector_rect_stacked",
                confidence=0.90,
                values=pts,
            )
        )

    return out


def _extract_lines(curves: List[VectorCurve], fig: FigureObject) -> List[ExtractedSeries]:
    if fig.y_mapping is None or not fig.x_ticks:
        return []

    out: List[ExtractedSeries] = []
    for i, c in enumerate(curves):
        pts = c.points or []
        if len(pts) < 2:
            continue
        pts = sorted(pts, key=lambda p: p[0])

        series_pts: List[SeriesPoint] = []
        for xt in fig.x_ticks:
            x = float(xt.anchor_x)
            y = _interp_y(pts, x)
            if y is None:
                continue
            val = float(fig.y_mapping.map_y(y))
            series_pts.append(SeriesPoint(x=xt.raw, y=val))

        if series_pts:
            out.append(
                ExtractedSeries(
                    series_id=f"{fig.object_id}_s{i+1}",
                    name=f"Series {i+1}",
                    method="vector_curve",
                    confidence=1.0,
                    values=series_pts,
                )
            )

    return out


def _interp_y(points: List[Tuple[float, float]], x: float) -> Optional[float]:
    for (x1, y1), (x2, y2) in zip(points[:-1], points[1:]):
        if (x1 <= x <= x2) or (x2 <= x <= x1):
            if x2 == x1:
                return float(y1)
            t = (x - x1) / (x2 - x1)
            return float(y1 + t * (y2 - y1))
    return None


def _compute_confidence(fig: FigureObject) -> None:
    conf = 1.0
    if fig.y_mapping is not None and fig.y_mapping.r2 < 0.99:
        conf -= 0.20
    if len(fig.x_ticks) < 3:
        conf -= 0.15
    if fig.chart_type == "unknown":
        conf -= 0.10
    conf = max(0.0, min(1.0, conf))
    for s in fig.series:
        s.confidence = conf

    fig.checks.axis_mapping_r2 = fig.y_mapping.r2 if fig.y_mapping else None
    fig.checks.x_tick_count = len(fig.x_ticks)
    fig.checks.y_tick_count = len(fig.y_ticks)
