from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np

from appendix_a.core.api import DataInventory
from appendix_a.adapters.pdfplumber_adapter import pdfplumber_open, PDFPlumberPage


def export_renders(pdf_path: str, inv: DataInventory, render_dir: str, dpi: int = 220) -> None:
    out = Path(render_dir)
    out.mkdir(parents=True, exist_ok=True)

    with pdfplumber_open(pdf_path) as doc:
        for obj in inv.objects:
            if obj.chart_bbox is None:
                continue
            p = PDFPlumberPage(doc.pages[obj.page_index], obj.page_index)
            img = p.render_image(dpi)
            scale = float(dpi) / 72.0
            x0 = int(round(obj.chart_bbox.x0 * scale))
            x1 = int(round(obj.chart_bbox.x1 * scale))
            y0 = int(round((p.page_bbox().y1 - obj.chart_bbox.y1) * scale))
            y1 = int(round((p.page_bbox().y1 - obj.chart_bbox.y0) * scale))
            x0, x1 = sorted([max(0, x0), max(0, x1)])
            y0, y1 = sorted([max(0, y0), max(0, y1)])
            arr = np.asarray(img)
            crop = arr[y0:y1, x0:x1, :]
            if crop.size == 0:
                continue
            from PIL import Image
            im = Image.fromarray(crop)
            name = f"{obj.object_id}_p{obj.page_index+1}.png"
            path = out / name
            im.save(path)
            obj.rendered_image_path = str(path)
