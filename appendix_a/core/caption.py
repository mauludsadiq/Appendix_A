from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Set, Tuple

from .api import BBox, ExtractConfig, FigureObject, PageAdapter, TextBlock


_CAPTION_PATTERNS = [
    re.compile(r"^(Figure|Fig\.|FIGURE)\s+([A-Z]?\d+)(:|\.|\s)", re.IGNORECASE),
    re.compile(r"^(Table|TABLE)\s+([A-Z]?\d+)(:|\.|\s)", re.IGNORECASE),
]

_STOP_PATTERNS = [
    re.compile(r"^Source:", re.IGNORECASE),
    re.compile(r"^Notes?:", re.IGNORECASE),
    re.compile(r"^Panel\s+[A-Z]:", re.IGNORECASE),
    re.compile(r"^\d+$"),
    re.compile(r"^\s*$"),
]


def detect_caption(page: PageAdapter, cfg: ExtractConfig) -> List[FigureObject]:
    """Detect Figure/Table captions on a page deterministically."""
    blocks = page.extract_text_blocks()

    out: List[FigureObject] = []
    used: Set[int] = set()

    # deterministic order: the adapter guarantees stable ordering; we still sort by y descending then x
    blocks_idx = list(enumerate(blocks))
    blocks_idx.sort(key=lambda it: (-it[1].bbox.y1, it[1].bbox.x0))

    for idx, tb in blocks_idx:
        if idx in used:
            continue
        t = (tb.text or "").strip()
        if not t:
            continue

        m = None
        kind = None
        for pat in _CAPTION_PATTERNS:
            mm = pat.match(t)
            if mm:
                m = mm
                kind = "figure" if "figure" in pat.pattern.lower() else "table"
                break
        if m is None:
            continue

        # Reject false positives
        if _reject_caption(tb, blocks, page, cfg):
            continue

        caption_text, used_idxs = _build_caption(blocks, idx, cfg)
        used.update(used_idxs)

        object_id = f"obj_{len(out):04d}"
        label = m.group(0).strip()
        out.append(
            FigureObject(
                object_id=object_id,
                kind=kind or "figure",
                label=label,
                caption=caption_text,
                page_index=page.page_index(),
                caption_bbox=tb.bbox,
            )
        )

    return out


def _reject_caption(tb: TextBlock, blocks: List[TextBlock], page: PageAdapter, cfg: ExtractConfig) -> bool:
    # Too short (height)
    if tb.bbox.height() < 6.0:
        return True

    # Content after "Figure N" too short
    clean = re.sub(
        r"^(Figure|Fig\.|FIGURE|Table|TABLE)\s+[A-Z]?\d+[:\.]?\s*",
        "",
        (tb.text or "").strip(),
        flags=re.IGNORECASE,
    )
    if len(clean) < cfg.caption_min_chars:
        return True

    # Header suppression: top 5% of page and body-sized font
    pb = page.page_bbox()
    header_y = pb.y1 - 0.05 * pb.height()
    if tb.bbox.y1 > header_y:
        # median font size of blocks (body proxy)
        sizes = [b.font_size for b in blocks if b.font_size]
        med = sorted(sizes)[len(sizes)//2] if sizes else 10.0
        if tb.font_size and abs(tb.font_size - med) <= 0.5:
            return True

    return False


def _build_caption(blocks: List[TextBlock], start_idx: int, cfg: ExtractConfig) -> Tuple[str, Set[int]]:
    """Concatenate continuation lines deterministically."""
    used: Set[int] = {start_idx}
    lines = [(blocks[start_idx].text or "").strip()]

    prev = blocks[start_idx]
    i = start_idx + 1

    while i < len(blocks):
        tb = blocks[i]
        s = (tb.text or "").strip()
        if any(p.match(s) for p in _STOP_PATTERNS):
            break
        if not s:
            break

        # Continuation rule: left-aligned and near vertically
        if abs(tb.bbox.x0 - prev.bbox.x0) > cfg.caption_left_align_tol_pt:
            break
        vgap = tb.bbox.y0 - prev.bbox.y1
        if vgap > cfg.caption_line_gap_tol_pt:
            break

        lines.append(s)
        used.add(i)
        prev = tb
        i += 1

    caption = " ".join([" ".join(l.split()) for l in lines]).strip()
    return caption, used
