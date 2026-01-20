from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class CompileOutputs:
    out_dir: str
    results_json: str
    appendix_dir: str
    figure_index_csv: str
    coverage_summary_csv: str
    data_inventory_json: str
    renders_dir: Optional[str]


def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _read_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _write_json(p: Path, obj: Any) -> None:
    _ensure_dir(p.parent)
    p.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")


def _csv_escape(s: str) -> str:
    s = "" if s is None else str(s)
    if any(ch in s for ch in [",", '"', "\n", "\r"]):
        s = s.replace('"', '""')
        return f'"{s}"'
    return s


def _write_csv(p: Path, header: List[str], rows: List[List[Any]]) -> None:
    _ensure_dir(p.parent)
    lines: List[str] = []
    lines.append(",".join(_csv_escape(h) for h in header))
    for r in rows:
        lines.append(",".join(_csv_escape(x) for x in r))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _infer_caption_bucket(caption: str) -> str:
    c = (caption or "").lower()
    keys = [
        ("public opinion", ["public opinion", "survey", "trust", "optimism", "attitudes"]),
        ("economy", ["economy", "jobs", "labor", "workforce", "productivity", "wages"]),
        ("rd", ["r&d", "research", "publications", "patents", "compute", "models"]),
        ("policy", ["policy", "regulation", "law", "governance", "legislation"]),
        ("education", ["education", "school", "students", "teachers", "curriculum"]),
        ("industry", ["industry", "companies", "business", "enterprise", "organizations"]),
        ("safety", ["safety", "risk", "bias", "privacy", "alignment", "security"]),
    ]
    for bucket, toks in keys:
        for t in toks:
            if t in c:
                return bucket
    return "other"


def _list_render_files(renders_dir: Path, object_id: str) -> List[str]:
    if not renders_dir.exists():
        return []
    prefix = f"{object_id}_p"
    files = sorted([f.name for f in renders_dir.iterdir() if f.is_file() and f.name.startswith(prefix)])
    return files


def compile_paper_pack(
    inventory_json: str,
    renders_dir: Optional[str],
    seed_json: Optional[str],
    out_dir: str,
) -> CompileOutputs:
    inv_path = Path(inventory_json).resolve()
    out_path = Path(out_dir).resolve()
    appendix_path = out_path / "appendix"
    artifacts_path = out_path / "artifacts"

    _ensure_dir(out_path)
    _ensure_dir(appendix_path)
    _ensure_dir(artifacts_path)

    inv = _read_json(inv_path)
    objs = inv.get("objects", []) or []

    seed_obj: Optional[Dict[str, Any]] = None
    if seed_json:
        seed_path = Path(seed_json).resolve()
        if seed_path.exists():
            seed_obj = _read_json(seed_path)

    out_inventory_path = artifacts_path / "data_inventory.json"
    _write_json(out_inventory_path, inv)

    out_renders_path: Optional[Path] = None
    if renders_dir:
        src_renders = Path(renders_dir).resolve()
        if src_renders.exists():
            out_renders_path = (artifacts_path / "renders").resolve()
            if src_renders != out_renders_path:
                if out_renders_path.exists():
                    shutil.rmtree(out_renders_path)
                shutil.copytree(src_renders, out_renders_path, dirs_exist_ok=True)
    fig_index_rows: List[List[Any]] = []
    status_counts: Dict[str, int] = {}
    bucket_counts: Dict[str, int] = {}
    type_counts: Dict[str, int] = {}
    mode_counts: Dict[str, int] = {}
    series_counts = {"with_series": 0, "no_series": 0}
    bbox_counts = {"with_bbox": 0, "no_bbox": 0}

    renders_root = out_renders_path if out_renders_path else (Path(renders_dir).resolve() if renders_dir else Path("__no_renders__"))

    for o in objs:
        object_id = o.get("object_id", "")
        kind = o.get("kind", "")
        label = o.get("label", "")
        page_index = o.get("page_index", "")
        caption = o.get("caption", "")
        chart_type = o.get("chart_type", o.get("chartType", "unknown")) or "unknown"
        render_mode = o.get("render_mode", o.get("renderMode", "none")) or "none"

        checks = o.get("checks", {}) or {}
        status = checks.get("status", "unusable") or "unusable"

        chart_bbox = o.get("chart_bbox", None)
        has_bbox = chart_bbox is not None
        bbox_counts["with_bbox" if has_bbox else "no_bbox"] += 1

        series = o.get("series", []) or []
        has_series = len(series) > 0
        series_counts["with_series" if has_series else "no_series"] += 1

        rfiles = _list_render_files(renders_root, object_id)
        render_count = len(rfiles)

        bucket = _infer_caption_bucket(caption)

        status_counts[status] = status_counts.get(status, 0) + 1
        bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
        type_counts[str(chart_type)] = type_counts.get(str(chart_type), 0) + 1
        mode_counts[str(render_mode)] = mode_counts.get(str(render_mode), 0) + 1

        fig_index_rows.append([
            object_id,
            kind,
            label,
            page_index,
            bucket,
            chart_type,
            render_mode,
            status,
            "1" if has_bbox else "0",
            "1" if has_series else "0",
            str(render_count),
            caption,
        ])

    fig_index_csv = appendix_path / "figure_index.csv"
    _write_csv(
        fig_index_csv,
        header=[
            "object_id",
            "kind",
            "label",
            "page_index",
            "caption_bucket",
            "chart_type",
            "render_mode",
            "status",
            "has_bbox",
            "has_series",
            "render_count",
            "caption",
        ],
        rows=fig_index_rows,
    )

    def _sorted_kv(d: Dict[str, int]) -> List[List[Any]]:
        return [[k, d[k]] for k in sorted(d.keys())]

    coverage_rows: List[List[Any]] = []
    coverage_rows.append(["metric", "value"])
    coverage_rows.append(["object_count", len(objs)])
    coverage_rows.append(["with_bbox", bbox_counts["with_bbox"]])
    coverage_rows.append(["no_bbox", bbox_counts["no_bbox"]])
    coverage_rows.append(["with_series", series_counts["with_series"]])
    coverage_rows.append(["no_series", series_counts["no_series"]])

    coverage_summary_csv = appendix_path / "coverage_summary.csv"
    _ensure_dir(coverage_summary_csv.parent)

    lines: List[str] = []
    lines.append("section,key,value")
    for k, v in coverage_rows[1:]:
        lines.append(f"overall,{_csv_escape(k)},{_csv_escape(v)}")

    for k, v in _sorted_kv(status_counts):
        lines.append(f"status,{_csv_escape(k)},{_csv_escape(v)}")
    for k, v in _sorted_kv(bucket_counts):
        lines.append(f"caption_bucket,{_csv_escape(k)},{_csv_escape(v)}")
    for k, v in _sorted_kv(type_counts):
        lines.append(f"chart_type,{_csv_escape(k)},{_csv_escape(v)}")
    for k, v in _sorted_kv(mode_counts):
        lines.append(f"render_mode,{_csv_escape(k)},{_csv_escape(v)}")

    coverage_summary_csv.write_text("\n".join(lines) + "\n", encoding="utf-8")

    results = {
        "seed": seed_obj,
        "meta": {
            "source_inventory": str(inv_path),
            "source_renders": str(Path(renders_dir).resolve()) if renders_dir else None,
            "out_dir": str(out_path),
        },
        "artifacts": {
            "data_inventory_json": str(out_inventory_path),
            "renders_dir": str(out_renders_path) if out_renders_path else None,
            "figure_index_csv": str(fig_index_csv),
            "coverage_summary_csv": str(coverage_summary_csv),
        },
        "summary": {
            "object_count": len(objs),
            "with_bbox": bbox_counts["with_bbox"],
            "with_series": series_counts["with_series"],
            "status_counts": status_counts,
            "bucket_counts": bucket_counts,
            "chart_type_counts": type_counts,
            "render_mode_counts": mode_counts,
        },
    }

    results_json = out_path / "results.json"
    _write_json(results_json, results)

    return CompileOutputs(
        out_dir=str(out_path),
        results_json=str(results_json),
        appendix_dir=str(appendix_path),
        figure_index_csv=str(fig_index_csv),
        coverage_summary_csv=str(coverage_summary_csv),
        data_inventory_json=str(out_inventory_path),
        renders_dir=str(out_renders_path) if out_renders_path else None,
    )
