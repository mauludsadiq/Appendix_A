from __future__ import annotations

import pdfplumber
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .pdfplumber_adapter import _PdfPlumberPageAdapter
from .api import DataInventory, ExtractConfig, FigureObject, InventoryMeta, utcnow_iso
from .caption import detect_caption
from .bbox_locator import locate_chart_bbox
from .ticks import detect_ticks, fit_y_axis_mapping
from .render_mode import infer_render_mode
from .chart_type import infer_chart_type
from .units import infer_units
from .vector_extract import extract_series_vector
from .raster_extract import extract_series_raster
from .table_extract import extract_table
from .serialization import serialize_data_inventory
from ..adapters.pdfplumber_adapter import PDFPlumberPage, pdfplumber_open


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_inventory(pdf_path: str, cfg: ExtractConfig) -> DataInventory:
    pdf_sha = sha256_file(pdf_path)

    objects = []

    with pdfplumber.open(pdf_path) as pdf:
        page_count = len(pdf.pages)

        for page_idx, page in enumerate(pdf.pages):
            page_adapter = _PdfPlumberPageAdapter(page, page_idx=page_idx)

            caps = detect_caption(page_adapter, cfg=cfg)

            for fig in caps:
                bbox = locate_chart_bbox(page_adapter, fig, cfg=cfg)
                if bbox is None:
                    continue

                fig.chart_bbox = bbox

                render_mode = infer_render_mode(page_adapter, bbox, cfg=cfg)
                fig.render_mode = render_mode

                x_ticks, y_ticks = detect_ticks(page_adapter, bbox, cfg=cfg)
                fig.x_ticks = x_ticks
                fig.y_ticks = y_ticks

                fig.y_mapping = fit_y_axis_mapping(y_ticks, cfg=cfg)

                fig.units, _ = infer_units(fig.caption, y_ticks, cfg=cfg)

                if render_mode == "vector":
                    fig = extract_series_vector(page_adapter, fig, cfg=cfg)
                elif render_mode == "raster":
                    fig = extract_series_raster(page_adapter, fig, cfg=cfg)

                objects.append(fig)

    meta = InventoryMeta(
        pdf_file=pdf_path,
        extraction_version=cfg.extraction_version,
        dpi=cfg.dpi,
        created_utc=utcnow_iso(),
        page_count=page_count,
        pdf_sha256=pdf_sha,
        cfg=cfg.as_dict(),
    )

    inv = DataInventory(meta=meta, objects=objects)

    return inv


def extract_csv_inventory(csv_path: str, cfg: Optional[ExtractConfig] = None) -> DataInventory:
    cfg = cfg or ExtractConfig()

    p = Path(csv_path)
    df = pd.read_csv(p)

    # Column inventory (econ friendly)
    cols = []
    for c in df.columns:
        s = df[c]
        col = {
            "name": str(c),
            "dtype": str(s.dtype),
            "n": int(s.shape[0]),
            "missing": int(s.isna().sum()),
        }
        if pd.api.types.is_numeric_dtype(s):
            col.update(
                {
                    "mean": float(s.mean(skipna=True)) if s.notna().any() else None,
                    "std": float(s.std(skipna=True)) if s.notna().any() else None,
                    "min": float(s.min(skipna=True)) if s.notna().any() else None,
                    "max": float(s.max(skipna=True)) if s.notna().any() else None,
                }
            )
        cols.append(col)

    # Heuristic keys
    lower = {c.lower(): c for c in df.columns}
    unit_key = None
    time_key = None

    for k in ["id", "unit", "firm", "person", "county", "state", "fips", "school", "worker", "household"]:
        if k in lower:
            unit_key = lower[k]
            break

    for k in ["year", "date", "month", "quarter", "time", "t"]:
        if k in lower:
            time_key = lower[k]
            break

    meta = InventoryMeta(
        pdf_file=str(csv_path),
        extraction_version=cfg.extraction_version,
        created_utc=utcnow_iso(),
        page_count=1,
        pdf_sha256=sha256_file(csv_path),
        cfg=cfg.as_dict(),
    )

    inv = DataInventory(meta=meta, objects=[])
    inv.extra["csv"] = {
        "rows": int(df.shape[0]),
        "cols": int(df.shape[1]),
        "suggested_unit_key": unit_key,
        "suggested_time_key": time_key,
        "columns": cols,
    }

    return inv


def write_inventory_json(inv: DataInventory, out_path: str) -> None:
    obj = serialize_data_inventory(inv)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
