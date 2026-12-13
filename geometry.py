"""Coupe dans (Y, Z) perpendiculaire à l'axe du pli X."""

from dataclasses import dataclass
from math import cos, pi, radians, sin, tan

from model import Sheet, Tooling


Point = tuple[float, float]
Polygon = tuple[Point, ...]


@dataclass(frozen=True)
class Frame:
    inner: Polygon
    outer: Polygon
    punch_z: float

    @property
    def strips(self):
        return tuple(
            (self.outer[i], self.outer[i + 1], self.inner[i + 1], self.inner[i])
            for i in range(len(self.outer) - 1)
        )


def outer_bend_bottom(outside_radius: float, half_angle: float, shoulder: float) -> float:
    """Hauteur du point bas quand les flancs extérieurs reposent sur le V."""
    return (
        -outside_radius * 2 * sin(half_angle / 2) ** 2
        - (shoulder - outside_radius * sin(half_angle)) * tan(half_angle)
    )


def bend(sheet: Sheet, tooling: Tooling, angle: float) -> Frame:
    """Conserve la longueur médiane du pli et place les flancs sur les lèvres du V."""
    if not 0 <= angle <= 90:
        raise ValueError("Le prototype accepte un angle de pli de 0 à 90°.")

    half_angle = radians(angle / 2)
    half_thickness = sheet.thickness / 2
    arc_length = (sheet.inner_radius + half_thickness) * pi / 2
    radius = arc_length / radians(angle) if angle else 0
    shoulder = tooling.opening / 2
    outside_radius = radius + half_thickness
    # 2 sin²(a/2) évite la perte de précision lorsque a tend vers zéro.
    bottom_z = outer_bend_bottom(outside_radius, half_angle, shoulder)

    def surface(offset: float) -> Polygon:
        if not angle:
            y = arc_length / 2 + sheet.flange
            z = half_thickness + offset
            return ((-y, z), (y, z))
        arc_radius = radius - offset
        start_z = bottom_z + half_thickness + offset
        points = []
        for i in range(-24, 25):
            theta = half_angle * i / 24
            points.append((arc_radius * sin(theta), start_z + 2 * arc_radius * sin(theta / 2) ** 2))
        y, z = points[-1]
        end_y = y + sheet.flange * cos(half_angle)
        end_z = z + sheet.flange * sin(half_angle)
        return ((-end_y, end_z), *points, (end_y, end_z))

    return Frame(surface(half_thickness), surface(-half_thickness), bottom_z + sheet.thickness)


def punch_profile(tooling: Tooling) -> Polygon:
    nose = tooling.nose_radius
    half_angle = radians(55)
    arc = tuple(
        (nose * sin(theta), nose * (1 - cos(theta)))
        for theta in (half_angle * i / 12 for i in range(-12, 13))
    )
    nose_y, nose_z = arc[-1]
    flank_height = nose_z + (10 - nose_y) * tan(half_angle)
    return ((-10, 29), (-10, flank_height), *arc, (10, flank_height), (10, 29))


def die_profile(tooling: Tooling) -> Polygon:
    w, v = tooling.tool_half_width, tooling.opening / 2
    return ((-w, -21), (w, -21), (w, 0), (v, 0), (0, -v), (-v, 0), (-w, 0))


def die_halves(tooling: Tooling) -> tuple[Polygon, Polygon]:
    w, v = tooling.tool_half_width, tooling.opening / 2
    left = ((-w, -21), (0, -21), (0, -v), (-v, 0), (-w, 0))
    return left, tuple((-y, z) for y, z in reversed(left))
