"""Contrôle discret des volumes réellement représentés dans la scène."""

from dataclasses import dataclass
from math import hypot

from geometry import Frame, Polygon, die_halves, punch_profile
from model import Sheet, Setup, Tooling


TOLERANCE = 0.02
SEGMENT_MARGIN = 1.0


@dataclass(frozen=True)
class Finding:
    kind: str
    message: str
    actors: tuple[str, ...] = ()


def span_gap(left, right) -> float:
    return max(left[0] - right[1], right[0] - left[1])


def profile_gap(left: Polygon, right: Polygon) -> float:
    """Plus grand écart signé sur les axes séparateurs des polygones convexes."""
    gap = float("-inf")
    for polygon in (left, right):
        for (y1, z1), (y2, z2) in zip(polygon, (*polygon[1:], polygon[0])):
            ny, nz = z2 - z1, y1 - y2
            length = hypot(ny, nz)
            if not length:
                continue
            first = [y * ny + z * nz for y, z in left]
            second = [y * ny + z * nz for y, z in right]
            gap = max(gap, span_gap((min(first), max(first)), (min(second), max(second))) / length)
    return gap


def segment_finding(setup: Setup) -> Finding | None:
    margin = None
    for family, label in (("punch", "poinçons"), ("die", "matrices")):
        keys = (family + "_a", family + "_b")
        first, second = (getattr(setup, name) for name in keys)
        gap = span_gap(first.span, second.span)
        if gap < -TOLERANCE:
            return Finding("collision", f"Chevauchement des {label} de {-gap:.1f} mm.", keys)
        if gap < SEGMENT_MARGIN and margin is None:
            margin = Finding("margin", f"Écart entre {label} inférieur à 1 mm.", keys)
    return margin


def inspect(sheet: Sheet, tooling: Tooling, setup: Setup, frame: Frame) -> Finding:
    margin = segment_finding(setup)
    if margin and margin.kind == "collision":
        return margin
    profiles = {
        "punch": (tuple((y, z + frame.punch_z) for y, z in punch_profile(tooling)),),
        "die": die_halves(tooling),
    }
    strips = frame.strips
    sheet_span = (-sheet.width / 2, sheet.width / 2)
    active = set()
    for key, label in (
        ("punch_a", "poinçon A"), ("punch_b", "poinçon B"),
        ("die_a", "matrice A"), ("die_b", "matrice B"),
    ):
        family, _ = key.split("_")
        if span_gap(sheet_span, getattr(setup, key).span) >= -TOLERANCE:
            continue
        active.add(family)
        if any(profile_gap(strip, profile) < -TOLERANCE for profile in profiles[family] for strip in strips):
            return Finding("collision", f"Interférence entre la tôle et le {label}." if family == "punch"
                           else f"Interférence entre la tôle et la {label}.", ("sheet", key))

    if margin:
        return margin
    if len(active) != 2:
        return Finding("unverified", "Tôle hors de portée d’un type d’outil.")
    return Finding("clear", "Aucune interférence détectée à cet angle.")
