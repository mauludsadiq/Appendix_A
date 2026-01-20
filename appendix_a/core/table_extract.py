from __future__ import annotations


def extract_table(page, table_obj, cfg):
    """Compatibility wrapper.

    inventory.py imports extract_table(...).
    Internally we support either extract_tables(...) or extract_table_objects(...).
    This wrapper routes deterministically to whatever exists in this module.
    """
    if "extract_tables" in globals():
        out = extract_tables(page, cfg=cfg)
        if isinstance(out, list) and out:
            return out[0]
        return None

    if "extract_table_objects" in globals():
        out = extract_table_objects(page, cfg=cfg)
        if isinstance(out, list) and out:
            return out[0]
        return None

    return None
import re
from dataclasses import asdict
from typing import List, Optional, Tuple, Dict, Any
from collections import defaultdict

from .api import (
    BBox,
    TextBlock,
    TableCell,
    TableObject,
    ExtractConfig,
    PageAdapter,
)

TABLE_PAT = re.compile(r"^(TABLE|Table)\s+([A-Z]?\d+)([:\.]|\s)")

def detect_table_captions(page: PageAdapter, cfg: ExtractConfig) -> List[TableObject]:
    blocks = page.extract_text_blocks()
    out: List[TableObject] = []
    used = set()

    for i, b in enumerate(blocks):
        if i in used:
            continue
        m = TABLE_PAT.match((b.text or "").strip())
        if not m:
            continue

        tail = re.sub(r"^(TABLE|Table)\s+[A-Z]?\d+[:\.]?\s*", "", b.text.strip())
        if len(tail) < max(6, cfg.caption_min_chars):
            continue

        cap_lines = [b.text.strip()]
        used.add(i)

        j = i + 1
        while j < len(blocks):
            bb = blocks[j]
            t = (bb.text or "").strip()
            if not t:
                break
            if t.startswith("Source:") or t.startswith("Notes:"):
                break
            if TABLE_PAT.match(t):
                break
            if abs(bb.bbox.x0 - b.bbox.x0) > cfg.caption_left_align_tol_pt:
                break
            if (bb.bbox.y0 - b.bbox.y1) > cfg.caption_line_gap_tol_pt:
                break
            cap_lines.append(t)
            used.add(j)
            j += 1

        caption = " ".join(cap_lines).strip()

        table_id = f"tab_{len(out):04d}"
        out.append(
            TableObject(
                table_id=table_id,
                label=m.group(0).strip(),
                caption=caption,
                page_index=page.page_index(),
                caption_bbox=b.bbox,
            )
        )

    return out


def locate_table_bbox(page: PageAdapter, tab: TableObject, cfg: ExtractConfig) -> Optional[BBox]:
    blocks = page.extract_text_blocks()
    page_bbox = page.page_bbox()

    if tab.caption_bbox is None:
        return None

    caption_y0 = tab.caption_bbox.y0

    in_body = []
    for b in blocks:
        if b.bbox.y1 < caption_y0:
            continue
        if b.bbox.height() < 5.0:
            continue
        in_body.append(b)

    if not in_body:
        return None

    x0 = min(b.bbox.x0 for b in in_body)
    y0 = min(b.bbox.y0 for b in in_body)
    x1 = max(b.bbox.x1 for b in in_body)
    y1 = max(b.bbox.y1 for b in in_body)

    if (x1 - x0) * (y1 - y0) < 0.01 * page_bbox.area():
        return None

    pad = 6.0
    x0 = max(page_bbox.x0, x0 - pad)
    y0 = max(page_bbox.y0, y0 - pad)
    x1 = min(page_bbox.x1, x1 + pad)
    y1 = min(page_bbox.y1, y1 + pad)

    return BBox(x0, y0, x1, y1)


def extract_table_cells(page: PageAdapter, tab: TableObject, cfg: ExtractConfig) -> TableObject:
    if tab.table_bbox is None:
        return tab

    blocks = page.extract_text_blocks()
    tb = tab.table_bbox

    inside: List[TextBlock] = []
    for b in blocks:
        if b.bbox.x0 >= tb.x0 and b.bbox.x1 <= tb.x1 and b.bbox.y0 >= tb.y0 and b.bbox.y1 <= tb.y1:
            if b.text.strip():
                inside.append(b)

    if not inside:
        return tab

    row_tol = 4.0
    rows: Dict[float, List[TextBlock]] = defaultdict(list)
    for b in inside:
        key = round(((b.bbox.y0 + b.bbox.y1) * 0.5) / row_tol) * row_tol
        rows[key].append(b)

    row_keys = sorted(rows.keys(), reverse=True)

    all_x = []
    for rk in row_keys:
        for b in rows[rk]:
            all_x.append((b.bbox.x0 + b.bbox.x1) * 0.5)

    if not all_x:
        return tab

    all_x.sort()
    col_centers = []
    for x in all_x:
        if not col_centers:
            col_centers.append(x)
        else:
            if abs(x - col_centers[-1]) >= 18.0:
                col_centers.append(x)

    cells: List[TableCell] = []

    for r_i, rk in enumerate(row_keys):
        rblocks = rows[rk]
        rblocks.sort(key=lambda z: z.bbox.x0)

        assigned = defaultdict(list)
        for b in rblocks:
            cx = (b.bbox.x0 + b.bbox.x1) * 0.5
            j = min(range(len(col_centers)), key=lambda k: abs(col_centers[k] - cx))
            assigned[j].append(b)

        for c_i in range(len(col_centers)):
            if c_i not in assigned:
                continue
            parts = [bb.text.strip() for bb in assigned[c_i] if bb.text.strip()]
            if not parts:
                continue
            text = " ".join(parts)

            bx0 = min(bb.bbox.x0 for bb in assigned[c_i])
            by0 = min(bb.bbox.y0 for bb in assigned[c_i])
            bx1 = max(bb.bbox.x1 for bb in assigned[c_i])
            by1 = max(bb.bbox.y1 for bb in assigned[c_i])

            cells.append(TableCell(row=r_i, col=c_i, text=text, bbox=BBox(bx0, by0, bx1, by1)))

    tab.cells = cells
    tab.n_rows = (max((c.row for c in cells), default=-1) + 1)
    tab.n_cols = (max((c.col for c in cells), default=-1) + 1)
    return tab


def table_to_json(tab: TableObject) -> Dict[str, Any]:
    d = {
        "table_id": tab.table_id,
        "label": tab.label,
        "caption": tab.caption,
        "page_index": tab.page_index,
        "caption_bbox": asdict(tab.caption_bbox) if tab.caption_bbox else None,
        "table_bbox": asdict(tab.table_bbox) if tab.table_bbox else None,
        "n_rows": tab.n_rows,
        "n_cols": tab.n_cols,
        "cells": [
            {
                "row": c.row,
                "col": c.col,
                "text": c.text,
                "bbox": asdict(c.bbox) if c.bbox else None,
            }
            for c in tab.cells
        ],
        "render_path": tab.render_path,
    }
    return d
