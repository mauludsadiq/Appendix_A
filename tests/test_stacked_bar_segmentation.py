import numpy as np
from appendix_a.core.api import BBox, VectorRect, AxisMapping, FigureObject, Tick
from appendix_a.core.stacked_bar import extract_stacked_bar_series

def test_stacked_bar_segmentation_produces_multiple_series():
    fig = FigureObject(
        object_id="obj_0000",
        kind="figure",
        label="Figure 1",
        caption="Stacked bar example",
        page_index=0,
        caption_bbox=BBox(0,0,10,10),
    )
    fig.chart_type = "stacked_bar"
    fig.y_mapping = AxisMapping(a=1.0, b=0.0, r2=1.0)
    fig.x_ticks = [
        Tick(raw="A", value=None, unit_hint=None, anchor_x=10.0, anchor_y=0.0),
        Tick(raw="B", value=None, unit_hint=None, anchor_x=30.0, anchor_y=0.0),
    ]

    r = []
    r.append(VectorRect(bbox=BBox(8, 0, 12, 10)))
    r.append(VectorRect(bbox=BBox(8, 10, 12, 20)))
    r.append(VectorRect(bbox=BBox(28, 0, 32, 5)))
    r.append(VectorRect(bbox=BBox(28, 5, 32, 15)))

    out = extract_stacked_bar_series(r, fig)
    assert len(out) == 2
    assert out[0].name == "stack_1"
    assert out[1].name == "stack_2"
    assert len(out[0].values) >= 1
