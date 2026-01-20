from __future__ import annotations

from typing import List, Tuple

from .api import BBox, ChartType, ExtractConfig, PageAdapter, Tick


def infer_chart_type(
    page: PageAdapter,
    chart_bbox: BBox,
    render_mode: str,
    caption_text: str,
    x_ticks: List[Tick],
    y_ticks: List[Tick],
    cfg: ExtractConfig,
) -> Tuple[ChartType, str]:
    """Deterministic chart type rules.

    Vector:
    - many rectangles -> bar or stacked
    - curves -> line
    - many small rect -> scatter (weak)
    Raster:
    - unknown (series extraction via geometry is implemented separately)
    """

    if render_mode == "vector":
        rects = [r for r in page.extract_vector_rects() if r.bbox.inside(chart_bbox, margin=cfg.chart_inside_margin_pt)]
        curves = [c for c in page.extract_vector_curves() if c.bbox.inside(chart_bbox, margin=cfg.chart_inside_margin_pt)]

        # Bar candidates
        bar_rects = [r for r in rects if cfg.bar_min_w_pt <= r.bbox.width() <= cfg.bar_max_w_pt and r.bbox.height() >= cfg.bar_min_h_pt]

        if len(bar_rects) >= cfg.bar_min_count:
            # stacked heuristic: repeated x-overlap groups
            stacks = _group_into_stacks(bar_rects)
            if stacks:
                median_stack = sorted([len(s) for s in stacks])[len(stacks)//2]
                if median_stack >= 2:
                    return "stacked_bar", "V_stack_median_ge_2"
            return "bar", "V_bar_rects"

        if len(curves) >= 1:
            return "line_vector", "V_curves"

        # Scatter: many tiny rectangles
        tiny = [r for r in rects if 4.0 <= r.bbox.area() <= 60.0]
        if len(tiny) >= 40:
            return "scatter", "V_many_tiny"

        return "unknown", "V_no_match"

    if render_mode == "raster":
        return "unknown", "R_default"

    return "unknown", "none"


def _group_into_stacks(rects) -> List[List]:
    if not rects:
        return []
    rects_sorted = sorted(rects, key=lambda r: (r.bbox.x0 + r.bbox.x1) / 2)
    stacks = []
    cur = [rects_sorted[0]]
    for r in rects_sorted[1:]:
        last = cur[-1]
        overlap = _x_overlap(last.bbox, r.bbox)
        if overlap >= 0.8:
            cur.append(r)
        else:
            stacks.append(cur)
            cur = [r]
    stacks.append(cur)
    return stacks


def _x_overlap(b1, b2) -> float:
    inter_x0 = max(b1.x0, b2.x0)
    inter_x1 = min(b1.x1, b2.x1)
    if inter_x1 <= inter_x0:
        return 0.0
    inter_w = inter_x1 - inter_x0
    min_w = min(b1.width(), b2.width())
    return inter_w / min_w if min_w > 0 else 0.0
