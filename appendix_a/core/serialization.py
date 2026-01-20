from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any, Dict


def _round_floats(x: Any, ndigits: int = 6) -> Any:
    if isinstance(x, float):
        return round(x, ndigits)
    if isinstance(x, dict):
        return {k: _round_floats(v, ndigits) for k, v in x.items()}
    if isinstance(x, list):
        return [_round_floats(v, ndigits) for v in x]
    return x


def serialize_data_inventory(inv: Any) -> Dict[str, Any]:
    """Convert a DataInventory dataclass tree to JSON-safe dict.

    Determinism:
    - floats rounded
    - key ordering is handled by json.dumps(sort_keys=True)
    """
    if is_dataclass(inv):
        d = asdict(inv)
    elif isinstance(inv, dict):
        d = inv
    else:
        raise TypeError(f"cannot serialize type: {type(inv)}")
    return _round_floats(d, ndigits=6)
