from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Protocol, Tuple, Literal

RenderMode = Literal["vector", "raster", "none"]
ChartType = Literal["bar", "stacked_bar", "line_vector", "scatter", "unknown"]


@dataclass(frozen=True)
class BBox:
    x0: float
    y0: float
    x1: float
    y1: float

    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    def area(self) -> float:
        return self.width() * self.height()

    def expand(self, dx: float, dy: float) -> "BBox":
        return BBox(self.x0 - dx, self.y0 - dy, self.x1 + dx, self.y1 + dy)


@dataclass(frozen=True)
class TextBlock:
    text: str
    bbox: BBox
    font_size: Optional[float] = None


@dataclass(frozen=True)
class VectorRect:
    bbox: BBox


@dataclass(frozen=True)
class VectorLine:
    x0: float
    y0: float
    x1: float
    y1: float

    def length(self) -> float:
        dx = self.x1 - self.x0
        dy = self.y1 - self.y0
        return (dx * dx + dy * dy) ** 0.5

    def bbox(self) -> BBox:
        return BBox(min(self.x0, self.x1), min(self.y0, self.y1), max(self.x0, self.x1), max(self.y0, self.y1))


@dataclass(frozen=True)
class VectorCurve:
    bbox: BBox
    points: Optional[List[Tuple[float, float]]] = None


@dataclass(frozen=True)
class EmbeddedImage:
    bbox: BBox
    image_id: str


@dataclass(frozen=True)
class Tick:
    raw: str
    value: Optional[float]
    unit_hint: Optional[str]
    anchor_x: float
    anchor_y: float


@dataclass(frozen=True)
class AxisMapping:
    a: float
    b: float
    r2: float

    def map_y(self, y: float) -> float:
        return self.a * y + self.b


@dataclass(frozen=True)
class Units:
    y_unit: str  # "percent" | "level" | "log"
    scale_hint: str  # "linear" | "log10" | "loge" | "log"
    y_unit_hint: Optional[str] = None


@dataclass(frozen=True)
class SeriesPoint:
    x: Any
    y: float


@dataclass
class ExtractedSeries:
    series_id: str
    name: str
    method: str
    confidence: float
    values: List[SeriesPoint] = field(default_factory=list)


@dataclass
class FigureChecks:
    status: str = "ok"  # ok | unusable
    warnings: List[str] = field(default_factory=list)
    axis_mapping_r2: Optional[float] = None
    x_tick_count: int = 0
    y_tick_count: int = 0


@dataclass

@dataclass
class TableCell:
    row: int
    col: int
    text: str
    bbox: Optional[BBox] = None

@dataclass
class TableObject:
    table_id: str
    label: str
    caption: str
    page_index: int
    caption_bbox: Optional[BBox] = None
    table_bbox: Optional[BBox] = None
    n_rows: int = 0
    n_cols: int = 0
    cells: List[TableCell] = field(default_factory=list)
    render_path: Optional[str] = None
class FigureObject:
    object_id: str
    kind: str  # figure|table
    label: str
    caption: str
    page_index: int
    caption_bbox: Optional[BBox]

    chart_bbox: Optional[BBox] = None
    render_mode: RenderMode = "none"
    chart_type: ChartType = "unknown"
    chart_type_rule: Optional[str] = None

    rendered_image_path: Optional[str] = None

    x_ticks: List[Tick] = field(default_factory=list)
    y_ticks: List[Tick] = field(default_factory=list)
    y_mapping: Optional[AxisMapping] = None

    units: Optional[Units] = None
    units_rule: Optional[str] = None

    series: List[ExtractedSeries] = field(default_factory=list)

    table_data: Optional[Dict[str, Any]] = None

    checks: FigureChecks = field(default_factory=FigureChecks)


@dataclass
@dataclass
class InventoryMeta:
    pdf_file: str
    extraction_version: str
    dpi: int = 0
    created_utc: str = ""
    page_count: int = 0
    pdf_sha256: str = ""
    cfg: dict = None
@dataclass
class DataInventory:
    meta: InventoryMeta
    objects: List[FigureObject] = field(default_factory=list)
    tables: List[TableObject] = field(default_factory=list)
    dataset: Optional[Dict[str, Any]] = None  # for csv summaries


@dataclass
class ExtractConfig:
    extraction_version: str = "appendix-a-pdf-0.2.0"
    # PDF layout rules
    footer_zone_share: float = 0.08
    caption_min_chars: int = 10
    caption_left_align_tol_pt: float = 18.0
    caption_line_gap_tol_pt: float = 14.0

    def as_dict(self) -> dict:
        return {
            "dpi": int(self.dpi),
            "caption_min_chars": int(self.caption_min_chars),
            "caption_left_align_tol_pt": float(self.caption_left_align_tol_pt),
            "caption_line_gap_tol_pt": float(self.caption_line_gap_tol_pt),
            "footer_zone_share": float(self.footer_zone_share),
            "chart_min_area_share_of_page": float(self.chart_min_area_share_of_page),
            "cluster_iou_threshold": float(self.cluster_iou_threshold),
            "cluster_dist_threshold_pt": float(self.cluster_dist_threshold_pt),
            "rect_min_area_pt2": float(self.rect_min_area_pt2),
            "curve_min_length_pt": float(self.curve_min_length_pt),
            "line_min_length_pt": float(self.line_min_length_pt),
            "axis_r2_accept": float(self.axis_r2_accept),
            "extraction_version": str(self.extraction_version),
        }


    # chart bbox clustering
    cluster_iou_threshold: float = 0.10
    cluster_dist_threshold_pt: float = 48.0
    chart_min_area_share_of_page: float = 0.03

    # tick zones
    x_tick_zone_bottom_share: float = 0.20
    y_tick_zone_left_share: float = 0.25

    # axis mapping acceptance
    axis_r2_accept: float = 0.985

    # vector primitive filters
    rect_min_area_pt2: float = 20.0
    curve_min_length_pt: float = 60.0
    line_min_length_pt: float = 40.0

    # rendering for raster fallback
    dpi: int = 220


class PageAdapter(Protocol):
    """Backend interface (pdfplumber adapter provided)."""

    def page_index(self) -> int: ...
    def page_bbox(self) -> BBox: ...

    def extract_text_blocks(self) -> List[TextBlock]: ...
    def extract_vector_rects(self) -> List[VectorRect]: ...
    def extract_vector_lines(self) -> List[VectorLine]: ...
    def extract_vector_curves(self) -> List[VectorCurve]: ...
    def extract_embedded_images(self) -> List[EmbeddedImage]: ...

    def render_image(self, dpi: int) -> Any: ...

    def extract_tables_in_bbox(self, bbox: BBox) -> List[List[str]]: ...


def utcnow_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
