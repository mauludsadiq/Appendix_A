from __future__ import annotations

import math
from typing import List, Tuple

from .api import ExtractConfig, Tick, Units


_PERCENT_WORDS = ["%", "percent", "percentage", "share", "proportion", "fraction"]
_LOG_WORDS = ["log", "logarithm", "ln", "log scale", "logarithmic"]
_GROWTH_WORDS = ["growth", "change", "increase", "decrease", "delta", "Δ"]


def infer_units(caption_text: str, y_ticks: List[Tick], cfg: ExtractConfig) -> Tuple[Units, str]:
    c = (caption_text or "").lower()

    # P1: y ticks include '%'
    for t in y_ticks:
        if (t.unit_hint or "") == "%":
            return Units(y_unit="percent", scale_hint="linear", y_unit_hint="percent"), "P1_tick_percent"

    # P2: caption mentions percent-like language
    if any(w in c for w in _PERCENT_WORDS):
        vals = [t.value for t in y_ticks if t.value is not None]
        if vals and min(vals) >= -10 and max(vals) <= 120:
            return Units(y_unit="percent", scale_hint="linear", y_unit_hint="caption_percent"), "P2_caption_percent"

    # L1: caption has log words
    if any(w in c for w in _LOG_WORDS):
        if "ln" in c or "natural" in c:
            return Units(y_unit="log", scale_hint="loge", y_unit_hint=None), "L1_caption_ln"
        return Units(y_unit="log", scale_hint="log10", y_unit_hint=None), "L1_caption_log"

    # L2: y ticks look like powers of 10
    vals = [t.value for t in y_ticks if t.value is not None and t.value > 0]
    if len(vals) >= 3:
        ok = True
        for v in vals:
            lv = math.log10(v)
            if abs(lv - round(lv)) > 0.05:
                ok = False
                break
        if ok:
            return Units(y_unit="log", scale_hint="log10", y_unit_hint=None), "L2_pow10_ticks"

    # G1: growth keywords -> percent-like scale
    if any(w in c for w in _GROWTH_WORDS):
        vals2 = [t.value for t in y_ticks if t.value is not None]
        if vals2 and min(vals2) >= -100 and max(vals2) <= 100:
            return Units(y_unit="percent", scale_hint="linear", y_unit_hint="pct_change_or_pp"), "G1_growth_keywords"

    return Units(y_unit="level", scale_hint="linear", y_unit_hint=None), "D1_default_level"
