"""Optical properties shared by retained glass controls."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class GlassOptics:
    depth: float = 0.55
    bend: float = 1.7
    dispersion: float = 1.4
    zoom: float = 1.29
    blur_px: float = 0.0
    saturation: float = 1.0
    rim_shine: float = 0.8

    def __post_init__(self):
        for name, low, high in (("depth", 0, 1), ("bend", 0, 4), ("dispersion", 0, 4),
                                ("zoom", 0.25, 8), ("blur_px", 0, 32),
                                ("saturation", 0, 4), ("rim_shine", 0, 1)):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or not isfinite(value) or not low <= value <= high:
                raise ValueError(f"glass.{name} must be between {low} and {high}")


DEFAULT_GLASS = GlassOptics()
active_optics = ContextVar("bui_glass_optics", default=DEFAULT_GLASS)
active_lift = ContextVar("bui_glass_lift", default=0.0)


@contextmanager
def optical_scope(variable, value):
    token = variable.set(value)
    try:
        yield
    finally:
        variable.reset(token)
