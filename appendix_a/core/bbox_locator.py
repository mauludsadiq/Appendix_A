from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .api import BBox, ExtractConfig, FigureObject, PageAdapter


def _intersect(b1: BBox, b2: BBox) -> Optional[BBox]:
    x0 = max(b1.x0, b2.x0)
    y0 = max(b1.y0, b2.y0)
    x1 = min(b1.x1, b2.x1)
    y1 = min(b1.y1, b2.y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return BBox(x0, y0, x1, y1)


def _iou(b1: BBox, b2: BBox) -> float:
    inter = _intersect(b1, b2)
    if inter is None:
        return 0.0
    u = b1.area() + b2.area() - inter.area()
    return inter.area() / u if u > 0 else 0.0


def _center(b: BBox) -> Tuple[float, float]:
    return (0.5*(b.x0+b.x1), 0.5*(b.y0+b.y1))


def _dist_pt(b1: BBox, b2: BBox) -> float:
    (x1, y1) = _center(b1)
    (x2, y2) = _center(b2)
    dx = x1 - x2
    dy = y1 - y2
    return (dx*dx + dy*dy) ** 0.5


@dataclass
class ChartBBoxLocator:
    cfg: ExtractConfig

    def locate(self, page: PageAdapter, caption: FigureObject) -> Optional[BBox]:
        page_bbox = page.page_bbox()
        footer_top = page_bbox.y0 + self.cfg.footer_zone_share * page_bbox.height()

        # Collect primitive bboxes (we do not area-filter primitives; we filter clusters after merge)
        prims: List[BBox] = []
        for r in page.extract_vector_rects():
            prims.append(r.bbox)
        for c in page.extract_vector_curves():
            prims.append(c.bbox)
        for l in page.extract_vector_lines():
            # approximate bbox for line
            x0 = min(l.x0, l.x1)
            x1 = max(l.x0, l.x1)
            y0 = min(l.y0, l.y1)
            y1 = max(l.y0, l.y1)
            prims.append(BBox(x0, y0, x1, y1))
        for im in page.extract_embedded_images():
            prims.append(im.bbox)

        if not prims:
            return None

        # Hard filter: reject objects in footer
        prims = [b for b in prims if b.y1 > footer_top]
        if not prims:
            return None

        # Cluster bboxes by adjacency (IoU or distance)
        clusters = self._clusters(prims)
        if not clusters:
            return None

        # Merge clusters -> candidate regions
        candidates: List[BBox] = []
        for cl in clusters:
            x0 = min(b.x0 for b in cl)
            y0 = min(b.y0 for b in cl)
            x1 = max(b.x1 for b in cl)
            y1 = max(b.y1 for b in cl)
            merged = BBox(x0, y0, x1, y1)
            # require minimum area share at the cluster-level
            if merged.area() >= self.cfg.chart_min_area_share_of_page * page_bbox.area():
                candidates.append(merged)

        if not candidates:
            return None

        # Score candidates relative to caption location
        cap = caption.caption_bbox
        cap_y = cap.y0 if cap is not None else page_bbox.y1

        scored: List[Tuple[float, BBox]] = []
        for b in candidates:
            area_score = b.area() / page_bbox.area()

            # vertical distance to caption (both above/below allowed)
            dy = abs(b.y1 - cap_y)
            max_dist = 0.8 * page_bbox.height()
            dist_score = 1.0 - min(dy / max_dist, 1.0)

            # footer overlap penalty
            footer_overlap = 0.0
            if b.y0 < footer_top:
                inter = _intersect(b, BBox(page_bbox.x0, page_bbox.y0, page_bbox.x1, footer_top))
                if inter is not None:
                    footer_overlap = inter.area() / b.area()

            score = (+3.0 * area_score) + (+2.0 * dist_score) - (1.0 * footer_overlap)
            scored.append((score, b))

        scored.sort(key=lambda t: (-t[0], -t[1].area(), abs(t[1].y1 - cap_y), t[1].x0))
        return scored[0][1]

    def _clusters(self, bboxes: List[BBox]) -> List[List[BBox]]:
        n = len(bboxes)
        if n == 0:
            return []

        adj = [[False]*n for _ in range(n)]
        for i in range(n):
            for j in range(i+1, n):
                if _iou(bboxes[i], bboxes[j]) >= self.cfg.cluster_iou_threshold:
                    adj[i][j] = adj[j][i] = True
                else:
                    if _dist_pt(bboxes[i], bboxes[j]) <= self.cfg.cluster_dist_threshold_pt:
                        adj[i][j] = adj[j][i] = True

        visited = [False]*n
        clusters: List[List[BBox]] = []
        for i in range(n):
            if visited[i]:
                continue
            stack = [i]
            visited[i] = True
            comp: List[BBox] = []
            while stack:
                k = stack.pop()
                comp.append(bboxes[k])
                for j in range(n):
                    if adj[k][j] and not visited[j]:
                        visited[j] = True
                        stack.append(j)
            clusters.append(comp)

        return clusters


def locate_chart_bbox(page: PageAdapter, caption: FigureObject, cfg: ExtractConfig) -> Optional[BBox]:
    """Functional wrapper for ChartBBoxLocator."""
    return ChartBBoxLocator(cfg).locate(page, caption)
