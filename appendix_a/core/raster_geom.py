from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple, Dict, Any

import numpy as np

from appendix_a.core.api import BBox, ExtractConfig, FigureObject, PageAdapter, SeriesPoint, ExtractedSeries


@dataclass(frozen=True)
class _PxMap:
    scale: float
    x0: float
    y0: float
    x1: float
    y1: float

    def pt_to_px(self, x_pt: float, y_pt: float) -> Tuple[int, int]:
        x = int(round((x_pt - self.x0) * self.scale))
        y = int(round((self.y1 - y_pt) * self.scale))
        return x, y

    def px_to_pt_y(self, y_px: float) -> float:
        return self.y1 - (y_px / self.scale)


def _make_pxmap(chart_bbox: BBox, dpi: int) -> _PxMap:
    scale = float(dpi) / 72.0
    return _PxMap(scale=scale, x0=chart_bbox.x0, y0=chart_bbox.y0, x1=chart_bbox.x1, y1=chart_bbox.y1)


def _crop_chart_rgb(page: PageAdapter, chart_bbox: BBox, dpi: int) -> np.ndarray:
    img = page.render_image(dpi)
    pm = _make_pxmap(chart_bbox, dpi)
    x0, y1 = pm.pt_to_px(chart_bbox.x0, chart_bbox.y1)
    x1, y0 = pm.pt_to_px(chart_bbox.x1, chart_bbox.y0)
    x0, x1 = sorted([max(0, x0), max(0, x1)])
    y0, y1 = sorted([max(0, y0), max(0, y1)])
    arr = np.asarray(img)
    return arr[y0:y1, x0:x1, :]


def _to_gray(rgb: np.ndarray) -> np.ndarray:
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        return rgb.astype(np.float32)
    r = rgb[:, :, 0].astype(np.float32)
    g = rgb[:, :, 1].astype(np.float32)
    b = rgb[:, :, 2].astype(np.float32)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _ink_mask(gray: np.ndarray) -> np.ndarray:
    bg = float(np.median(gray))
    delta = 25.0
    return gray < (bg - delta)


def _plot_region_from_ticks(fig: FigureObject, pm: _PxMap, h_px: int, w_px: int) -> Tuple[int, int]:
    ys = [t.anchor_y for t in fig.y_ticks if t.value is not None]
    if len(ys) >= 2:
        y_min_pt = float(min(ys))
        y_max_pt = float(max(ys))
        _, y_min_px = pm.pt_to_px(fig.chart_bbox.x0, y_min_pt)
        _, y_max_px = pm.pt_to_px(fig.chart_bbox.x0, y_max_pt)
        y_lo = int(min(y_min_px, y_max_px))
        y_hi = int(max(y_min_px, y_max_px))
        y_lo = max(0, min(h_px - 1, y_lo))
        y_hi = max(0, min(h_px - 1, y_hi))
        if y_hi - y_lo >= 5:
            return y_lo, y_hi
    return int(0.05 * h_px), int(0.95 * h_px)


def _x_centers_from_ticks(fig: FigureObject, pm: _PxMap, w_px: int) -> List[int]:
    xs = [pm.pt_to_px(t.anchor_x, fig.chart_bbox.y0)[0] for t in fig.x_ticks]
    xs = [int(x) for x in xs if 0 <= x < w_px]
    xs = sorted(xs)
    out = []
    for x in xs:
        if not out or abs(x - out[-1]) >= 3:
            out.append(x)
    return out


def extract_raster_bar(fig: FigureObject, rgb: np.ndarray, cfg: ExtractConfig) -> List[ExtractedSeries]:
    if fig.chart_bbox is None or fig.y_mapping is None or not fig.x_ticks:
        return []

    pm = _make_pxmap(fig.chart_bbox, cfg.dpi)
    gray = _to_gray(rgb)
    mask = _ink_mask(gray)

    h, w = mask.shape[:2]
    y_lo, y_hi = _plot_region_from_ticks(fig, pm, h, w)
    x_centers = _x_centers_from_ticks(fig, pm, w)

    if len(x_centers) < 2:
        return []

    pts: List[SeriesPoint] = []

    for tick, x_c in zip(fig.x_ticks, x_centers):
        x0 = max(0, x_c - max(2, int(0.03 * w)))
        x1 = min(w - 1, x_c + max(2, int(0.03 * w)))
        slab = mask[y_lo:y_hi, x0:x1]

        cols = np.any(slab, axis=1)
        if not np.any(cols):
            continue

        top_idx = int(np.argmax(cols))
        y_px = float(y_lo + top_idx)
        y_pt = pm.px_to_pt_y(y_px)
        val = float(fig.y_mapping.map_y(y_pt))

        pts.append(SeriesPoint(x=tick.raw, y=val))

    if not pts:
        return []

    return [
        ExtractedSeries(
            series_id=f"{fig.object_id}_r1",
            name="Series 1",
            method="raster_bar_geometry",
            confidence=0.60,
            values=pts,
        )
    ]


def extract_raster_line(fig: FigureObject, rgb: np.ndarray, cfg: ExtractConfig) -> List[ExtractedSeries]:
    if fig.chart_bbox is None or fig.y_mapping is None or not fig.x_ticks:
        return []

    pm = _make_pxmap(fig.chart_bbox, cfg.dpi)
    gray = _to_gray(rgb)
    mask = _ink_mask(gray)

    h, w = mask.shape[:2]
    y_lo, y_hi = _plot_region_from_ticks(fig, pm, h, w)
    x_centers = _x_centers_from_ticks(fig, pm, w)

    if len(x_centers) < 2:
        return []

    pts: List[SeriesPoint] = []

    win = max(2, int(0.01 * w))
    for tick, x_c in zip(fig.x_ticks, x_centers):
        x0 = max(0, x_c - win)
        x1 = min(w - 1, x_c + win)
        slab = mask[y_lo:y_hi, x0:x1]

        if slab.size == 0:
            continue

        rows_has = np.any(slab, axis=1)
        if not np.any(rows_has):
            continue

        y_idx = int(np.argmax(rows_has))
        y_px = float(y_lo + y_idx)
        y_pt = pm.px_to_pt_y(y_px)
        val = float(fig.y_mapping.map_y(y_pt))
        pts.append(SeriesPoint(x=tick.raw, y=val))

    if not pts:
        return []

    return [
        ExtractedSeries(
            series_id=f"{fig.object_id}_r1",
            name="Series 1",
            method="raster_line_geometry",
            confidence=0.55,
            values=pts,
        )
    ]


def infer_raster_chart_type(fig: FigureObject, rgb: np.ndarray) -> str:
    gray = _to_gray(rgb)
    mask = _ink_mask(gray)
    h, w = mask.shape[:2]

    col_density = np.mean(mask, axis=0)
    peaks = int(np.sum(col_density > (np.median(col_density) + 0.02)))

    if peaks >= max(6, int(0.08 * w)):
        return "bar"

    return "line_vector"
