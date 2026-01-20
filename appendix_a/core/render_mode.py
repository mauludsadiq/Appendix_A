from __future__ import annotations

from typing import List

from .api import BBox, ExtractConfig, PageAdapter, RenderMode
from .ticks import detect_ticks


def infer_render_mode(page: PageAdapter, chart_bbox: BBox, cfg: ExtractConfig) -> RenderMode:
    """Deterministic vector-vs-raster decision based on primitives + embedded images."""

    # Count primitives inside bbox
    rects = [r for r in page.extract_vector_rects() if r.bbox.area() >= cfg.rect_min_area_pt2 and _mostly_inside(r.bbox, chart_bbox, 0.8)]
    curves = [c for c in page.extract_vector_curves() if c.bbox.area() > 0 and _mostly_inside(c.bbox, chart_bbox, 0.8)]
    lines = [l for l in page.extract_vector_lines() if l.length() >= cfg.line_min_length_pt and _line_inside(l, chart_bbox)]
    images = [im for im in page.extract_embedded_images() if _iou(im.bbox, chart_bbox) >= 0.10]

    vector_signal = (len(rects) >= 6) or (len(curves) >= 1) or (len(lines) >= 12)

    # Raster feasible: needs an image and ticks
    x_ticks, y_ticks = detect_ticks(page, chart_bbox, cfg)
    raster_signal = (len(images) >= 1) and ((len(x_ticks) >= 2) or (len(y_ticks) >= 2))

    if vector_signal:
        # Border-only false positives: tiny total ink in primitives
        ink_area = sum(r.bbox.area() for r in rects)
        ink_share = ink_area / chart_bbox.area() if chart_bbox.area() > 0 else 0.0
        if ink_share < 0.005 and len(curves) == 0 and len(lines) < 10 and raster_signal:
            return "raster"
        return "vector"

    if raster_signal:
        return "raster"

    return "none"


def _intersect(b1: BBox, b2: BBox):
    x0 = max(b1.x0, b2.x0)
    y0 = max(b1.y0, b2.y0)
    x1 = min(b1.x1, b2.x1)
    y1 = min(b1.y1, b2.y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return BBox(x0, y0, x1, y1)


def _iou(b1: BBox, b2: BBox) -> float:
    inter = _intersect(b1, b2)
    if inter is None:
        return 0.0
    union = b1.area() + b2.area() - inter.area()
    if union <= 0:
        return 0.0
    return inter.area() / union


def _mostly_inside(inner: BBox, outer: BBox, thresh: float) -> bool:
    inter = _intersect(inner, outer)
    if inter is None:
        return False
    a = inner.area()
    if a <= 0:
        return False
    return inter.area() / a >= thresh


def _line_inside(line, outer: BBox) -> bool:
    return (outer.x0 <= line.x0 <= outer.x1 and outer.y0 <= line.y0 <= outer.y1 and
            outer.x0 <= line.x1 <= outer.x1 and outer.y0 <= line.y1 <= outer.y1)
