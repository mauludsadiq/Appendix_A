from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Any, Tuple, Dict
import numpy as np

from .api import (
    BBox,
    TextBlock,
    VectorRect,
    VectorLine,
    VectorCurve,
    EmbeddedImage,
    PageAdapter,
)

def _to_bottom_origin_bbox(page_height: float, x0: float, top: float, x1: float, bottom: float) -> BBox:
    y0 = page_height - float(bottom)
    y1 = page_height - float(top)
    if y1 < y0:
        y0, y1 = y1, y0
    return BBox(float(x0), float(y0), float(x1), float(y1))


@dataclass
class _Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: Optional[float]


class _PdfPlumberPageAdapter(PageAdapter):
    """
    Adapter that converts pdfplumber coordinates (origin top-left, y down)
    into bottom-left PDF coordinates (origin bottom-left, y up), which the
    deterministic rulebook assumes.
    """

    def __init__(self, page: Any, page_idx: int):
        self._page = page
        self._page_idx = page_idx
        self._w = float(page.width)
        self._h = float(page.height)

    def page_index(self) -> int:
        return self._page_idx

    def page_bbox(self) -> BBox:
        return BBox(0.0, 0.0, self._w, self._h)

    def extract_text_blocks(self) -> List[TextBlock]:
        """
        Deterministic line grouping over word tokens.

        Goal: produce line-level TextBlock text like "Figure 1: Title..."
        so caption regexes can fire.
        """

        raw = self._page.extract_words(extra_attrs=["size"])
        words: List[_Word] = []
        for w in raw:
            t = (w.get("text") or "").strip()
            if not t:
                continue
            words.append(
                _Word(
                    text=t,
                    x0=float(w["x0"]),
                    x1=float(w["x1"]),
                    top=float(w["top"]),
                    bottom=float(w["bottom"]),
                    size=float(w["size"]) if w.get("size") is not None else None,
                )
            )

        if not words:
            return []

        line_key_tol = 2.5
        buckets: Dict[float, List[_Word]] = {}

        for wd in words:
            key = round(wd.top / line_key_tol) * line_key_tol
            buckets.setdefault(key, []).append(wd)

        keys = sorted(buckets.keys())

        blocks: List[TextBlock] = []
        for k in keys:
            ws = buckets[k]
            ws.sort(key=lambda z: (z.x0, z.x1))

            parts = []
            prev_x1 = None
            for w in ws:
                if prev_x1 is None:
                    parts.append(w.text)
                else:
                    gap = w.x0 - prev_x1
                    if gap >= 2.0:
                        parts.append(" ")
                    parts.append(w.text)
                prev_x1 = w.x1

            text = "".join(parts).strip()

            x0 = min(w.x0 for w in ws)
            x1 = max(w.x1 for w in ws)
            top = min(w.top for w in ws)
            bottom = max(w.bottom for w in ws)

            bbox = _to_bottom_origin_bbox(self._h, x0, top, x1, bottom)

            sizes = [w.size for w in ws if w.size is not None]
            font_size = float(np.median(sizes)) if sizes else None

            blocks.append(TextBlock(text=text, bbox=bbox, font_size=font_size))

        return blocks

    def extract_vector_rects(self) -> List[VectorRect]:
        rects: List[VectorRect] = []
        for r in self._page.rects:
            bbox = _to_bottom_origin_bbox(self._h, float(r["x0"]), float(r["top"]), float(r["x1"]), float(r["bottom"]))
            rects.append(VectorRect(bbox=bbox))
        return rects

    def extract_vector_lines(self) -> List[VectorLine]:
        lines: List[VectorLine] = []
        for l in self._page.lines:
            x0 = float(l["x0"])
            x1 = float(l["x1"])
            top = float(l["top"])
            bottom = float(l["bottom"])

            y0 = self._h - bottom
            y1 = self._h - top

            lines.append(VectorLine(x0=x0, y0=y0, x1=x1, y1=y1))
        return lines

    def extract_vector_curves(self) -> List[VectorCurve]:
        curves: List[VectorCurve] = []
        for c in self._page.curves:
            bbox = _to_bottom_origin_bbox(self._h, float(c["x0"]), float(c["top"]), float(c["x1"]), float(c["bottom"]))
            curves.append(VectorCurve(bbox=bbox, points=None))
        return curves

    def extract_embedded_images(self) -> List[EmbeddedImage]:
        imgs: List[EmbeddedImage] = []
        for im in self._page.images:
            bbox = _to_bottom_origin_bbox(self._h, float(im["x0"]), float(im["top"]), float(im["x1"]), float(im["bottom"]))
            imgs.append(EmbeddedImage(image_id=f"img_{self._page_idx:03d}_{len(imgs):04d}", bbox=bbox))
        return imgs
