from __future__ import annotations

from appendix_a.core.api import ExtractConfig, FigureObject, PageAdapter
from appendix_a.core.raster_geom import _crop_chart_rgb, extract_raster_bar, extract_raster_line, infer_raster_chart_type


def extract_series_raster(page: PageAdapter, fig: FigureObject, cfg: ExtractConfig) -> FigureObject:
    if fig.chart_bbox is None:
        fig.checks.status = "unusable"
        fig.checks.warnings.append("raster_missing_chart_bbox")
        return fig

    rgb = _crop_chart_rgb(page, fig.chart_bbox, cfg.dpi)

    if fig.chart_type == "unknown":
        fig.chart_type = infer_raster_chart_type(fig, rgb)

    if fig.chart_type == "bar":
        fig.series = extract_raster_bar(fig, rgb, cfg)
    else:
        fig.series = extract_raster_line(fig, rgb, cfg)

    if not fig.series:
        fig.checks.status = "unusable"
        fig.checks.warnings.append("raster_no_series_extracted")
        return fig

    fig.checks.status = "ok"
    return fig
