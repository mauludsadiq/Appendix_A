from __future__ import annotations

import argparse
import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from appendix_a.core.api import ExtractConfig
from appendix_a.core.inventory import extract_pdf_inventory
from appendix_a.core.compiler import compile_paper_pack


def _write_json_path(p: str, obj: Any) -> None:
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    if is_dataclass(obj):
        obj = asdict(obj)
    Path(p).write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")


def _read_json_path(p: str) -> Dict[str, Any]:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _ensure_cfg(cfg_path: Optional[str]) -> ExtractConfig:
    if not cfg_path:
        return ExtractConfig()
    d = _read_json_path(cfg_path)
    return ExtractConfig(**d)


def _inv_to_dict(inv: Any) -> Dict[str, Any]:
    if is_dataclass(inv):
        return asdict(inv)
    if isinstance(inv, dict):
        return inv
    raise TypeError(f"inventory must be dict or dataclass, got {type(inv)}")


def _render_crops_from_inventory(pdf_path: str, inv: Dict[str, Any], render_dir: str, dpi: int) -> None:
    """
    Deterministic crop renderer.

    - inv["objects"][i]["chart_bbox"] is expected to be either:
        * dict: {"x0":..,"x1":..,"y0":..,"y1":..}  (or top/bottom)
        * tuple/list: (x0, top, x1, bottom)

    Writes crops to:
        render_dir/{object_id}_p{page_index:03d}.png
    """
    import pdfplumber

    out_dir = Path(render_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    objects = inv.get("objects", []) or []

    written = 0
    skipped = 0
    failed = 0

    with pdfplumber.open(pdf_path) as pdf:
        for i, o in enumerate(objects):
            bbox = o.get("chart_bbox")
            if not bbox:
                skipped += 1
                continue

            page_index = int(o.get("page_index", 0))
            object_id = o.get("object_id", "obj")

            try:
                if isinstance(bbox, dict):
                    x0 = float(bbox["x0"])
                    x1 = float(bbox["x1"])
                    top = float(bbox.get("top", bbox.get("y0")))
                    bottom = float(bbox.get("bottom", bbox.get("y1")))
                    bbox_t = (x0, top, x1, bottom)
                else:
                    x0, top, x1, bottom = bbox
                    bbox_t = (float(x0), float(top), float(x1), float(bottom))

                page = pdf.pages[page_index]

                crop = page.crop(bbox_t, strict=False)
                img = crop.to_image(resolution=int(dpi))

                out_path = out_dir / f"{i:04d}_{object_id}_p{page_index:03d}.png"
                img.save(str(out_path))
                written += 1

            except Exception as e:
                failed += 1
                print(f"[RENDER_FAIL] {object_id} p{page_index} err={type(e).__name__}: {e}")

    print(f"[RENDER_DONE] written={written} skipped={skipped} failed={failed} out={out_dir}")


def _cmd_full_stack(args: argparse.Namespace) -> int:
    cfg = _ensure_cfg(args.cfg)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    artifacts_dir = out_dir / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    inv_path = artifacts_dir / "data_inventory.json"
    renders_dir = artifacts_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)

    inv = extract_pdf_inventory(args.pdf, cfg=cfg)
    inv_dict = _inv_to_dict(inv)

    _write_json_path(str(inv_path), inv_dict)
    _render_crops_from_inventory(args.pdf, inv_dict, str(renders_dir), int(args.dpi))

    outputs = compile_paper_pack(
        inventory_json=str(inv_path),
        renders_dir=str(renders_dir),
        seed_json=args.seed,
        out_dir=str(out_dir),
    )

    print(f"WROTE: {inv_path}")
    print(f"WROTE: {renders_dir}")
    print(f"WROTE: {outputs.results_json}")
    print(f"WROTE: {outputs.figure_index_csv}")
    print(f"WROTE: {outputs.coverage_summary_csv}")
    return 0


def _cmd_extract_pdf(args: argparse.Namespace) -> int:
    """
    Extract PDF -> artifacts/data_inventory.json (+ optional renders/)
    This is the extraction-only command. Full-stack is the full pipeline.
    """
    cfg = ExtractConfig()
    if getattr(args, "cfg", None):
        cfg_dict = _read_json_path(args.cfg)
        cfg = ExtractConfig(**cfg_dict)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    inv_path = out_dir / "artifacts" / "data_inventory.json"
    renders_dir = out_dir / "artifacts" / "renders"

    inv = extract_pdf_inventory(args.pdf, cfg=cfg)
    if is_dataclass(inv):
        inv = asdict(inv)

    _write_json_path(str(inv_path), inv)

    # optional crop render
    if getattr(args, "render", False):
        _render_crops_from_inventory(args.pdf, inv, str(renders_dir), int(args.dpi))

    print(f"WROTE: {inv_path}")
    if getattr(args, "render", False):
        print(f"WROTE: {renders_dir}")
    return 0


def _cmd_compile_paper(args: argparse.Namespace) -> int:
    """
    Compile inventory + renders into a paper-ready appendix directory.
    """
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs = compile_paper_pack(
        inventory_json=args.inventory,
        renders_dir=args.renders_dir,
        seed_json=args.seed,
        out_dir=str(out_dir),
    )

    print(f"WROTE: {outputs.results_json}")
    print(f"WROTE: {outputs.figure_index_csv}")
    print(f"WROTE: {outputs.coverage_summary_csv}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="appendix_a")
    sub = p.add_subparsers(dest="cmd")

    sp = sub.add_parser("extract-pdf", help="PDF -> data_inventory.json (+ optional renders)")
    sp.add_argument("--pdf", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--dpi", type=int, default=200)
    sp.add_argument("--render-dir", default=None)
    sp.add_argument("--cfg", default=None)
    sp.set_defaults(fn=_cmd_extract_pdf)

    sp = sub.add_parser("compile-paper", help="inventory + renders + seed -> paper pack")
    sp.add_argument("--inventory", required=True)
    sp.add_argument("--renders-dir", required=True)
    sp.add_argument("--seed", required=True)
    sp.add_argument("--out-dir", required=True)
    sp.set_defaults(fn=_cmd_compile_paper)

    sp = sub.add_parser("full-stack", help="PDF -> inventory -> renders -> paper pack")
    sp.add_argument("--pdf", required=True)
    sp.add_argument("--seed", required=True)
    sp.add_argument("--dpi", type=int, default=200)
    sp.add_argument("--out-dir", required=True)
    sp.add_argument("--cfg", default=None)
    sp.set_defaults(fn=_cmd_full_stack)

    args = p.parse_args()
    if not hasattr(args, "fn"):
        p.print_help()
        return 2
    return int(args.fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
