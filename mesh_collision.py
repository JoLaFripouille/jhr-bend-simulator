"""Vérifie si les triangles importés entrent dans le volume des outils."""

import numpy as np

from collision import Finding, TOLERANCE, segment_finding, span_gap
from geometry import die_halves, punch_profile


def penetrates(mesh, span, profile):
    yz = np.array(profile)
    ys, zs = yz.T
    bounds = np.array(((span[0], ys.min(), zs.min()), (span[1], ys.max(), zs.max())))
    box_min, box_max = mesh.min(axis=1), mesh.max(axis=1)
    mask = ((box_max >= bounds[0] + TOLERANCE) & (box_min <= bounds[1] - TOLERANCE)).all(axis=1)
    candidates = mesh[mask]
    if not len(candidates):
        return False

    edges = np.roll(yz, -1, axis=0) - yz
    normals = np.column_stack((np.zeros(len(yz)), -edges[:, 1], edges[:, 0]))
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    offsets = (normals[:, 1:] * yz).sum(axis=1)
    normals = np.vstack((normals, (1, 0, 0), (-1, 0, 0)))
    offsets = np.r_[offsets, span[0], -span[1]] + TOLERANCE
    distances = candidates @ normals.T - offsets
    if (distances >= 0).all(axis=2).any():
        return True
    candidates = candidates[(distances >= 0).any(axis=1).all(axis=1)]
    for triangle in candidates:
        polygon = list(triangle)
        for normal, offset in zip(normals, offsets, strict=True):
            clipped = []
            previous = polygon[-1]
            old_distance = previous @ normal - offset
            for point in polygon:
                distance = point @ normal - offset
                if (old_distance < 0) != (distance < 0):
                    fraction = old_distance / (old_distance - distance)
                    clipped.append(previous + fraction * (point - previous))
                if distance >= 0:
                    clipped.append(point)
                previous, old_distance = point, distance
            if not clipped:
                break
            polygon = clipped
        else:
            return True
    return False


def inspect_mesh(vertices, triangles, punch_z, tooling, setup):
    mount = segment_finding(setup)
    if mount and mount.kind == "collision":
        return mount
    sheet_span = (vertices[:, 0].min(), vertices[:, 0].max())
    mesh = vertices[triangles]
    profiles = {
        "punch": (tuple((y, z + punch_z) for y, z in punch_profile(tooling)),),
        "die": die_halves(tooling),
    }
    active = set()
    for family, label in (("punch", "le poinçon"), ("die", "la matrice")):
        for suffix in ("a", "b"):
            key = family + "_" + suffix
            span = getattr(setup, key).span
            if span_gap(sheet_span, span) >= -TOLERANCE:
                continue
            active.add(family)
            if any(penetrates(mesh, span, profile) for profile in profiles[family]):
                return Finding("collision", f"Interférence tôle–outil avec {label} {suffix.upper()}.",
                               ("sheet", key))
    if mount and any(abs(span_gap(a.span,b.span))>1e-6 for a,b in ((setup.punch_a,setup.punch_b),(setup.die_a,setup.die_b))):
        return mount
    if len(active) != 2:
        return Finding("unverified", "Tôle hors de portée d’un type d’outil.")
    return Finding("clear", "Aucune interférence détectée à cet angle.")
