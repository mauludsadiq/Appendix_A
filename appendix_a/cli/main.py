from __future__ import annotations

import argparse
import json
from pathlib import Path
from dataclasses import asdict, is_dataclass

from appendix_a.core.inventory import extract_pdf_inventory, extract_csv_inventory
from appendix_a.core.api import ExtractConfig


def _to_jsonable(obj):
    if is_dataclass(obj):
        return asdict(obj)
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_jsonable(x) for x in obj]
    return obj


def _write_json(obj, out_path: str) -> None:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_to_jsonable(obj), indent=2, sort_keys=True), encoding="utf-8")


def _maybe_render_crops(pdf_path: str, inv, render_dir: str, dpi: int) -> None:
    if not render_dir:
        return

    import pdfplumber

    outdir = Path(render_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    with pdfplumber.open(pdf_path) as pdf:
        for obj in getattr(inv, "objects", []):
            bbox = getattr(obj, "chart_bbox", None)
            if bbox is None:
                continue

            page_index = int(getattr(obj, "page_index", 0))
            if not (0 <= page_index < len(pdf.pages)):
                continue

            page = pdf.pages[page_index]
            h = float(page.height)

            top = h - bbox.y1
            bottom = h - bbox.y0

            try:
                cropped_page = page.crop((bbox.x0, top, bbox.x1, bottom))
                img = cropped_page.to_image(resolution=int(dpi))
                out = outdir / f"{obj.object_id}_p{page_index:03d}.png"
                img.save(str(out))
            except Exception:
                continue

        for tab in getattr(inv, "tables", []):
            bbox = getattr(tab, "table_bbox", None)
            if bbox is None:
                continue

            page_index = int(getattr(tab, "page_index", 0))
            if not (0 <= page_index < len(pdf.pages)):
                continue

            page = pdf.pages[page_index]
            h = float(page.height)

            top = h - bbox.y1
            bottom = h - bbox.y0

            try:
                cropped_page = page.crop((bbox.x0, top, bbox.x1, bottom))
                img = cropped_page.to_image(resolution=int(dpi))
                out = outdir / f"{tab.table_id}_p{page_index:03d}.png"
                img.save(str(out))
                tab.render_path = str(out)
            except Exception:
                continue


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="appendix_a", description="Deterministic PDF/CSV extractor")

    sub = p.add_subparsers(dest="cmd", required=True)

    p_pdf = sub.add_parser("extract-pdf", help="Extract PDF figure inventory")
    p_pdf.add_argument("--pdf", required=True, help="Path to PDF")
    p_pdf.add_argument("--out", required=True, help="Output json path")
    p_pdf.add_argument("--dpi", type=int, default=220)
    p_pdf.add_argument("--render-dir", default="", help="Directory to write figure/table renders")

    p_csv = sub.add_parser("extract-csv", help="Extract CSV dataset inventory")
    p_csv.add_argument("--csv", required=True, help="Path to CSV")
    p_csv.add_argument("--out", required=True, help="Output json path")

    return p


def main() -> int:
    args = build_parser().parse_args()

    if args.cmd == "extract-pdf":
        cfg = ExtractConfig(dpi=int(args.dpi))
        inv = extract_pdf_inventory(args.pdf, cfg=cfg)
        _maybe_render_crops(args.pdf, inv, args.render_dir, int(args.dpi))
        _write_json(inv, args.out)
        print(f"WROTE: {args.out}")
        return 0

    if args.cmd == "extract-csv":
        cfg = ExtractConfig()
        inv = extract_csv_inventory(args.csv, cfg=cfg)
        _write_json(inv, args.out)
        print(f"WROTE: {args.out}")
        return 0

    raise SystemExit("unknown command")
