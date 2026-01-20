from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import pdfplumber

from appendix_a.core.api import (
    BBox,
    EmbeddedImage,
    PageAdapter,
    TextBlock,
    VectorCurve,
    VectorLine,
    VectorRect,
)


def _bbox_from_obj(o: Dict[str, Any], page_height: float) -> BBox:
    """Convert pdfplumber-style bboxes into bottom-left-origin bboxes.

    pdfplumber objects typically expose:
      x0, x1 (left/right)
      top, bottom (dist from top of page)

    We convert to:
      x0, y0, x1, y1 where y=0 is bottom of page.
    """
    x0 = float(o.get("x0", 0.0))
    x1 = float(o.get("x1", 0.0))
    top = float(o.get("top", 0.0))
    bottom = float(o.get("bottom", 0.0))
    y1 = page_height - top
    y0 = page_height - bottom
    return BBox(x0=x0, y0=y0, x1=x1, y1=y1)


@dataclass
class PDFPlumberPage(PageAdapter):
    """Concrete PageAdapter backed by pdfplumber."""

    _page: Any
    _page_index: int

    def page_index(self) -> int:
        return self._page_index

    def page_bbox(self) -> BBox:
        w = float(self._page.width)
        h = float(self._page.height)
        return BBox(0.0, 0.0, w, h)

    def extract_text_blocks(self) -> List[TextBlock]:
        # Use extract_words for stable bboxes; group lines via "line" key.
        # keep_blank_chars=False ensures deterministic word boxes.
        words = self._page.extract_words(
            keep_blank_chars=False,
            use_text_flow=True,
            extra_attrs=["size", "fontname"],
        )
        h = float(self._page.height)

        blocks: List[TextBlock] = []
        # A word is a TextBlock; higher-level grouping happens in our caption detector.
        for w in words:
            text = (w.get("text") or "").strip()
            if not text:
                continue
            bbox = _bbox_from_obj(w, h)
            fs = w.get("size")
            blocks.append(TextBlock(text=text, bbox=bbox, font_size=float(fs) if fs is not None else None))

        return blocks

    def extract_vector_rects(self) -> List[VectorRect]:
        h = float(self._page.height)
        rects: List[VectorRect] = []
        for r in self._page.rects or []:
            bbox = _bbox_from_obj(r, h)
            rects.append(VectorRect(bbox=bbox, stroke=r.get("stroking_color"), fill=r.get("non_stroking_color")))
        return rects

    def extract_vector_lines(self) -> List[VectorLine]:
        h = float(self._page.height)
        out: List[VectorLine] = []
        for l in self._page.lines or []:
            # lines have x0,x1,top,bottom but may also have y0,y1 depending on pdfminer
            bbox = _bbox_from_obj(l, h)
            # approximate endpoints from bbox for deterministic fallback
            out.append(VectorLine(x0=bbox.x0, y0=bbox.y0, x1=bbox.x1, y1=bbox.y1))
        return out

    def extract_vector_curves(self) -> List[VectorCurve]:
        h = float(self._page.height)
        curves: List[VectorCurve] = []
        for c in self._page.curves or []:
            bbox = _bbox_from_obj(c, h)
            pts = c.get("points")
            curves.append(VectorCurve(bbox=bbox, points=pts))
        return curves

    def extract_embedded_images(self) -> List[EmbeddedImage]:
        h = float(self._page.height)
        imgs: List[EmbeddedImage] = []
        for im in self._page.images or []:
            bbox = _bbox_from_obj(im, h)
            imgs.append(EmbeddedImage(bbox=bbox))
        return imgs

    def render_image(self, dpi: int) -> Any:
        return self._page.to_image(resolution=int(dpi)).original


    def extract_tables_in_bbox(self, bbox: BBox):
        h = float(self._page.height)
        x0 = float(bbox.x0)
        x1 = float(bbox.x1)
        top = float(h - bbox.y1)
        bottom = float(h - bbox.y0)
        cropped = self._page.crop((x0, top, x1, bottom))
        settings = dict(
            vertical_strategy="lines",
            horizontal_strategy="lines",
            snap_tolerance=3,
            join_tolerance=3,
            edge_min_length=3,
            intersection_tolerance=3,
            text_tolerance=2,
        )
        tables = cropped.extract_tables(table_settings=settings)
        if not tables:
            return []
        best = max(tables, key=lambda t: (len(t), max((len(r) for r in t), default=0)))
        return best


@dataclass
class PDFPlumberDocument:
    pdf: Any

    @classmethod
    def open(cls, path: str) -> "PDFPlumberDocument":
        return cls(pdf=pdfplumber.open(path))

    def __enter__(self) -> "PDFPlumberDocument":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        self.pdf.close()

    def pages(self) -> List[PDFPlumberPage]:
        return [PDFPlumberPage(p, i) for i, p in enumerate(self.pdf.pages)]


def pdfplumber_open(pdf_path: str) -> pdfplumber.PDF:
    """Open PDF via pdfplumber in a deterministic config."""
    # pdfplumber itself is deterministic given the same file bytes.
    return pdfplumber.open(pdf_path)
